"""Layer 2: store an immutable GovTrack revision and reconcile it into cases.

Each distinct source record gets exactly one case status. Only records that are
reviewed, unambiguous, and matched to a Bioguide ID by exact identifier are
published; everything else is withheld and counted, never guessed.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import delete, func, insert, select, union
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.accountability_review import ReviewManifest, current_manifest
from app.db import async_session_factory
from app.models.accountability import (
    AccountabilityIntake,
    AccountabilityReconciliation,
    AccountabilityRecord,
)
from app.models.crosswalk import IdCrosswalk
from app.models.legislator_identity import LegislatorIdentity
from app.models.member import Member
from app.normalize.dates import normalize_date_range
from app.pipelines.govtrack_misconduct import (
    MAX_BYTES,
    SOURCE_REVISION,
    SOURCE_UPDATED_AT,
    STAGING_PATH,
    content_digest,
    record_fingerprint,
)
from app.schemas.accountability import (
    STATUS_TAGS,
    CaseStatus,
    GovTrackRecordRaw,
    GovTrackSnapshotRaw,
    IdentityStatus,
    Lineage,
    source_status,
    split_tags,
)

logger = logging.getLogger(__name__)
_CHUNK = 1000
CASE_STATUSES: tuple[CaseStatus, ...] = (
    "published",
    "withheld_review",
    "withheld_ambiguous",
    "withheld_identity",
    "withheld_manual",
)
LINEAGES: tuple[Lineage, ...] = ("baseline", "unchanged", "corrected", "new")


@dataclass(frozen=True)
class PriorCase:
    case_id: str
    reviewed: bool


@dataclass(frozen=True)
class Identity:
    bioguide_id: str | None
    status: IdentityStatus
    note: str | None = None


@dataclass(frozen=True)
class Reconciliation:
    rows: list[dict]
    counts: dict[str, int]


def mint_case_id(fingerprint: str) -> str:
    return f"gtm-{fingerprint[:16]}"


def resolve_identity(person: int, candidates: set[str], manifest: ReviewManifest) -> Identity:
    """Exact GovTrack-ID resolution; a reviewed override wins, a name never does."""
    override = manifest.identity_overrides.get(person)
    if override is not None:
        if override.bioguide_id is None:
            return Identity(None, "unmapped", override.note)
        return Identity(override.bioguide_id, "matched", override.note)
    if len(candidates) == 1:
        return Identity(next(iter(candidates)), "matched")
    return Identity(None, "ambiguous" if candidates else "unmapped")


def normalize_record(record: GovTrackRecordRaw) -> dict:
    """Source wording and tags verbatim; dates keep their source precision.
    GovTrack's debugging `name` is dropped so it can never be shown as identity."""
    consequences = []
    for event in record.consequences:
        when = normalize_date_range(event.date)
        if when is None:
            raise ValueError("GovTrack consequence is missing its required date")
        consequences.append(
            {
                "date": {
                    "value": when.value,
                    "precision": when.precision,
                    "earliest": when.earliest.isoformat(),
                    "latest": when.latest.isoformat(),
                },
                "body": event.body,
                "action": event.action,
                "text": event.text,
                "links": event.links(),
                "tags": split_tags(event.tags),
            }
        )
    return {
        "allegation": record.allegation,
        "text": record.text,
        "tags": split_tags(record.tags),
        "consequences": consequences,
    }


def _row(
    revision: str,
    fingerprint: str,
    record: GovTrackRecordRaw,
    *,
    case_id: str,
    occurrences: int,
    identity: Identity,
    lineage: Lineage,
    reviewed: bool,
    case_status: CaseStatus,
) -> dict:
    normalized = normalize_record(record)
    events = normalized["consequences"]
    return {
        "revision": revision,
        "record_sha256": fingerprint,
        "case_id": case_id,
        "source_occurrences": occurrences,
        "person": record.person,
        "bioguide_id": identity.bioguide_id,
        "identity_status": identity.status,
        "identity_note": identity.note,
        "lineage": lineage,
        "reviewed": reviewed,
        "case_status": case_status,
        "source_status": source_status(record.tags),
        "topic_tags": [tag for tag in normalized["tags"] if tag not in STATUS_TAGS],
        "outcome_tags": sorted({tag for event in events for tag in event["tags"]}),
        "first_date": min(date.fromisoformat(event["date"]["earliest"]) for event in events),
        "last_date": max(date.fromisoformat(event["date"]["latest"]) for event in events),
        "record": normalized,
    }


def reconcile(
    records: list[GovTrackRecordRaw],
    *,
    revision: str,
    previous: dict[str, PriorCase] | None,
    identities: dict[int, set[str]],
    manifest: ReviewManifest,
) -> Reconciliation:
    """Assign case identity and one status to every source record.

    `previous` maps fingerprints of the previous reconciled revision to their
    cases, or is None when no earlier revision has been reconciled. Exact
    unchanged records keep their case; an edited record is a new case unless
    the manifest links it to the case it corrects. Duplicates and splits are
    withheld as ambiguous rather than resolved by position or similarity.
    """
    fingerprints = [record_fingerprint(record) for record in records]
    occurrences = Counter(fingerprints)
    first: dict[str, GovTrackRecordRaw] = {}
    for fingerprint, record in zip(fingerprints, records, strict=True):
        first.setdefault(fingerprint, record)
    previous_cases = {prior.case_id for prior in (previous or {}).values()}

    decided: dict[str, tuple[str, Lineage, bool]] = {}
    for fingerprint in first:
        link = manifest.case_links.get(fingerprint)
        prior = (previous or {}).get(fingerprint)
        if prior is not None:
            if link is not None and link.case_id != prior.case_id:
                raise ValueError(
                    f"manifest links unchanged record {fingerprint} to a different case"
                )
            reviewed = prior.reviewed or fingerprint in manifest.approved_new
            decided[fingerprint] = (prior.case_id, "unchanged", reviewed)
        elif link is not None:
            if link.case_id not in previous_cases:
                raise ValueError(
                    f"manifest links {fingerprint} to {link.case_id}, which is not in the "
                    "previous revision"
                )
            decided[fingerprint] = (link.case_id, "corrected", True)
        elif previous is None and revision == manifest.baseline_revision:
            decided[fingerprint] = (mint_case_id(fingerprint), "baseline", True)
        else:
            decided[fingerprint] = (
                mint_case_id(fingerprint),
                "new",
                fingerprint in manifest.approved_new,
            )

    claims = Counter(case_id for case_id, _lineage, _reviewed in decided.values())
    rows: list[dict] = []
    counts = Counter[str]()
    for fingerprint, record in first.items():
        case_id, lineage, reviewed = decided[fingerprint]
        identity = resolve_identity(record.person, identities.get(record.person, set()), manifest)
        status: CaseStatus
        if occurrences[fingerprint] > 1 or claims[case_id] > 1:
            status = "withheld_ambiguous"
        elif not reviewed:
            status = "withheld_review"
        elif case_id in manifest.withheld_cases:
            status = "withheld_manual"
        elif identity.status != "matched":
            status = "withheld_identity"
        else:
            status = "published"
        rows.append(
            _row(
                revision,
                fingerprint,
                record,
                case_id=case_id,
                occurrences=occurrences[fingerprint],
                identity=identity,
                lineage=lineage,
                reviewed=reviewed,
                case_status=status,
            )
        )
        counts[status] += occurrences[fingerprint]
        counts[lineage] += occurrences[fingerprint]

    current_cases = {row["case_id"] for row in rows}
    result = {key: counts[key] for key in (*CASE_STATUSES, *LINEAGES)}
    result["source_records"] = len(records)
    result["removed"] = len(previous_cases - current_cases)
    return Reconciliation(rows=rows, counts=result)


def _validated_snapshot(path: Path) -> GovTrackSnapshotRaw:
    if path.stat().st_size > MAX_BYTES * 8:
        raise ValueError("GovTrack staging exceeds the intake byte limit")
    try:
        snapshot = GovTrackSnapshotRaw.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise ValueError("GovTrack staging snapshot is invalid") from exc
    if snapshot.revision != SOURCE_REVISION or snapshot.source_updated_at != SOURCE_UPDATED_AT:
        raise ValueError("GovTrack staging does not match the reviewed source pin")
    if snapshot.content_sha256 != content_digest(snapshot.records):
        raise ValueError("GovTrack staging content digest does not match")
    return snapshot


async def load_accountability(path: Path = STAGING_PATH) -> int:
    snapshot = _validated_snapshot(path)
    manifest = current_manifest()

    async with async_session_factory() as session:
        async with session.begin():
            values = {
                "revision": snapshot.revision,
                "source_sha256": snapshot.source_sha256,
                "content_sha256": snapshot.content_sha256,
                "source_updated_at": snapshot.source_updated_at,
                "fetched_at": snapshot.fetched_at,
                "record_count": snapshot.record_count,
                "records": [record.model_dump(mode="json") for record in snapshot.records],
            }
            statement = pg_insert(AccountabilityIntake).values(values)
            stored = await session.execute(
                statement.on_conflict_do_update(
                    index_elements=[AccountabilityIntake.revision],
                    set_={
                        "fetched_at": func.greatest(
                            AccountabilityIntake.fetched_at, statement.excluded.fetched_at
                        )
                    },
                    where=(
                        (AccountabilityIntake.source_sha256 == statement.excluded.source_sha256)
                        & (AccountabilityIntake.content_sha256 == statement.excluded.content_sha256)
                    ),
                ).returning(AccountabilityIntake.revision)
            )
            if stored.scalar_one_or_none() is None:
                raise ValueError("GovTrack immutable revision has conflicting content")

            previous_revision = await session.scalar(
                select(AccountabilityReconciliation.revision)
                .join(
                    AccountabilityIntake,
                    AccountabilityIntake.revision == AccountabilityReconciliation.revision,
                )
                .where(AccountabilityIntake.source_updated_at < snapshot.source_updated_at)
                .order_by(AccountabilityIntake.source_updated_at.desc())
                .limit(1)
            )
            previous: dict[str, PriorCase] | None = None
            if previous_revision is not None:
                previous = {
                    row.record_sha256: PriorCase(row.case_id, row.reviewed)
                    for row in await session.execute(
                        select(
                            AccountabilityRecord.record_sha256,
                            AccountabilityRecord.case_id,
                            AccountabilityRecord.reviewed,
                        ).where(AccountabilityRecord.revision == previous_revision)
                    )
                }

            people = {record.person for record in snapshot.records}
            if not await session.scalar(select(LegislatorIdentity.bioguide_id).limit(1)):
                # Without it every former member would be withheld as unmapped.
                raise ValueError(
                    "historical identities are not loaded; refresh legislators_historical first"
                )
            identities: dict[int, set[str]] = {}
            for model in (LegislatorIdentity, IdCrosswalk):
                for person, bioguide in await session.execute(
                    select(model.govtrack, model.bioguide_id).where(model.govtrack.in_(people))
                ):
                    identities.setdefault(person, set()).add(bioguide)

            targets = {
                override.bioguide_id
                for override in manifest.identity_overrides.values()
                if override.bioguide_id is not None
            }
            if targets:
                known = set(
                    (
                        await session.scalars(
                            union(
                                select(Member.bioguide_id).where(Member.bioguide_id.in_(targets)),
                                select(LegislatorIdentity.bioguide_id).where(
                                    LegislatorIdentity.bioguide_id.in_(targets)
                                ),
                            )
                        )
                    ).all()
                )
                if targets - known:
                    raise ValueError(
                        f"identity overrides name unknown Bioguide IDs: {sorted(targets - known)}"
                    )

            result = reconcile(
                snapshot.records,
                revision=snapshot.revision,
                previous=previous,
                identities=identities,
                manifest=manifest,
            )
            # Re-running a revision recomputes it; the cascade drops its records.
            await session.execute(
                delete(AccountabilityReconciliation).where(
                    AccountabilityReconciliation.revision == snapshot.revision
                )
            )
            await session.execute(
                insert(AccountabilityReconciliation).values(
                    revision=snapshot.revision,
                    previous_revision=previous_revision,
                    reconciled_at=datetime.now(UTC),
                    manifest_sha256=manifest.digest(),
                    **result.counts,
                )
            )
            for start in range(0, len(result.rows), _CHUNK):
                await session.execute(
                    insert(AccountabilityRecord), result.rows[start : start + _CHUNK]
                )

    logger.info(
        "GovTrack %s: %d records -> %s",
        snapshot.revision[:12],
        snapshot.record_count,
        ", ".join(f"{key} {value}" for key, value in result.counts.items()),
    )
    return snapshot.record_count
