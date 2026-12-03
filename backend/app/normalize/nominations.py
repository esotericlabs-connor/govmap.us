"""Layer 2: civilian nominations, their positions (with the nominee of each
single-nominee position), and their actions.

Each staged nomination is upserted and its positions and actions replaced.
Stored nominations of the staged Congress that the complete civilian list no
longer names are removed. Status is derived from the published actions only
(never inferred from elapsed time); see ``classify_nomination``.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db import async_session_factory
from app.models.executive import Nomination, NominationAction, NominationPosition
from app.normalize.dates import normalize_date
from app.normalize.executive_common import (
    aware_datetime,
    insert_chunks,
    read_staging,
    save_source_state,
)
from app.pipelines.congress_nominations import SOURCE_NAME, STAGING_PATH
from app.schemas.executive import NominationRow, NominationSnapshot, NominationStatus, NomineeRaw

logger = logging.getLogger(__name__)


def classify_nomination(actions: Sequence[tuple[str | None, str]]) -> NominationStatus:
    """Status from ``(action type, text)`` pairs. A final Senate outcome wins
    over a committee report, which wins over nothing."""
    kinds = [(kind or "").lower() for kind, _ in actions]
    lowered = [text.lower() for _, text in actions]
    if any("confirmed by the senate" in text for text in lowered):
        return "confirmed"
    if any("withdrawal of nomination" in text for text in lowered):
        return "withdrawn"
    if any("returned to the president" in text for text in lowered):
        return "returned"
    if any("rejected by the senate" in text for text in lowered):
        return "rejected"
    if any(
        kind == "committee" and text.startswith("reported")
        for kind, text in zip(kinds, lowered, strict=True)
    ):
        return "reported"
    return "pending"


def nominee_name(nominee: NomineeRaw) -> str | None:
    parts = [nominee.firstName, nominee.middleName, nominee.lastName]
    name = " ".join(part.strip() for part in parts if part and part.strip())
    if name and nominee.suffix:
        name = f"{name}, {nominee.suffix.strip()}"
    return name or None


def nomination_values(row: NominationRow) -> dict[str, Any] | None:
    detail = row.detail
    updated = aware_datetime(row.listed_update_date)
    if updated is None:
        return None
    latest = detail.latestAction
    pairs = [(action.type, action.text) for action in row.actions]
    if not pairs and latest is not None and latest.text:
        pairs = [(None, latest.text)]
    return {
        "congress": detail.congress,
        "number": detail.number,
        "part_number": detail.partNumber.zfill(2),
        "citation": detail.citation,
        "description": detail.description,
        "organization": detail.organization,
        "received_date": normalize_date(detail.receivedDate),
        "authority_date": normalize_date(detail.authorityDate),
        "is_privileged": detail.isPrivileged,
        "is_list": detail.isList,
        "executive_calendar_number": detail.executiveCalendarNumber,
        "latest_action_date": normalize_date(latest.actionDate) if latest else None,
        "latest_action_text": latest.text if latest else None,
        "status": classify_nomination(pairs),
        "nominee_count": sum(item.position.nomineeCount or 0 for item in row.positions),
        "update_date": updated,
    }


def child_values(row: NominationRow, key: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    positions = []
    for item in row.positions:
        position, nominee = item.position, item.nominee
        positions.append(
            {
                **key,
                "ordinal": position.ordinal,
                "position_title": position.positionTitle,
                "organization": position.organization,
                "division": position.division,
                "intro_text": position.introText,
                "nominee_count": position.nomineeCount,
                "nominee_name": nominee_name(nominee) if nominee else None,
                "nominee_state": nominee.state if nominee else None,
                "predecessor_name": nominee.predecessorName if nominee else None,
                "effective_date": normalize_date(nominee.effectiveDate) if nominee else None,
            }
        )
    actions = [
        {
            **key,
            "seq": seq,
            "action_date": normalize_date(action.actionDate),
            "action_code": action.actionCode,
            "action_type": action.type,
            "text": action.text,
        }
        for seq, action in enumerate(row.actions)
    ]
    return positions, actions


async def known_update_dates(congress: int) -> dict[str, datetime]:
    """Stored ``updateDate`` per citation, so the pipeline skips unchanged ones."""
    async with async_session_factory() as session:
        rows = await session.execute(
            select(Nomination.citation, Nomination.update_date).where(
                Nomination.congress == congress
            )
        )
        return {citation: updated for citation, updated in rows}


async def load_nominations(path: Path = STAGING_PATH) -> int:
    try:
        snapshot = NominationSnapshot.model_validate_json(read_staging(path))
    except ValidationError as exc:
        raise ValueError("nomination staging is invalid") from exc

    nominations: list[dict[str, Any]] = []
    positions: list[dict] = []
    actions: list[dict] = []
    for row in snapshot.nominations:
        values = nomination_values(row)
        if values is None or values["congress"] != snapshot.congress:
            logger.warning("nominations: skipped %s (bad update date or congress)", row.detail.citation)
            continue
        key = {name: values[name] for name in ("congress", "number", "part_number")}
        row_positions, row_actions = child_values(row, key)
        if len({p["ordinal"] for p in row_positions}) != len(row_positions):
            logger.warning("nominations: skipped %s (repeated position)", row.detail.citation)
            continue
        nominations.append(values)
        positions.extend(row_positions)
        actions.extend(row_actions)

    keys = [(n["congress"], n["number"], n["part_number"]) for n in nominations]
    delisted: list[str] = []
    async with async_session_factory() as session:
        async with session.begin():
            if nominations:
                stmt = pg_insert(Nomination).values(nominations)
                await session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["congress", "number", "part_number"],
                        set_={
                            name: stmt.excluded[name]
                            for name in nominations[0]
                            if name not in ("congress", "number", "part_number")
                        },
                    )
                )
                for model in (NominationPosition, NominationAction):
                    await session.execute(
                        delete(model).where(
                            tuple_(model.congress, model.number, model.part_number).in_(keys)
                        )
                    )
                await insert_chunks(session, NominationPosition, positions)
                await insert_chunks(session, NominationAction, actions)
            # An empty list never prunes: it cannot be told apart from an
            # upstream that briefly returned nothing.
            if snapshot.listed_citations:
                # Positions and actions follow through ON DELETE CASCADE.
                removed = await session.execute(
                    delete(Nomination)
                    .where(
                        Nomination.congress == snapshot.congress,
                        Nomination.citation.not_in(snapshot.listed_citations),
                    )
                    .returning(Nomination.citation)
                )
                delisted = sorted(removed.scalars().all())
            await save_source_state(session, SOURCE_NAME, backlog=snapshot.backlog)
    if delisted:
        logger.info(
            "nominations: removed %d no longer listed by Congress.gov: %s",
            len(delisted), ", ".join(delisted),
        )
    logger.info(
        "nominations: loaded %d (%d civilian listed, backlog %d)",
        len(nominations), snapshot.listed_civilian, snapshot.backlog,
    )
    return len(nominations)
