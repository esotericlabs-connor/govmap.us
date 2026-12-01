"""Layer 1: a pinned, bounded CC0 GovTrack snapshot. Publication is decided later
by reconciliation (app.normalize.accountability), never by this fetch."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import requests
from yaml import YAMLError

from app.pipelines.batch import BatchResult
from app.pipelines.staging import write_json_atomic
from app.schemas.accountability import GovTrackRecordRaw, GovTrackSnapshotRaw
from app.services.bounded_http import read_body
from app.services.safe_parse import load_yaml

logger = logging.getLogger(__name__)
SOURCE_NAME = "govtrack_misconduct"
SOURCE_REVISION = "87a4a9e72c779f0fd1f755222f771cde23fe9ac9"
SOURCE_UPDATED_AT = datetime(2026, 11, 19, 19, 53, 19, tzinfo=UTC)
SOURCE_URL = (
    f"https://raw.githubusercontent.com/govtrack/misconduct/{SOURCE_REVISION}/misconduct.yaml"
)
STAGING_PATH = Path(__file__).resolve().parents[2] / "data" / "staging" / "govtrack_misconduct_raw.json"
MAX_BYTES = 4 * 1024 * 1024


class GovTrackSnapshotInvalidError(RuntimeError):
    """The snapshot failed validation; retrying the same pinned revision cannot help."""


def _canonical(record: GovTrackRecordRaw) -> str:
    return json.dumps(record.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def record_fingerprint(record: GovTrackRecordRaw) -> str:
    """Exact-content key: equal only for byte-identical source records. Any edit
    yields a new fingerprint, which reconciliation treats as a new or corrected
    case; it never infers that an edited record is the same case."""
    return hashlib.sha256(_canonical(record).encode("utf-8")).hexdigest()


def content_digest(records: list[GovTrackRecordRaw]) -> str:
    # Sorting makes a source reorder immaterial. This is snapshot integrity,
    # never a durable case ID or permission to join two changed allegations.
    serialized = sorted(_canonical(record) for record in records)
    return hashlib.sha256(json.dumps(serialized, ensure_ascii=True).encode("utf-8")).hexdigest()


def parse_snapshot(body: bytes, *, fetched_at: datetime) -> GovTrackSnapshotRaw:
    if len(body) > MAX_BYTES:
        raise GovTrackSnapshotInvalidError("GovTrack source exceeds the intake byte limit")
    try:
        raw = load_yaml(body, reject_duplicate_keys=True)
        if not isinstance(raw, list) or not 1 <= len(raw) <= 5000:
            raise ValueError("expected 1 through 5000 GovTrack source records")
        records = [GovTrackRecordRaw.model_validate(record) for record in raw]
        return GovTrackSnapshotRaw(
            source=SOURCE_NAME,
            revision=SOURCE_REVISION,
            source_updated_at=SOURCE_UPDATED_AT,
            fetched_at=fetched_at,
            source_sha256=hashlib.sha256(body).hexdigest(),
            content_sha256=content_digest(records),
            record_count=len(records),
            records=records,
        )
    except (ValueError, YAMLError) as exc:
        raise GovTrackSnapshotInvalidError("GovTrack source snapshot is invalid") from exc


def run() -> BatchResult:
    response = requests.get(SOURCE_URL, timeout=(10, 30), stream=True, allow_redirects=False)
    try:
        if response.status_code != 200:
            raise RuntimeError(f"GovTrack pinned source returned HTTP {response.status_code}")
        body = read_body(
            response, max_bytes=MAX_BYTES, deadline_s=60, label="GovTrack misconduct snapshot"
        )
    finally:
        response.close()
    snapshot = parse_snapshot(body, fetched_at=datetime.now(UTC))
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info("GovTrack: staged %d source records", snapshot.record_count)
    return BatchResult(total=snapshot.record_count, succeeded=snapshot.record_count, failed=0)
