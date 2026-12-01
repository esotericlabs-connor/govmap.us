"""Pure helpers for the Executive API: public links and coverage rules."""

from __future__ import annotations

FINAL_PERIOD = 12


def ordinal(number: int) -> str:
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def congress_gov_nomination_url(congress: int, number: int) -> str:
    return f"https://www.congress.gov/nomination/{ordinal(congress)}-congress/{number}"


def govinfo_package_url(package_id: str) -> str:
    return f"https://www.govinfo.gov/app/details/{package_id}"


def usaspending_agency_url(slug: str | None) -> str | None:
    return f"https://www.usaspending.gov/agency/{slug}" if slug else None


def is_complete(latest_period: int | None) -> bool:
    """A fiscal year is complete once its final period has been reported."""
    return latest_period == FINAL_PERIOD
