"""Layer 2: replace the historical identity reference in one transaction."""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import delete, insert

from app.db import async_session_factory
from app.models.legislator_identity import LegislatorIdentity
from app.pipelines.legislators_historical import MAX_BYTES, SOURCE_REVISION, STAGING_PATH
from app.schemas.legislator_identity import LegislatorIdentitySnapshot

logger = logging.getLogger(__name__)
# Ten columns per row stays far below asyncpg's bind-parameter ceiling.
_CHUNK = 2000


async def load_legislator_identities(path: Path = STAGING_PATH) -> int:
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("historical identity staging exceeds the byte limit")
    try:
        snapshot = LegislatorIdentitySnapshot.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise ValueError("historical identity staging is invalid") from exc
    if snapshot.revision != SOURCE_REVISION:
        raise ValueError("historical identity staging does not match the reviewed pin")

    rows = [
        {**row.model_dump(), "source_revision": snapshot.revision} for row in snapshot.identities
    ]
    async with async_session_factory() as session:
        async with session.begin():
            await session.execute(delete(LegislatorIdentity))
            for start in range(0, len(rows), _CHUNK):
                await session.execute(insert(LegislatorIdentity), rows[start : start + _CHUNK])
    logger.info("historical identities: loaded %d", len(rows))
    return len(rows)
