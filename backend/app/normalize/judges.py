"""Layer 2: FJC judges and service records.

The directory is replaced whole in one transaction: the export is the complete
published record, so a judge or service the FJC removes disappears here too.
Courts are linked only through the reviewed FJC name map in
app/judicial_review.py; a name it does not list stays unlinked.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete

from app.db import async_session_factory
from app.judicial_review import court_for_fjc, validate_manifest
from app.models.judicial import JudicialJudge, JudicialService
from app.normalize.dates import normalize_date
from app.normalize.executive_common import insert_chunks, read_staging
from app.pipelines.fjc_judges import STAGING_PATH
from app.schemas.judicial import FjcJudgeRow, FjcServiceRow, FjcSnapshot

logger = logging.getLogger(__name__)

_DATE_FIELDS = (
    "recess_appointment_date",
    "nomination_date",
    "committee_referral_date",
    "hearing_date",
    "committee_action_date",
    "confirmation_date",
    "commission_date",
    "senior_status_date",
    "termination_date",
)
_YEAR_FIELDS = (
    "chief_judge_begin",
    "chief_judge_end",
    "second_chief_judge_begin",
    "second_chief_judge_end",
)
_TEXT_FIELDS = (
    "court_type",
    "court_name",
    "appointment_title",
    "appointing_president",
    "appointing_party",
    "reappointing_president",
    "reappointing_party",
    "aba_rating",
    "seat_id",
    "statute",
    "committee_action",
    "senate_vote_type",
    "ayes_nays",
    "termination",
)


def _strict_date(value: str | None, field: str) -> date | None:
    if value is None:
        return None
    parsed = normalize_date(value)
    if parsed is None:
        raise ValueError(f"FJC {field} {value!r} is not a date")
    return parsed


def judge_values(judge: FjcJudgeRow, fetched_at: datetime) -> dict[str, Any]:
    birth = judge.birth_year
    approximate = birth is not None and birth.startswith("ca. ")
    return {
        "nid": judge.nid,
        "jid": judge.jid,
        "last_name": judge.last_name,
        "first_name": judge.first_name,
        "middle_name": judge.middle_name,
        "suffix": judge.suffix,
        "birth_year": int(birth.removeprefix("ca. ")) if birth else None,
        "birth_year_approximate": approximate,
        "death_year": int(judge.death_year) if judge.death_year else None,
        "fetched_at": fetched_at,
    }


def service_values(service: FjcServiceRow) -> dict[str, Any]:
    values: dict[str, Any] = {"nid": service.nid, "sequence": service.sequence}
    for field in _TEXT_FIELDS:
        values[field] = getattr(service, field)
    for field in _DATE_FIELDS:
        values[field] = _strict_date(getattr(service, field), field)
    for field in _YEAR_FIELDS:
        year = getattr(service, field)
        values[field] = int(year) if year else None
    values["court_code"] = court_for_fjc(service.court_name)
    return values


async def load_judges(path: Path = STAGING_PATH) -> int:
    validate_manifest()
    try:
        snapshot = FjcSnapshot.model_validate_json(read_staging(path))
    except ValidationError as exc:
        raise ValueError("FJC staging is invalid") from exc
    judges = [judge_values(judge, snapshot.fetched_at) for judge in snapshot.judges]
    services = [service_values(service) for service in snapshot.services]

    async with async_session_factory() as session:
        async with session.begin():
            await session.execute(delete(JudicialService))
            await session.execute(delete(JudicialJudge))
            await insert_chunks(session, JudicialJudge, judges)
            await insert_chunks(session, JudicialService, services, chunk=1000)
    linked = sum(1 for row in services if row["court_code"] is not None)
    logger.info(
        "fjc: loaded %d judges and %d services (%d linked to a court)",
        len(judges), len(services), linked,
    )
    return len(judges)
