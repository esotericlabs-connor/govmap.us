"""The source registry, the refreshers, and the scheduler must describe the
same set of sources: a refresher outside the registry would run without run
history or locking, and a registered source without a job would never refresh."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from app import scheduler
from app.pipelines import refresh
from app.pipelines.runs import TrackedRefresh, tracked
from app.sources import SOURCES


def test_every_refresher_is_tracked_under_a_registered_source() -> None:
    sources = []
    for name, fn in refresh.REFRESHERS.items():
        assert isinstance(fn, TrackedRefresh), name
        assert fn.source in SOURCES, name
        sources.append(fn.source)
    assert len(sources) == len(set(sources)), "two refreshers record the same source"
    assert set(sources) == set(SOURCES)


def test_every_refresher_has_exactly_one_scheduled_job() -> None:
    scheduled = [fn for _job_id, fn, _trigger in scheduler.JOBS]
    assert all(isinstance(fn, TrackedRefresh) for fn in scheduled)
    assert sorted(fn.source for fn in scheduled) == sorted(
        fn.source for fn in refresh.REFRESHERS.values()
    )


def test_registry_entries_are_well_formed() -> None:
    for name, spec in SOURCES.items():
        assert spec.name == name
        assert spec.endpoints, name
        assert all(e.url.startswith("https://") for e in spec.endpoints), name
        assert all(path.parent.name == "staging" for path in spec.staging_files), name
        # Only the pinned GovTrack dataset has a reviewed rights statement.
        if name != "govtrack_misconduct":
            assert spec.rights is None, name


def test_govtrack_source_is_pinned_unofficial_and_reconciled() -> None:
    spec = SOURCES["govtrack_misconduct"]
    assert spec.auth_env is None
    assert len(spec.endpoints) == 1
    assert not spec.endpoints[0].official
    assert "/87a4a9e72c779f0fd1f755222f771cde23fe9ac9/" in spec.endpoints[0].url
    assert spec.rights == "CC0-1.0 (dataset only; linked documents retain their own rights)"
    assert "reconciled" in spec.title
    assert "accountability_intake" not in refresh.CORE_REFRESHERS


def test_historical_identities_are_pinned_and_load_before_reconciliation() -> None:
    spec = SOURCES["legislators_historical"]
    assert len(spec.endpoints) == 1
    assert not spec.endpoints[0].official
    assert "/141c98ad08b3130d26f95993c4642ced0176f6bf/" in spec.endpoints[0].url
    names = list(refresh.EXTRA_REFRESHERS)
    assert names.index("legislators_historical") < names.index("accountability_intake")
    assert "legislators_historical" not in refresh.CORE_REFRESHERS


def test_fec_candidate_catalog_is_registered_as_official_and_keyed() -> None:
    spec = SOURCES["fec_candidates"]
    assert spec.publisher == "Federal Election Commission (OpenFEC API)"
    assert spec.auth_env == "FEC_API_KEY"
    assert len(spec.endpoints) == 1
    assert spec.endpoints[0].official
    assert spec.staging_files[0].name == "fec_candidates_raw.json"


def test_fec_election_calendar_is_registered_as_official_and_keyed() -> None:
    spec = SOURCES["fec_election_calendar"]
    assert spec.publisher == "Federal Election Commission (OpenFEC API)"
    assert spec.auth_env == "FEC_API_KEY"
    assert len(spec.endpoints) == 1
    assert spec.endpoints[0].official
    assert spec.endpoints[0].url.endswith("/calendar-dates/")
    assert spec.staging_files[0].name == "fec_election_calendar_raw.json"


def test_fec_candidate_finance_bulk_source_is_official_and_unkeyed() -> None:
    spec = SOURCES["fec_candidate_totals"]
    assert spec.publisher == "Federal Election Commission (bulk data)"
    assert spec.auth_env is None
    assert all(endpoint.official for endpoint in spec.endpoints)
    assert len(spec.endpoints) == 2
    assert spec.endpoints[0].url.endswith(".zip")
    assert spec.endpoints[1].url.endswith(".zip")
    assert spec.staging_files[0].name == "fec_candidate_totals_raw.json"


@pytest.mark.parametrize(
    ("name", "auth_env", "staging"),
    [
        ("usaspending_agencies", None, "agencies_raw.json"),
        ("federal_register", None, "federal_register_raw.json"),
        ("govinfo_presidential", "GOVINFO_API_KEY", "govinfo_presidential_raw.json"),
        ("congress_nominations", "CONGRESS_GOV_API_KEY", "nominations_raw.json"),
        ("fjc_judges", None, "fjc_judges_raw.json"),
        ("uscourts_vacancies", None, "uscourts_vacancies_raw.json"),
        ("govinfo_uscourts", "GOVINFO_API_KEY", "govinfo_uscourts_raw.json"),
        ("supreme_court_opinions", None, "supreme_court_opinions_raw.json"),
    ],
)
def test_executive_and_judicial_sources_are_official_and_keyed_as_documented(
    name: str, auth_env: str | None, staging: str
) -> None:
    spec = SOURCES[name]
    assert spec.auth_env == auth_env
    assert all(endpoint.official for endpoint in spec.endpoints)
    assert [path.name for path in spec.staging_files] == [staging]
    assert name not in {fn.source for fn in refresh.CORE_REFRESHERS.values()}


def test_bill_index_is_official_and_loads_before_the_backfill() -> None:
    spec = SOURCES["congress_bill_index"]
    assert spec.auth_env == "CONGRESS_GOV_API_KEY"
    assert all(endpoint.official for endpoint in spec.endpoints)
    assert [path.name for path in spec.staging_files] == ["bill_index_raw.json"]
    names = list(refresh.REFRESHERS)
    assert names.index("bill_index") < names.index("backfill_bills")


@pytest.mark.parametrize(
    ("never_succeeded", "backlog", "expected"),
    [
        ({"congress_nominations", "congress_bill_index"}, 0, ["bill_index", "nominations"]),
        (set(), 0, None),
        # An earlier success doesn't make an unfinished nominations backfill complete.
        (set(), 445, ["nominations"]),
        ({"congress_bill_index"}, 445, ["bill_index", "nominations"]),
    ],
)
def test_startup_catch_up_runs_unfinished_sources(
    monkeypatch: pytest.MonkeyPatch,
    never_succeeded: set[str],
    backlog: int,
    expected: list[str] | None,
) -> None:
    succeeded = set(SOURCES) - never_succeeded
    monkeypatch.setattr(refresh, "_succeeded_sources", AsyncMock(return_value=succeeded))
    monkeypatch.setattr(refresh, "_nominations_backlog", AsyncMock(return_value=backlog))
    run = AsyncMock(return_value=[])
    monkeypatch.setattr(refresh, "run_refreshers", run)
    assert asyncio.run(refresh.catch_up_at_startup()) == []
    if expected is None:
        run.assert_not_awaited()
    else:
        targets = run.await_args.args[0]
        assert list(targets) == expected  # registry order
        # Bounded batches at startup; only the explicit bootstrap drains.
        assert targets["nominations"] is refresh.REFRESHERS["nominations"]


def test_bootstrap_runs_every_source_and_drains_nominations() -> None:
    targets = refresh.bootstrap_refreshers()
    assert list(targets) == list(refresh.REFRESHERS)
    nominations = targets["nominations"]
    assert nominations.source == "congress_nominations"
    assert nominations.fn.keywords == {"drain": True}


def test_tracking_rejects_an_unregistered_source() -> None:
    async def fn() -> None:
        return None

    with pytest.raises(ValueError, match="not in app.sources"):
        tracked("not_a_source", fn)
