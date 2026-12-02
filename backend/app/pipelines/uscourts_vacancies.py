"""Layer 1: U.S. Courts judicial vacancy listings.

Fetches the four official listings — current vacancies, future vacancies,
judicial emergencies and the confirmation listing — each a single unpaginated
page. Every listing is staged as its own report: the kinds answer different
questions and are never merged, and a future vacancy is never an empty seat.

Each page's "Update as of" timestamp and headline total are parsed from its
header and the table's row count must equal that total, so a reshaped or
partially rendered page fails loudly before anything is staged.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

from pydantic import ValidationError

from app.pipelines.batch import BatchResult
from app.pipelines.staging import write_json_atomic
from app.schemas.judicial import VacancyKind, VacancyReportRaw, VacancyRowRaw, VacancySnapshot
from app.services.html_tables import HtmlTableError, Table, parse_tables
from app.services.judicial import VACANCY_URLS
from app.services.public_api import get_bytes

logger = logging.getLogger(__name__)

SOURCE_NAME = "uscourts_vacancies"
STAGING_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "staging" / "uscourts_vacancies_raw.json"
)

_MAX_BYTES = 4 * 1024 * 1024

# Columns each listing publishes, by the field name in its cells' ``headers``.
_COLUMNS: dict[VacancyKind, frozenset[str]] = {
    "current": frozenset(
        {"court_index", "incumbent", "reason", "opening_date", "nominee", "nomination_date"}
    ),
    "future": frozenset(
        {"court_index", "incumbent", "reason", "notice_date", "opening_date", "nominee",
         "nomination_date"}
    ),
    "emergency": frozenset(
        {"court_index", "incumbent", "reason", "opening_date", "days_pending", "weighted",
         "adjusted"}
    ),
    "confirmation": frozenset(
        {"nominee", "nomination_date", "confirmation_date", "court_index", "incumbent", "reason",
         "opening_date"}
    ),
}
_TOTAL_LABEL: dict[VacancyKind, str] = {
    "current": "Total Vacancies",
    "future": "Total Vacancies",
    "emergency": "Total Emergencies",
    "confirmation": "Total Confirmations",
}
_HEADERS_ATTR = re.compile(r"^view-field-([a-z-]+)-table-column(?:--\d+)?$")
_CONGRESS = re.compile(r"^(\d{1,3})(?:st|nd|rd|th) Congress$")
_COUNT = re.compile(r"^(?P<label>[A-Za-z ]+):\s*(?P<value>[\d,]+)$")


class VacancySnapshotInvalidError(RuntimeError):
    """A vacancy listing broke the expected shape; existing data is kept."""


class _HeaderParser(HTMLParser):
    """Paragraph texts and ``<time datetime>`` values inside ``div.view-header``."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[str] = []
        self.times: list[str] = []
        self.headers_seen = 0
        self._depth = 0
        self._paragraph: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "div":
            if self._depth:
                self._depth += 1
            elif "view-header" in (dict(attrs).get("class") or "").split():
                self.headers_seen += 1
                self._depth = 1
        elif self._depth and tag == "p":
            self._paragraph = []
        elif self._depth and tag == "time":
            value = dict(attrs).get("datetime")
            if value:
                self.times.append(value.strip())

    def handle_endtag(self, tag: str) -> None:
        if not self._depth:
            return
        if tag == "div":
            self._depth -= 1
        elif tag == "p" and self._paragraph is not None:
            text = " ".join("".join(self._paragraph).split())
            if text:
                self.paragraphs.append(text)
            self._paragraph = None

    def handle_data(self, data: str) -> None:
        if self._paragraph is not None:
            self._paragraph.append(data)


def _listing_table(tables: list[Table]) -> Table | None:
    listings = [
        table for table in tables
        if any(
            cell.headers_attr and _HEADERS_ATTR.fullmatch(cell.headers_attr)
            for row in table.data_rows for cell in row
        )
    ]
    if len(listings) > 1:
        raise VacancySnapshotInvalidError("the page has more than one listing table")
    return listings[0] if listings else None


def parse_listing(kind: VacancyKind, html: str) -> VacancyReportRaw:
    header = _HeaderParser()
    header.feed(html)
    header.close()
    if header.headers_seen != 1 or len(header.times) != 1:
        raise VacancySnapshotInvalidError(f"{kind}: no single dated listing header")
    congress: int | None = None
    counts: dict[str, int] = {}
    for text in header.paragraphs:
        if match := _CONGRESS.fullmatch(text):
            congress = int(match[1])
        elif match := _COUNT.fullmatch(text):
            counts[match["label"].strip()] = int(match["value"].replace(",", ""))
    if _TOTAL_LABEL[kind] not in counts:
        raise VacancySnapshotInvalidError(f"{kind}: header has no '{_TOTAL_LABEL[kind]}'")

    try:
        table = _listing_table(parse_tables(html))
    except HtmlTableError as exc:
        raise VacancySnapshotInvalidError(f"{kind}: {exc}") from exc
    allowed = _COLUMNS[kind]
    rows: list[VacancyRowRaw] = []
    for cells in table.data_rows if table is not None else []:
        values: dict[str, str] = {}
        for cell in cells:
            match = _HEADERS_ATTR.fullmatch(cell.headers_attr or "")
            field = match[1].replace("-", "_") if match else None
            if field not in allowed or field in values:
                raise VacancySnapshotInvalidError(f"{kind}: unexpected column {field!r}")
            if cell.text:
                values[field] = cell.text
        try:
            rows.append(VacancyRowRaw.model_validate(values))
        except ValidationError as exc:
            raise VacancySnapshotInvalidError(f"{kind}: row {len(rows) + 1} is invalid") from exc

    total = counts[_TOTAL_LABEL[kind]]
    if len(rows) != total:
        raise VacancySnapshotInvalidError(f"{kind}: {len(rows)} rows but the page states {total}")
    try:
        return VacancyReportRaw.model_validate(
            {
                "kind": kind,
                "congress": congress,
                "as_of": header.times[0],
                "published_total": total,
                "nominees_pending": counts.get("Total Nominees Pending"),
                "rows": rows,
            }
        )
    except ValidationError as exc:
        raise VacancySnapshotInvalidError(f"{kind}: header values are invalid") from exc


def run() -> BatchResult:
    fetched_at = datetime.now(UTC)
    reports: list[VacancyReportRaw] = []
    for kind, url in VACANCY_URLS.items():
        body = get_bytes(url, label=f"U.S. Courts {kind} listing", max_bytes=_MAX_BYTES)
        try:
            html = body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise VacancySnapshotInvalidError(f"{kind}: page is not UTF-8") from exc
        reports.append(parse_listing(kind, html))
    snapshot = VacancySnapshot(fetched_at=fetched_at, reports=reports)
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    total = sum(len(report.rows) for report in reports)
    logger.info(
        "uscourts vacancies: staged %s",
        ", ".join(f"{r.kind}={len(r.rows)}" for r in reports),
    )
    return BatchResult(total=total, succeeded=total, failed=0)
