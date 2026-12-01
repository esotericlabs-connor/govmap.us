"""The single ISO-8601 date/datetime utility every normalizer routes through
(AGENTS.md rule). A regression here silently breaks every date-range query, so
its parsing + fail-soft behavior is pinned down here.
"""

from datetime import UTC, date, datetime

import pytest

from app.normalize.dates import DateRange, normalize_date, normalize_date_range, normalize_datetime


def test_normalize_date_from_plain_iso():
    assert normalize_date("2026-07-22") == date(2026, 7, 22)


def test_normalize_date_from_timestamp_with_z():
    assert normalize_date("2026-07-22T08:09:17Z") == date(2026, 7, 22)


def test_normalize_date_passthrough_objects():
    assert normalize_date(date(2026, 1, 2)) == date(2026, 1, 2)
    assert normalize_date(datetime(2026, 1, 2, 3, 4)) == date(2026, 1, 2)


def test_normalize_date_none_and_empty_are_none():
    assert normalize_date(None) is None
    assert normalize_date("") is None


def test_normalize_date_unparseable_is_none():
    # Fail soft (None), never raise — one bad value can't abort a batch.
    assert normalize_date("not a date") is None
    assert normalize_date("07/22/2026") is None


def test_normalize_datetime_tolerates_z():
    assert normalize_datetime("2026-07-22T08:09:17Z") == datetime(
        2026, 7, 22, 8, 9, 17, tzinfo=UTC
    )


def test_normalize_datetime_from_date():
    assert normalize_datetime(date(2026, 1, 2)) == datetime(2026, 1, 2)


def test_normalize_datetime_unparseable_is_none():
    assert normalize_datetime("nope") is None
    assert normalize_datetime(None) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (2024, DateRange("2024", "year", date(2024, 1, 1), date(2024, 12, 31))),
        ("1789", DateRange("1789", "year", date(1789, 1, 1), date(1789, 12, 31))),
        ("2024-02", DateRange("2024-02", "month", date(2024, 2, 1), date(2024, 2, 29))),
        ("1900-02", DateRange("1900-02", "month", date(1900, 2, 1), date(1900, 2, 28))),
        ("2026-07-22", DateRange("2026-07-22", "day", date(2026, 7, 22), date(2026, 7, 22))),
        (date(2026, 7, 22), DateRange("2026-07-22", "day", date(2026, 7, 22), date(2026, 7, 22))),
        (
            "2026-07-22T23:59:59-05:00",
            DateRange("2026-07-22", "day", date(2026, 7, 22), date(2026, 7, 22)),
        ),
    ],
)
def test_precision_dates_preserve_source_calendar_bounds(raw: object, expected: DateRange) -> None:
    assert normalize_date_range(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [True, False, 0, "0000", 2024.0, "2024-00", "2024-13", "2023-02-29", "7/22/2026", "20260722", "unknown"],
)
def test_invalid_precision_dates_are_not_missing(raw: object) -> None:
    with pytest.raises(ValueError):
        normalize_date_range(raw)


def test_missing_precision_dates_and_explicit_reviewed_mdy_format() -> None:
    assert normalize_date_range(None) is None
    assert normalize_date_range("") is None
    assert normalize_date("7/22/2026") is None
    assert normalize_date("7/22/2026", source_format="mdy") == date(2026, 7, 22)
    assert normalize_date_range("2/29/2024", source_format="mdy") == DateRange(
        "2024-02-29", "day", date(2024, 2, 29), date(2024, 2, 29)
    )
    with pytest.raises(ValueError):
        normalize_date_range("2/29/2023", source_format="mdy")
    assert normalize_date("2026-07-22", source_format="mdy") is None
