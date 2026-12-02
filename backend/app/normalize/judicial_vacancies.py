"""Layer 2: U.S. Courts vacancy listings.

Each staged listing replaces its stored report and rows in one transaction.
Dates are MM/DD/YYYY and must parse; the published placeholders ("TBD",
"N/A") become NULL, with an opening-date placeholder kept as text so a future
vacancy without a date is shown as published, not as an open seat.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete

from app.db import async_session_factory
from app.judicial_review import parse_court_index, validate_manifest
from app.models.judicial import JudicialVacancy, JudicialVacancyReport
from app.normalize.executive_common import insert_chunks, read_staging
from app.pipelines.uscourts_vacancies import STAGING_PATH
from app.schemas.judicial import VacancyReportRaw, VacancyRowRaw, VacancySnapshot
from app.services.judicial import listing_count, listing_date

logger = logging.getLogger(__name__)

_COURT_INDEX_MAX = 40
_PLACEHOLDER_MAX = 40


def vacancy_values(kind: str, ordinal: int, row: VacancyRowRaw) -> dict[str, Any]:
    if len(row.court_index) > _COURT_INDEX_MAX:
        raise ValueError(f"{kind} row {ordinal}: court index is too long")
    index = parse_court_index(row.court_index)
    opening, opening_text = listing_date(row.opening_date)
    if opening_text is not None and len(opening_text) > _PLACEHOLDER_MAX:
        raise ValueError(f"{kind} row {ordinal}: opening date text is too long")
    values: dict[str, Any] = {
        "kind": kind,
        "ordinal": ordinal,
        "court_index": row.court_index,
        "circuit": index.circuit,
        "court_code": index.court_code,
        "incumbent": row.incumbent,
        "reason": row.reason,
        "opening_date": opening,
        "opening_date_text": opening_text,
        "nominee": row.nominee,
        "days_pending": listing_count(row.days_pending),
        "weighted": listing_count(row.weighted),
        "adjusted": listing_count(row.adjusted),
    }
    for field in ("notice_date", "nomination_date", "confirmation_date"):
        values[field] = listing_date(getattr(row, field))[0]
    return values


def report_values(report: VacancyReportRaw, fetched_at: datetime) -> dict[str, Any]:
    return {
        "kind": report.kind,
        "congress": report.congress,
        "as_of": report.as_of,
        "published_total": report.published_total,
        "nominees_pending": report.nominees_pending,
        "fetched_at": fetched_at,
    }


async def load_vacancies(path: Path = STAGING_PATH) -> int:
    validate_manifest()
    try:
        snapshot = VacancySnapshot.model_validate_json(read_staging(path))
    except ValidationError as exc:
        raise ValueError("vacancy staging is invalid") from exc
    kinds = [report.kind for report in snapshot.reports]
    if len(set(kinds)) != len(kinds):
        raise ValueError("vacancy staging repeats a listing")
    reports = [report_values(report, snapshot.fetched_at) for report in snapshot.reports]
    rows = [
        vacancy_values(report.kind, ordinal, row)
        for report in snapshot.reports
        for ordinal, row in enumerate(report.rows, start=1)
    ]

    async with async_session_factory() as session:
        async with session.begin():
            if kinds:
                await session.execute(
                    delete(JudicialVacancy).where(JudicialVacancy.kind.in_(kinds))
                )
                await session.execute(
                    delete(JudicialVacancyReport).where(JudicialVacancyReport.kind.in_(kinds))
                )
            await insert_chunks(session, JudicialVacancyReport, reports)
            await insert_chunks(session, JudicialVacancy, rows)
    logger.info("uscourts vacancies: loaded %d rows across %s", len(rows), kinds)
    return len(rows)
