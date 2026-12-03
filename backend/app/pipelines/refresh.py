"""Per-source refresh orchestration: pull -> normalize -> record status.

The single entry point both the scheduler and manual/deploy runs call, so
pipeline_status and source_runs stay consistent no matter how a refresh is
triggered. Add a new source by registering it in app/sources.py, writing its
refresh_* coroutine, adding it to REFRESHERS through runs.tracked, and giving it
a scheduler job (tests/test_sources.py checks all three line up).

Run directly: `python -m app.pipelines.refresh` (refreshes the core sources) — this
is what scripts/deploy.sh invokes on the legacy VM. On the deployment platform,
run it inside the `worker` container, which owns scheduled refreshes.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from functools import partial

from sqlalchemy import select

from app.config import settings
from app.db import async_session_factory
from app.models.member import Member
from app.models.pipeline_status import PipelineStatusRow
from app.normalize.accountability import load_accountability
from app.normalize.agencies import load_agencies
from app.normalize.bill_index import load_bill_index
from app.normalize.bills import normalize_and_load as normalize_bills
from app.normalize.campaign_money import load_campaign_money
from app.normalize.committee_meetings import load_committee_meetings
from app.normalize.committees import load_committees
from app.normalize.court_opinions import load_court_opinions, load_supreme_court
from app.normalize.crosswalk import load_crosswalk
from app.normalize.elections import load_candidates
from app.normalize.election_calendar import load_calendar
from app.normalize.executive_common import read_source_state
from app.normalize.federal_register import load_federal_register
from app.normalize.finance import load_finance
from app.normalize.govinfo import load_govinfo_presidential
from app.normalize.judges import load_judges
from app.normalize.judicial_vacancies import load_vacancies
from app.normalize.legislator_identities import load_legislator_identities
from app.normalize.member_sponsored import load_member_sponsored
from app.normalize.members import normalize_and_load
from app.normalize.nominations import known_update_dates, load_nominations
from app.normalize.votes import known_vote_numbers
from app.normalize.votes import normalize_and_load as normalize_votes
from app.normalize.zip_districts import load_zip_districts
from app.pipelines import (
    congress_bill_index,
    congress_committee_meetings,
    congress_gov_bills,
    congress_legislators,
    congress_member_sponsored,
    congress_nominations,
    fec_candidates,
    fec_candidate_totals,
    fec_election_calendar,
    fec_finance,
    federal_register,
    fjc_judges,
    govinfo_presidential,
    govinfo_uscourts,
    govtrack_misconduct,
    house_clerk_votes,
    legislators_historical,
    senate_lis_votes,
    supreme_court_opinions,
    usaspending_agencies,
    uscourts_vacancies,
    voteview_senate_votes,
    zip_crosswalk,
)
from app.pipelines.batch import BatchResult
from app.pipelines.runs import RunSkippedError, TrackedRefresh, current_run_id, note_batch, tracked
from app.pipelines.status import record_run, send_alert
from app.services.bill_enrich import backfill_unenriched
from app.services.upstream import UpstreamCapacityError, UpstreamUnavailableError

logger = logging.getLogger(__name__)

_SEAT_CHANGE_LIST_CAP = 12
_FR_FULL_SWEEP_AGE = timedelta(days=7)
# The bootstrap drain waits out a spent request budget instead of stopping; these
# bound one wait and the consecutive waits without progress.
_DRAIN_MAX_WAIT_SECONDS = 3600
_DRAIN_MAX_BUDGET_WAITS = 6


class VoteRefreshIncompleteError(RuntimeError):
    """A degraded vote refresh must not be retried as a whole batch."""


class RosterChangeWithheldError(RuntimeError):
    """Departures were found but not applied; an operator must review them.
    Retrying can't change the outcome, so it isn't retried."""


async def _held_house_districts() -> set[str]:
    """The set of currently-held House seats, keyed like the map (STATE-DISTRICT,
    at-large = STATE-0). A district absent from this set is vacant."""
    async with async_session_factory() as session:
        rows = (
            await session.execute(
                select(Member.state, Member.district).where(
                    Member.chamber == "house", Member.in_office.is_(True)
                )
            )
        ).all()
    return {f"{state}-{district if district is not None else 0}" for state, district in rows}


async def _alert_seat_changes(before: set[str], after: set[str]) -> None:
    """Notify (log + webhook) when House seats flip vacant<->filled between roster
    refreshes — e.g. a special-election winner being seated. Skips the very first
    load (empty `before`) so we don't alert on all 435 seats at once."""
    if not before:
        return
    for label, changed in (
        ("newly filled", sorted(after - before)),
        ("newly vacant", sorted(before - after)),
    ):
        if not changed:
            continue
        shown = ", ".join(changed[:_SEAT_CHANGE_LIST_CAP])
        overflow = len(changed) - _SEAT_CHANGE_LIST_CAP
        extra = f" (+{overflow} more)" if overflow > 0 else ""
        msg = f"GovMap: {len(changed)} House seat(s) {label} — {shown}{extra}"
        logger.info(msg)
        await send_alert(msg)


async def refresh_members(*, allow_roster_turnover: bool = False) -> None:
    """The congress-legislators source family: one pull (legislators +
    committees + memberships), normalized into members, member_terms,
    id_crosswalk, committees, and committee_memberships. Order matters — members
    first (crosswalk + memberships FK it), then committees (memberships FK them).

    Departures beyond the normalizer's guard are withheld: the run is recorded
    'partial', an alert is sent, and RosterChangeWithheldError is raised. An
    operator confirms a real turnover with `allow_roster_turnover`."""
    source = "congress_legislators"
    try:
        held_before = await _held_house_districts()
        # The pull is synchronous (requests) — run it off the event loop.
        pull = await asyncio.to_thread(congress_legislators.run)
        roster = await normalize_and_load(
            roster_complete=pull.skipped_legislators == 0,
            allow_turnover=allow_roster_turnover,
            source_run_id=current_run_id(),
        )
        await load_crosswalk()
        await load_committees()
        if roster.withheld:
            status, detail = "partial", roster.withheld
        else:
            status = "ok"
            detail = (
                f"marked {len(roster.departed)} member(s) departed: {', '.join(roster.departed)}"
                if roster.departed
                else None
            )
        await record_run(source, roster.count, status, detail)
        logger.info(
            "refresh %s: %s (%d members + crosswalk + committees)", source, status, roster.count
        )
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise
    if roster.withheld:
        await send_alert(f"GovMap roster change needs review: {roster.withheld}")
        raise RosterChangeWithheldError(roster.withheld)
    # Roster refreshed + status recorded. Surface any seat that flipped vacant<->
    # filled. Best-effort: a hiccup here must never fail an otherwise-good refresh.
    try:
        await _alert_seat_changes(held_before, await _held_house_districts())
    except Exception:
        logger.warning("refresh %s: seat-change check failed", source, exc_info=True)


async def _record_batch(source: str, count: int, result: BatchResult, noun: str) -> str:
    """Record a batch pull: 'partial' when it stopped early or lost too many items
    (last_success then stays put, so staleness stays visible), else 'ok'."""
    status = "partial" if result.degraded else "ok"
    note_batch(source, result)
    await record_run(source, count, status, result.describe(noun))
    return status


async def refresh_bills() -> None:
    """Congress.gov bills: pull the most-recently-updated current-Congress bills
    (detail + actions + cosponsors) and normalize into bills/bill_actions/
    cosponsors. Independent of refresh_members — no shared FKs (sponsor/
    cosponsor bioguide columns are unenforced), so it can run in any order."""
    source = "congress_gov_bills"
    try:
        result = await asyncio.to_thread(congress_gov_bills.run)
        count = await normalize_bills()
        status = await _record_batch(source, count, result, "bills")
        logger.info("refresh %s: %s (%d bills + actions + cosponsors)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def _pull_senate_votes(known: frozenset[int]) -> str:
    """Try official LIS, then Voteview; return the source that staged the data."""
    try:
        await asyncio.to_thread(partial(senate_lis_votes.run, known=known))
        return senate_lis_votes.SOURCE_NAME
    except Exception as exc:
        logger.warning("votes: official senate LIS pull failed, falling back to Voteview: %s", exc)
    await asyncio.to_thread(partial(voteview_senate_votes.run, known=known))
    return voteview_senate_votes.SOURCE_NAME


async def refresh_votes() -> None:
    """Roll-call votes from two chambers (House Clerk XML; Senate LIS XML with a
    Voteview CSV fallback), normalized together. Each chamber pulls every roll
    call of the configured session it hasn't stored yet plus its newest
    VOTES_LIMIT, so any database converges on the complete session. The two
    chambers are independent — one chamber's sources being down still loads the
    other (recorded as 'partial'). Incomplete refreshes raise after recording
    status, so the CLI reports degradation without retrying the whole batch.
    A fallback is partial: Voteview excludes some roll
    calls and its freshness relative to the official feed is not established.
    LIS positions resolve LIS->Bioguide via
    id_crosswalk in the normalizer; Voteview positions carry Bioguide ids."""
    source = "votes"
    failed: list[str] = []
    notes: list[str] = []
    used_fallback = False
    congress, session = settings.congress_number, settings.congress_session
    try:
        try:
            known_house = await known_vote_numbers("house", congress, session)
            await asyncio.to_thread(partial(house_clerk_votes.run, known=known_house))
        except Exception as exc:
            failed.append("house")
            logger.warning("votes: house pull failed: %s", exc)
        try:
            known_senate = await known_vote_numbers("senate", congress, session)
            senate_source = await _pull_senate_votes(known_senate)
            if senate_source != senate_lis_votes.SOURCE_NAME:
                used_fallback = True
                notes.append(
                    f"senate via {senate_source} fallback (senate.gov LIS unavailable; "
                    "official coverage/freshness unverified)"
                )
        except Exception as exc:
            failed.append("senate")
            logger.warning("votes: senate pull failed (official LIS and Voteview fallback): %s", exc)
        if len(failed) == 2:
            raise VoteRefreshIncompleteError("both House and Senate vote pulls failed")
        count = await normalize_votes(
            include_house="house" not in failed, include_senate="senate" not in failed
        )
        status = "partial" if failed or used_fallback else "ok"
        if failed:
            notes.insert(0, f"chamber(s) failed: {', '.join(failed)}")
        detail = "; ".join(notes) or None
        await record_run(source, count, status, detail)
        logger.info("refresh votes: %s (%d votes; %s)", status, count, detail or "all official sources")
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise
    if status == "partial":
        raise VoteRefreshIncompleteError(detail)


async def refresh_sponsored_bills() -> None:
    """Per-member sponsored legislation → complete sponsored-bill coverage for
    the current Congress. Reads the legislators staging file (so refresh_members
    should have run first) and upserts index rows into `bills`. Independent of
    refresh_bills — the upsert is on bill_id and doesn't touch the enriched
    actions/cosponsors."""
    source = "member_sponsored"
    try:
        result = await asyncio.to_thread(congress_member_sponsored.run)
        count = await load_member_sponsored()
        status = await _record_batch(source, count, result, "members")
        logger.info("refresh %s: %s (%d sponsored bills)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_bill_index() -> None:
    """Every bill of the current Congress from the Congress.gov bill list,
    upserted as index rows so the stored bill count matches Congress.gov no
    matter when the database was created. Never overwrites enriched detail. A
    list that returns fewer bills than it reports is recorded 'partial'."""
    source = congress_bill_index.SOURCE_NAME
    try:
        result = await asyncio.to_thread(congress_bill_index.run)
        count = await load_bill_index()
        status = "partial" if result.degraded else "ok"
        note_batch(source, result)
        detail = (
            f"{result.failed} of {result.total} listed bills were not returned"
            if result.failed
            else None
        )
        await record_run(source, count, status, detail)
        logger.info("refresh %s: %s (%d listed bills)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_finance() -> None:
    """FEC campaign-finance totals per member. Reads the legislators staging file
    for FEC candidate ids (so refresh_members should have run first) and upserts
    into member_finance. Requires FEC_API_KEY — without it this records a
    non-fatal error (like the bills pipeline without a Congress.gov key)."""
    source = "fec_finance"
    try:
        await asyncio.to_thread(fec_finance.run)
        count = await load_finance()
        await record_run(source, count, "ok")
        logger.info("refresh %s: ok (%d finance rows)", source, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_election_candidates() -> None:
    """Complete OpenFEC candidate snapshot for the configured FEC cycle."""
    source = "fec_candidates"
    try:
        result = await asyncio.to_thread(fec_candidates.run)
        count = await load_candidates()
        status = await _record_batch(source, count, result, "candidates")
        logger.info("refresh %s: %s (%d candidates)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_election_calendar() -> None:
    """Complete OpenFEC Election Dates snapshot for the configured FEC cycle year."""
    source = "fec_election_calendar"
    try:
        result = await asyncio.to_thread(fec_election_calendar.run)
        count = await load_calendar()
        status = await _record_batch(source, count, result, "election dates")
        logger.info("refresh %s: %s (%d election dates)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_campaign_money() -> None:
    """Complete FEC candidate-finance and committee-linkage bulk snapshots."""
    source = "fec_candidate_totals"
    try:
        result = await asyncio.to_thread(fec_candidate_totals.run)
        count = await load_campaign_money()
        status = await _record_batch(source, count, result, "candidate summaries")
        logger.info("refresh %s: %s (%d candidate summaries)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_committee_meetings() -> None:
    """Committee meetings from Congress.gov (detail per event) → committee_meetings.
    Independent of the other sources except the committees FK, so refresh_members
    should have run first (it does, on every deploy). Full-replace load."""
    source = "committee_meetings"
    try:
        result = await asyncio.to_thread(congress_committee_meetings.run)
        count = await load_committee_meetings()
        status = await _record_batch(source, count, result, "meetings")
        logger.info("refresh %s: %s (%d meetings)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_legislator_identities() -> None:
    """Pinned historical Bioguide <-> GovTrack reference for former members.
    Replaces legislator_identities only; never touches the current roster."""
    source = "legislators_historical"
    try:
        result = await asyncio.to_thread(legislators_historical.run)
        count = await load_legislator_identities()
        status = await _record_batch(source, count, result, "historical identities")
        logger.info("refresh %s: %s (%d historical identities)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_accountability_intake() -> None:
    """Pinned GovTrack revision: store it, then reconcile every record into
    exactly one published or withheld case (app/accountability_review.py)."""
    source = "govtrack_misconduct"
    try:
        result = await asyncio.to_thread(govtrack_misconduct.run)
        count = await load_accountability()
        status = await _record_batch(source, count, result, "reconciled source records")
        logger.info("refresh %s: %s (%d reconciled records)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_agencies() -> None:
    """Toptier agency directory with budgetary resources, cumulative obligations
    and subcomponents from USAspending. Replaces the agency tables."""
    source = usaspending_agencies.SOURCE_NAME
    try:
        result = await asyncio.to_thread(usaspending_agencies.run)
        count = await load_agencies()
        status = await _record_batch(source, count, result, "agencies")
        logger.info("refresh %s: %s (%d agencies)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_federal_register() -> None:
    """Federal Register agencies plus presidential documents, rules and proposed
    rules. Recent months daily; the whole window since 2021-01-20 when no full
    sweep has completed in the last week, so edits and corrections to older
    documents are picked up."""
    source = federal_register.SOURCE_NAME
    try:
        state = await read_source_state(source)
        last_sweep = state.full_sweep_at if state else None
        full_sweep = last_sweep is None or datetime.now(UTC) - last_sweep > _FR_FULL_SWEEP_AGE
        result = await asyncio.to_thread(partial(federal_register.run, full_sweep=full_sweep))
        count = await load_federal_register()
        status = await _record_batch(source, count, result, "documents")
        logger.info("refresh %s: %s (%d documents, full sweep %s)", source, status, count, full_sweep)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_govinfo_presidential() -> None:
    """GovInfo Compilation of Presidential Documents package listings changed
    since the stored checkpoint. Needs GOVINFO_API_KEY; without it the run is
    recorded as an error naming the missing key."""
    source = govinfo_presidential.SOURCE_NAME
    try:
        state = await read_source_state(source)
        checkpoint = state.checkpoint if state else None
        result = await asyncio.to_thread(partial(govinfo_presidential.run, checkpoint=checkpoint))
        count = await load_govinfo_presidential()
        status = await _record_batch(source, count, result, "packages")
        logger.info("refresh %s: %s (%d packages)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_nominations(*, drain: bool = False) -> None:
    """Civilian nominations for the current Congress from Congress.gov. Only new
    or changed nominations are fetched in detail, a bounded batch at a time;
    batches repeat while a backlog remains, up to
    NOMINATIONS_MAX_BATCHES_PER_RUN per run, so a new database catches up
    within a few runs. Each batch is loaded before the next starts, so a budget
    stop never loses fetched work. ``drain`` (the bootstrap) has no batch limit
    and waits out the request budget instead of stopping."""
    source = congress_nominations.SOURCE_NAME
    batches = budget_waits = 0
    total = succeeded = failed = count = 0
    stopped: str | None = None
    incomplete = False
    backlog: int | None = None
    try:
        while True:
            known = await known_update_dates(settings.congress_number)
            try:
                result = await asyncio.to_thread(partial(congress_nominations.run, known=known))
            except UpstreamCapacityError as exc:
                if drain and budget_waits < _DRAIN_MAX_BUDGET_WAITS:
                    budget_waits += 1
                    wait = min(exc.retry_after, _DRAIN_MAX_WAIT_SECONDS)
                    logger.info("refresh %s: request budget spent; resuming in %ds", source, wait)
                    await asyncio.sleep(wait)
                    continue
                if not batches:
                    raise
                logger.warning(
                    "refresh %s: request budget spent after %d batch(es); the backlog "
                    "continues next run", source, batches,
                )
                break
            count += await load_nominations()
            batches += 1
            budget_waits = 0
            total += result.total
            succeeded += result.succeeded
            failed += result.failed
            stopped = result.stopped
            incomplete = incomplete or result.incomplete
            state = await read_source_state(source)
            previous, backlog = backlog, (state.backlog if state else None) or 0
            if (
                backlog == 0
                or result.degraded
                or not result.succeeded
                or (previous is not None and backlog >= previous)
                or (not drain and batches >= settings.nominations_max_batches_per_run)
            ):
                break
        combined = BatchResult(
            total=total, succeeded=succeeded, failed=failed, stopped=stopped, incomplete=incomplete
        )
        status = await _record_batch(source, count, combined, "nominations")
        logger.info(
            "refresh %s: %s (%d nominations in %d batch(es), backlog %s)",
            source, status, count, batches, backlog,
        )
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_judges() -> None:
    """FJC Biographical Directory: every Article III judge and service record.
    Replaces the judge tables from the complete published export."""
    source = fjc_judges.SOURCE_NAME
    try:
        result = await asyncio.to_thread(fjc_judges.run)
        count = await load_judges()
        status = await _record_batch(source, count, result, "judges")
        logger.info("refresh %s: %s (%d judges)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_judicial_vacancies() -> None:
    """U.S. Courts current, future and emergency vacancy listings and the
    confirmation listing. Each listing replaces its stored report."""
    source = uscourts_vacancies.SOURCE_NAME
    try:
        result = await asyncio.to_thread(uscourts_vacancies.run)
        count = await load_vacancies()
        status = await _record_batch(source, count, result, "listing rows")
        logger.info("refresh %s: %s (%d listing rows)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_court_opinions() -> None:
    """GovInfo USCOURTS case packages modified since the stored checkpoint, in
    bounded day slices. Needs GOVINFO_API_KEY; without it the run is recorded
    as an error naming the missing key."""
    source = govinfo_uscourts.SOURCE_NAME
    try:
        state = await read_source_state(source)
        checkpoint = state.checkpoint if state else None
        result = await asyncio.to_thread(partial(govinfo_uscourts.run, checkpoint=checkpoint))
        count = await load_court_opinions()
        status = await _record_batch(source, count, result, "packages")
        logger.info("refresh %s: %s (%d packages)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_supreme_court() -> None:
    """Supreme Court slip opinions for the current and previous October Terms."""
    source = supreme_court_opinions.SOURCE_NAME
    try:
        result = await asyncio.to_thread(supreme_court_opinions.run)
        count = await load_supreme_court()
        status = await _record_batch(source, count, result, "opinions")
        logger.info("refresh %s: %s (%d opinions)", source, status, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_backfill_bills() -> None:
    """Rolling enrichment of the sponsored-legislation "stub" bills: each run
    enriches the next batch of not-yet-enriched bills (actions + cosponsors +
    summary + text link), most-recently-active first, so the full ~17k corpus
    fills in over successive scheduled runs. On-demand enrichment (routers/bills)
    already covers any bill a visitor opens; this walks the long tail. Bounded
    per run (bills_backfill_per_run) to stay under the Congress.gov rate limit."""
    source = "backfill_bills"
    try:
        result = await backfill_unenriched(settings.bills_backfill_per_run)
        status = await _record_batch(source, result.succeeded, result, "bills")
        logger.info("refresh %s: %s (%d bills enriched this run)", source, status, result.succeeded)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


async def refresh_zip_districts() -> None:
    """ZIP→congressional-district crosswalk from HUD's USPS ZIP crosswalk API.
    Rare-change data (moves only on redistricting), but cheap to reload;
    a full replace keeps stale mappings from lingering. Independent of the other
    sources — no shared FKs."""
    source = "zip_districts"
    try:
        await asyncio.to_thread(zip_crosswalk.run)
        count = await load_zip_districts()
        await record_run(source, count, "ok")
        logger.info("refresh %s: ok (%d ZIP→district rows)", source, count)
    except Exception as exc:
        await record_run(source, 0, "error", str(exc))
        logger.exception("refresh %s failed", source)
        raise


# Every refresher is wrapped by runs.tracked: it holds the source's advisory
# lock while it runs and records a source_runs row (see app/pipelines/runs.py).
# The second name is the source registered in app/sources.py.

# Fast / essential sources refreshed on EVERY deploy (the CLI default). Each is
# a modest, well-behaved pull, so the deploy stays quick.
CORE_REFRESHERS: dict[str, TrackedRefresh] = {
    "members": tracked("congress_legislators", refresh_members),
    "bills": tracked("congress_gov_bills", refresh_bills),
    "votes": tracked("votes", refresh_votes),
}

# Heavier / slow-cadence / rate-limited sources kept OFF the deploy hot path.
# Some make hundreds of third-party calls (FEC is throttled to ~1000/hr);
# others are bounded snapshots not needed for core deploy readiness.
# They run on their own scheduler cadence (see app/scheduler.py) and on
# demand, e.g.:  docker compose exec worker python -m app.pipelines.refresh finance
# (`backend` instead of `worker` on the legacy single-VM compose).
# member_sponsored and finance read the legislators staging that refresh_members
# writes in the same container, so a members refresh must have run there first:
# the 07:00 members job precedes the 08:00 and 09:00 jobs, the worker's staging
# volume keeps that file across redeploys, and the legacy deploy runs members.
EXTRA_REFRESHERS: dict[str, TrackedRefresh] = {
    "sponsored_bills": tracked("member_sponsored", refresh_sponsored_bills),
    # Before backfill_bills, so a new database's first backfill already sees
    # every bill of the Congress.
    "bill_index": tracked(congress_bill_index.SOURCE_NAME, refresh_bill_index),
    "finance": tracked("fec_finance", refresh_finance),
    "election_candidates": tracked("fec_candidates", refresh_election_candidates),
    "election_calendar": tracked("fec_election_calendar", refresh_election_calendar),
    "money_totals": tracked("fec_candidate_totals", refresh_campaign_money),
    # Identities first so `refresh all` reconciles against a loaded reference.
    "legislators_historical": tracked("legislators_historical", refresh_legislator_identities),
    "accountability_intake": tracked("govtrack_misconduct", refresh_accountability_intake),
    "zip_districts": tracked("zip_districts", refresh_zip_districts),
    "committee_meetings": tracked("committee_meetings", refresh_committee_meetings),
    "backfill_bills": tracked("backfill_bills", refresh_backfill_bills),
    "agencies": tracked(usaspending_agencies.SOURCE_NAME, refresh_agencies),
    "federal_register": tracked(federal_register.SOURCE_NAME, refresh_federal_register),
    "govinfo_presidential": tracked(
        govinfo_presidential.SOURCE_NAME, refresh_govinfo_presidential
    ),
    "nominations": tracked(congress_nominations.SOURCE_NAME, refresh_nominations),
    "judges": tracked(fjc_judges.SOURCE_NAME, refresh_judges),
    "judicial_vacancies": tracked(uscourts_vacancies.SOURCE_NAME, refresh_judicial_vacancies),
    "court_opinions": tracked(govinfo_uscourts.SOURCE_NAME, refresh_court_opinions),
    "supreme_court": tracked(supreme_court_opinions.SOURCE_NAME, refresh_supreme_court),
}

# Full registry (deploy core + extras) — the target for a manual `refresh all`.
REFRESHERS: dict[str, TrackedRefresh] = {**CORE_REFRESHERS, **EXTRA_REFRESHERS}

# Failures that retrying can't fix: a known upstream outage, an exhausted
# request budget, a degraded vote batch, a withheld roster change, or another
# run of the same source already in progress.
_NOT_RETRIED = (
    UpstreamUnavailableError,
    UpstreamCapacityError,
    fec_finance.FecRateLimited,
    VoteRefreshIncompleteError,
    RosterChangeWithheldError,
    RunSkippedError,
    fec_candidates.CandidateSnapshotIncompleteError,
    fec_election_calendar.CalendarSnapshotIncompleteError,
    fec_candidate_totals.CampaignMoneySnapshotIncompleteError,
    govtrack_misconduct.GovTrackSnapshotInvalidError,
    legislators_historical.IdentitySnapshotInvalidError,
    usaspending_agencies.AgencySnapshotInvalidError,
    federal_register.FederalRegisterSnapshotInvalidError,
    govinfo_presidential.GovInfoNotConfiguredError,
    govinfo_presidential.GovInfoSnapshotInvalidError,
    congress_nominations.NominationListInvalidError,
    congress_bill_index.BillIndexInvalidError,
    fjc_judges.FjcSnapshotInvalidError,
    uscourts_vacancies.VacancySnapshotInvalidError,
    supreme_court_opinions.SupremeCourtSnapshotInvalidError,
)


async def _run_with_retry(
    name: str, fn: Callable[[], Awaitable[None]], retries: int = 2, delay: float = 5.0
) -> bool:
    """Retry unexpected failures, but not the ones in _NOT_RETRIED. Each attempt
    of a tracked refresher records its own source_runs row. Returns True on
    success."""
    for attempt in range(1, retries + 2):
        try:
            await fn()
            return True
        except _NOT_RETRIED as exc:
            logger.error("refresh '%s' failed: %s — not retrying", name, exc)
            return False
        except Exception:
            if attempt <= retries:
                logger.warning("refresh '%s' failed (attempt %d) — retrying in %ss", name, attempt, delay)
                await asyncio.sleep(delay)
            else:
                logger.exception("refresh '%s' failed after %d attempts", name, attempt)
    return False


async def run_refreshers(targets: Mapping[str, Callable[[], Awaitable[None]]]) -> list[str]:
    """Run the given sources. One failing doesn't stop the rest — each records
    its own status. Returns the failed source names so the CLI can exit non-zero
    (a partial load must never pass silently)."""
    failed: list[str] = []
    for name, fn in targets.items():
        if not await _run_with_retry(name, fn):
            failed.append(name)
    if failed:
        logger.error("refresh finished WITH FAILURES: %s", ", ".join(failed))
    else:
        logger.info("refresh: all %d source(s) ok", len(targets))
    return failed


async def refresh_all() -> list[str]:
    """Every registered source (core + extras). Used by a manual `refresh all`;
    the scheduler runs each source on its own cadence instead."""
    return await run_refreshers(REFRESHERS)


def bootstrap_refreshers() -> dict[str, TrackedRefresh]:
    """Every source, in registry order, with nominations drained to an empty
    backlog (waiting out the request budget) rather than one bounded run."""
    return {
        **REFRESHERS,
        "nominations": tracked(
            congress_nominations.SOURCE_NAME, partial(refresh_nominations, drain=True)
        ),
    }


async def _succeeded_sources() -> set[str]:
    async with async_session_factory() as session:
        rows = await session.execute(
            select(PipelineStatusRow.source).where(PipelineStatusRow.last_success.is_not(None))
        )
        return set(rows.scalars().all())


async def _nominations_backlog() -> int:
    state = await read_source_state(congress_nominations.SOURCE_NAME)
    return (state.backlog if state else None) or 0


async def catch_up_at_startup() -> list[str]:
    """Run, in registry order, every source that has never completed a fully
    successful run, so a new database or a newly added source fills at deploy
    time instead of waiting for its first scheduled fire, plus nominations
    while a detail backlog remains (an earlier success says nothing about
    completeness there). Sources that end 'partial' or 'error' stay eligible
    and run again on the next start. Nominations run their bounded batches;
    only the explicit bootstrap drains without limit, so a start never holds
    the shared Congress.gov budget for hours. Returns the names that failed."""
    succeeded = await _succeeded_sources()
    backlog = await _nominations_backlog()
    targets = {
        name: fn
        for name, fn in REFRESHERS.items()
        if fn.source not in succeeded
        or (fn.source == congress_nominations.SOURCE_NAME and backlog)
    }
    if not targets:
        logger.info("startup catch-up: every source has succeeded and nothing is backlogged")
        return []
    logger.info(
        "startup catch-up: %s%s",
        ", ".join(targets),
        f" (nominations backlog {backlog})" if backlog else "",
    )
    return await run_refreshers(targets)


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)

    # Usage:
    #   python -m app.pipelines.refresh            # deploy default: CORE only
    #   python -m app.pipelines.refresh all        # every source (core + extras)
    #   python -m app.pipelines.refresh bootstrap  # every source, nominations
    #       # drained to an empty backlog: the one-time fill for a new database
    #   python -m app.pipelines.refresh finance …  # named source(s), on demand
    #   python -m app.pipelines.refresh members --allow-roster-turnover
    #       # confirm a withheld roster change (more than 3 departures)
    turnover_flag = "--allow-roster-turnover"
    args = [a for a in sys.argv[1:] if a != turnover_flag]
    allow_turnover = turnover_flag in sys.argv[1:]
    targets: Mapping[str, Callable[[], Awaitable[None]]]
    if not args:
        targets = CORE_REFRESHERS
    elif args == ["all"]:
        targets = REFRESHERS
    elif args == ["bootstrap"]:
        targets = bootstrap_refreshers()
    else:
        unknown = [a for a in args if a not in REFRESHERS]
        if unknown:
            sys.exit(
                f"unknown refresher(s): {', '.join(unknown)} — "
                f"choose from {', '.join(REFRESHERS)}, 'all' or 'bootstrap'"
            )
        targets = {a: REFRESHERS[a] for a in args}
    if allow_turnover:
        if "members" not in targets:
            sys.exit(f"{turnover_flag} only applies to the members refresher")
        targets = {
            **targets,
            "members": tracked(
                "congress_legislators", partial(refresh_members, allow_roster_turnover=True)
            ),
        }

    # Non-zero exit on any failure so scripts/deploy.sh surfaces the WARNING
    # (still non-fatal for the deploy — a transient source outage shouldn't
    # block a ship — but never green-and-silent again).
    sys.exit(1 if asyncio.run(run_refreshers(targets)) else 0)
