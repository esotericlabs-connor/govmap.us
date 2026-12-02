"""Layer 1: Federal Judicial Center Biographical Directory of Article III judges.

Downloads the directory's two published CSV exports: demographics (one row per
judge, keyed by FJC ``nid``) and federal judicial service (one row per
appointment, keyed by ``nid`` + ``Sequence``). Only identity, birth/death years
and service columns are read; the demographics file's gender and race/ethnicity
columns are never read or staged.

The whole snapshot is validated before staging: required headers, unique keys,
every service belonging to a listed judge, and row-count floors well below the
published totals, so a truncated or reshaped export fails loudly instead of
replacing good data.
"""

from __future__ import annotations

import csv
import io
import logging
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from app.pipelines.batch import BatchResult
from app.pipelines.staging import write_json_atomic
from app.schemas.judicial import FjcJudgeRow, FjcServiceRow, FjcSnapshot
from app.services.public_api import get_bytes

logger = logging.getLogger(__name__)

SOURCE_NAME = "fjc_judges"
BASE_URL = "https://www.fjc.gov/sites/default/files/history"
DEMOGRAPHICS_URL = f"{BASE_URL}/demographics.csv"
SERVICE_URL = f"{BASE_URL}/federal-judicial-service.csv"
STAGING_PATH = Path(__file__).resolve().parents[2] / "data" / "staging" / "fjc_judges_raw.json"

# The directory lists about 4,100 judges and 4,800 service records; far fewer
# means a truncated export.
MIN_JUDGES = 3500
MIN_SERVICES = 4000
_MAX_BYTES = 32 * 1024 * 1024

_JUDGE_COLUMNS: dict[str, str] = {
    "nid": "nid",
    "jid": "jid",
    "Last Name": "last_name",
    "First Name": "first_name",
    "Middle Name": "middle_name",
    "Suffix": "suffix",
    "Birth Year": "birth_year",
    "Death Year": "death_year",
}

_SERVICE_COLUMNS: dict[str, str] = {
    "nid": "nid",
    "Sequence": "sequence",
    "Court Type": "court_type",
    "Court Name": "court_name",
    "Appointment Title": "appointment_title",
    "Appointing President": "appointing_president",
    "Party of Appointing President": "appointing_party",
    "Reappointing President": "reappointing_president",
    "Party of Reappointing President": "reappointing_party",
    "ABA Rating": "aba_rating",
    "Seat ID": "seat_id",
    "Statute Authorizing New Seat": "statute",
    "Recess Appointment Date": "recess_appointment_date",
    "Nomination Date": "nomination_date",
    "Committee Referral Date": "committee_referral_date",
    "Hearing Date": "hearing_date",
    "Judiciary Committee Action": "committee_action",
    "Committee Action Date": "committee_action_date",
    "Senate Vote Type": "senate_vote_type",
    "Ayes/Nays": "ayes_nays",
    "Confirmation Date": "confirmation_date",
    "Commission Date": "commission_date",
    "Service as Chief Judge, Begin": "chief_judge_begin",
    "Service as Chief Judge, End": "chief_judge_end",
    "2nd Service as Chief Judge, Begin": "second_chief_judge_begin",
    "2nd Service as Chief Judge, End": "second_chief_judge_end",
    "Senior Status Date": "senior_status_date",
    "Termination": "termination",
    "Termination Date": "termination_date",
}


class FjcSnapshotInvalidError(RuntimeError):
    """An FJC export broke the expected shape; existing data is kept."""


def _rows(body: bytes, columns: Mapping[str, str], label: str) -> Iterator[dict[str, str | None]]:
    """Mapped rows with trimmed values; blank cells become None. Columns not in
    ``columns`` are dropped before anything else sees them."""
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FjcSnapshotInvalidError(f"{label} is not UTF-8") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""))
    missing = set(columns) - set(reader.fieldnames or [])
    if missing:
        raise FjcSnapshotInvalidError(f"{label} is missing columns {sorted(missing)}")
    for raw in reader:
        if None in raw:
            raise FjcSnapshotInvalidError(f"{label} has a row with extra cells")
        yield {
            field: ((raw[header] or "").strip() or None) for header, field in columns.items()
        }


def parse_judges(body: bytes) -> list[FjcJudgeRow]:
    judges: dict[int, FjcJudgeRow] = {}
    try:
        for row in _rows(body, _JUDGE_COLUMNS, "FJC demographics"):
            judge = FjcJudgeRow.model_validate(row)
            if judge.nid in judges:
                raise FjcSnapshotInvalidError(f"FJC demographics repeats nid {judge.nid}")
            judges[judge.nid] = judge
    except ValidationError as exc:
        raise FjcSnapshotInvalidError("an FJC demographics row failed validation") from exc
    return list(judges.values())


def parse_services(body: bytes) -> list[FjcServiceRow]:
    services: dict[tuple[int, int], FjcServiceRow] = {}
    try:
        for row in _rows(body, _SERVICE_COLUMNS, "FJC service"):
            service = FjcServiceRow.model_validate(row)
            key = (service.nid, service.sequence)
            if key in services:
                raise FjcSnapshotInvalidError(f"FJC service repeats {key}")
            services[key] = service
    except ValidationError as exc:
        raise FjcSnapshotInvalidError("an FJC service row failed validation") from exc
    return list(services.values())


def build_snapshot(
    demographics: bytes, service: bytes, *, fetched_at: datetime
) -> FjcSnapshot:
    judges = parse_judges(demographics)
    services = parse_services(service)
    if len(judges) < MIN_JUDGES or len(services) < MIN_SERVICES:
        raise FjcSnapshotInvalidError(
            f"FJC export too small: {len(judges)} judges, {len(services)} services"
        )
    known = {judge.nid for judge in judges}
    orphans = {service.nid for service in services} - known
    if orphans:
        raise FjcSnapshotInvalidError(f"{len(orphans)} service nids have no demographics row")
    return FjcSnapshot(fetched_at=fetched_at, judges=judges, services=services)


def run() -> BatchResult:
    fetched_at = datetime.now(UTC)
    demographics = get_bytes(
        DEMOGRAPHICS_URL, label="FJC demographics", max_bytes=_MAX_BYTES, deadline_s=120
    )
    service = get_bytes(SERVICE_URL, label="FJC service", max_bytes=_MAX_BYTES, deadline_s=120)
    snapshot = build_snapshot(demographics, service, fetched_at=fetched_at)
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info(
        "fjc: staged %d judges and %d service records",
        len(snapshot.judges), len(snapshot.services),
    )
    total = len(snapshot.judges)
    return BatchResult(total=total, succeeded=total, failed=0)
