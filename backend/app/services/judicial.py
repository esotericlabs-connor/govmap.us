"""Pure helpers for the Judicial pipelines, normalizers and API: official
links, the service-status rule, Supreme Court terms and strict parsing of the
published listing values."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from app.normalize.dates import normalize_date

ServiceStatus = Literal["active", "senior", "former"]
VacancyKind = Literal["current", "future", "emergency", "confirmation"]

_USCOURTS = "https://www.uscourts.gov/data-news/judicial-vacancies"
VACANCY_URLS: dict[VacancyKind, str] = {
    "current": f"{_USCOURTS}/current-judicial-vacancies",
    "future": f"{_USCOURTS}/future-judicial-vacancies",
    "emergency": f"{_USCOURTS}/judicial-emergencies",
    "confirmation": f"{_USCOURTS}/confirmation-listing",
}
SUPREME_COURT = "https://www.supremecourt.gov"

# A listing whose "Update as of" date is older than this is flagged stale.
VACANCY_STALE_AFTER = timedelta(days=45)

# Published stand-ins for a value that is not (yet) known.
_PLACEHOLDERS = frozenset({"TBD", "N/A"})
_PACKAGE_ID = re.compile(r"^USCOURTS-(?P<court>[A-Za-z0-9]{2,6})-(?P<case>[A-Za-z0-9._-]{1,80})$")
_SLIP_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2})$")


def fjc_judge_url(nid: int) -> str:
    return f"https://www.fjc.gov/node/{nid}"


def supreme_court_pdf_url(pdf_path: str) -> str:
    return f"{SUPREME_COURT}{pdf_path}"


def slip_opinion_url(term: int) -> str:
    return f"{SUPREME_COURT}/opinions/slipopinion/{term % 100:02d}"


def supreme_court_term(day: date) -> int:
    """October Term: a term opens on the first Monday of October and is named
    for that year."""
    return day.year if day.month >= 10 else day.year - 1


def service_status(
    termination: str | None,
    termination_date: date | None,
    senior_status_date: date | None,
    today: date,
) -> ServiceStatus:
    """Mirrors the router's SQL CASE: any recorded end of service is former;
    senior status takes effect on its date; otherwise active."""
    if termination or termination_date:
        return "former"
    if senior_status_date is not None and senior_status_date <= today:
        return "senior"
    return "active"


def is_stale(as_of: datetime, now: datetime | None = None) -> bool:
    return (now or datetime.now(UTC)) - as_of > VACANCY_STALE_AFTER


def parse_package_id(package_id: str) -> tuple[str, str] | None:
    """USCOURTS package ID -> (GovInfo court code, case number)."""
    match = _PACKAGE_ID.fullmatch(package_id)
    return (match["court"], match["case"]) if match else None


def listing_date(text: str | None) -> tuple[date | None, str | None]:
    """A U.S. Courts MM/DD/YYYY cell -> (date, placeholder text). Blank and the
    published placeholders are (None, text); anything else must be a date."""
    if text is None:
        return None, None
    if text.upper() in _PLACEHOLDERS:
        return None, text
    parsed = normalize_date(text, source_format="mdy")
    if parsed is None:
        raise ValueError(f"unexpected listing date {text!r}")
    return parsed, None


def listing_count(text: str | None) -> int | None:
    """A U.S. Courts count cell ("1,234"); blank or N/A is None."""
    if text is None or text.upper() in _PLACEHOLDERS:
        return None
    digits = text.replace(",", "")
    if not digits.isdigit():
        raise ValueError(f"unexpected listing count {text!r}")
    return int(digits)


def slip_opinion_date(text: str, term: int) -> date:
    """Supreme Court M/D/YY -> date, which must fall in the term's two calendar
    years (October of ``term`` through the following summer)."""
    match = _SLIP_DATE.fullmatch(text)
    if match is None:
        raise ValueError(f"unexpected slip opinion date {text!r}")
    month, day, short_year = (int(part) for part in match.groups())
    year = 2000 + short_year
    parsed = normalize_date(f"{month:02d}/{day:02d}/{year}", source_format="mdy")
    if parsed is None or year not in (term, term + 1):
        raise ValueError(f"slip opinion date {text!r} is outside October Term {term}")
    return parsed
