import asyncio
import json
import os
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import accountability_review as review
from app.db import Base
from app.models.accountability import (
    AccountabilityIntake,
    AccountabilityReconciliation,
    AccountabilityRecord,
)
from app.models.crosswalk import IdCrosswalk
from app.models.legislator_identity import LegislatorIdentity
from app.models.member import Member
from app.normalize import accountability as normalizer
from app.normalize import legislator_identities as identity_normalizer
from app.pipelines import govtrack_misconduct as pipeline
from app.pipelines import legislators_historical, refresh
from app.routers import accountability as accountability_router
from app.routers.accountability import coverage, list_cases
from app.schemas.accountability import GovTrackRecordRaw, GovTrackSnapshotRaw
from app.services import accountability_cases
from app.services.accountability_cases import member_accountability

_NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)
_BASELINE = review.BASELINE_REVISION
_LATER = "1" * 40
_needs_postgres = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="isolated CI PostgreSQL only"
)
_TABLES = [
    Member.__table__,
    IdCrosswalk.__table__,
    LegislatorIdentity.__table__,
    AccountabilityIntake.__table__,
    AccountabilityReconciliation.__table__,
    AccountabilityRecord.__table__,
]


def _record(person: int = 123) -> dict:
    return {
        "person": person,
        "name": "Source debugging label",
        "allegation": "synthetic allegation",
        "text": "Source wording with [a malformed link](not a URL). <script>not rendered</script>",
        "tags": "ethics unresolved",
        "consequences": [
            {
                "date": "2024-02",
                "body": "Example review body",
                "action": "opened an investigation, not a finding",
                "link": ["https://example.org/report", "http://example.org/context"],
            },
            {"date": 2025, "text": "Context only.", "link": "javascript:never-render-me"},
        ],
    }


def _raw(person: int = 123, **changes: object) -> GovTrackRecordRaw:
    return GovTrackRecordRaw.model_validate({**_record(person), **changes})


def _manifest(**changes: object) -> review.ReviewManifest:
    return replace(review.ReviewManifest(_BASELINE, {}, {}, {}, {}), **changes)


def _stage(path: Path, records: list[dict]) -> GovTrackSnapshotRaw:
    snapshot = pipeline.parse_snapshot(json.dumps(records).encode(), fetched_at=_NOW)
    path.write_text(snapshot.model_dump_json(), encoding="utf-8")
    return snapshot


def _reconcile(
    records: list[GovTrackRecordRaw],
    *,
    revision: str = _BASELINE,
    previous: dict[str, normalizer.PriorCase] | None = None,
    identities: dict[int, set[str]] | None = None,
    manifest: review.ReviewManifest | None = None,
) -> normalizer.Reconciliation:
    result = normalizer.reconcile(
        records,
        revision=revision,
        previous=previous,
        identities={123: {"A000001"}, 456: {"B000001"}} if identities is None else identities,
        manifest=manifest or _manifest(),
    )
    counts = result.counts
    statuses = sum(counts[status] for status in normalizer.CASE_STATUSES)
    lineages = sum(counts[lineage] for lineage in normalizer.LINEAGES)
    assert statuses == lineages == counts["source_records"] == len(records)
    return result


def _rows(result: normalizer.Reconciliation) -> dict[int, dict]:
    return {row["person"]: row for row in result.rows}


def _prior(result: normalizer.Reconciliation) -> dict[str, normalizer.PriorCase]:
    return {
        row["record_sha256"]: normalizer.PriorCase(row["case_id"], row["reviewed"])
        for row in result.rows
    }


def test_source_wording_tags_links_and_date_precision_survive_normalization() -> None:
    original = _record()
    normalized = normalizer.normalize_record(GovTrackRecordRaw.model_validate(original))
    assert normalized["text"] == original["text"]
    assert normalized["tags"] == ["ethics", "unresolved"]
    # GovTrack's debugging name is never carried as identity.
    assert "name" not in normalized
    assert normalized["consequences"][0]["links"] == original["consequences"][0]["link"]
    assert normalized["consequences"][1]["links"] == ["javascript:never-render-me"]
    assert normalized["consequences"][0]["date"] == {
        "value": "2024-02", "precision": "month", "earliest": "2024-02-01", "latest": "2024-02-29",
    }
    assert normalized["consequences"][1]["date"] == {
        "value": "2025", "precision": "year", "earliest": "2025-01-01", "latest": "2025-12-31",
    }


def test_yaml_years_and_date_objects_are_not_lost() -> None:
    raw = b"""
- person: 123
  name: Synthetic
  allegation: synthetic allegation
  text: Source narrative
  tags: ethics resolved
  consequences:
  - date: 2024-02-29
    text: Context only.
  - date: 1900
    body: Example body
    action: reviewed the matter
    tags: confirmation
"""
    snapshot = pipeline.parse_snapshot(raw, fetched_at=_NOW)
    assert snapshot.records[0].consequences[0].date == date(2024, 2, 29)
    normalized = normalizer.normalize_record(snapshot.records[0])
    assert normalized["tags"] == ["ethics", "resolved"]
    assert normalized["consequences"][1]["tags"] == ["confirmation"]


def _bad_records() -> Iterator[list[dict]]:
    for key, value in [("person", True), ("person", "123"), ("person", 0), ("tags", ""),
                       ("tags", "ethics misconduct"), ("tags", "resolved unresolved"),
                       ("consequences", []), ("unexpected", "field")]:
        record = _record()
        record[key] = value
        yield [record]
    for bad_date in [True, 1.5, None, "", "2025-02-29", "2000-99"]:
        record = _record()
        record["consequences"][0]["date"] = bad_date
        yield [record]
    record = _record()
    record["consequences"] = [{"date": "2024-01"}]
    yield [record]
    record = _record()
    record["consequences"][0]["text"] = "Cannot also be a contextual event."
    yield [record]
    record = _record()
    record["consequences"][0]["tags"] = "guilty"
    yield [record]


@pytest.mark.parametrize("records", list(_bad_records()))
def test_invalid_source_shape_fails_entire_snapshot(records: list[dict]) -> None:
    with pytest.raises(pipeline.GovTrackSnapshotInvalidError):
        pipeline.parse_snapshot(json.dumps(records).encode(), fetched_at=_NOW)


def test_record_without_a_status_tag_is_kept_as_unspecified() -> None:
    # The pinned revision has one such record; it must not reject the snapshot.
    record = _record()
    record["tags"] = "ethics"
    snapshot = pipeline.parse_snapshot(json.dumps([record]).encode(), fetched_at=_NOW)
    row = _reconcile(snapshot.records).rows[0]
    assert row["source_status"] == "unspecified"
    assert row["topic_tags"] == ["ethics"]
    assert row["case_status"] == "published"


@pytest.mark.parametrize(
    "body",
    [
        b"[]",
        b"not: a list",
        b"!!map [not, a, mapping]",
        b"- person: 123\n  person: 456\n",
        b"- &anchor {person: 123}\n- *anchor\n",
        b"- !!python/object/apply:os.system ['not executed']",
    ],
)
def test_yaml_aliases_duplicate_keys_and_invalid_documents_are_refused(body: bytes) -> None:
    with pytest.raises(pipeline.GovTrackSnapshotInvalidError):
        pipeline.parse_snapshot(body, fetched_at=_NOW)


def test_duplicate_identity_key_cannot_silently_replace_a_valid_person_id() -> None:
    body = json.dumps([_record()]).replace('"person": 123', '"person": 123, "person": 456')
    with pytest.raises(pipeline.GovTrackSnapshotInvalidError) as raised:
        pipeline.parse_snapshot(body.encode(), fetched_at=_NOW)
    assert "duplicate YAML mapping key" in str(raised.value.__cause__)


def test_fingerprint_is_exact_content_and_digest_is_order_independent() -> None:
    records = [_raw(123), _raw(456)]
    assert pipeline.content_digest(records) == pipeline.content_digest(records[::-1])
    assert pipeline.content_digest(records) != pipeline.content_digest(records + records[:1])
    edited = records[0].model_copy(update={"text": "An editorial correction."})
    assert pipeline.record_fingerprint(records[0]) == pipeline.record_fingerprint(_raw(123))
    assert pipeline.record_fingerprint(records[0]) != pipeline.record_fingerprint(edited)


def test_source_byte_limit_accepts_boundary_and_refuses_overflow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = json.dumps([_record()]).encode()
    monkeypatch.setattr(pipeline, "MAX_BYTES", len(body))
    assert pipeline.parse_snapshot(body, fetched_at=_NOW).record_count == 1
    monkeypatch.setattr(pipeline, "MAX_BYTES", len(body) - 1)
    with pytest.raises(pipeline.GovTrackSnapshotInvalidError, match="byte limit"):
        pipeline.parse_snapshot(body, fetched_at=_NOW)


def test_invalid_source_never_replaces_staging_and_response_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "intake.json"
    path.write_text("previous complete snapshot", encoding="utf-8")
    response = Mock(status_code=200)
    get = Mock(return_value=response)
    monkeypatch.setattr(pipeline.requests, "get", get)
    monkeypatch.setattr(pipeline, "STAGING_PATH", path)
    monkeypatch.setattr(pipeline, "read_body", Mock(return_value=b"[]"))
    with pytest.raises(pipeline.GovTrackSnapshotInvalidError):
        pipeline.run()
    assert path.read_text(encoding="utf-8") == "previous complete snapshot"
    response.close.assert_called_once()
    get.assert_called_once_with(
        pipeline.SOURCE_URL, timeout=(10, 30), stream=True, allow_redirects=False
    )


def test_successful_fetch_is_bounded_and_stages_complete_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "intake.json"
    response = Mock(status_code=200)
    read = Mock(return_value=json.dumps([_record()]).encode())
    monkeypatch.setattr(pipeline.requests, "get", Mock(return_value=response))
    monkeypatch.setattr(pipeline, "read_body", read)
    monkeypatch.setattr(pipeline, "STAGING_PATH", path)
    result = pipeline.run()
    snapshot = GovTrackSnapshotRaw.model_validate_json(path.read_text(encoding="utf-8"))
    assert snapshot.revision == pipeline.SOURCE_REVISION
    assert snapshot.record_count == result.succeeded == result.total == 1
    assert not result.degraded
    read.assert_called_once_with(
        response, max_bytes=4 * 1024 * 1024, deadline_s=60, label="GovTrack misconduct snapshot"
    )
    response.close.assert_called_once()


@pytest.mark.parametrize("http_status", [302, 404, 503])
def test_non_200_source_is_not_parsed_or_staged(
    monkeypatch: pytest.MonkeyPatch, http_status: int
) -> None:
    response = Mock(status_code=http_status)
    read = Mock()
    write = Mock()
    monkeypatch.setattr(pipeline.requests, "get", Mock(return_value=response))
    monkeypatch.setattr(pipeline, "read_body", read)
    monkeypatch.setattr(pipeline, "write_json_atomic", write)
    with pytest.raises(RuntimeError, match=f"HTTP {http_status}"):
        pipeline.run()
    read.assert_not_called()
    write.assert_not_called()
    response.close.assert_called_once()


@pytest.mark.parametrize("mutation", ["count", "content", "revision", "timestamp"])
def test_corrupt_staging_is_refused_before_any_database_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    path = tmp_path / "intake.json"
    _stage(path, [_record()])
    staged = json.loads(path.read_text(encoding="utf-8"))
    if mutation == "count":
        staged["record_count"] = 2
    elif mutation == "content":
        staged["records"][0]["text"] = "Silently changed source wording."
    elif mutation == "timestamp":
        staged["source_updated_at"] = "2026-11-18T19:53:19Z"
    else:
        staged["revision"] = "0" * 40
    path.write_text(json.dumps(staged), encoding="utf-8")
    factory = Mock(side_effect=AssertionError("database must not be used"))
    monkeypatch.setattr(normalizer, "async_session_factory", factory)
    with pytest.raises(ValueError):
        asyncio.run(normalizer.load_accountability(path))
    factory.assert_not_called()


def test_refresh_records_failure_without_loading_stale_staging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = pipeline.GovTrackSnapshotInvalidError("invalid pinned source")
    monkeypatch.setattr(pipeline, "run", Mock(side_effect=error))
    load = AsyncMock()
    record_run = AsyncMock()
    monkeypatch.setattr(refresh, "load_accountability", load)
    monkeypatch.setattr(refresh, "record_run", record_run)
    with pytest.raises(pipeline.GovTrackSnapshotInvalidError):
        asyncio.run(refresh.refresh_accountability_intake())
    load.assert_not_awaited()
    record_run.assert_awaited_once_with("govtrack_misconduct", 0, "error", str(error))
    assert isinstance(error, refresh._NOT_RETRIED)


# --- reconciliation -------------------------------------------------------


def test_baseline_publishes_only_exactly_matched_identities() -> None:
    result = _reconcile(
        [_raw(123), _raw(456), _raw(789), _raw(999)],
        identities={123: {"A000001"}, 456: {"B000001"}, 789: {"C000001", "D000001"}},
    )
    rows = _rows(result)
    first = rows[123]
    assert first["case_status"] == "published"
    assert first["lineage"] == "baseline"
    assert first["bioguide_id"] == "A000001"
    assert first["case_id"] == f"gtm-{first['record_sha256'][:16]}"
    assert first["topic_tags"] == ["ethics"]
    assert first["source_status"] == "unresolved"
    assert first["outcome_tags"] == []
    assert (first["first_date"], first["last_date"]) == (date(2024, 2, 1), date(2025, 12, 31))
    assert (rows[789]["identity_status"], rows[789]["bioguide_id"]) == ("ambiguous", None)
    assert rows[789]["case_status"] == "withheld_identity"
    assert (rows[999]["identity_status"], rows[999]["case_status"]) == (
        "unmapped", "withheld_identity",
    )
    assert result.counts["published"] == 2
    assert result.counts["withheld_identity"] == 2
    assert result.counts["baseline"] == 4
    assert result.counts["removed"] == 0


def test_an_unreviewed_first_revision_publishes_nothing() -> None:
    result = _reconcile([_raw(123), _raw(456)], revision=_LATER)
    assert {row["lineage"] for row in result.rows} == {"new"}
    assert {row["case_status"] for row in result.rows} == {"withheld_review"}
    assert result.counts["published"] == 0


def test_unchanged_records_keep_their_case_and_an_edit_is_never_assumed_the_same() -> None:
    base = _reconcile([_raw(123), _raw(456)])
    old = _rows(base)
    edited = _raw(123, text="Corrected source wording.")
    later = _reconcile([edited, _raw(456)], revision=_LATER, previous=_prior(base))
    rows = _rows(later)
    assert rows[456]["case_id"] == old[456]["case_id"]
    assert (rows[456]["lineage"], rows[456]["case_status"]) == ("unchanged", "published")
    assert rows[123]["case_id"] != old[123]["case_id"]
    assert (rows[123]["lineage"], rows[123]["case_status"]) == ("new", "withheld_review")
    assert later.counts["removed"] == 1


def test_a_reviewed_link_carries_a_correction_onto_the_existing_case() -> None:
    base = _reconcile([_raw(123), _raw(456)])
    case_id = _rows(base)[123]["case_id"]
    edited = _raw(123, text="Corrected source wording.")
    manifest = _manifest(
        case_links={
            pipeline.record_fingerprint(edited): review.CaseLink(case_id, "source fixed a typo")
        }
    )
    later = _reconcile(
        [edited, _raw(456)], revision=_LATER, previous=_prior(base), manifest=manifest
    )
    row = _rows(later)[123]
    assert (row["case_id"], row["lineage"], row["case_status"]) == (
        case_id, "corrected", "published",
    )
    assert row["record"]["text"] == "Corrected source wording."
    assert later.counts["corrected"] == 1
    assert later.counts["removed"] == 0
    # Unchanged on the next revision, it keeps its case and reviewed state.
    again = _reconcile(
        [edited, _raw(456)], revision="2" * 40, previous=_prior(later), manifest=manifest
    )
    assert (_rows(again)[123]["lineage"], _rows(again)[123]["case_status"]) == (
        "unchanged", "published",
    )


def test_links_must_target_a_case_in_the_previous_revision() -> None:
    base = _reconcile([_raw(123)])
    edited = _raw(123, text="Corrected source wording.")
    unknown = _manifest(
        case_links={
            pipeline.record_fingerprint(edited): review.CaseLink("gtm-" + "0" * 16, "typo")
        }
    )
    with pytest.raises(ValueError, match="not in the previous revision"):
        _reconcile([edited], revision=_LATER, previous=_prior(base), manifest=unknown)
    unchanged = _manifest(
        case_links={
            pipeline.record_fingerprint(_raw(123)): review.CaseLink("gtm-" + "0" * 16, "typo")
        }
    )
    with pytest.raises(ValueError, match="different case"):
        _reconcile([_raw(123)], revision=_LATER, previous=_prior(base), manifest=unchanged)


def test_an_approved_new_record_publishes_under_a_new_case() -> None:
    base = _reconcile([_raw(123)])
    added = _raw(456)
    manifest = _manifest(approved_new={pipeline.record_fingerprint(added): "reviewed"})
    later = _reconcile([_raw(123), added], revision=_LATER, previous=_prior(base), manifest=manifest)
    row = _rows(later)[456]
    assert (row["lineage"], row["reviewed"], row["case_status"]) == ("new", True, "published")


def test_duplicate_records_are_withheld_and_counted_per_occurrence() -> None:
    result = _reconcile([_raw(123), _raw(123), _raw(456)])
    rows = _rows(result)
    assert len(result.rows) == 2
    assert (rows[123]["source_occurrences"], rows[123]["case_status"]) == (2, "withheld_ambiguous")
    assert result.counts["withheld_ambiguous"] == 2
    assert result.counts["published"] == 1


def test_a_case_split_into_two_records_is_withheld_as_ambiguous() -> None:
    base = _reconcile([_raw(123)])
    case_id = base.rows[0]["case_id"]
    first, second = _raw(123, text="Part one."), _raw(123, text="Part two.")
    manifest = _manifest(
        case_links={
            pipeline.record_fingerprint(first): review.CaseLink(case_id, "split upstream"),
            pipeline.record_fingerprint(second): review.CaseLink(case_id, "split upstream"),
        }
    )
    later = _reconcile([first, second], revision=_LATER, previous=_prior(base), manifest=manifest)
    assert {row["case_status"] for row in later.rows} == {"withheld_ambiguous"}


def test_manual_withholding_and_identity_overrides_apply() -> None:
    base = _reconcile([_raw(123)])
    withheld = _manifest(withheld_cases={base.rows[0]["case_id"]: "pending source correction"})
    assert _reconcile([_raw(123)], manifest=withheld).rows[0]["case_status"] == "withheld_manual"

    overrides = _manifest(
        identity_overrides={
            123: review.IdentityOverride(None, "GovTrack ID reassigned upstream"),
            789: review.IdentityOverride("C000001", "confirmed against the Bioguide"),
        }
    )
    rows = _rows(
        _reconcile(
            [_raw(123), _raw(789)],
            identities={123: {"A000001"}, 789: {"C000001", "D000001"}},
            manifest=overrides,
        )
    )
    assert (rows[123]["identity_status"], rows[123]["case_status"]) == (
        "unmapped", "withheld_identity",
    )
    assert (rows[789]["bioguide_id"], rows[789]["case_status"]) == ("C000001", "published")
    assert rows[789]["identity_note"] == "confirmed against the Bioguide"


@pytest.mark.parametrize(
    "changes",
    [
        {"baseline_revision": "not-a-sha"},
        {"case_links": {"short": review.CaseLink("gtm-" + "0" * 16, "note")}},
        {"case_links": {"a" * 64: review.CaseLink("case-1", "note")}},
        {"case_links": {"a" * 64: review.CaseLink("gtm-" + "0" * 16, " ")}},
        {"approved_new": {"a" * 64: ""}},
        {
            "case_links": {"a" * 64: review.CaseLink("gtm-" + "0" * 16, "note")},
            "approved_new": {"a" * 64: "note"},
        },
        {"withheld_cases": {"gtm-XYZ": "reason"}},
        {"identity_overrides": {0: review.IdentityOverride(None, "note")}},
        {"identity_overrides": {123: review.IdentityOverride("a000001", "note")}},
        {"identity_overrides": {123: review.IdentityOverride(None, "x" * 501)}},
    ],
)
def test_malformed_manifest_entries_are_refused(changes: dict) -> None:
    with pytest.raises(ValueError):
        _manifest(**changes).validate()


def test_committed_manifest_is_valid_and_its_digest_tracks_content() -> None:
    manifest = review.current_manifest()
    assert manifest.digest() == review.current_manifest().digest()
    changed = replace(manifest, withheld_cases={"gtm-" + "0" * 16: "reason"})
    assert changed.digest() != manifest.digest()


# --- historical identities ------------------------------------------------


def _historical(bioguide: str = "H000001", govtrack: int = 456) -> dict:
    return {
        "id": {"bioguide": bioguide, "govtrack": govtrack, "icpsr": 1},
        "name": {"first": "Historic", "last": "Member"},
        "bio": {"birthday": "1900-01-01"},
        "terms": [
            {"type": "sen", "start": "1993-01-05", "end": "1999-01-03", "state": "OH"},
            {"type": "rep", "start": "1990-01-03", "end": "1993-01-03", "state": "OH"},
        ],
    }


def test_historical_identity_uses_term_boundaries_and_last_seat() -> None:
    snapshot = legislators_historical.parse_snapshot(
        json.dumps([_historical()]).encode(), fetched_at=_NOW
    )
    row = snapshot.identities[0]
    assert (row.bioguide_id, row.govtrack) == ("H000001", 456)
    assert (row.first_served, row.last_served) == (date(1990, 1, 3), date(1999, 1, 3))
    assert (row.last_chamber, row.last_state) == ("senate", "OH")


def _bad_historical() -> Iterator[list[dict]]:
    yield [_historical(), _historical(govtrack=457)]
    for path, value in [
        (("id", "bioguide"), "h000001"),
        (("id", "govtrack"), "456"),
        (("name", "last"), ""),
        (("terms",), []),
    ]:
        person = _historical()
        person[path[0]] = value if len(path) == 1 else {**person[path[0]], path[1]: value}
        yield [person]
    person = _historical()
    person["terms"][0]["end"] = "1990-01-01"
    yield [person]


@pytest.mark.parametrize("people", list(_bad_historical()))
def test_invalid_historical_reference_fails_entire_snapshot(people: list[dict]) -> None:
    with pytest.raises(legislators_historical.IdentitySnapshotInvalidError):
        legislators_historical.parse_snapshot(json.dumps(people).encode(), fetched_at=_NOW)


def test_historical_fetch_refuses_redirects_and_never_replaces_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "identities.json"
    path.write_text("previous complete snapshot", encoding="utf-8")
    response = Mock(status_code=200)
    get = Mock(return_value=response)
    monkeypatch.setattr(legislators_historical.requests, "get", get)
    monkeypatch.setattr(legislators_historical, "STAGING_PATH", path)
    monkeypatch.setattr(legislators_historical, "read_body", Mock(return_value=b"{}"))
    with pytest.raises(legislators_historical.IdentitySnapshotInvalidError):
        legislators_historical.run()
    assert path.read_text(encoding="utf-8") == "previous complete snapshot"
    get.assert_called_once_with(
        legislators_historical.SOURCE_URL, timeout=(10, 60), stream=True, allow_redirects=False
    )
    response.close.assert_called_once()
    assert isinstance(
        legislators_historical.IdentitySnapshotInvalidError("x"), refresh._NOT_RETRIED
    )


# --- PostgreSQL end to end -----------------------------------------------


def _member(bioguide: str) -> Member:
    return Member(
        bioguide_id=bioguide, first_name="Synthetic", last_name="Only",
        official_full_name="Synthetic Only", chamber="house", state="CA", district=1,
        party="Example", term_start=date(2025, 1, 3), fec_candidate_ids=[],
    )


def _source(person: int, text: str | None = None) -> dict:
    record = _record(person)
    record["text"] = text or f"Record for {person}"
    return record


async def _cases(session, **filters):
    params = {
        "bioguide": None, "topic": None, "outcome": None, "status": None,
        "year_from": None, "year_to": None, "limit": 25, "offset": 0,
    }
    return await list_cases(db=session, **{**params, **filters})


@_needs_postgres
def test_reconciliation_publication_correction_and_removal_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "intake.json"
    identity_path = tmp_path / "identities.json"
    records = [_source(person) for person in (123, 456, 789, 999)]
    original = _stage(path, records)
    identities = legislators_historical.parse_snapshot(
        json.dumps([_historical(), _historical("B000002", 789)]).encode(), fetched_at=_NOW
    )
    identity_path.write_text(identities.model_dump_json(), encoding="utf-8")

    async def scenario() -> None:
        engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
        factory = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(normalizer, "async_session_factory", factory)
        monkeypatch.setattr(identity_normalizer, "async_session_factory", factory)

        async def count(model: type) -> int:
            async with factory() as session:
                return await session.scalar(select(func.count()).select_from(model)) or 0

        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=_TABLES))
            async with factory() as session:
                unloaded = await coverage(session)
                assert (unloaded.loaded, unloaded.source_records) == (False, 0)
                assert not (await _cases(session)).loaded
                assert not (await member_accountability(session, "A000001")).loaded
                session.add_all([_member("A000001"), _member("B000001")])
                await session.flush()
                session.add_all([
                    IdCrosswalk(bioguide_id="A000001", govtrack=123),
                    IdCrosswalk(bioguide_id="B000001", govtrack=789),
                ])
                await session.commit()

            # Never reconcile against a missing identity reference.
            with pytest.raises(ValueError, match="historical identities"):
                await normalizer.load_accountability(path)
            assert await count(AccountabilityIntake) == 0

            for _ in range(2):
                assert await identity_normalizer.load_legislator_identities(identity_path) == 2
            assert await count(LegislatorIdentity) == 2

            for _ in range(2):
                assert await normalizer.load_accountability(path) == 4
            assert await count(AccountabilityRecord) == 4
            assert await count(AccountabilityReconciliation) == 1

            async with factory() as session:
                result = await coverage(session)
                assert result.loaded and result.previous_revision is None
                assert (result.source_records, result.published, result.withheld_identity) == (
                    4, 2, 2,
                )
                assert (result.baseline, result.published_people) == (4, 2)

                listed = await _cases(session)
                assert (listed.total, listed.published_total) == (2, 2)
                people = {case.person.bioguide_id: case.person for case in listed.cases}
                assert people["A000001"].name == "Synthetic Only"
                assert people["A000001"].has_profile
                assert (people["H000001"].name, people["H000001"].has_profile) == (
                    "Historic Member", False,
                )
                assert (people["H000001"].chamber, people["H000001"].state) == ("senate", "OH")
                body = listed.model_dump_json()
                assert "Record for 789" not in body and "Record for 999" not in body
                assert "Source debugging label" not in body
                assert [(f.value, f.count) for f in listed.facets.topics] == [("ethics", 2)]

                assert (await _cases(session, bioguide="A000001")).total == 1
                assert (await _cases(session, topic="crime")).total == 0
                assert (await _cases(session, status="unresolved")).total == 2
                assert (await _cases(session, year_from=2024, year_to=2024)).total == 2
                assert (await _cases(session, year_from=2025)).total == 0

                profile = await member_accountability(session, "A000001")
                assert profile.loaded and profile.total == 1
                assert profile.cases == [
                    case for case in listed.cases if case.person.bioguide_id == "A000001"
                ]
                first_case = profile.cases[0].case_id

            changed = [_source(123, "Different content"), *records[1:]]
            _stage(path, changed)
            with pytest.raises(ValueError, match="immutable revision"):
                await normalizer.load_accountability(path)
            path.write_text(original.model_dump_json(), encoding="utf-8")

            def fail_write(_conn: object, _cursor: object, statement: str, *_args: object) -> None:
                if statement.startswith("INSERT INTO accountability_records"):
                    raise RuntimeError("interrupted reconciliation write")

            event.listen(engine.sync_engine, "before_cursor_execute", fail_write)
            try:
                with pytest.raises(RuntimeError, match="interrupted reconciliation write"):
                    await normalizer.load_accountability(path)
            finally:
                event.remove(engine.sync_engine, "before_cursor_execute", fail_write)
            assert await count(AccountabilityRecord) == 4

            # A later revision: 123 corrected (reviewed link), 456 and 999
            # unchanged, 789 removed, 321 new and awaiting review.
            later_updated = datetime(2026, 11, 25, tzinfo=UTC)
            for module in (pipeline, normalizer, accountability_router, accountability_cases):
                monkeypatch.setattr(module, "SOURCE_REVISION", _LATER)
                monkeypatch.setattr(module, "SOURCE_UPDATED_AT", later_updated)
            corrected = _source(123, "Corrected record for 123")
            fingerprint = pipeline.record_fingerprint(GovTrackRecordRaw.model_validate(corrected))
            manifest = _manifest(
                case_links={fingerprint: review.CaseLink(first_case, "source corrected wording")}
            )
            monkeypatch.setattr(normalizer, "current_manifest", lambda: manifest)
            _stage(path, [corrected, records[1], records[3], _source(321)])
            assert await normalizer.load_accountability(path) == 4

            async with factory() as session:
                revised = await coverage(session)
                assert revised.previous_revision == original.revision
                assert (revised.corrected, revised.unchanged, revised.new, revised.removed) == (
                    1, 2, 1, 1,
                )
                assert (revised.published, revised.withheld_review, revised.withheld_identity) == (
                    2, 1, 1,
                )
                listed = await _cases(session, bioguide="A000001")
                case = listed.cases[0]
                assert (case.case_id, case.corrected, case.text) == (
                    first_case, True, "Corrected record for 123",
                )
                assert "Record for 123" not in listed.model_dump_json()
                assert "Record for 321" not in (await _cases(session)).model_dump_json()
            # The superseded revision stays stored as evidence.
            assert await count(AccountabilityIntake) == 2
            assert await count(AccountabilityReconciliation) == 2
        finally:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: Base.metadata.drop_all(sync, tables=_TABLES))
            await engine.dispose()

    asyncio.run(scenario())
