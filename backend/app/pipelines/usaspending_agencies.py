"""Layer 1: USAspending toptier agencies, budgetary resources, and sub-components.

Keyless and official. One list call names every toptier agency; each agency
then gets its profile, every published fiscal year of budgetary resources
(with cumulative obligations by period), and the sub-component breakdown for
its latest reporting fiscal year. A failed agency is counted and skipped — the
normalizer keeps its previous rows — so one bad agency can't blank the
directory.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.pipelines.batch import BatchResult, OutageBreaker
from app.pipelines.staging import write_json_atomic
from app.schemas.executive import (
    AgencyDetailRaw,
    AgencyRow,
    AgencySnapshot,
    BudgetYearRaw,
    BudgetYearRow,
    SubComponentRaw,
    SubComponentRow,
    ToptierAgencyRaw,
)
from app.services.public_api import get_json

logger = logging.getLogger(__name__)

SOURCE_NAME = "usaspending_agencies"
API_BASE = "https://api.usaspending.gov/api/v2"
STAGING_PATH = Path(__file__).resolve().parents[2] / "data" / "staging" / "agencies_raw.json"

_MAX_AGENCIES = 300
_MAX_FISCAL_YEARS = 60
_SUBCOMPONENT_PAGE = 100
_SUBCOMPONENT_MAX_PAGES = 10
_MAX_BYTES = 8 * 1024 * 1024
_BREAKER_THRESHOLD = 3


class AgencySnapshotInvalidError(RuntimeError):
    """The toptier agency list failed validation; retrying cannot help."""


class AgencyDetailIncompleteError(RuntimeError):
    """One agency's detail was malformed or exceeded a page cap."""


def _get(path: str, **params: str | int) -> Any:
    return get_json(
        f"{API_BASE}/{path}",
        params=params,
        label=f"usaspending {path}",
        max_bytes=_MAX_BYTES,
        decimal=True,
    )


def parse_toptier(payload: Any) -> list[ToptierAgencyRaw]:
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list) or not 1 <= len(results) <= _MAX_AGENCIES:
        raise AgencySnapshotInvalidError(
            f"toptier agency list must hold 1 through {_MAX_AGENCIES} agencies"
        )
    try:
        agencies = [ToptierAgencyRaw.model_validate(item) for item in results]
    except ValidationError as exc:
        raise AgencySnapshotInvalidError("toptier agency list failed validation") from exc
    codes = [agency.toptier_code for agency in agencies]
    if len(set(codes)) != len(codes):
        raise AgencySnapshotInvalidError("toptier agency list repeats a toptier code")
    return agencies


def budget_years(payload: Any) -> list[BudgetYearRow]:
    """Every published fiscal year, oldest first. Period values are cumulative
    year-to-date and are kept as published (never summed)."""
    years = payload.get("agency_data_by_year") if isinstance(payload, dict) else None
    if not isinstance(years, list) or len(years) > _MAX_FISCAL_YEARS:
        raise AgencyDetailIncompleteError("budgetary resources are not a bounded list")
    rows: dict[int, BudgetYearRow] = {}
    for item in years:
        raw = BudgetYearRaw.model_validate(item)
        periods = sorted(raw.agency_obligation_by_period, key=lambda p: p.period)
        if len({p.period for p in periods}) != len(periods):
            raise AgencyDetailIncompleteError(f"FY{raw.fiscal_year} repeats a period")
        if raw.fiscal_year in rows:
            raise AgencyDetailIncompleteError(f"FY{raw.fiscal_year} appears twice")
        rows[raw.fiscal_year] = BudgetYearRow(
            fiscal_year=raw.fiscal_year,
            budgetary_resources=raw.agency_budgetary_resources,
            obligated=raw.agency_total_obligated,
            outlayed=raw.agency_total_outlayed,
            government_budgetary_resources=raw.total_budgetary_resources,
            periods=periods,
        )
    return [rows[year] for year in sorted(rows)]


def reporting_year(years: list[BudgetYearRow]) -> int | None:
    """The latest fiscal year with any reported period (the current year
    mid-year, otherwise the last closed one)."""
    reported = [year.fiscal_year for year in years if year.periods]
    return max(reported) if reported else None


def _subcomponents(code: str, fiscal_year: int) -> list[SubComponentRow]:
    rows: dict[str, SubComponentRow] = {}
    for page in range(1, _SUBCOMPONENT_MAX_PAGES + 1):
        payload = _get(
            f"agency/{code}/sub_components/",
            fiscal_year=fiscal_year,
            limit=_SUBCOMPONENT_PAGE,
            page=page,
        )
        results = payload.get("results") if isinstance(payload, dict) else None
        meta = payload.get("page_metadata") if isinstance(payload, dict) else None
        if not isinstance(results, list) or not isinstance(meta, dict):
            raise AgencyDetailIncompleteError(f"{code}: sub-component page is malformed")
        for item in results:
            raw = SubComponentRaw.model_validate(item)
            if raw.id in rows:
                raise AgencyDetailIncompleteError(f"{code}: sub-component {raw.id} repeats")
            rows[raw.id] = SubComponentRow(
                slug=raw.id,
                name=raw.name,
                obligations=raw.total_obligations,
                outlays=raw.total_outlays,
                budgetary_resources=raw.total_budgetary_resources,
            )
        if meta.get("hasNext") is not True:
            return list(rows.values())
    raise AgencyDetailIncompleteError(f"{code}: more than {_SUBCOMPONENT_MAX_PAGES} pages")


def fetch_agency(item: ToptierAgencyRaw) -> AgencyRow:
    code = item.toptier_code
    try:
        detail = AgencyDetailRaw.model_validate(_get(f"agency/{code}/"))
        years = budget_years(_get(f"agency/{code}/budgetary_resources/"))
        fiscal_year = reporting_year(years)
        subcomponents = _subcomponents(code, fiscal_year) if fiscal_year is not None else []
    except ValidationError as exc:
        raise AgencyDetailIncompleteError(f"{code}: detail failed validation") from exc
    return AgencyRow(
        toptier_code=code,
        agency_id=item.agency_id,
        name=item.agency_name,
        abbreviation=item.abbreviation,
        slug=item.agency_slug,
        mission=detail.mission,
        website=detail.website,
        congressional_justification_url=item.congressional_justification_url,
        subtier_agency_count=detail.subtier_agency_count,
        budget_years=years,
        subcomponent_fiscal_year=fiscal_year,
        subcomponents=subcomponents,
    )


def run() -> BatchResult:
    fetched_at = datetime.now(UTC)
    listed = parse_toptier(_get("references/toptier_agencies/"))
    breaker = OutageBreaker(_BREAKER_THRESHOLD)
    agencies: list[AgencyRow] = []
    failed = 0
    for item in listed:
        try:
            agencies.append(fetch_agency(item))
            breaker.success()
        except Exception as exc:
            failed += 1
            logger.warning("usaspending agency %s failed: %s", item.toptier_code, exc)
            if breaker.failure(exc):
                break
    if not agencies:
        raise RuntimeError("usaspending: no agency detail could be fetched")
    snapshot = AgencySnapshot(
        fetched_at=fetched_at,
        listed_codes=[item.toptier_code for item in listed],
        agencies=agencies,
    )
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info("usaspending: staged %d of %d agencies", len(agencies), len(listed))
    return BatchResult(
        total=len(listed),
        succeeded=len(agencies),
        failed=failed,
        stopped=breaker.reason if breaker.tripped else None,
    )
