"""Layer 1 pipeline: the complete bill list of the current Congress.

Congress.gov's `GET /bill/{congress}` lists every bill and resolution of the
Congress with its title and latest action (one call per 250 bills). Neither the
enriched bills pull (the newest-updated CONGRESS_GOV_BILL_LIMIT) nor the
sponsored-legislation index (current members only) covers bills whose sponsor
has left office, so without this source the stored bill count depends on when
the database was created. Staged rows become "index" bills; detail (actions,
cosponsors, summary) arrives through the rolling backfill and on-demand
enrichment, exactly like the sponsored-legislation index rows.

Offset pages can shift while the crawl runs: sorted by update date (newest
first), a bill updated mid-crawl jumps to the front, so a bill could be missed
and one already seen repeats. After the full pass, the leading pages are read
again until they reach bills last updated before the crawl started (a day of
margin, since the list reports dates only), which collects every bill that moved.
Rows are deduplicated by bill id, and a run that still holds fewer unique bills
than the list reports is recorded as incomplete instead of being passed off as
the whole Congress.

Requires CONGRESS_GOV_API_KEY. Run directly:
`python -m app.pipelines.congress_bill_index`.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from pydantic import ValidationError

from app.config import settings
from app.pipelines.batch import BatchResult
from app.pipelines.congress_gov_bills import _PAGE, _get
from app.pipelines.staging import write_json_atomic
from app.schemas.bill import BillIndexItemRaw

logger = logging.getLogger(__name__)

SOURCE_NAME = "congress_bill_index"
STAGING_PATH = Path(__file__).resolve().parents[2] / "data" / "staging" / "bill_index_raw.json"

# A Congress has introduced at most ~20k measures (about 80 pages); the cap
# only guards against a pagination loop.
_MAX_PAGES = 200


class BillIndexInvalidError(RuntimeError):
    """The bill list broke the expected shape; retrying cannot help."""


def _page(congress: int, offset: int) -> tuple[list[BillIndexItemRaw], int, bool]:
    """One list page: validated items, the reported total, and whether a next
    page exists."""
    data = _get(f"bill/{congress}", sort="updateDate desc", limit=_PAGE, offset=offset)
    page = data.get("bills") if isinstance(data, dict) else None
    pagination = data.get("pagination") if isinstance(data, dict) else None
    if not isinstance(page, list) or not isinstance(pagination, dict):
        raise BillIndexInvalidError("bill list page has an invalid shape")
    count = pagination.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise BillIndexInvalidError("bill list page has no valid total count")
    try:
        items = [BillIndexItemRaw.model_validate(item) for item in page]
    except ValidationError as exc:
        raise BillIndexInvalidError("bill list item failed validation") from exc
    if any(item.congress != congress for item in items):
        raise BillIndexInvalidError(f"bill list for congress {congress} returned another congress")
    return items, count, bool(pagination.get("next"))


def bill_id(item: BillIndexItemRaw) -> str:
    return f"{item.type.lower()}{item.number}-{item.congress}"


def _crawl(
    congress: int, collected: dict[str, BillIndexItemRaw], *, stop_before: date | None = None
) -> int:
    """Read list pages from the newest, adding every bill to ``collected``.
    Without ``stop_before`` the whole list is read; with it, reading stops after
    the first page whose last bill was updated before that date. Returns the
    total the last page reported."""
    offset = 0
    count = 0
    for _ in range(_MAX_PAGES):
        items, count, has_next = _page(congress, offset)
        for item in items:
            collected[bill_id(item)] = item
        if not items or not has_next:
            return count
        if stop_before is not None:
            last = items[-1].updateDate
            if last is not None and last < stop_before:
                return count
        offset += _PAGE
    raise BillIndexInvalidError(f"bill list exceeded {_MAX_PAGES} pages")


def _row(item: BillIndexItemRaw) -> dict:
    action = item.latestAction
    return {
        "bill_id": bill_id(item),
        "congress": item.congress,
        "type": item.type,
        "number": item.number,
        "title": item.title,
        "latest_action": action.text if action else None,
        "latest_action_date": (
            action.actionDate.isoformat() if action and action.actionDate else None
        ),
    }


def run() -> BatchResult:
    """Stage every bill of the current Congress."""
    if not settings.congress_gov_api_key:
        raise RuntimeError("CONGRESS_GOV_API_KEY is not set — required for the bill index")
    congress = settings.congress_number
    started = datetime.now(UTC).date()
    collected: dict[str, BillIndexItemRaw] = {}
    _crawl(congress, collected)
    count = _crawl(congress, collected, stop_before=started - timedelta(days=1))
    if not collected:
        if count:
            raise BillIndexInvalidError(f"bill list reported {count} bills but returned none")
        logger.info("congress_bill_index: no bills listed yet for congress %d", congress)

    rows = [_row(item) for item in collected.values()]
    write_json_atomic(STAGING_PATH, rows)
    missing = max(count - len(rows), 0)
    result = BatchResult(
        total=max(count, len(rows)),
        succeeded=len(rows),
        failed=missing,
        incomplete=missing > 0,
    )
    logger.info(
        "congress_bill_index: staged %d bills (congress %d, %d listed)",
        len(rows), congress, count,
    )
    return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run()
