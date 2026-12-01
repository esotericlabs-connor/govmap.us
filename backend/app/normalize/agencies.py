"""Layer 2: USAspending agencies, fiscal-year budgets, cumulative obligations by
period, and sub-components.

Agencies USAspending no longer lists are removed (their children cascade). A
listed agency whose detail failed this run keeps its previous rows; every
agency that loaded has its fiscal years and sub-components replaced whole.
Branch comes only from the reviewed manifest in app/executive_review.py.
"""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db import async_session_factory
from app.executive_review import branch_for, validate_manifest
from app.models.executive import (
    Agency,
    AgencyBudgetYear,
    AgencyObligationPeriod,
    AgencySubcomponent,
)
from app.normalize.executive_common import insert_chunks, read_staging
from app.pipelines.usaspending_agencies import STAGING_PATH
from app.schemas.executive import AgencyRow, AgencySnapshot

logger = logging.getLogger(__name__)


def agency_values(row: AgencyRow) -> dict[str, object]:
    branch, note = branch_for(row.toptier_code)
    return {
        "toptier_code": row.toptier_code,
        "agency_id": row.agency_id,
        "name": row.name,
        "abbreviation": row.abbreviation,
        "slug": row.slug,
        "branch": branch,
        "branch_note": note,
        "mission": row.mission,
        "website": row.website,
        "congressional_justification_url": row.congressional_justification_url,
        "subtier_agency_count": row.subtier_agency_count,
    }


def year_values(row: AgencyRow) -> tuple[list[dict], list[dict]]:
    """Fiscal-year rows and their cumulative period rows. ``latest_period`` is
    the last period USAspending reported for the year (12 = closed)."""
    years: list[dict] = []
    periods: list[dict] = []
    for year in row.budget_years:
        years.append(
            {
                "toptier_code": row.toptier_code,
                "fiscal_year": year.fiscal_year,
                "budgetary_resources": year.budgetary_resources,
                "obligated": year.obligated,
                "outlayed": year.outlayed,
                "government_budgetary_resources": year.government_budgetary_resources,
                "latest_period": max((p.period for p in year.periods), default=None),
            }
        )
        periods.extend(
            {
                "toptier_code": row.toptier_code,
                "fiscal_year": year.fiscal_year,
                "period": period.period,
                "cumulative_obligated": period.obligated,
            }
            for period in year.periods
        )
    return years, periods


def subcomponent_values(row: AgencyRow) -> list[dict]:
    if row.subcomponent_fiscal_year is None:
        return []
    return [
        {
            "toptier_code": row.toptier_code,
            "fiscal_year": row.subcomponent_fiscal_year,
            **sub.model_dump(),
        }
        for sub in row.subcomponents
    ]


async def load_agencies(path: Path = STAGING_PATH) -> int:
    validate_manifest()
    try:
        snapshot = AgencySnapshot.model_validate_json(read_staging(path))
    except ValidationError as exc:
        raise ValueError("agency staging is invalid") from exc
    listed = set(snapshot.listed_codes)
    loaded = [row.toptier_code for row in snapshot.agencies]
    if len(set(loaded)) != len(loaded) or not set(loaded) <= listed:
        raise ValueError("agency staging repeats or invents a toptier code")

    agencies = [
        {**agency_values(row), "fetched_at": snapshot.fetched_at} for row in snapshot.agencies
    ]
    years: list[dict] = []
    periods: list[dict] = []
    subcomponents: list[dict] = []
    for row in snapshot.agencies:
        row_years, row_periods = year_values(row)
        years.extend(row_years)
        periods.extend(row_periods)
        subcomponents.extend(subcomponent_values(row))

    async with async_session_factory() as session:
        async with session.begin():
            await session.execute(delete(Agency).where(Agency.toptier_code.not_in(listed)))
            await session.execute(
                delete(AgencyBudgetYear).where(AgencyBudgetYear.toptier_code.in_(loaded))
            )
            await session.execute(
                delete(AgencySubcomponent).where(AgencySubcomponent.toptier_code.in_(loaded))
            )
            stmt = pg_insert(Agency).values(agencies)
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["toptier_code"],
                    set_={
                        key: stmt.excluded[key] for key in agencies[0] if key != "toptier_code"
                    },
                )
            )
            await insert_chunks(session, AgencyBudgetYear, years)
            await insert_chunks(session, AgencyObligationPeriod, periods)
            await insert_chunks(session, AgencySubcomponent, subcomponents)
    logger.info(
        "agencies: loaded %d of %d listed (%d fiscal years, %d sub-components)",
        len(agencies), len(listed), len(years), len(subcomponents),
    )
    return len(agencies)
