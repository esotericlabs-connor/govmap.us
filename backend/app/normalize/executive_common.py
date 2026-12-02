"""Shared helpers for the Executive normalizers."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import Base, async_session_factory
from app.models.executive import ExecutiveSourceState
from app.normalize.dates import normalize_datetime

# Staged executive snapshots stay well under this; a larger file is not ours.
MAX_STAGING_BYTES = 256 * 1024 * 1024


def read_staging(path: Path) -> str:
    if path.stat().st_size > MAX_STAGING_BYTES:
        raise ValueError(f"{path.name} exceeds the staging byte limit")
    return path.read_text(encoding="utf-8")


def aware_datetime(value: object) -> datetime | None:
    """ISO timestamp -> timezone-aware datetime (UTC assumed when unzoned)."""
    parsed = normalize_datetime(value)
    if parsed is None:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


async def read_source_state(source: str) -> ExecutiveSourceState | None:
    async with async_session_factory() as session:
        return await session.get(ExecutiveSourceState, source)


async def save_source_state(session: AsyncSession, source: str, **values: Any) -> None:
    """Upsert one executive_source_state row; only the given columns change."""
    values["updated_at"] = datetime.now(UTC)
    stmt = pg_insert(ExecutiveSourceState).values(source=source, **values)
    await session.execute(stmt.on_conflict_do_update(index_elements=["source"], set_=values))


async def insert_chunks(
    session: AsyncSession, model: type[Base], rows: list[dict[str, Any]], chunk: int = 2000
) -> None:
    """Plain INSERT in chunks that stay under asyncpg's bind-parameter ceiling."""
    for start in range(0, len(rows), chunk):
        await session.execute(insert(model), rows[start : start + chunk])
