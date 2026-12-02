"""Layer 2: GovInfo court-opinion case packages and Supreme Court slip opinions.

USCOURTS packages are upserted, then anything not modified within
``RETENTION_DAYS`` is pruned, so the table is a rolling window of recent
activity rather than a growing archive. The checkpoint and backlog move only in
the same transaction that stores the packages.

Supreme Court terms are replaced whole: each staged term is the Court's complete
listing for that term, and a term the pipeline skipped is left untouched.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db import async_session_factory
from app.models.judicial import CourtOpinionPackage, SupremeCourtOpinion
from app.normalize.dates import normalize_date
from app.normalize.executive_common import (
    aware_datetime,
    insert_chunks,
    read_staging,
    save_source_state,
)
from app.pipelines import govinfo_uscourts, supreme_court_opinions
from app.schemas.executive import GovInfoPackageRaw
from app.schemas.judicial import (
    CourtPackageSnapshot,
    SupremeCourtOpinionRaw,
    SupremeCourtSnapshot,
)
from app.services.judicial import parse_package_id, slip_opinion_date

logger = logging.getLogger(__name__)

RETENTION_DAYS = 120
_CHUNK = 2000


def package_values(package: GovInfoPackageRaw) -> dict[str, Any]:
    parsed = parse_package_id(package.packageId)
    modified = aware_datetime(package.lastModified)
    if parsed is None or modified is None:
        raise ValueError(f"court package {package.packageId} has no court code or lastModified")
    court_code, case_number = parsed
    return {
        "package_id": package.packageId,
        "court_code": court_code,
        "case_number": case_number,
        "title": package.title,
        "date_issued": normalize_date(package.dateIssued),
        "last_modified": modified,
    }


async def load_court_opinions(path: Path = govinfo_uscourts.STAGING_PATH) -> int:
    try:
        snapshot = CourtPackageSnapshot.model_validate_json(read_staging(path))
    except ValidationError as exc:
        raise ValueError("court-opinion staging is invalid") from exc
    rows = [package_values(package) for package in snapshot.packages]
    cutoff = snapshot.fetched_at - timedelta(days=RETENTION_DAYS)

    async with async_session_factory() as session:
        async with session.begin():
            for start in range(0, len(rows), _CHUNK):
                stmt = pg_insert(CourtOpinionPackage).values(rows[start : start + _CHUNK])
                await session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["package_id"],
                        set_={key: stmt.excluded[key] for key in rows[0] if key != "package_id"},
                    )
                )
            await session.execute(
                delete(CourtOpinionPackage).where(CourtOpinionPackage.last_modified < cutoff)
            )
            await save_source_state(
                session,
                govinfo_uscourts.SOURCE_NAME,
                checkpoint=snapshot.window_end,
                backlog=snapshot.backlog_days,
            )
    logger.info(
        "govinfo USCOURTS: loaded %d packages through %s (%d days behind)",
        len(rows), snapshot.window_end, snapshot.backlog_days,
    )
    return len(rows)


def opinion_values(opinion: SupremeCourtOpinionRaw, fetched_at: datetime) -> dict[str, Any]:
    return {
        "term": opinion.term,
        "r_number": opinion.r_number,
        "decided": slip_opinion_date(opinion.decided, opinion.term),
        "docket": opinion.docket,
        "case_name": opinion.case_name,
        "author_code": opinion.author_code,
        "citation": opinion.citation,
        "pdf_path": opinion.pdf_path,
        "holding": opinion.holding,
        "fetched_at": fetched_at,
    }


async def load_supreme_court(path: Path = supreme_court_opinions.STAGING_PATH) -> int:
    try:
        snapshot = SupremeCourtSnapshot.model_validate_json(read_staging(path))
    except ValidationError as exc:
        raise ValueError("Supreme Court staging is invalid") from exc
    terms = set(snapshot.terms)
    if len(terms) != len(snapshot.terms) or any(o.term not in terms for o in snapshot.opinions):
        raise ValueError("Supreme Court staging terms are inconsistent")
    rows = [opinion_values(opinion, snapshot.fetched_at) for opinion in snapshot.opinions]

    async with async_session_factory() as session:
        async with session.begin():
            if terms:
                await session.execute(
                    delete(SupremeCourtOpinion).where(SupremeCourtOpinion.term.in_(terms))
                )
            await insert_chunks(session, SupremeCourtOpinion, rows)
    logger.info("supreme court: loaded %d opinions for terms %s", len(rows), sorted(terms))
    return len(rows)
