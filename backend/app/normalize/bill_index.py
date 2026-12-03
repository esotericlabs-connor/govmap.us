"""Layer 2 normalizer: complete bill-list staging -> bills upsert.

Every bill of the current Congress is upserted as an "index" row (identity,
title, latest action) through the sponsored-legislation upsert, so it never
downgrades a stored value, never moves the latest action back in time, and
never touches the sponsor, status, update date or the enriched detail. Bills
already stored keep everything they have; bills missing from the database
appear with their sponsor and detail filled in by the rolling backfill or the
first visit. Idempotent.

Run directly: `python -m app.normalize.bill_index`.
"""

from __future__ import annotations

import asyncio
import json
import logging

from app.db import async_session_factory
from app.normalize.dates import normalize_date
from app.normalize.member_sponsored import upsert_statement
from app.pipelines.congress_bill_index import STAGING_PATH

logger = logging.getLogger(__name__)

_CHUNK = 1000  # 10 cols/row -> 10000 params, under the 32767 cap.


def _bill_row(r: dict) -> dict:
    btype = str(r["type"]).lower()
    return {
        "bill_id": f"{btype}{r['number']}-{r['congress']}",
        "congress": r["congress"],
        "bill_type": btype,
        "number": r["number"],
        "title": r.get("title"),
        "sponsor_bioguide_id": None,
        "introduced_date": None,
        "latest_action": r.get("latest_action"),
        "latest_action_date": normalize_date(r.get("latest_action_date")),
        "policy_area": None,
    }


async def load_bill_index() -> int:
    if not STAGING_PATH.exists():
        raise FileNotFoundError(
            f"no staging data at {STAGING_PATH} — run congress_bill_index first"
        )
    staged = json.loads(STAGING_PATH.read_text(encoding="utf-8"))
    rows = list({row["bill_id"]: row for row in map(_bill_row, staged)}.values())
    if not rows:
        logger.info("bill_index: nothing to load")
        return 0

    async with async_session_factory() as session:
        for i in range(0, len(rows), _CHUNK):
            await session.execute(upsert_statement(rows[i : i + _CHUNK]))
        await session.commit()

    logger.info("bill_index: upserted %d listed bills", len(rows))
    return len(rows)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(load_bill_index())
