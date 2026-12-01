"""Layer 2: Federal Register agencies and documents.

Agencies are upserted, never deleted, so document links stay valid; their
USAspending link (``toptier_code``) is re-applied from the reviewed manifest on
every load. Documents are upserted; each loaded document's agency links are
replaced, and an agency id the agency list doesn't know is counted, not linked.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db import async_session_factory
from app.executive_review import FR_TOPTIER_LINKS, validate_manifest
from app.models.executive import (
    FederalRegisterAgency,
    FederalRegisterDocument,
    FederalRegisterDocumentAgency,
)
from app.normalize.dates import normalize_date
from app.normalize.executive_common import insert_chunks, read_staging, save_source_state
from app.pipelines.federal_register import SOURCE_NAME, STAGING_PATH
from app.schemas.executive import FederalRegisterSnapshot, FrAgencyRaw, FrDocumentRaw

logger = logging.getLogger(__name__)
# 23 columns per document row stays under asyncpg's bind-parameter ceiling.
_DOCUMENT_CHUNK = 1000
_KINDS = {
    "Presidential Document": "presidential_document",
    "Rule": "rule",
    "Proposed Rule": "proposed_rule",
}
_DOCUMENT_URL = re.compile(r"/documents/([A-Za-z0-9-]{1,40})(?:\.json)?/?$")


def corrected_document(value: str | None) -> str | None:
    """``correction_of`` is an API URL; keep only the corrected document number."""
    if not value:
        return None
    match = _DOCUMENT_URL.search(value)
    return match.group(1) if match else None


def agency_values(agency: FrAgencyRaw) -> dict[str, Any]:
    code, note = FR_TOPTIER_LINKS.get(agency.id, (None, None))
    return {**agency.model_dump(), "toptier_code": code, "link_note": note}


def document_values(document: FrDocumentRaw, fetched_at: datetime) -> dict[str, Any] | None:
    """One document row, or None when its publication date is unreadable."""
    published = normalize_date(document.publication_date)
    if published is None:
        return None
    kind = _KINDS[document.type]
    names: list[str] = []
    for agency in document.agencies:
        name = agency.name or agency.raw_name
        if name and name not in names:
            names.append(name)
    return {
        "document_number": document.document_number,
        "kind": kind,
        "subtype": document.subtype,
        "title": document.title,
        "publication_date": published,
        "signing_date": normalize_date(document.signing_date),
        "effective_on": normalize_date(document.effective_on),
        "comments_close_on": normalize_date(document.comments_close_on),
        "executive_order_number": document.executive_order_number,
        "presidential_document_number": document.presidential_document_number,
        "proclamation_number": document.proclamation_number,
        "citation": document.citation,
        "html_url": document.html_url,
        "pdf_url": document.pdf_url,
        # The API attaches the sitting president to every document; it is only
        # meaningful as the issuer of a presidential document.
        "president_name": (
            document.president.name
            if kind == "presidential_document" and document.president is not None
            else None
        ),
        "correction_of": corrected_document(document.correction_of),
        "docket_ids": list(dict.fromkeys(document.docket_ids)),
        "regulation_id_numbers": list(dict.fromkeys(document.regulation_id_numbers)),
        "significant": document.significant,
        "action": document.action,
        "abstract": document.abstract,
        "agency_names": names,
        "fetched_at": fetched_at,
    }


async def load_federal_register(path: Path = STAGING_PATH) -> int:
    validate_manifest()
    try:
        snapshot = FederalRegisterSnapshot.model_validate_json(read_staging(path))
    except ValidationError as exc:
        raise ValueError("federal register staging is invalid") from exc

    agencies = [agency_values(agency) for agency in snapshot.agencies]
    missing = set(FR_TOPTIER_LINKS) - {agency.id for agency in snapshot.agencies}
    if missing:
        logger.warning("federal register: reviewed links name unknown agencies %s", sorted(missing))
    documents: list[dict[str, Any]] = []
    links: list[tuple[str, int]] = []
    skipped = 0
    for document in snapshot.documents:
        values = document_values(document, snapshot.fetched_at)
        if values is None:
            skipped += 1
            continue
        documents.append(values)
        ids = {agency.id for agency in document.agencies if agency.id is not None}
        links.extend((document.document_number, agency_id) for agency_id in sorted(ids))

    async with async_session_factory() as session:
        async with session.begin():
            # Clear links first so a re-pointed toptier code can't collide with
            # the row that held it before this load.
            await session.execute(
                update(FederalRegisterAgency).values(toptier_code=None, link_note=None)
            )
            stmt = pg_insert(FederalRegisterAgency).values(agencies)
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["id"],
                    set_={key: stmt.excluded[key] for key in agencies[0] if key != "id"},
                )
            )
            known_ids = set((await session.scalars(select(FederalRegisterAgency.id))).all())
            for start in range(0, len(documents), _DOCUMENT_CHUNK):
                chunk = documents[start : start + _DOCUMENT_CHUNK]
                doc_stmt = pg_insert(FederalRegisterDocument).values(chunk)
                await session.execute(
                    doc_stmt.on_conflict_do_update(
                        index_elements=["document_number"],
                        set_={
                            key: doc_stmt.excluded[key]
                            for key in chunk[0]
                            if key != "document_number"
                        },
                    )
                )
                await session.execute(
                    delete(FederalRegisterDocumentAgency).where(
                        FederalRegisterDocumentAgency.document_number.in_(
                            [row["document_number"] for row in chunk]
                        )
                    )
                )
            linked = [
                {"document_number": number, "agency_id": agency_id}
                for number, agency_id in links
                if agency_id in known_ids
            ]
            await insert_chunks(session, FederalRegisterDocumentAgency, linked)
            state: dict[str, Any] = {"checkpoint": snapshot.fetched_at}
            if snapshot.full_sweep:
                state["full_sweep_at"] = snapshot.fetched_at
            await save_source_state(session, SOURCE_NAME, **state)
    unlinked = len(links) - len(linked)
    logger.info(
        "federal register: loaded %d agencies, %d documents (%d skipped for an unreadable "
        "date, %d agency links to unknown agencies)",
        len(agencies), len(documents), skipped, unlinked,
    )
    return len(documents)
