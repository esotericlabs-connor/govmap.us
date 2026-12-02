"""Layer 1: Supreme Court of the United States slip opinions.

Reads the Court's slip-opinion listing for the current October Term and the
one before it. Each row keeps what the Court publishes: the R-number, decision
date, docket, case name, authoring-justice code, U.S. Reports citation, the PDF
path and the holding text the Court attaches to the link. A term whose page
does not exist yet (the Court redirects it) is skipped, never staged empty, so
its stored rows are not replaced.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from app.pipelines.batch import BatchResult
from app.pipelines.staging import write_json_atomic
from app.schemas.judicial import SupremeCourtOpinionRaw, SupremeCourtSnapshot
from app.services.html_tables import HtmlTableError, Table, parse_tables
from app.services.judicial import slip_opinion_date, slip_opinion_url, supreme_court_term
from app.services.public_api import PublicSourceStatusError, get_bytes

logger = logging.getLogger(__name__)

SOURCE_NAME = "supreme_court_opinions"
STAGING_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "staging" / "supreme_court_opinions_raw.json"
)

HEADER = ["R-", "Date", "Docket", "Name", "J.", "Citation"]
_MAX_BYTES = 8 * 1024 * 1024
_REDIRECTS = frozenset({301, 302, 303, 307, 308})


class SupremeCourtSnapshotInvalidError(RuntimeError):
    """A slip-opinion page broke the expected shape; existing data is kept."""


def _opinion_tables(tables: list[Table]) -> list[Table]:
    found = [table for table in tables if table.header[:1] == ["R-"]]
    for table in found:
        if table.header != HEADER:
            raise SupremeCourtSnapshotInvalidError(f"unexpected header {table.header!r}")
    return found


def parse_term(term: int, html: str) -> list[SupremeCourtOpinionRaw]:
    try:
        tables = _opinion_tables(parse_tables(html))
    except HtmlTableError as exc:
        raise SupremeCourtSnapshotInvalidError(f"term {term}: {exc}") from exc
    if not tables:
        raise SupremeCourtSnapshotInvalidError(f"term {term}: no slip-opinion table")
    opinions: dict[int, SupremeCourtOpinionRaw] = {}
    for table in tables:
        for cells in table.data_rows:
            if len(cells) != len(HEADER) or len(cells[3].links) != 1:
                raise SupremeCourtSnapshotInvalidError(f"term {term}: malformed row")
            r_number, decided, docket, name, author, citation = cells
            link = name.links[0]
            try:
                slip_opinion_date(decided.text, term)
                opinion = SupremeCourtOpinionRaw(
                    term=term,
                    r_number=int(r_number.text),
                    decided=decided.text,
                    docket=docket.text,
                    case_name=link.text or name.text,
                    pdf_path=link.href,
                    author_code=author.text or None,
                    citation=citation.text or None,
                    holding=link.title,
                )
            except (ValueError, ValidationError) as exc:
                raise SupremeCourtSnapshotInvalidError(
                    f"term {term}: row {r_number.text!r} is invalid"
                ) from exc
            if opinion.r_number in opinions:
                raise SupremeCourtSnapshotInvalidError(
                    f"term {term}: R-{opinion.r_number} appears twice"
                )
            opinions[opinion.r_number] = opinion
    return list(opinions.values())


def run() -> BatchResult:
    fetched_at = datetime.now(UTC)
    current = supreme_court_term(fetched_at.date())
    terms: list[int] = []
    opinions: list[SupremeCourtOpinionRaw] = []
    for term in (current - 1, current):
        label = f"Supreme Court slip opinions OT{term}"
        try:
            body = get_bytes(slip_opinion_url(term), label=label, max_bytes=_MAX_BYTES)
        except PublicSourceStatusError as exc:
            if term == current and exc.status in _REDIRECTS:
                logger.info("supreme court: OT%d has no slip-opinion page yet", term)
                continue
            raise
        try:
            html = body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SupremeCourtSnapshotInvalidError(f"term {term}: page is not UTF-8") from exc
        opinions.extend(parse_term(term, html))
        terms.append(term)
    snapshot = SupremeCourtSnapshot(fetched_at=fetched_at, terms=terms, opinions=opinions)
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info("supreme court: staged %d opinions for terms %s", len(opinions), terms)
    return BatchResult(total=len(opinions), succeeded=len(opinions), failed=0)
