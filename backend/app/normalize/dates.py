"""Shared date/datetime normalization for the Layer 2 normalizers.

AGENTS.md rule: every date is ISO 8601, parsed through one shared utility — never
store a raw source date string. Sources hand dates back inconsistently (a plain
"2026-07-22", a full timestamp "2026-07-22T08:09:17Z", or an already-parsed
date/datetime object). The legacy exact-date helpers fail soft to None.
Precision-aware sources use normalize_date_range: missing remains None, while
invalid dates raise so an incomplete source snapshot cannot replace good data.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal


def normalize_date(value: object, *, source_format: Literal["iso", "mdy"] = "iso") -> date | None:
    """Reduce any ISO-8601 date/datetime string (or date/datetime object) to a
    plain `date`. Returns None for empty/None or an unparseable value.
    Numeric month/day/year is accepted only with the reviewed `mdy` option."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            if source_format == "mdy":
                if not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value):
                    return None
                return datetime.strptime(value, "%m/%d/%Y").date()
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    return None


@dataclass(frozen=True)
class DateRange:
    value: str
    precision: Literal["year", "month", "day"]
    earliest: date
    latest: date


def normalize_date_range(
    value: object, *, source_format: Literal["iso", "mdy"] = "iso"
) -> DateRange | None:
    """Preserve reviewed source precision; missing is None, invalid raises."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("boolean is not a source date")
    if isinstance(value, int):
        value = str(value)
    if source_format == "iso" and isinstance(value, str):
        if re.fullmatch(r"\d{4}", value):
            year = int(value)
            if not 1 <= year <= 9999:
                raise ValueError("invalid source year")
            return DateRange(value, "year", date(year, 1, 1), date(year, 12, 31))
        if re.fullmatch(r"\d{4}-\d{2}", value):
            year, month = (int(part) for part in value.split("-"))
            try:
                last_day = calendar.monthrange(year, month)[1]
                return DateRange(value, "month", date(year, month, 1), date(year, month, last_day))
            except ValueError as exc:
                raise ValueError("invalid source month") from exc
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ].+)?", value):
            raise ValueError("invalid source date format")
    exact = normalize_date(value, source_format=source_format)
    if exact is None:
        raise ValueError("invalid source date")
    return DateRange(exact.isoformat(), "day", exact, exact)


def normalize_datetime(value: object) -> datetime | None:
    """Parse an ISO-8601 datetime (tolerating a trailing 'Z') to a `datetime`.
    Returns None for empty/None or an unparseable value."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None
