"""Layer 1: Federal Register agencies and documents (presidential documents,
final rules, proposed rules).

Keyless and official. Documents are pulled in calendar-month windows so every
window stays far below the API's 10,000-result ceiling: presidential documents
from 2021-01-20, rules and proposed rules from 2025-01-01. A daily run re-sweeps
only the current and previous two months (catching late corrections and
re-indexed documents); the refresher asks for a full sweep when the last one
is a week old. Loading is upsert-only, so a partial window never removes data —
but any window that fails raises before staging, so a sweep is all or nothing.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.pipelines.batch import BatchResult
from app.pipelines.staging import write_json_atomic
from app.schemas.executive import FederalRegisterSnapshot, FrAgencyRaw, FrDocumentRaw
from app.services.public_api import get_json

logger = logging.getLogger(__name__)

SOURCE_NAME = "federal_register"
API_BASE = "https://www.federalregister.gov/api/v1"
STAGING_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "staging" / "federal_register_raw.json"
)

PRESIDENTIAL_FROM = date(2021, 1, 20)
RULES_FROM = date(2025, 1, 1)
INCREMENTAL_MONTHS = 3
# (FR type codes, coverage start) — each group is swept month by month.
_GROUPS: tuple[tuple[tuple[str, ...], date], ...] = (
    (("PRESDOCU",), PRESIDENTIAL_FROM),
    (("RULE", "PRORULE"), RULES_FROM),
)
FIELDS = (
    "document_number", "type", "subtype", "title", "publication_date", "signing_date",
    "effective_on", "comments_close_on", "executive_order_number",
    "presidential_document_number", "proclamation_number", "agencies", "html_url",
    "pdf_url", "citation", "correction_of", "president", "docket_ids",
    "regulation_id_numbers", "significant", "action", "abstract",
)
_PER_PAGE = 1000
_MAX_PAGES = 10
_MAX_AGENCIES = 2000
_MAX_BYTES = 32 * 1024 * 1024


class FederalRegisterSnapshotInvalidError(RuntimeError):
    """The agency list or a document window broke the expected shape."""


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def month_windows(start: date, end: date) -> list[tuple[date, date]]:
    """Inclusive [first, last] publication-date windows covering start..end,
    one per calendar month."""
    windows: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        following = _next_month(cursor)
        windows.append((cursor, min(end, date.fromordinal(following.toordinal() - 1))))
        cursor = following
    return windows


def sweep_start(today: date, *, full_sweep: bool) -> date:
    if full_sweep:
        return PRESIDENTIAL_FROM
    month = _month_start(today)
    for _ in range(INCREMENTAL_MONTHS - 1):
        month = _month_start(date.fromordinal(month.toordinal() - 1))
    return month


def parse_agencies(payload: Any) -> list[FrAgencyRaw]:
    if not isinstance(payload, list) or not 1 <= len(payload) <= _MAX_AGENCIES:
        raise FederalRegisterSnapshotInvalidError(
            f"agency list must hold 1 through {_MAX_AGENCIES} agencies"
        )
    try:
        agencies = [FrAgencyRaw.model_validate(item) for item in payload]
    except ValidationError as exc:
        raise FederalRegisterSnapshotInvalidError("agency list failed validation") from exc
    if len({agency.id for agency in agencies}) != len(agencies):
        raise FederalRegisterSnapshotInvalidError("agency list repeats an id")
    return agencies


def _window(types: tuple[str, ...], first: date, last: date) -> tuple[list[FrDocumentRaw], int]:
    """Every document in one window plus the count that failed validation."""
    documents: list[FrDocumentRaw] = []
    invalid = 0
    for page in range(1, _MAX_PAGES + 1):
        payload = get_json(
            f"{API_BASE}/documents.json",
            params={
                "per_page": _PER_PAGE,
                "page": page,
                "order": "oldest",
                "conditions[type][]": list(types),
                "conditions[publication_date][gte]": first.isoformat(),
                "conditions[publication_date][lte]": last.isoformat(),
                "fields[]": list(FIELDS),
            },
            label=f"federal register {'+'.join(types)} {first:%Y-%m}",
            max_bytes=_MAX_BYTES,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("count"), int):
            raise FederalRegisterSnapshotInvalidError(f"{first:%Y-%m}: page has no count")
        count = payload["count"]
        if count > _PER_PAGE * _MAX_PAGES:
            raise FederalRegisterSnapshotInvalidError(
                f"{first:%Y-%m}: {count} documents exceed the per-window ceiling"
            )
        results = payload.get("results", [])
        if not isinstance(results, list):
            raise FederalRegisterSnapshotInvalidError(f"{first:%Y-%m}: results are not a list")
        for item in results:
            try:
                documents.append(FrDocumentRaw.model_validate(item))
            except ValidationError:
                invalid += 1
                logger.warning("federal register %s: skipped an invalid document", first)
        total_pages = payload.get("total_pages", 0)
        if not isinstance(total_pages, int) or page >= total_pages:
            return documents, invalid
    raise FederalRegisterSnapshotInvalidError(f"{first:%Y-%m}: more than {_MAX_PAGES} pages")


def run(*, full_sweep: bool, today: date | None = None) -> BatchResult:
    fetched_at = datetime.now(UTC)
    today = today or fetched_at.date()
    swept_from = sweep_start(today, full_sweep=full_sweep)
    agencies = parse_agencies(
        get_json(f"{API_BASE}/agencies", label="federal register agencies", max_bytes=_MAX_BYTES)
    )
    documents: dict[str, FrDocumentRaw] = {}
    invalid = 0
    for types, origin in _GROUPS:
        for first, last in month_windows(max(origin, swept_from), today):
            found, skipped = _window(types, first, last)
            invalid += skipped
            for document in found:
                documents[document.document_number] = document
    snapshot = FederalRegisterSnapshot(
        fetched_at=fetched_at,
        full_sweep=full_sweep,
        swept_from=swept_from,
        agencies=agencies,
        documents=list(documents.values()),
    )
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info(
        "federal register: staged %d agencies and %d documents from %s (full sweep: %s)",
        len(agencies), len(documents), swept_from, full_sweep,
    )
    total = len(documents) + invalid
    return BatchResult(total=total, succeeded=len(documents), failed=invalid)
