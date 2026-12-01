"""Layer 1: pinned historical identity reference from @unitedstates/congress-legislators.

Only the identifier and term-boundary fields needed to resolve third-party
GovTrack person IDs are staged. This never feeds the current-roster load, so it
cannot add members or mark anyone departed.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import requests
from pydantic import ValidationError

from app.pipelines.batch import BatchResult
from app.pipelines.staging import write_json_atomic
from app.schemas.legislator_identity import (
    HistoricalLegislatorRaw,
    LegislatorIdentityRow,
    LegislatorIdentitySnapshot,
)
from app.services.bounded_http import read_body

logger = logging.getLogger(__name__)
SOURCE_NAME = "legislators_historical"
SOURCE_REVISION = "141c98ad08b3130d26f95993c4642ced0176f6bf"
SOURCE_URL = (
    "https://raw.githubusercontent.com/unitedstates/congress-legislators/"
    f"{SOURCE_REVISION}/legislators-historical.json"
)
STAGING_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "staging" / "legislator_identities_raw.json"
)
# The pinned file is about 13.5 MB.
MAX_BYTES = 32 * 1024 * 1024
MAX_RECORDS = 50_000


class IdentitySnapshotInvalidError(RuntimeError):
    """The pinned file failed validation; retrying the same revision cannot help."""


def identity_row(person: HistoricalLegislatorRaw) -> LegislatorIdentityRow:
    terms = sorted(person.terms, key=lambda term: (term.start, term.end))
    last = terms[-1]
    return LegislatorIdentityRow(
        bioguide_id=person.id.bioguide,
        govtrack=person.id.govtrack,
        first_name=person.name.first,
        last_name=person.name.last,
        official_full_name=person.name.official_full,
        first_served=terms[0].start,
        last_served=max(term.end for term in terms),
        last_chamber="senate" if last.type == "sen" else "house",
        last_state=last.state,
    )


def parse_snapshot(body: bytes, *, fetched_at: datetime) -> LegislatorIdentitySnapshot:
    if len(body) > MAX_BYTES:
        raise IdentitySnapshotInvalidError("historical legislators exceed the byte limit")
    try:
        raw = json.loads(body)
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_RECORDS:
            raise ValueError(f"expected 1 through {MAX_RECORDS} historical legislators")
        rows = [identity_row(HistoricalLegislatorRaw.model_validate(item)) for item in raw]
        return LegislatorIdentitySnapshot(
            source=SOURCE_NAME,
            revision=SOURCE_REVISION,
            fetched_at=fetched_at,
            source_sha256=hashlib.sha256(body).hexdigest(),
            record_count=len(rows),
            identities=rows,
        )
    except (ValueError, ValidationError) as exc:
        raise IdentitySnapshotInvalidError("historical legislators snapshot is invalid") from exc


def run() -> BatchResult:
    response = requests.get(SOURCE_URL, timeout=(10, 60), stream=True, allow_redirects=False)
    try:
        if response.status_code != 200:
            raise RuntimeError(f"historical legislators returned HTTP {response.status_code}")
        body = read_body(
            response, max_bytes=MAX_BYTES, deadline_s=180, label="historical legislators"
        )
    finally:
        response.close()
    snapshot = parse_snapshot(body, fetched_at=datetime.now(UTC))
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info("historical legislators: staged %d identities", snapshot.record_count)
    return BatchResult(total=snapshot.record_count, succeeded=snapshot.record_count, failed=0)
