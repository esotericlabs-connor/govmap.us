import asyncio
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import judicial_review as review
from app.config import settings
from app.db import Base
from app.models.executive import ExecutiveSourceState, Nomination
from app.models.judicial import (
    CourtOpinionPackage,
    JudicialJudge,
    JudicialService,
    JudicialVacancy,
    JudicialVacancyReport,
    SupremeCourtOpinion,
)
from app.models.pipeline_status import PipelineStatusRow
from app.normalize import court_opinions as opinion_normalizer
from app.normalize import executive_common
from app.normalize import judges as judge_normalizer
from app.normalize import judicial_vacancies as vacancy_normalizer
from app.pipelines import fjc_judges, govinfo_uscourts, supreme_court_opinions, uscourts_vacancies
from app.pipelines.govinfo_presidential import GovInfoNotConfiguredError
from app.routers import judicial as router
from app.schemas.executive import GovInfoPackageRaw
from app.schemas.judicial import (
    CourtPackageSnapshot,
    FjcJudgeRow,
    FjcServiceRow,
    FjcSnapshot,
    SupremeCourtOpinionRaw,
    SupremeCourtSnapshot,
    VacancyReportRaw,
    VacancyRowRaw,
    VacancySnapshot,
)
from app.services import html_tables
from app.services.judicial import (
    fjc_judge_url,
    is_stale,
    listing_count,
    listing_date,
    parse_package_id,
    service_status,
    slip_opinion_date,
    slip_opinion_url,
    supreme_court_term,
)

_NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
_needs_postgres = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="isolated CI PostgreSQL only"
)
_TABLES = [
    PipelineStatusRow.__table__,
    ExecutiveSourceState.__table__,
    Nomination.__table__,
    JudicialJudge.__table__,
    JudicialService.__table__,
    JudicialVacancyReport.__table__,
    JudicialVacancy.__table__,
    CourtOpinionPackage.__table__,
    SupremeCourtOpinion.__table__,
]
_SDNY = "U.S. District Court for the Southern District of New York"
_CA2 = "U.S. Court of Appeals for the Second Circuit"


# --- reviewed manifest ------------------------------------------------------


def test_reviewed_manifest_is_consistent() -> None:
    review.validate_manifest()
    assert review.court_for_fjc(_SDNY) == "nysd"
    assert review.court_for_fjc(_CA2) == "ca2"
    assert review.court_for_fjc("U.S. Court of Appeals for the Federal Circuit") == "ca13"
    assert review.court_for_fjc("U.S. Court of International Trade") == "cit"
    # Historical courts have no successor code; territorial courts have no
    # Article III judges, so neither is linked.
    assert review.court_for_fjc("U.S. Customs Court") is None
    assert review.court_for_fjc("Supreme Court of the United States") is None
    for prefix in review.TERRITORIAL_DISTRICTS:
        assert f"{prefix}d" in review.COURTS
        assert f"{prefix}d" not in review.FJC_COURT_CODES.values()


@pytest.mark.parametrize(
    "links",
    [
        {(119, "PN12"): (1, 1, "")},
        {(119, "12"): (1, 1, "reviewed")},
        {(119, "PN12"): (1, 1, "reviewed"), (119, "PN13"): (1, 1, "reviewed")},
    ],
)
def test_manifest_refuses_an_unreviewed_or_duplicate_nomination_link(
    monkeypatch: pytest.MonkeyPatch, links: dict[tuple[int, str], tuple[int, int, str]]
) -> None:
    monkeypatch.setattr(review, "JUDICIAL_NOMINATION_LINKS", links)
    with pytest.raises(ValueError):
        review.validate_manifest()


def test_manifest_refuses_an_unknown_court_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(review, "FJC_COURT_CODES", {"U.S. District Court for Nowhere": "zzd"})
    with pytest.raises(ValueError, match="zzd"):
        review.validate_manifest()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("01 -  MA   ", ("1st", "mad")),
        ("02 - NY-S", ("2nd", "nysd")),
        ("03 - PAE", ("3rd", "paed")),
        ("05 - CCA", ("5th", "ca5")),
        ("DC - CCA", ("DC", "caDC")),
        ("DC - DC", ("DC", "dcd")),
        ("FED - CCA", ("Federal", "ca13")),
        ("IT -", ("Federal", "cit")),
        # A district must sit in the circuit the index names.
        ("09 - NY-S", ("9th", None)),
        ("12 - CCA", (None, None)),
        ("Massachusetts", (None, None)),
    ],
)
def test_parse_court_index(raw: str, expected: tuple[str | None, str | None]) -> None:
    index = review.parse_court_index(raw)
    assert (index.circuit, index.court_code) == expected


# --- pure helpers -------------------------------------------------------------


def test_links_point_at_the_official_pages() -> None:
    assert fjc_judge_url(1381) == "https://www.fjc.gov/node/1381"
    assert slip_opinion_url(2025) == "https://www.supremecourt.gov/opinions/slipopinion/25"
    assert slip_opinion_url(2009) == "https://www.supremecourt.gov/opinions/slipopinion/09"


def test_supreme_court_term_opens_in_october() -> None:
    assert supreme_court_term(date(2026, 9, 30)) == 2025
    assert supreme_court_term(date(2026, 10, 1)) == 2026


def test_service_status_rule() -> None:
    today = date(2026, 12, 1)
    assert service_status(None, None, None, today) == "active"
    assert service_status(None, None, date(2020, 1, 1), today) == "senior"
    # Senior status announced for a future date has not taken effect yet.
    assert service_status(None, None, date(2027, 1, 1), today) == "active"
    assert service_status("Death", None, date(2020, 1, 1), today) == "former"
    assert service_status(None, date(2025, 1, 1), None, today) == "former"


def test_vacancy_listing_goes_stale_after_45_days() -> None:
    assert not is_stale(_NOW - timedelta(days=45), _NOW)
    assert is_stale(_NOW - timedelta(days=46), _NOW)


def test_parse_package_id() -> None:
    assert parse_package_id("USCOURTS-nysd-1_24-cv-01234") == ("nysd", "1_24-cv-01234")
    assert parse_package_id("USCOURTS-caDC-24-5001") == ("caDC", "24-5001")
    assert parse_package_id("DCPD-202500001") is None
    assert parse_package_id("USCOURTS-nysd-") is None


def test_listing_values_parse_strictly() -> None:
    assert listing_date("05/31/2025") == (date(2025, 5, 31), None)
    assert listing_date("TBD") == (None, "TBD")
    assert listing_date("n/a") == (None, "n/a")
    assert listing_date(None) == (None, None)
    with pytest.raises(ValueError):
        listing_date("2025-05-31")
    assert listing_count("1,234") == 1234
    assert listing_count("N/A") is None
    assert listing_count(None) is None
    with pytest.raises(ValueError):
        listing_count("12.5")


def test_slip_opinion_date_must_fall_in_its_term() -> None:
    assert slip_opinion_date("9/25/26", 2025) == date(2026, 9, 25)
    assert slip_opinion_date("11/3/25", 2025) == date(2025, 11, 3)
    with pytest.raises(ValueError):
        slip_opinion_date("6/30/24", 2025)
    with pytest.raises(ValueError):
        slip_opinion_date("2026-09-25", 2025)
    with pytest.raises(ValueError):
        slip_opinion_date("2/30/26", 2025)


# --- HTML tables --------------------------------------------------------------


def test_html_tables_keep_cells_links_and_nested_tables_apart() -> None:
    tables = html_tables.parse_tables(
        "<table><tr><th>A<th>B"
        "<tr><td headers='col-a'> one <br>two </td>"
        "<td><a href=' /x.pdf ' title=' The   holding '>Case &amp; Name</a>"
        "<table><tr><td>inner</td></tr></table></td>"
        "</table>"
        "<table><tr><td>unclosed"
    )
    outer, inner, unclosed = tables
    assert outer.header == ["A", "B"]
    [row] = outer.data_rows
    assert row[0].text == "one two"
    assert row[0].headers_attr == "col-a"
    assert row[1].links == [html_tables.Link(href="/x.pdf", title="The holding", text="Case & Name")]
    assert [[cell.text for cell in r] for r in inner.rows] == [["inner"]]
    assert [[cell.text for cell in r] for r in unclosed.rows] == [["unclosed"]]


def test_html_tables_are_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(html_tables, "MAX_ROWS", 2)
    with pytest.raises(html_tables.HtmlTableError):
        html_tables.parse_tables("<table>" + "<tr><td>x</td></tr>" * 3 + "</table>")
    monkeypatch.setattr(html_tables, "MAX_TABLES", 1)
    with pytest.raises(html_tables.HtmlTableError):
        html_tables.parse_tables("<table></table><table></table>")


# --- FJC Biographical Directory --------------------------------------------------

_DEMO_HEADER = (
    '"nid","jid","Last Name","First Name","Middle Name","Suffix","Birth Month","Birth Day",'
    '"Birth Year","Birth City","Birth State","Death Month","Death Day","Death Year",'
    '"Death City","Death State","Gender","Race or Ethnicity"'
)
_SERVICE_HEADER = ",".join(f'"{column}"' for column in ["Judge Name", *fjc_judges._SERVICE_COLUMNS])


def _demo(*rows: str) -> bytes:
    return "\n".join([_DEMO_HEADER, *rows]).encode("utf-8-sig")


def _demo_row(nid: int, last: str, birth: str = "1960") -> str:
    return f'"{nid}","{nid}","{last}","Ann","","","","","{birth}","City","NY","","","","","","Female","White"'


def _service(*rows: dict[str, str]) -> bytes:
    lines = [_SERVICE_HEADER]
    for row in rows:
        values = [row.get("Judge Name", "Name"), *(row.get(c, "") for c in fjc_judges._SERVICE_COLUMNS)]
        lines.append(",".join(f'"{value}"' for value in values))
    return "\n".join(lines).encode("utf-8")


def _service_row(nid: int, sequence: int = 1, **values: str) -> dict[str, str]:
    return {
        "nid": str(nid),
        "Sequence": str(sequence),
        "Court Type": "U.S. District Court",
        "Court Name": _SDNY,
        "Commission Date": "2015-01-02",
        **values,
    }


@pytest.fixture
def small_floors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fjc_judges, "MIN_JUDGES", 1)
    monkeypatch.setattr(fjc_judges, "MIN_SERVICES", 1)


@pytest.mark.usefixtures("small_floors")
def test_fjc_snapshot_reads_identity_and_service_only() -> None:
    snapshot = fjc_judges.build_snapshot(
        _demo(_demo_row(1, "Abelson"), _demo_row(2, "Marshall", birth="ca. 1755")),
        _service(
            _service_row(1, **{"Ayes/Nays": " 53/43", "Senior Status Date": ""}),
            _service_row(2, 1, **{"Termination": "Death", "Termination Date": "1835-07-06"}),
        ),
        fetched_at=_NOW,
    )
    assert [judge.nid for judge in snapshot.judges] == [1, 2]
    assert snapshot.judges[1].birth_year == "ca. 1755"
    # Gender and race/ethnicity are never read or staged.
    staged = snapshot.model_dump_json()
    assert "Female" not in staged and "White" not in staged
    assert snapshot.services[0].ayes_nays == "53/43"
    assert snapshot.services[0].senior_status_date is None
    assert snapshot.services[1].termination == "Death"


@pytest.mark.usefixtures("small_floors")
@pytest.mark.parametrize(
    ("demographics", "service", "message"),
    [
        (_demo(_demo_row(1, "A"), _demo_row(1, "B")), _service(_service_row(1)), "repeats nid"),
        (_demo(_demo_row(1, "A")), _service(_service_row(1), _service_row(1)), "repeats"),
        (_demo(_demo_row(1, "A")), _service(_service_row(2)), "no demographics row"),
        (_demo(_demo_row(1, "A") + ',"extra"'), _service(_service_row(1)), "extra cells"),
        (b'"nid","Last Name"\n"1","A"', _service(_service_row(1)), "missing columns"),
        (_demo(_demo_row(1, "A", birth="about 1900")), _service(_service_row(1)), "validation"),
        (_demo(_demo_row(1, "A")), _service(_service_row(1, **{"Commission Date": "1/2/2015"})), "validation"),
        (_demo(_demo_row(1, "A")).replace(b"Ann", b"\xff"), _service(_service_row(1)), "UTF-8"),
    ],
)
def test_fjc_snapshot_refuses_a_malformed_export(
    demographics: bytes, service: bytes, message: str
) -> None:
    with pytest.raises(fjc_judges.FjcSnapshotInvalidError, match=message):
        fjc_judges.build_snapshot(demographics, service, fetched_at=_NOW)


def test_fjc_snapshot_refuses_a_truncated_export() -> None:
    with pytest.raises(fjc_judges.FjcSnapshotInvalidError, match="too small"):
        fjc_judges.build_snapshot(
            _demo(_demo_row(1, "A")), _service(_service_row(1)), fetched_at=_NOW
        )


# --- U.S. Courts vacancy listings -----------------------------------------------


def _cell(field: str, value: str) -> str:
    return f'<td headers="view-field-{field.replace("_", "-")}-table-column--2" class="x">{value}   </td>'


def _vacancy_page(
    label: str, total: int, rows: list[dict[str, str]], *, header: bool = True
) -> str:
    head = (
        '<div class="view-header"><p>119th Congress</p>'
        '<p>Update as of <time datetime="2026-12-01T12:00:00Z">12/01/2026</time>\n</p>'
        f"<p>{label}: {total}</p><p>Total Nominees Pending: 1</p></div>"
        if header
        else ""
    )
    body = "".join(
        "<tr>" + "".join(_cell(field, value) for field, value in row.items()) + "</tr>"
        for row in rows
    )
    return (
        f'<main>{head}<div class="view-content"><table class="usa-table"><thead><tr>'
        '<th id="view-field-court-index-table-column--2">Court '
        '<a href="?order=field_court_index&amp;sort=desc" title="sort">Court</a></th>'
        f"</tr></thead><tbody>{body}</tbody></table></div></main>"
    )


_CURRENT_ROWS = [
    {
        "court_index": "01 -  MA",
        "incumbent": "Gorton,Nathaniel M.",
        "reason": "Senior",
        "opening_date": "05/31/2025",
        "nominee": "",
        "nomination_date": "",
    },
    {
        "court_index": "02 - NY-S",
        "incumbent": "Doe,Jane",
        "reason": "Elevated",
        "opening_date": "06/01/2025",
        "nominee": "Roe,Richard",
        "nomination_date": "01/15/2026",
    },
]


def test_vacancy_listing_parses_header_and_rows() -> None:
    report = uscourts_vacancies.parse_listing(
        "current", _vacancy_page("Total Vacancies", 2, _CURRENT_ROWS)
    )
    assert (report.kind, report.congress, report.published_total) == ("current", 119, 2)
    assert report.nominees_pending == 1
    assert report.as_of == _NOW
    first, second = report.rows
    assert first.court_index == "01 - MA"
    assert first.nominee is None and first.nomination_date is None
    assert second.nominee == "Roe,Richard"


def test_empty_vacancy_listing_has_no_rows() -> None:
    report = uscourts_vacancies.parse_listing("emergency", _vacancy_page("Total Emergencies", 0, []))
    assert report.rows == []


_ONE_ROW = _vacancy_page("Total Vacancies", 1, [{"court_index": "01 - MA", "reason": "Senior"}])


@pytest.mark.parametrize(
    ("html", "message"),
    [
        (_vacancy_page("Total Vacancies", 3, _CURRENT_ROWS), "states 3"),
        (_vacancy_page("Total Emergencies", 2, _CURRENT_ROWS), "Total Vacancies"),
        (_vacancy_page("Total Vacancies", 2, _CURRENT_ROWS, header=False), "header"),
        (
            _vacancy_page("Total Vacancies", 1, [{"court_index": "01 - MA", "days_pending": "9"}]),
            "days_pending",
        ),
        (_ONE_ROW.replace("<tr><td", "<tr>" + _cell("reason", "Again") + "<td", 1), "'reason'"),
        (_ONE_ROW.replace("</tr></tbody>", "<td>stray</td></tr></tbody>"), "None"),
        (_vacancy_page("Total Vacancies", 1, [{"reason": "Senior"}]), "invalid"),
    ],
)
def test_vacancy_listing_refuses_a_reshaped_page(html: str, message: str) -> None:
    with pytest.raises(uscourts_vacancies.VacancySnapshotInvalidError, match=message):
        uscourts_vacancies.parse_listing("current", html)


def test_vacancy_values_keep_placeholders_as_published() -> None:
    row = VacancyRowRaw(court_index="05 - CCA", notice_date="01/02/2026", opening_date="TBD")
    values = vacancy_normalizer.vacancy_values("future", 1, row)
    assert (values["circuit"], values["court_code"]) == ("5th", "ca5")
    assert (values["opening_date"], values["opening_date_text"]) == (None, "TBD")
    assert values["notice_date"] == date(2026, 1, 2)
    with pytest.raises(ValueError, match="too long"):
        vacancy_normalizer.vacancy_values("future", 1, VacancyRowRaw(court_index="0" * 41))


def test_vacancy_load_refuses_a_repeated_listing(tmp_path: Path) -> None:
    report = _report("current", _NOW, _CURRENT_STAGED)
    path = tmp_path / "vacancies.json"
    path.write_text(
        VacancySnapshot(fetched_at=_NOW, reports=[report, report]).model_dump_json(),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="repeats"):
        asyncio.run(vacancy_normalizer.load_vacancies(path))


# --- GovInfo USCOURTS -----------------------------------------------------------


def test_uscourts_window_starts_a_month_back_then_overlaps_the_checkpoint() -> None:
    assert govinfo_uscourts.window_start(None, _NOW) == _NOW - timedelta(days=30)
    assert govinfo_uscourts.window_start(_NOW, _NOW) == _NOW - timedelta(days=1)


def test_uscourts_slices_are_bounded_and_report_the_backlog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows, backlog = govinfo_uscourts.slices(_NOW - timedelta(hours=30), _NOW)
    assert windows == [
        (_NOW - timedelta(hours=30), _NOW - timedelta(hours=6)),
        (_NOW - timedelta(hours=6), _NOW),
    ]
    assert backlog == 0
    monkeypatch.setattr(govinfo_uscourts, "MAX_SLICES", 2)
    windows, backlog = govinfo_uscourts.slices(_NOW - timedelta(days=4, hours=12), _NOW)
    assert len(windows) == 2
    assert windows[-1][1] == _NOW - timedelta(days=2, hours=12)
    assert backlog == 3
    assert govinfo_uscourts.slices(_NOW, _NOW) == ([], 0)


def test_uscourts_refuses_to_run_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(govinfo_uscourts.settings, "govinfo_api_key", "")
    with pytest.raises(GovInfoNotConfiguredError):
        govinfo_uscourts.run(checkpoint=None)


def test_court_package_needs_a_court_code_and_last_modified() -> None:
    values = opinion_normalizer.package_values(
        GovInfoPackageRaw(
            packageId="USCOURTS-ca2-24-100", dateIssued="2026-11-30", lastModified="2026-12-01T10:00:00Z"
        )
    )
    assert (values["court_code"], values["case_number"]) == ("ca2", "24-100")
    assert values["date_issued"] == date(2026, 11, 30)
    for package in (
        GovInfoPackageRaw(packageId="DCPD-202500001", lastModified="2026-12-01T10:00:00Z"),
        GovInfoPackageRaw(packageId="USCOURTS-ca2-24-100", lastModified="yesterday"),
    ):
        with pytest.raises(ValueError):
            opinion_normalizer.package_values(package)


# --- Supreme Court slip opinions --------------------------------------------------

_SCOTUS_HEADER = "".join(f"<th scope='col'>{text}</th>" for text in supreme_court_opinions.HEADER)


def _scotus_row(r_number: str, decided: str, pdf: str = "/opinions/25pdf/609us2r73_k5fm.pdf") -> str:
    return (
        f"<tr><td>{r_number}</td><td>{decided}</td><td>26A388</td>"
        f"<td><a href='{pdf}' target='_blank' title='The Court grants the application.'>"
        "People Not Politicians v. Onder</a></td><td>PC</td>"
        "<td><span>609 U.S. 1106</span></td></tr>"
    )


def _scotus_page(*rows: str, header: str = _SCOTUS_HEADER) -> str:
    return f"<table class='table'><tr>{header}</tr>{''.join(rows)}</table>"


def test_slip_opinions_keep_what_the_court_publishes() -> None:
    [opinion] = supreme_court_opinions.parse_term(2025, _scotus_page(_scotus_row("73", "9/25/26")))
    assert (opinion.term, opinion.r_number, opinion.decided) == (2025, 73, "9/25/26")
    assert opinion.case_name == "People Not Politicians v. Onder"
    assert opinion.pdf_path == "/opinions/25pdf/609us2r73_k5fm.pdf"
    assert (opinion.author_code, opinion.citation) == ("PC", "609 U.S. 1106")
    assert opinion.holding == "The Court grants the application."


@pytest.mark.parametrize(
    ("html", "message"),
    [
        (_scotus_page(_scotus_row("73", "9/25/26"), _scotus_row("73", "9/26/26")), "twice"),
        (_scotus_page(_scotus_row("73", "9/25/24")), "invalid"),
        (_scotus_page(_scotus_row("73", "9/25/26", pdf="https://elsewhere.example/x.pdf")), "invalid"),
        (_scotus_page(_scotus_row("73", "9/25/26"), header="<th>R-</th><th>Date</th>"), "header"),
        ("<p>No opinions</p>", "no slip-opinion table"),
    ],
)
def test_slip_opinions_refuse_a_reshaped_page(html: str, message: str) -> None:
    with pytest.raises(supreme_court_opinions.SupremeCourtSnapshotInvalidError, match=message):
        supreme_court_opinions.parse_term(2025, html)


def test_supreme_court_load_refuses_inconsistent_terms(tmp_path: Path) -> None:
    path = tmp_path / "scotus.json"
    path.write_text(
        SupremeCourtSnapshot(fetched_at=_NOW, terms=[2024], opinions=_opinions()).model_dump_json(),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="inconsistent"):
        asyncio.run(opinion_normalizer.load_supreme_court(path))


# --- PostgreSQL scenario ------------------------------------------------------------


def _judge(nid: int, last: str, **values: Any) -> FjcJudgeRow:
    return FjcJudgeRow(nid=nid, jid=nid, last_name=last, first_name=values.pop("first", "Pat"), **values)


def _fjc_service(nid: int, sequence: int = 1, **values: Any) -> FjcServiceRow:
    fields: dict[str, Any] = {
        "court_type": "U.S. District Court",
        "court_name": _SDNY,
        "appointing_president": "Example President",
        "appointing_party": "Example Party",
        "commission_date": "2015-01-02",
        **values,
    }
    return FjcServiceRow(nid=nid, sequence=sequence, **fields)


def _fjc_snapshot(*, with_customs: bool = True) -> FjcSnapshot:
    judges = [
        _judge(1001, "Active", first="Ann"),
        _judge(1002, "Senior", first="Sam"),
        _judge(1003, "Former", first="Fred", birth_year="ca. 1793", death_year="1860"),
        _judge(1004, "Justice", first="Jill"),
    ]
    services = [
        _fjc_service(1001),
        _fjc_service(
            1002, 1, termination="Appointment to Another Judicial Position",
            termination_date="2010-01-04",
        ),
        _fjc_service(
            1002, 2, court_type="U.S. Court of Appeals", court_name=_CA2,
            commission_date="2010-01-05", senior_status_date="2020-06-01",
            chief_judge_begin="2015", chief_judge_end="2019",
        ),
        _fjc_service(1003, termination="Death", termination_date="1860-01-01"),
        _fjc_service(
            1004, court_type="Supreme Court", court_name="Supreme Court of the United States"
        ),
    ]
    if with_customs:
        judges.append(_judge(1005, "Customs", first="Carl"))
        services.append(_fjc_service(1005, court_type="Other", court_name="U.S. Customs Court"))
    return FjcSnapshot(fetched_at=_NOW, judges=judges, services=services)


# As the pipeline stages them: whitespace collapsed, blank cells omitted.
_CURRENT_STAGED = [
    VacancyRowRaw.model_validate({k: " ".join(v.split()) for k, v in row.items() if v})
    for row in _CURRENT_ROWS
]


def _report(kind: str, as_of: datetime, rows: list[VacancyRowRaw]) -> VacancyReportRaw:
    return VacancyReportRaw.model_validate(
        {
            "kind": kind,
            "congress": 119,
            "as_of": as_of,
            "published_total": len(rows),
            "nominees_pending": 1,
            "rows": rows,
        }
    )


def _opinions() -> list[SupremeCourtOpinionRaw]:
    return [
        SupremeCourtOpinionRaw(
            term=2025, r_number=number, decided=decided, docket=docket, case_name=name,
            pdf_path=f"/opinions/25pdf/{docket}_x.pdf", author_code="PC",
            citation=None, holding="Published holding text.",
        )
        for number, decided, docket, name in (
            (1, "11/3/25", "24-100", "First v. Case"),
            (73, "9/25/26", "26A388", "People Not Politicians v. Onder"),
        )
    ]


def _packages(now: datetime) -> CourtPackageSnapshot:
    today = now.date().isoformat()
    modified = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    stale = (now - timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return CourtPackageSnapshot(
        fetched_at=now,
        window_start=now - timedelta(days=30),
        window_end=now - timedelta(hours=1),
        backlog_days=2,
        packages=[
            GovInfoPackageRaw(
                packageId="USCOURTS-nysd-1_24-cv-00001", title="Doe v. Roe",
                docClass="USCOURTS", dateIssued=today, lastModified=modified,
            ),
            GovInfoPackageRaw(
                packageId="USCOURTS-ca2-24-100", title="United States v. Smith",
                dateIssued=today, lastModified=modified,
            ),
            GovInfoPackageRaw(
                packageId="USCOURTS-zzzz-1", title="Unlisted Court Case",
                dateIssued=today, lastModified=modified,
            ),
            # Outside the retention window: pruned on load.
            GovInfoPackageRaw(
                packageId="USCOURTS-ca2-19-1", title="Old Case",
                dateIssued="2019-01-02", lastModified=stale,
            ),
        ],
    )


def _nominations() -> list[Nomination]:
    updated = datetime(2026, 2, 1, tzinfo=UTC)
    return [
        Nomination(
            congress=119, number=number, part_number="00", citation=f"PN{number}",
            description=description, organization=organization, received_date=received,
            status=status, nominee_count=1, update_date=updated,
        )
        for number, organization, description, received, status in (
            (100, "The Judiciary", "Ann Active, of New York, to be U.S. District Judge",
             date(2026, 1, 10), "pending"),
            (102, "The Judiciary", "Pat Example, to be U.S. Circuit Judge",
             date(2026, 1, 5), "confirmed"),
            (101, "Department of State", "An ambassador", date(2026, 1, 20), "confirmed"),
        )
    ]


@_needs_postgres
def test_judicial_sources_load_idempotently_and_serve_their_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "congress_number", 119)
    # PN100 links to a judge that is not loaded, so it is shown unlinked.
    monkeypatch.setattr(
        router,
        "JUDICIAL_NOMINATION_LINKS",
        {(119, "PN102"): (1002, 2, "reviewed"), (119, "PN100"): (9999, 1, "reviewed")},
    )
    now = datetime.now(UTC)
    today = now.date()
    fjc_path = tmp_path / "fjc.json"
    vacancy_path = tmp_path / "vacancies.json"
    package_path = tmp_path / "packages.json"
    scotus_path = tmp_path / "scotus.json"
    fjc_path.write_text(_fjc_snapshot().model_dump_json(), encoding="utf-8")
    future = VacancyRowRaw(court_index="05 - CCA", notice_date="01/02/2026", opening_date="TBD")
    vacancy_path.write_text(
        VacancySnapshot(
            fetched_at=now,
            reports=[
                _report("current", now - timedelta(days=60), _CURRENT_STAGED),
                _report("future", now, [future]),
            ],
        ).model_dump_json(),
        encoding="utf-8",
    )
    package_path.write_text(_packages(now).model_dump_json(), encoding="utf-8")
    scotus_path.write_text(
        SupremeCourtSnapshot(fetched_at=now, terms=[2025], opinions=_opinions()).model_dump_json(),
        encoding="utf-8",
    )

    async def scenario() -> None:
        engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
        factory = async_sessionmaker(engine, expire_on_commit=False)
        for module in (judge_normalizer, vacancy_normalizer, opinion_normalizer, executive_common):
            monkeypatch.setattr(module, "async_session_factory", factory)

        async def count(model: type) -> int:
            async with factory() as session:
                return await session.scalar(select(func.count()).select_from(model)) or 0

        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=_TABLES))
            async with factory() as session:
                assert not (await router.list_judges(db=session)).loaded
                assert not (await router.list_vacancies(db=session)).loaded
                assert not (await router.list_nominations(db=session)).loaded
                assert not (await router.list_opinions(db=session)).loaded
                assert not (await router.opinion_trends(db=session)).loaded
                assert not (await router.supreme_court(db=session)).loaded
                empty = await router.overview(db=session)
                assert not empty.judges_loaded and empty.unlinked_sitting_services == 0

            for _ in range(2):
                assert await judge_normalizer.load_judges(fjc_path) == 5
                assert await vacancy_normalizer.load_vacancies(vacancy_path) == 3
                assert await opinion_normalizer.load_court_opinions(package_path) == 4
                assert await opinion_normalizer.load_supreme_court(scotus_path) == 2
            assert await count(JudicialService) == 6
            assert await count(CourtOpinionPackage) == 3
            async with factory() as session:
                session.add_all(_nominations())
                await session.commit()

            async with factory() as session:
                overview = await router.overview(db=session)
                assert overview.judges_total == 5
                assert [(f.value, f.count) for f in overview.sitting_by_status] == [
                    ("active", 3), ("senior", 1),
                ]
                # The Customs Court judge is sitting with no court link; the
                # Supreme Court justice is excluded by design.
                assert overview.unlinked_sitting_services == 1
                assert [(r.kind, r.stale) for r in overview.vacancy_reports] == [
                    ("current", True), ("future", False),
                ]
                assert [(f.value, f.count) for f in overview.nominations_by_status] == [
                    ("confirmed", 1), ("pending", 1),
                ]
                assert overview.opinion_packages == 3
                assert overview.opinions_checkpoint == now - timedelta(hours=1)
                assert (overview.supreme_court_term, overview.supreme_court_opinions) == (2025, 2)
                assert len(overview.sources) == 5

                judges = await router.list_judges(db=session)
                assert [j.nid for j in judges.judges] == [1001, 1005, 1003, 1004, 1002]
                assert [(f.value, f.count) for f in judges.statuses] == [
                    ("active", 3), ("former", 1), ("senior", 1),
                ]
                senior = await router.list_judges(db=session, status="senior")
                assert senior.total == 1
                [sam] = senior.judges
                assert sam.court is not None and sam.court.code == "ca2"
                assert sam.court_name == _CA2
                assert [j.nid for j in (await router.list_judges(db=session, court="nysd")).judges] == [
                    1001, 1003,
                ]
                assert [
                    j.nid for j in (await router.list_judges(db=session, supreme_court=True)).judges
                ] == [1004]
                assert [j.nid for j in (await router.list_judges(db=session, q="ann active")).judges] == [
                    1001
                ]
                assert (await router.list_judges(db=session, limit=2, offset=4)).total == 5

                detail = await router.judge_detail(1002, db=session)
                assert [(s.sequence, s.status) for s in detail.services] == [
                    (1, "former"), (2, "senior"),
                ]
                assert detail.services[1].chief_judge_years == ["2015–2019"]
                assert detail.services[1].appointing_party == "Example Party"
                assert detail.fjc_url == "https://www.fjc.gov/node/1002"
                former = await router.judge_detail(1003, db=session)
                assert (former.birth_year, former.birth_year_approximate) == (1793, True)
                with pytest.raises(HTTPException) as missing_judge:
                    await router.judge_detail(9999, db=session)
                assert missing_judge.value.status_code == 404

                courts = {c.code: c for c in (await router.list_courts(db=session)).courts}
                assert (courts["nysd"].active_judges, courts["nysd"].current_vacancies) == (1, 1)
                assert courts["nysd"].opinion_packages == 1
                assert (courts["ca2"].senior_judges, courts["ca2"].opinion_packages) == (1, 1)
                assert courts["ca5"].future_vacancies == 1
                assert courts["mad"].current_vacancies == 1
                assert courts["gud"].territorial and not courts["nysd"].territorial
                national = await router.list_courts(db=session, kind="national")
                assert {c.kind for c in national.courts} == {"national"}

                sdny = await router.court_detail("nysd", db=session)
                assert [j.nid for j in sdny.judges] == [1001]
                assert [v.nominee for v in sdny.vacancies] == ["Roe,Richard"]
                assert [o.package_id for o in sdny.recent_opinions] == ["USCOURTS-nysd-1_24-cv-00001"]
                with pytest.raises(HTTPException) as missing_court:
                    await router.court_detail("zzzz", db=session)
                assert missing_court.value.status_code == 404

                current = await router.list_vacancies(db=session)
                assert current.report is not None and current.report.stale
                assert current.report.source_url.endswith("/current-judicial-vacancies")
                assert [(v.ordinal, v.court_index) for v in current.vacancies] == [
                    (1, "01 - MA"), (2, "02 - NY-S"),
                ]
                assert current.vacancies[1].nomination_date == date(2026, 1, 15)
                future_list = await router.list_vacancies(db=session, kind="future")
                [seat] = future_list.vacancies
                assert (seat.opening_date, seat.opening_date_text) == (None, "TBD")
                assert not (await router.list_vacancies(db=session, kind="emergency")).loaded

                nominations = await router.list_nominations(db=session)
                assert [n.citation for n in nominations.nominations] == ["PN100", "PN102"]
                pending, confirmed = nominations.nominations
                assert pending.fjc_nid is None
                assert (confirmed.fjc_nid, confirmed.fjc_sequence) == (1002, 2)
                assert confirmed.fjc_commission_date == date(2010, 1, 5)
                assert confirmed.congress_gov_url.endswith("/119th-congress/102")
                assert (await router.list_nominations(db=session, status="pending")).total == 1
                assert (await router.list_nominations(db=session, q="circuit")).total == 1

                opinions = await router.list_opinions(db=session)
                assert opinions.loaded and opinions.backlog_days == 2
                assert opinions.retention_days == opinion_normalizer.RETENTION_DAYS
                assert opinions.total == 3
                assert [(f.value, f.count) for f in opinions.court_kinds] == [
                    ("appellate", 1), ("district", 1), ("unlisted", 1),
                ]
                assert (await router.list_opinions(db=session, kind="district")).total == 1
                assert (await router.list_opinions(db=session, court="ca2")).total == 1
                assert (await router.list_opinions(db=session, q="doe")).total == 1

                trend = await router.opinion_trends(db=session, days=7)
                assert trend.unit == "case packages by date issued"
                assert [d.day for d in trend.days] == [
                    today - timedelta(days=6 - offset) for offset in range(7)
                ]
                assert trend.days[-1].count == 3 and sum(d.count for d in trend.days) == 3

                scotus = await router.supreme_court(db=session)
                assert (scotus.term, scotus.terms) == (2025, [2025])
                assert [o.r_number for o in scotus.opinions] == [73, 1]
                assert scotus.opinions[0].decided == date(2026, 9, 25)
                assert scotus.opinions[0].pdf_url == (
                    "https://www.supremecourt.gov/opinions/25pdf/26A388_x.pdf"
                )
                with pytest.raises(HTTPException) as missing_term:
                    await router.supreme_court(db=session, term=2024)
                assert missing_term.value.status_code == 404

            state = await executive_common.read_source_state(govinfo_uscourts.SOURCE_NAME)
            assert state is not None
            assert (state.checkpoint, state.backlog) == (now - timedelta(hours=1), 2)

            # The directory is replaced whole: a judge the FJC drops goes with
            # their service records.
            fjc_path.write_text(_fjc_snapshot(with_customs=False).model_dump_json(), encoding="utf-8")
            assert await judge_normalizer.load_judges(fjc_path) == 4
            assert await count(JudicialService) == 5
            async with factory() as session:
                assert (await router.overview(db=session)).unlinked_sitting_services == 0
        finally:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: Base.metadata.drop_all(sync, tables=_TABLES))
            await engine.dispose()

    asyncio.run(scenario())
