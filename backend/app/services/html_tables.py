"""Table extraction from official HTML listings, on the standard library only.

Collapses whitespace inside cells, keeps each data cell's ``headers``
attribute and its links (href, title, text), and tolerates the optional end
tags HTML allows for ``td``/``th``/``tr``. Nested tables are kept separate.
The parser never fetches anything a page references.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser

MAX_TABLES = 200
MAX_ROWS = 5000


class HtmlTableError(ValueError):
    """The page broke the table structure bounds."""


@dataclass
class Link:
    href: str
    title: str | None
    text: str


@dataclass
class Cell:
    text: str
    header: bool
    headers_attr: str | None
    links: list[Link] = field(default_factory=list)


@dataclass
class Table:
    rows: list[list[Cell]] = field(default_factory=list)

    @property
    def header(self) -> list[str]:
        """Texts of the first row made only of header cells."""
        for row in self.rows:
            if row and all(cell.header for cell in row):
                return [cell.text for cell in row]
        return []

    @property
    def data_rows(self) -> list[list[Cell]]:
        return [row for row in self.rows if row and not all(cell.header for cell in row)]


def _collapse(parts: list[str]) -> str:
    return " ".join("".join(parts).split())


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[Table] = []
        self._stack: list[tuple[Table, list[Cell] | None, Cell | None, list[str]]] = []
        self._link: tuple[str, str | None, list[str]] | None = None

    def _close_cell(self) -> None:
        table, row, cell, parts = self._stack[-1]
        if cell is not None and row is not None:
            cell.text = _collapse(parts)
            row.append(cell)
        self._stack[-1] = (table, row, None, [])

    def _close_row(self) -> None:
        self._close_cell()
        table, row, _cell, _parts = self._stack[-1]
        if row is not None:
            if len(table.rows) >= MAX_ROWS:
                raise HtmlTableError(f"a table exceeds {MAX_ROWS} rows")
            table.rows.append(row)
        self._stack[-1] = (table, None, None, [])

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            if len(self.tables) >= MAX_TABLES:
                raise HtmlTableError(f"the page has more than {MAX_TABLES} tables")
            table = Table()
            self.tables.append(table)
            self._stack.append((table, None, None, []))
            return
        if not self._stack:
            return
        if tag == "tr":
            self._close_row()
            table, _row, _cell, _parts = self._stack[-1]
            self._stack[-1] = (table, [], None, [])
        elif tag in ("td", "th"):
            self._close_cell()
            table, row, _cell, _parts = self._stack[-1]
            if row is None:
                row = []
            cell = Cell(text="", header=tag == "th", headers_attr=dict(attrs).get("headers"))
            self._stack[-1] = (table, row, cell, [])
        elif tag == "a" and self._stack[-1][2] is not None:
            values = dict(attrs)
            self._link = (values.get("href") or "", values.get("title"), [])
        elif tag == "br":
            self._stack[-1][3].append(" ")

    def handle_endtag(self, tag: str) -> None:
        if not self._stack:
            return
        if tag == "table":
            self._close_row()
            self._stack.pop()
        elif tag == "tr":
            self._close_row()
        elif tag in ("td", "th"):
            self._close_cell()
        elif tag == "a" and self._link is not None:
            cell = self._stack[-1][2]
            href, title, parts = self._link
            if cell is not None:
                cell.links.append(
                    Link(href=href.strip(), title=" ".join((title or "").split()) or None,
                         text=_collapse(parts))
                )
            self._link = None

    def handle_data(self, data: str) -> None:
        if self._stack and self._stack[-1][2] is not None:
            self._stack[-1][3].append(data)
            if self._link is not None:
                self._link[2].append(data)

    def close(self) -> None:
        super().close()
        while self._stack:  # an unclosed table still yields its rows
            self._close_row()
            self._stack.pop()


def parse_tables(html: str) -> list[Table]:
    """Every table in document order (an inner table follows its outer one)."""
    parser = _TableParser()
    parser.feed(html)
    parser.close()
    return parser.tables
