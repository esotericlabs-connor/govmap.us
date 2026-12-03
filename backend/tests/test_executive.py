import asyncio
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import executive_review as review
from app.config import settings
from app.db import Base
from app.models.executive import (
    Agency,
    AgencyBudgetYear,
    AgencyObligationPeriod,
    AgencySubcomponent,
    ExecutiveSourceState,
    FederalRegisterAgency,
    FederalRegisterDocument,
    FederalRegisterDocumentAgency,
    GovInfoPackage,
    Nomination,
    NominationAction,
    NominationPosition,
)
from app.models.pipeline_status import PipelineStatusRow
from app.normalize import agencies as agency_normalizer
from app.normalize import executive_common
from app.normalize import federal_register as fr_normalizer
from app.normalize import govinfo as govinfo_normalizer
from app.normalize import nominations as nomination_normalizer
from app.pipelines import congress_nominations, federal_register, govinfo_presidential, refresh
from app.pipelines.batch import BatchResult
from app.routers import executive as router
from app.schemas.executive import (
    AgencyRow,
    AgencySnapshot,
    BudgetYearRow,
    FederalRegisterSnapshot,
    FrAgencyRaw,
    FrDocumentRaw,
    GovInfoPackageRaw,
    GovInfoSnapshot,
    NominationListItemRaw,
    NominationRow,
    NominationSnapshot,
    NominationTypeRaw,
    NomineeRaw,
    ObligationPeriodRaw,
    SubComponentRow,
)
from app.services.executive import congress_gov_nomination_url, is_complete, ordinal
from app.services.upstream import UpstreamCapacityError

_NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)
_needs_postgres = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="isolated CI PostgreSQL only"
)
_TABLES = [
    PipelineStatusRow.__table__,
    Agency.__table__,
    AgencyBudgetYear.__table__,
    AgencyObligationPeriod.__table__,
    AgencySubcomponent.__table__,
    FederalRegisterAgency.__table__,
    FederalRegisterDocument.__table__,
    FederalRegisterDocumentAgency.__table__,
    GovInfoPackage.__table__,
    ExecutiveSourceState.__table__,
    Nomination.__table__,
    NominationPosition.__table__,
    NominationAction.__table__,
]


# --- reviewed manifest ------------------------------------------------------


def test_reviewed_manifest_is_consistent() -> None:
    review.validate_manifest()


def test_manifest_refuses_two_fr_agencies_on_one_toptier_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    links = {1: ("012", "note"), 2: ("012", "note")}
    monkeypatch.setattr(review, "FR_TOPTIER_LINKS", links)
    with pytest.raises(ValueError, match="same toptier code"):
        review.validate_manifest()


def test_manifest_refuses_a_malformed_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(review, "FR_TOPTIER_LINKS", {1: ("12a", "note")})
    with pytest.raises(ValueError, match="malformed"):
        review.validate_manifest()


def test_branch_defaults_to_executive_unless_reviewed() -> None:
    branch, note = review.branch_for("005")
    assert branch == "legislative" and note
    assert review.branch_for("012") == ("executive", None)


# --- USAspending --------------------------------------------------------------


def _period(period: int, obligated: str | None) -> ObligationPeriodRaw:
    return ObligationPeriodRaw(period=period, obligated=Decimal(obligated) if obligated else None)


def _year(fiscal_year: int, resources: str, periods: list[ObligationPeriodRaw]) -> BudgetYearRow:
    return BudgetYearRow(
        fiscal_year=fiscal_year,
        budgetary_resources=Decimal(resources),
        obligated=periods[-1].obligated if periods else None,
        outlayed=None,
        government_budgetary_resources=Decimal("9000.00"),
        periods=periods,
    )


def _agency(code: str, name: str, years: list[BudgetYearRow], **changes: Any) -> AgencyRow:
    values: dict[str, Any] = {
        "toptier_code": code,
        "agency_id": int(code),
        "name": name,
        "abbreviation": None,
        "slug": name.lower().replace(" ", "-"),
        "mission": None,
        "website": None,
        "congressional_justification_url": None,
        "subtier_agency_count": None,
        "budget_years": years,
        "subcomponent_fiscal_year": None,
        "subcomponents": [],
    }
    return AgencyRow.model_validate({**values, **changes})


def test_year_values_keep_cumulative_periods_and_mark_the_last_one() -> None:
    row = _agency(
        "012",
        "Department of Agriculture",
        [
            _year(2024, "300.00", [_period(3, "60.00"), _period(12, "250.00")]),
            _year(2025, "320.00", []),
        ],
    )
    years, periods = agency_normalizer.year_values(row)
    assert [(y["fiscal_year"], y["latest_period"]) for y in years] == [(2024, 12), (2025, None)]
    # Published cumulative values, never summed.
    assert [(p["period"], p["cumulative_obligated"]) for p in periods] == [
        (3, Decimal("60.00")),
        (12, Decimal("250.00")),
    ]


def test_fiscal_year_is_complete_only_at_the_final_period() -> None:
    assert is_complete(12)
    assert not is_complete(11)
    assert not is_complete(None)


# --- Federal Register ---------------------------------------------------------


def test_month_windows_cover_the_range_inclusively() -> None:
    assert federal_register.month_windows(date(2024, 12, 15), date(2025, 2, 10)) == [
        (date(2024, 12, 15), date(2024, 12, 31)),
        (date(2025, 1, 1), date(2025, 1, 31)),
        (date(2025, 2, 1), date(2025, 2, 10)),
    ]
    assert federal_register.month_windows(date(2025, 3, 1), date(2025, 2, 28)) == []


def test_incremental_sweep_reaches_back_three_calendar_months() -> None:
    assert federal_register.sweep_start(date(2025, 3, 15), full_sweep=False) == date(2025, 1, 1)
    assert federal_register.sweep_start(date(2025, 1, 5), full_sweep=False) == date(2024, 11, 1)
    assert (
        federal_register.sweep_start(date(2025, 3, 15), full_sweep=True)
        == federal_register.PRESIDENTIAL_FROM
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://www.federalregister.gov/api/v1/documents/2025-02000", "2025-02000"),
        ("https://www.federalregister.gov/api/v1/documents/2025-02000.json", "2025-02000"),
        ("https://www.federalregister.gov/documents/2025/02/03/2025-02000/", None),
        ("not a url", None),
        (None, None),
    ],
)
def test_corrected_document_keeps_only_the_document_number(
    value: str | None, expected: str | None
) -> None:
    assert fr_normalizer.corrected_document(value) == expected


def _document(number: str, kind: str, published: str, **changes: Any) -> dict[str, Any]:
    return {
        "document_number": number,
        "type": kind,
        "title": f"Document {number}",
        "publication_date": published,
        "html_url": f"https://www.federalregister.gov/d/{number}",
        "president": {"identifier": "example", "name": "Example President"},
        **changes,
    }


def test_document_values_name_the_president_only_on_presidential_documents() -> None:
    rule = FrDocumentRaw.model_validate(
        _document(
            "2025-02000",
            "Rule",
            "2025-02-03",
            agencies=[{"id": 12, "name": "A"}, {"id": 13, "name": "A"}, {"raw_name": "B"}],
            docket_ids=["X-1", "X-1"],
        )
    )
    values = fr_normalizer.document_values(rule, _NOW)
    assert values is not None
    assert values["president_name"] is None
    assert values["agency_names"] == ["A", "B"]
    assert values["docket_ids"] == ["X-1"]
    order = FrDocumentRaw.model_validate(
        _document("2025-01234", "Presidential Document", "2025-01-31")
    )
    order_values = fr_normalizer.document_values(order, _NOW)
    assert order_values is not None
    assert order_values["president_name"] == "Example President"
    unreadable = FrDocumentRaw.model_validate(_document("2025-09999", "Rule", "sometime"))
    assert fr_normalizer.document_values(unreadable, _NOW) is None


# --- GovInfo ------------------------------------------------------------------


def test_next_offset_mark_reads_the_cursor_from_next_page() -> None:
    assert govinfo_presidential.next_offset_mark(None) is None
    url = "https://api.govinfo.gov/collections/CPD/2025-01-01T00:00:00Z?offsetMark=AoJ%2Fx%2B1&pageSize=1000"
    assert govinfo_presidential.next_offset_mark(url) == "AoJ/x+1"


@pytest.mark.parametrize(
    "next_page",
    [42, "https://api.govinfo.gov/collections/CPD/x?pageSize=1000", "https://x?offsetMark="],
)
def test_next_offset_mark_rejects_an_unusable_cursor(next_page: object) -> None:
    with pytest.raises(govinfo_presidential.GovInfoSnapshotInvalidError):
        govinfo_presidential.next_offset_mark(next_page)


def test_window_start_overlaps_the_checkpoint_by_a_day() -> None:
    initial = govinfo_presidential.INITIAL_START
    assert govinfo_presidential.window_start(None) == initial
    assert govinfo_presidential.window_start(_NOW) == datetime(2026, 11, 29, 12, tzinfo=UTC)
    assert govinfo_presidential.window_start(datetime(1980, 1, 1, tzinfo=UTC)) == initial


def test_govinfo_refuses_to_run_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(govinfo_presidential.settings, "govinfo_api_key", "")
    with pytest.raises(govinfo_presidential.GovInfoNotConfiguredError):
        govinfo_presidential.run(checkpoint=None)


def test_govinfo_package_needs_a_readable_last_modified() -> None:
    package = GovInfoPackageRaw(packageId="DCPD-202500001", lastModified="yesterday")
    with pytest.raises(ValueError, match="lastModified"):
        govinfo_normalizer.package_values(package, "CPD")


# --- Congress.gov nominations -------------------------------------------------


def _listed(citation: str, updated: str, *, civilian: bool = True) -> NominationListItemRaw:
    number, _, part = citation.removeprefix("PN").partition("-")
    return NominationListItemRaw(
        citation=citation,
        congress=119,
        number=int(number),
        partNumber=part.zfill(2) if part else "00",
        updateDate=updated,
        nominationType=NominationTypeRaw(isCivilian=civilian, isMilitary=not civilian),
    )


def test_select_civilian_drops_military_lists_and_partition_parents() -> None:
    items = [
        _listed("PN10", "2025-03-01T00:00:00Z"),
        _listed("PN11", "2025-03-01T00:00:00Z", civilian=False),
        _listed("PN20", "2025-03-01T00:00:00Z"),
        _listed("PN20-1", "2025-03-01T00:00:00Z"),
        _listed("PN20-2", "2025-03-01T00:00:00Z"),
    ]
    selected = congress_nominations.select_civilian(items)
    assert [item.citation for item in selected] == ["PN10", "PN20-1", "PN20-2"]


def test_needs_detail_returns_new_or_changed_newest_first() -> None:
    items = [
        _listed("PN10", "2025-03-01T00:00:00Z"),
        _listed("PN12", "2025-03-03T00:00:00Z"),
        _listed("PN13", "2025-03-02T00:00:00Z"),
        _listed("PN14", "not a date"),
    ]
    known = {
        "PN10": datetime(2025, 3, 1, tzinfo=UTC),
        "PN12": datetime(2025, 3, 1, tzinfo=UTC),
    }
    changed = congress_nominations.needs_detail(items, known)
    assert [item.citation for item in changed] == ["PN12", "PN13"]


def test_detail_path_addresses_partitions() -> None:
    assert congress_nominations.detail_path(119, 1272, "00") == "nomination/119/1272"
    assert congress_nominations.detail_path(119, 1272, "02") == "nomination/119/1272-2"


def _patch_nomination_refresh(
    monkeypatch: pytest.MonkeyPatch, outcomes: list[Any], backlogs: list[int]
) -> tuple[AsyncMock, AsyncMock]:
    """Each run takes the next outcome (a BatchResult, or an exception to raise);
    each successful load leaves the next backlog behind."""
    pending = iter(outcomes)

    def run(*, known: object) -> BatchResult:
        outcome = next(pending)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    load = AsyncMock(return_value=150)
    record = AsyncMock()
    monkeypatch.setattr(settings, "nominations_max_batches_per_run", 3)
    monkeypatch.setattr(congress_nominations, "run", run)
    monkeypatch.setattr(refresh, "known_update_dates", AsyncMock(return_value={}))
    monkeypatch.setattr(refresh, "load_nominations", load)
    monkeypatch.setattr(
        refresh,
        "read_source_state",
        AsyncMock(side_effect=[SimpleNamespace(backlog=b) for b in backlogs]),
    )
    monkeypatch.setattr(refresh, "record_run", record)
    return load, record


_BATCH = BatchResult(total=150, succeeded=150, failed=0)


@pytest.mark.parametrize(
    ("backlogs", "batches"),
    [
        ([300, 150, 0], 3),  # drained
        ([450, 300, 150], 3),  # stops at NOMINATIONS_MAX_BATCHES_PER_RUN
        ([300, 300], 2),  # no progress: stop rather than spin
    ],
)
def test_nomination_refresh_repeats_batches_while_a_backlog_remains(
    monkeypatch: pytest.MonkeyPatch, backlogs: list[int], batches: int
) -> None:
    load, record = _patch_nomination_refresh(monkeypatch, [_BATCH] * 5, backlogs)
    asyncio.run(refresh.refresh_nominations())
    assert load.await_count == batches
    # One record for the whole run, summed across its batches.
    record.assert_awaited_once_with("congress_nominations", 150 * batches, "ok", None)


def test_nomination_refresh_keeps_loaded_batches_when_the_budget_runs_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spent = UpstreamCapacityError("congress", 900)
    load, record = _patch_nomination_refresh(monkeypatch, [_BATCH, spent], [300])
    asyncio.run(refresh.refresh_nominations())
    assert load.await_count == 1
    record.assert_awaited_once_with("congress_nominations", 150, "ok", None)


def test_nomination_refresh_errors_when_the_budget_is_spent_before_any_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spent = UpstreamCapacityError("congress", 900)
    load, record = _patch_nomination_refresh(monkeypatch, [spent], [])
    with pytest.raises(UpstreamCapacityError):
        asyncio.run(refresh.refresh_nominations())
    load.assert_not_awaited()
    record.assert_awaited_once_with("congress_nominations", 0, "error", str(spent))


def test_nomination_bootstrap_drain_waits_out_the_budget_past_the_batch_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spent = UpstreamCapacityError("congress", 7200)
    load, record = _patch_nomination_refresh(
        monkeypatch, [_BATCH, spent, _BATCH, _BATCH, _BATCH], [600, 450, 300, 0]
    )
    sleep = AsyncMock()
    monkeypatch.setattr(refresh.asyncio, "sleep", sleep)
    asyncio.run(refresh.refresh_nominations(drain=True))
    assert load.await_count == 4
    sleep.assert_awaited_once_with(3600)  # capped at one hour
    record.assert_awaited_once_with("congress_nominations", 600, "ok", None)


@pytest.mark.parametrize(
    ("actions", "expected"),
    [
        ([], "pending"),
        ([("IntroReferral", "Received in the Senate and referred.")], "pending"),
        ([("Committee", "Reported by Senator Example without printed report.")], "reported"),
        ([("Floor", "Reported favorably.")], "pending"),
        (
            [
                ("Committee", "Reported by Senator Example."),
                ("Floor", "Confirmed by the Senate by Voice Vote."),
            ],
            "confirmed",
        ),
        ([(None, "Received message of withdrawal of nomination from the President.")], "withdrawn"),
        ([(None, "Nomination returned to the President under Rule XXXI.")], "returned"),
        ([(None, "Nomination rejected by the Senate by Yea-Nay Vote.")], "rejected"),
        (
            [
                (None, "Confirmed by the Senate by Voice Vote."),
                (None, "Received message of withdrawal of nomination from the President."),
            ],
            "confirmed",
        ),
    ],
)
def test_status_comes_from_published_actions_in_precedence_order(
    actions: list[tuple[str | None, str]], expected: str
) -> None:
    assert nomination_normalizer.classify_nomination(actions) == expected


def test_nominee_name_joins_present_parts() -> None:
    nominee = NomineeRaw(firstName=" Jane ", middleName="", lastName="Doe", suffix="Jr.")
    assert nomination_normalizer.nominee_name(nominee) == "Jane Doe, Jr."
    assert nomination_normalizer.nominee_name(NomineeRaw(suffix="Jr.")) is None


@pytest.mark.parametrize(
    ("number", "expected"),
    [(1, "1st"), (2, "2nd"), (3, "3rd"), (11, "11th"), (12, "12th"), (13, "13th"),
     (21, "21st"), (22, "22nd"), (111, "111th"), (119, "119th")],
)
def test_ordinal(number: int, expected: str) -> None:
    assert ordinal(number) == expected


def test_congress_gov_nomination_url() -> None:
    assert (
        congress_gov_nomination_url(119, 12)
        == "https://www.congress.gov/nomination/119th-congress/12"
    )


# --- end to end against PostgreSQL --------------------------------------------


def _agency_snapshot(listed: list[str], agencies: list[AgencyRow]) -> AgencySnapshot:
    return AgencySnapshot(fetched_at=_NOW, listed_codes=listed, agencies=agencies)


def _usda() -> AgencyRow:
    return _agency(
        "012",
        "Department of Agriculture",
        [
            _year(2024, "300.00", [_period(3, "60.00"), _period(12, "250.00")]),
            _year(2025, "320.00", [_period(1, "30.00"), _period(2, "55.00"), _period(3, "90.00")]),
        ],
        subcomponent_fiscal_year=2025,
        subcomponents=[
            SubComponentRow(
                slug="forest-service",
                name="Forest Service",
                obligations=Decimal("40.00"),
                outlays=None,
                budgetary_resources=Decimal("100.00"),
            )
        ],
    )


def _gao() -> AgencyRow:
    return _agency(
        "005",
        "Government Accountability Office",
        [_year(2024, "10.00", [_period(12, "9.00")])],
    )


def _fr_snapshot() -> FederalRegisterSnapshot:
    return FederalRegisterSnapshot(
        fetched_at=_NOW,
        full_sweep=True,
        swept_from=federal_register.PRESIDENTIAL_FROM,
        agencies=[
            FrAgencyRaw(id=12, name="Agriculture Department"),
            FrAgencyRaw(id=900, name="Forest Service", parent_id=12),
            FrAgencyRaw(id=213, name="Government Accountability Office"),
        ],
        documents=[
            FrDocumentRaw.model_validate(
                _document(
                    "2025-01234",
                    "Presidential Document",
                    "2025-01-31",
                    subtype="Executive Order",
                    executive_order_number=14100,
                    agencies=[{"name": "Executive Office of the President"}],
                )
            ),
            FrDocumentRaw.model_validate(
                _document(
                    "2025-02000",
                    "Rule",
                    "2025-02-03",
                    agencies=[
                        {"id": 12, "name": "Agriculture Department"},
                        {"id": 900, "name": "Forest Service"},
                        {"id": 99999, "raw_name": "Unknown Office"},
                    ],
                )
            ),
            FrDocumentRaw.model_validate(
                _document(
                    "2025-03000",
                    "Rule",
                    "2025-03-10",
                    agencies=[{"id": 12, "name": "Agriculture Department"}],
                    correction_of="https://www.federalregister.gov/api/v1/documents/2025-02000",
                )
            ),
            FrDocumentRaw.model_validate(_document("2025-09999", "Rule", "sometime")),
        ],
    )


def _nomination(
    citation: str,
    *,
    congress: int = 119,
    received: str,
    actions: list[dict[str, Any]],
    positions: list[dict[str, Any]],
    listed_update_date: str = "2025-03-01T12:00:00Z",
) -> NominationRow:
    number, _, part = citation.removeprefix("PN").partition("-")
    return NominationRow.model_validate(
        {
            "listed_update_date": listed_update_date,
            "detail": {
                "citation": citation,
                "congress": congress,
                "number": int(number),
                "partNumber": part or "00",
                "description": f"Nomination {citation}",
                "organization": "Department of Example",
                "receivedDate": received,
                "isList": len(positions) == 1 and positions[0].get("nominee") is None,
                "latestAction": {"actionDate": received, "text": actions[-1]["text"]},
                "nominees": [item["position"] for item in positions],
                "updateDate": listed_update_date,
            },
            "positions": positions,
            "actions": actions,
        }
    )


def _nomination_snapshot() -> NominationSnapshot:
    confirmed = _nomination(
        "PN12",
        received="2025-01-20",
        actions=[
            {"actionDate": "2025-01-20", "text": "Received in the Senate.", "type": "IntroReferral"},
            {"actionDate": "2025-02-15", "text": "Reported by Senator Example.", "type": "Committee"},
            {"actionDate": "2025-03-01", "text": "Confirmed by the Senate by Voice Vote.", "type": "Floor"},
        ],
        positions=[
            {
                "position": {
                    "ordinal": 1,
                    "positionTitle": "Secretary of Example",
                    "nomineeCount": 1,
                },
                "nominee": {
                    "firstName": "Jane",
                    "middleName": "Q",
                    "lastName": "Doe",
                    "state": "VA",
                    "predecessorName": "John Roe",
                },
            }
        ],
    )
    listed = _nomination(
        "PN30-1",
        received="2025-02-10",
        actions=[{"actionDate": "2025-02-10", "text": "Received in the Senate.", "type": "IntroReferral"}],
        positions=[{"position": {"ordinal": 1, "introText": "Officers of Example", "nomineeCount": 25}}],
    )
    other_congress = _nomination(
        "PN99",
        congress=118,
        received="2024-01-10",
        actions=[{"text": "Received in the Senate."}],
        positions=[],
    )
    unreadable = _nomination(
        "PN98",
        received="2025-01-10",
        actions=[{"text": "Received in the Senate."}],
        positions=[],
        listed_update_date="not a date",
    )
    return NominationSnapshot(
        congress=119,
        fetched_at=_NOW,
        listed_civilian=5,
        backlog=3,
        nominations=[confirmed, listed, other_congress, unreadable],
    )


def _govinfo_snapshot() -> GovInfoSnapshot:
    return GovInfoSnapshot(
        collection="CPD",
        fetched_at=_NOW,
        window_start=govinfo_presidential.INITIAL_START,
        packages=[
            GovInfoPackageRaw(
                packageId="DCPD-202500001",
                title="Executive Order on Example",
                docClass="DCPD",
                dateIssued="2025-01-20",
                lastModified="2025-01-22T10:00:00Z",
            ),
            GovInfoPackageRaw(
                packageId="DCPD-202500002",
                dateIssued="2025-01-25",
                lastModified="2025-01-26T10:00:00Z",
            ),
        ],
    )


@_needs_postgres
def test_executive_sources_load_idempotently_and_serve_their_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "congress_number", 119)
    agencies_path = tmp_path / "agencies.json"
    fr_path = tmp_path / "fr.json"
    nominations_path = tmp_path / "nominations.json"
    govinfo_path = tmp_path / "govinfo.json"
    agencies_path.write_text(
        _agency_snapshot(["012", "005"], [_usda(), _gao()]).model_dump_json(), encoding="utf-8"
    )
    fr_path.write_text(_fr_snapshot().model_dump_json(), encoding="utf-8")
    nominations_path.write_text(_nomination_snapshot().model_dump_json(), encoding="utf-8")
    govinfo_path.write_text(_govinfo_snapshot().model_dump_json(), encoding="utf-8")

    async def scenario() -> None:
        engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
        factory = async_sessionmaker(engine, expire_on_commit=False)
        for module in (
            agency_normalizer,
            fr_normalizer,
            govinfo_normalizer,
            nomination_normalizer,
            executive_common,
        ):
            monkeypatch.setattr(module, "async_session_factory", factory)

        async def count(model: type) -> int:
            async with factory() as session:
                return await session.scalar(select(func.count()).select_from(model)) or 0

        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=_TABLES))
            async with factory() as session:
                assert not (await router.list_agencies(db=session)).loaded
                assert not (await router.list_documents(db=session)).loaded
                assert not (await router.list_nominations(db=session)).loaded
                assert not (await router.presidential_compilation(db=session)).loaded

            for _ in range(2):
                assert await agency_normalizer.load_agencies(agencies_path) == 2
                assert await fr_normalizer.load_federal_register(fr_path) == 3
                assert await nomination_normalizer.load_nominations(nominations_path) == 2
                assert await govinfo_normalizer.load_govinfo_presidential(govinfo_path) == 2
            assert await count(AgencyBudgetYear) == 3
            assert await count(AgencyObligationPeriod) == 6
            assert await count(FederalRegisterDocumentAgency) == 3
            assert await count(NominationAction) == 4
            assert await count(NominationPosition) == 2

            async with factory() as session:
                overview = await router.overview(db=session)
                assert overview.reference_fiscal_year == 2024
                assert overview.reference_fiscal_year_complete
                assert overview.reference_budgetary_resources == Decimal("310.00")
                assert [(f.value, f.count) for f in overview.agencies_by_branch] == [
                    ("executive", 1), ("legislative", 1),
                ]
                assert (overview.fr_agencies, overview.fr_agencies_linked) == (3, 2)
                assert overview.documents_since == date(2025, 1, 31)
                assert [(f.value, f.count) for f in overview.nominations_by_status] == [
                    ("confirmed", 1), ("pending", 1),
                ]
                assert overview.nominations_backlog == 3
                assert overview.compilation_loaded and overview.compilation_packages == 2

                listed = await router.list_agencies(db=session)
                assert (listed.fiscal_year, listed.fiscal_year_complete) == (2024, True)
                assert listed.available_fiscal_years == [2025, 2024]
                assert [(a.toptier_code, a.documents) for a in listed.agencies] == [
                    ("012", 2), ("005", 0),
                ]
                current = await router.list_agencies(db=session, fiscal_year=2025)
                assert not current.fiscal_year_complete
                assert [a.budgetary_resources for a in current.agencies] == [Decimal("320.00"), None]
                assert (await router.list_agencies(db=session, branch="legislative")).total == 1
                with pytest.raises(HTTPException) as missing_year:
                    await router.list_agencies(db=session, fiscal_year=2023)
                assert missing_year.value.status_code == 404

                usda = await router.agency_detail("012", db=session)
                assert [(y.fiscal_year, y.complete) for y in usda.budget_years] == [
                    (2025, False), (2024, True),
                ]
                assert usda.periods_fiscal_year == 2025
                assert [p.cumulative_obligated for p in usda.periods] == [
                    Decimal("30.00"), Decimal("55.00"), Decimal("90.00"),
                ]
                assert [s.slug for s in usda.subcomponents] == ["forest-service"]
                assert usda.federal_register_agency is not None
                assert usda.federal_register_agency.id == 12
                assert [c.id for c in usda.federal_register_children] == [900]
                assert [d.document_number for d in usda.recent_documents] == [
                    "2025-03000", "2025-02000",
                ]
                assert usda.usaspending_url == "https://www.usaspending.gov/agency/department-of-agriculture"

                documents = await router.list_documents(db=session, kind="rule")
                assert documents.total == 2
                assert [(f.value, f.count) for f in documents.kinds] == [
                    ("rule", 2), ("presidential_document", 1),
                ]
                assert (await router.list_documents(db=session, agency_id=900)).total == 1
                assert (await router.list_documents(db=session, date_from=date(2025, 2, 1))).total == 2
                rule = await router.document_detail("2025-02000", db=session)
                assert rule.corrections == ["2025-03000"]
                assert [a.id for a in rule.agencies] == [12, 900]
                assert rule.president_name is None
                order = await router.document_detail("2025-01234", db=session)
                assert order.president_name == "Example President"
                assert order.agencies == []

                nominations = await router.list_nominations(db=session)
                assert [n.citation for n in nominations.nominations] == ["PN30-1", "PN12"]
                assert [n.nominee_count for n in nominations.nominations] == [25, 1]
                assert (await router.list_nominations(db=session, status="confirmed")).total == 1
                confirmed = await router.nomination_detail(119, "PN12", db=session)
                assert confirmed.status == "confirmed"
                assert confirmed.positions[0].nominee is not None
                assert confirmed.positions[0].nominee.name == "Jane Q Doe"
                assert len(confirmed.actions) == 3
                assert confirmed.congress_gov_url.endswith("/119th-congress/12")
                partition = await router.nomination_detail(119, "PN30-1", db=session)
                assert partition.part_number == "01"
                assert partition.positions[0].nominee is None

                compilation = await router.presidential_compilation(db=session)
                assert compilation.loaded and compilation.checkpoint == _NOW
                assert [p.package_id for p in compilation.packages] == [
                    "DCPD-202500002", "DCPD-202500001",
                ]

            assert await nomination_normalizer.known_update_dates(119) == {
                "PN12": datetime(2025, 3, 1, 12, tzinfo=UTC),
                "PN30-1": datetime(2025, 3, 1, 12, tzinfo=UTC),
            }
            state = await executive_common.read_source_state(fr_normalizer.SOURCE_NAME)
            assert state is not None and state.full_sweep_at == _NOW

            # An agency USAspending stops listing is removed with its children; a
            # listed agency whose detail failed keeps its previous rows.
            agencies_path.write_text(
                _agency_snapshot(["012", "005"], [_usda()]).model_dump_json(), encoding="utf-8"
            )
            assert await agency_normalizer.load_agencies(agencies_path) == 1
            assert await count(Agency) == 2
            agencies_path.write_text(
                _agency_snapshot(["012"], [_usda()]).model_dump_json(), encoding="utf-8"
            )
            assert await agency_normalizer.load_agencies(agencies_path) == 1
            assert await count(Agency) == 1
            assert await count(AgencyBudgetYear) == 2

            # A nomination the complete list no longer names (a parent since
            # partitioned, say) is removed with its children. An empty list
            # never prunes.
            for listed, remaining in ((["PN12", "PN30-1"], 2), ([], 2), (["PN12"], 1)):
                snapshot = _nomination_snapshot().model_copy(
                    update={"nominations": [], "listed_citations": listed}
                )
                nominations_path.write_text(snapshot.model_dump_json(), encoding="utf-8")
                assert await nomination_normalizer.load_nominations(nominations_path) == 0
                assert await count(Nomination) == remaining
            assert await count(NominationPosition) == 1
            assert await count(NominationAction) == 3
        finally:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: Base.metadata.drop_all(sync, tables=_TABLES))
            await engine.dispose()

    asyncio.run(scenario())
