"""The complete bill list: offset pages that shift mid-crawl must still yield
every bill exactly once, and a list that returns fewer bills than it reports
must never pass as complete."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.config import settings
from app.normalize import bill_index as bill_index_normalizer
from app.pipelines import congress_bill_index

_TODAY = datetime.now(UTC).date().isoformat()
_OLD = (datetime.now(UTC).date() - timedelta(days=30)).isoformat()


def _bill(number: int, updated: str, congress: int = 119) -> dict:
    return {
        "congress": congress,
        "type": "HR",
        "number": str(number),
        "title": f"Bill {number}",
        "updateDate": updated,
        "latestAction": {"actionDate": "2026-03-02", "text": "Referred."},
    }


def _page(bills: list[dict], count: int, more: bool) -> dict:
    pagination: dict = {"count": count}
    if more:
        pagination["next"] = "https://api.congress.gov/v3/bill/119?offset=next"
    return {"bills": bills, "pagination": pagination}


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[tuple[int, dict]]:
    """Responses served in order; each call must ask for the expected offset."""
    monkeypatch.setattr(settings, "congress_gov_api_key", "test-key")
    monkeypatch.setattr(settings, "congress_number", 119)
    monkeypatch.setattr(congress_bill_index, "STAGING_PATH", tmp_path / "bill_index_raw.json")
    monkeypatch.setattr(congress_bill_index, "_PAGE", 2)
    served: list[tuple[int, dict]] = []

    def get(path: str, **params: object) -> dict:
        assert path == "bill/119"
        assert params["sort"] == "updateDate desc"
        offset, response = served.pop(0)
        assert params["offset"] == offset
        return response

    monkeypatch.setattr(congress_bill_index, "_get", get)
    return served


def test_bill_moved_mid_crawl_is_collected_by_the_catch_up_pass(pages: list) -> None:
    pages.extend([
        # Full pass: hr2 is updated between the two pages and jumps to the
        # front, so the second page repeats hr3 and hr2 is never served.
        (0, _page([_bill(4, _TODAY), _bill(3, _OLD)], 4, more=True)),
        (2, _page([_bill(3, _OLD), _bill(1, _OLD)], 4, more=False)),
        # Catch-up pass: reads until a page ends before the crawl began.
        (0, _page([_bill(2, _TODAY), _bill(4, _TODAY)], 4, more=True)),
        (2, _page([_bill(3, _OLD), _bill(1, _OLD)], 4, more=False)),
    ])
    result = congress_bill_index.run()
    assert not pages
    assert (result.total, result.succeeded, result.failed, result.degraded) == (4, 4, 0, False)
    staged = json.loads(congress_bill_index.STAGING_PATH.read_text())
    assert sorted(row["bill_id"] for row in staged) == ["hr1-119", "hr2-119", "hr3-119", "hr4-119"]
    assert staged[0]["latest_action_date"] == "2026-03-02"


def test_catch_up_pass_stops_at_bills_older_than_the_crawl(pages: list) -> None:
    pages.extend([
        (0, _page([_bill(4, _TODAY), _bill(3, _OLD)], 4, more=True)),
        (2, _page([_bill(2, _OLD), _bill(1, _OLD)], 4, more=False)),
        (0, _page([_bill(4, _TODAY), _bill(3, _OLD)], 4, more=True)),
    ])
    assert congress_bill_index.run().succeeded == 4
    assert not pages


def test_fewer_bills_than_reported_is_incomplete(pages: list) -> None:
    pages.extend([
        (0, _page([_bill(2, _OLD), _bill(1, _OLD)], 3, more=False)),
        (0, _page([_bill(2, _OLD), _bill(1, _OLD)], 3, more=False)),
    ])
    result = congress_bill_index.run()
    assert (result.total, result.succeeded, result.failed, result.degraded) == (3, 2, 1, True)


@pytest.mark.parametrize(
    "response",
    [
        _page([_bill(1, _OLD, congress=118)], 1, more=False),
        _page([{**_bill(1, _OLD), "type": "H.R."}], 1, more=False),
        {"bills": [], "pagination": {}},
        {"error": "bad request"},
    ],
    ids=["other-congress", "bad-type", "no-count", "no-list"],
)
def test_invalid_list_raises_without_staging(pages: list, response: dict) -> None:
    pages.append((0, response))
    with pytest.raises(congress_bill_index.BillIndexInvalidError):
        congress_bill_index.run()
    assert not congress_bill_index.STAGING_PATH.exists()


def test_normalizer_rows_leave_sponsor_and_detail_to_other_sources() -> None:
    row = bill_index_normalizer._bill_row(
        {"bill_id": "hjres5-119", "congress": 119, "type": "HJRES", "number": 5,
         "title": "A joint resolution", "latest_action": "Introduced.",
         "latest_action_date": "2026-01-06"}
    )
    assert row["bill_id"] == "hjres5-119"
    assert row["bill_type"] == "hjres"
    assert row["latest_action_date"].isoformat() == "2026-01-06"
    assert row["sponsor_bioguide_id"] is None
    assert row["introduced_date"] is None
    assert row["policy_area"] is None
