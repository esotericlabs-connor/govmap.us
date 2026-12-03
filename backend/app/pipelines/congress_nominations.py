"""Layer 1: civilian nominations for the current Congress from Congress.gov.

The list (all pages, newest update first) names every nomination; military
lists are skipped. Detail — the nomination, its actions, and the nominee of
each single-nominee position — is fetched only for nominations that are new or
whose ``updateDate`` moved since the last load, newest first, at most
NOMINATIONS_DETAIL_PER_RUN per run; the rest is reported as ``backlog`` and
picked up by the next run. The refresher passes the stored update dates in, so
this module stays DB-free.

When a nomination is partitioned (PN1272-1, PN1272-2, ...), the unpartitioned
parent record (PN1272, part 00) is sparse and its status would be misleading,
so it is skipped in favour of its partitions. The snapshot carries every listed
citation so the loader can remove stored nominations the list no longer names.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from app.config import settings
from app.pipelines.batch import BatchResult, OutageBreaker
from app.pipelines.congress_gov_bills import _PAGE, _get, _paginate
from app.pipelines.staging import write_json_atomic
from app.schemas.executive import (
    NominationActionRaw,
    NominationDetailRaw,
    NominationListItemRaw,
    NominationPositionRow,
    NominationRow,
    NominationSnapshot,
    NomineeRaw,
)
from app.services.upstream import UpstreamCapacityError

logger = logging.getLogger(__name__)

SOURCE_NAME = "congress_nominations"
STAGING_PATH = Path(__file__).resolve().parents[2] / "data" / "staging" / "nominations_raw.json"
_MAX_LIST_PAGES = 60


class NominationListInvalidError(RuntimeError):
    """The nomination list broke the expected shape; retrying cannot help."""


class NominationDetailIncompleteError(RuntimeError):
    """One nomination's detail was malformed; it is retried on the next run."""


def detail_path(congress: int, number: int, part_number: str) -> str:
    part = int(part_number)
    return f"nomination/{congress}/{number}" + (f"-{part}" if part else "")


def list_civilian(congress: int) -> list[NominationListItemRaw]:
    items: list[NominationListItemRaw] = []
    offset = 0
    for _ in range(_MAX_LIST_PAGES):
        data = _get(
            f"nomination/{congress}", sort="updateDate desc", limit=_PAGE, offset=offset
        )
        page = data.get("nominations") if isinstance(data, dict) else None
        pagination = data.get("pagination") if isinstance(data, dict) else None
        if not isinstance(page, list) or not isinstance(pagination, dict):
            raise NominationListInvalidError("nomination list page has an invalid shape")
        try:
            items.extend(NominationListItemRaw.model_validate(item) for item in page)
        except ValidationError as exc:
            raise NominationListInvalidError("nomination list item failed validation") from exc
        if not page or not pagination.get("next"):
            break
        offset += _PAGE
    else:
        raise NominationListInvalidError(f"nomination list exceeded {_MAX_LIST_PAGES} pages")
    return select_civilian(items)


def select_civilian(items: list[NominationListItemRaw]) -> list[NominationListItemRaw]:
    """Civilian nominations, one per citation, without partition parents."""
    civilian = {
        item.citation: item
        for item in items
        if item.nominationType is not None and item.nominationType.isCivilian is True
    }
    partitioned = {item.number for item in civilian.values() if int(item.partNumber)}
    return [
        item
        for item in civilian.values()
        if int(item.partNumber) or item.number not in partitioned
    ]


def needs_detail(
    items: list[NominationListItemRaw], known: Mapping[str, datetime]
) -> list[NominationListItemRaw]:
    """New or changed nominations, most recently updated first."""
    changed: list[tuple[datetime, NominationListItemRaw]] = []
    for item in items:
        try:
            updated = datetime.fromisoformat(item.updateDate)
        except ValueError:
            logger.warning("nomination %s has an unreadable updateDate", item.citation)
            continue
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=UTC)
        if known.get(item.citation) != updated:
            changed.append((updated, item))
    changed.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in changed]


def fetch_nomination(item: NominationListItemRaw) -> NominationRow:
    path = detail_path(item.congress, item.number, item.partNumber)
    try:
        payload = _get(path).get("nomination")
        detail = NominationDetailRaw.model_validate(payload)
        actions = [
            NominationActionRaw.model_validate(action)
            for action in _paginate(f"{path}/actions", "actions")
        ]
        positions: list[NominationPositionRow] = []
        for position in sorted(detail.nominees, key=lambda p: p.ordinal):
            nominee: NomineeRaw | None = None
            if position.nomineeCount == 1:
                listed = _get(f"{path}/{position.ordinal}").get("nominees")
                if isinstance(listed, list) and len(listed) == 1:
                    nominee = NomineeRaw.model_validate(listed[0])
            positions.append(NominationPositionRow(position=position, nominee=nominee))
    except ValidationError as exc:
        raise NominationDetailIncompleteError(f"{item.citation}: detail is malformed") from exc
    if detail.citation != item.citation:
        raise NominationDetailIncompleteError(f"{item.citation}: detail names {detail.citation}")
    return NominationRow(
        listed_update_date=item.updateDate, detail=detail, positions=positions, actions=actions
    )


def run(*, known: Mapping[str, datetime]) -> BatchResult:
    """Stage changed nominations; ``known`` maps citation -> stored update date."""
    if not settings.congress_gov_api_key:
        raise RuntimeError("CONGRESS_GOV_API_KEY is not set — required for nominations")
    congress = settings.congress_number
    fetched_at = datetime.now(UTC)
    listed = list_civilian(congress)
    pending = needs_detail(listed, known)
    batch = pending[: settings.nominations_detail_per_run]
    breaker = OutageBreaker(settings.congress_max_consecutive_failures)
    rows: list[NominationRow] = []
    failed = 0
    for item in batch:
        try:
            rows.append(fetch_nomination(item))
            breaker.success()
        except UpstreamCapacityError:
            raise
        except Exception as exc:
            failed += 1
            logger.warning("nomination %s failed: %s", item.citation, exc)
            if breaker.failure(exc):
                break
    backlog = len(pending) - len(rows)
    snapshot = NominationSnapshot(
        congress=congress,
        fetched_at=fetched_at,
        listed_civilian=len(listed),
        backlog=backlog,
        listed_citations=sorted(item.citation for item in listed),
        nominations=rows,
    )
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info(
        "nominations: staged %d of %d changed (%d civilian listed, backlog %d)",
        len(rows), len(pending), len(listed), backlog,
    )
    return BatchResult(
        total=len(batch),
        succeeded=len(rows),
        failed=failed,
        stopped=breaker.reason if breaker.tripped else None,
    )
