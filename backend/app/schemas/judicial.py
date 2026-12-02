"""Judicial-branch source contracts, staged snapshots, and API response shapes.

Staged rows keep each source's published text; dates stay strings until a
normalizer runs them through ``normalize_date``. The FJC demographics file's
gender and race/ethnicity columns are never read, staged or stored.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field

from app.schemas.executive import FacetCount, GovInfoPackageRaw, NominationStatus, SourceCoverage

IsoDate = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
Year = Annotated[str, Field(pattern=r"^\d{4}$")]
Text = Annotated[str, Field(min_length=1, max_length=500)]
CellText = Annotated[str, Field(min_length=1, max_length=200)]

VacancyKind = Literal["current", "future", "emergency", "confirmation"]
ServiceStatus = Literal["active", "senior", "former"]
CourtKind = Literal["appellate", "district", "bankruptcy", "national"]

# --- FJC Biographical Directory ----------------------------------------------


class FjcJudgeRow(BaseModel):
    nid: int = Field(ge=1)
    jid: int | None = Field(default=None, ge=1)
    last_name: Text
    first_name: Text | None = None
    middle_name: Text | None = None
    suffix: Text | None = None
    # "1793" or "ca. 1793"; the FJC marks uncertain years this way.
    birth_year: Annotated[str, Field(pattern=r"^(ca\. )?\d{4}$")] | None = None
    death_year: Year | None = None


class FjcServiceRow(BaseModel):
    nid: int = Field(ge=1)
    sequence: int = Field(ge=1, le=50)
    court_type: Text
    court_name: Text
    appointment_title: Text | None = None
    appointing_president: Text | None = None
    appointing_party: Text | None = None
    reappointing_president: Text | None = None
    reappointing_party: Text | None = None
    aba_rating: Text | None = None
    seat_id: Text | None = None
    statute: Text | None = None
    recess_appointment_date: IsoDate | None = None
    nomination_date: IsoDate | None = None
    committee_referral_date: IsoDate | None = None
    hearing_date: IsoDate | None = None
    committee_action: Text | None = None
    committee_action_date: IsoDate | None = None
    senate_vote_type: Text | None = None
    # Published text, sometimes malformed ("9//72"); never parsed into numbers.
    ayes_nays: Text | None = None
    confirmation_date: IsoDate | None = None
    commission_date: IsoDate | None = None
    chief_judge_begin: Year | None = None
    chief_judge_end: Year | None = None
    second_chief_judge_begin: Year | None = None
    second_chief_judge_end: Year | None = None
    senior_status_date: IsoDate | None = None
    termination: Text | None = None
    termination_date: IsoDate | None = None


class FjcSnapshot(BaseModel):
    fetched_at: AwareDatetime
    judges: list[FjcJudgeRow]
    services: list[FjcServiceRow]


# --- U.S. Courts vacancy listings --------------------------------------------


class VacancyRowRaw(BaseModel):
    court_index: CellText
    incumbent: CellText | None = None
    reason: CellText | None = None
    notice_date: CellText | None = None
    opening_date: CellText | None = None
    nominee: CellText | None = None
    nomination_date: CellText | None = None
    confirmation_date: CellText | None = None
    days_pending: CellText | None = None
    weighted: CellText | None = None
    adjusted: CellText | None = None


class VacancyReportRaw(BaseModel):
    kind: VacancyKind
    congress: int | None = Field(default=None, ge=1, le=200)
    as_of: AwareDatetime
    # The listing's own headline total; the row count is checked against it.
    published_total: int = Field(ge=0)
    nominees_pending: int | None = Field(default=None, ge=0)
    rows: list[VacancyRowRaw]


class VacancySnapshot(BaseModel):
    fetched_at: AwareDatetime
    reports: list[VacancyReportRaw]


# --- GovInfo United States Courts Opinions -----------------------------------


class CourtPackageSnapshot(BaseModel):
    fetched_at: AwareDatetime
    window_start: AwareDatetime
    # End of the last complete day slice; the checkpoint moves here on load.
    window_end: AwareDatetime
    # Whole days still to walk after this run (0 = caught up).
    backlog_days: int = Field(ge=0)
    packages: list[GovInfoPackageRaw]


# --- Supreme Court slip opinions ---------------------------------------------


class SupremeCourtOpinionRaw(BaseModel):
    term: int = Field(ge=2000, le=2100)
    r_number: int = Field(ge=1, le=1000)
    # As published: M/D/YY.
    decided: Annotated[str, Field(pattern=r"^\d{1,2}/\d{1,2}/\d{2}$")]
    docket: Annotated[str, Field(pattern=r"^[0-9A-Za-z][0-9A-Za-z ,.\-]{0,39}$")]
    case_name: Text
    pdf_path: Annotated[str, Field(pattern=r"^/opinions/\d{2}pdf/[A-Za-z0-9._-]{1,120}\.pdf$")]
    author_code: Annotated[str, Field(pattern=r"^[A-Z]{1,3}$")] | None = None
    citation: Annotated[str, Field(max_length=60)] | None = None
    holding: Annotated[str, Field(max_length=4000)] | None = None


class SupremeCourtSnapshot(BaseModel):
    fetched_at: AwareDatetime
    terms: list[int]
    opinions: list[SupremeCourtOpinionRaw]


# --- API responses -----------------------------------------------------------


class CourtRef(BaseModel):
    code: str
    name: str
    kind: CourtKind
    circuit: str
    state: str | None


class ServiceOut(BaseModel):
    sequence: int
    court_type: str
    court_name: str
    court: CourtRef | None
    appointment_title: str | None
    appointing_president: str | None
    # The appointing president's party — never the judge's own.
    appointing_party: str | None
    reappointing_president: str | None
    reappointing_party: str | None
    aba_rating: str | None
    recess_appointment_date: date | None
    nomination_date: date | None
    committee_referral_date: date | None
    hearing_date: date | None
    committee_action: str | None
    committee_action_date: date | None
    senate_vote_type: str | None
    ayes_nays: str | None
    confirmation_date: date | None
    commission_date: date | None
    chief_judge_years: list[str]
    senior_status_date: date | None
    termination: str | None
    termination_date: date | None
    status: ServiceStatus


class JudgeListItem(BaseModel):
    nid: int
    name: str
    birth_year: int | None
    death_year: int | None
    # The judge's most recent FJC service record.
    court_name: str
    court: CourtRef | None
    appointing_president: str | None
    commission_date: date | None
    status: ServiceStatus


class JudgeListOut(BaseModel):
    loaded: bool
    total: int
    limit: int
    offset: int
    statuses: list[FacetCount]
    judges: list[JudgeListItem]


class JudgeDetailOut(BaseModel):
    nid: int
    name: str
    birth_year: int | None
    birth_year_approximate: bool
    death_year: int | None
    fjc_url: str
    services: list[ServiceOut]


class CourtListItem(CourtRef):
    active_judges: int
    senior_judges: int
    current_vacancies: int
    future_vacancies: int
    emergencies: int
    opinion_packages: int
    # Territorial (Article IV) courts have no FJC judges by design.
    territorial: bool


class CourtListOut(BaseModel):
    judges_loaded: bool
    vacancies_loaded: bool
    opinions_loaded: bool
    courts: list[CourtListItem]


class VacancyOut(BaseModel):
    kind: VacancyKind
    ordinal: int
    court_index: str
    circuit: str | None
    court: CourtRef | None
    incumbent: str | None
    reason: str | None
    notice_date: date | None
    opening_date: date | None
    # The published text when the date is a placeholder ("TBD").
    opening_date_text: str | None
    nominee: str | None
    nomination_date: date | None
    confirmation_date: date | None
    days_pending: int | None
    weighted: int | None
    adjusted: int | None


class VacancyReportOut(BaseModel):
    kind: VacancyKind
    congress: int | None
    as_of: datetime
    stale: bool
    published_total: int
    nominees_pending: int | None
    source_url: str


class CourtOpinionItem(BaseModel):
    package_id: str
    court: CourtRef | None
    court_code: str
    case_number: str
    title: str | None
    date_issued: date | None
    last_modified: datetime
    govinfo_url: str


class CourtDetailOut(BaseModel):
    court: CourtRef
    territorial: bool
    judges_loaded: bool
    judges: list[JudgeListItem]
    vacancies: list[VacancyOut]
    recent_opinions: list[CourtOpinionItem]


class VacancyListOut(BaseModel):
    loaded: bool
    report: VacancyReportOut | None
    total: int
    vacancies: list[VacancyOut]


class JudicialNominationItem(BaseModel):
    congress: int
    citation: str
    description: str | None
    received_date: date | None
    latest_action_date: date | None
    latest_action_text: str | None
    # Congress.gov status; confirmation is not the start of service.
    status: NominationStatus
    congress_gov_url: str
    # Set only by a reviewed link in app/judicial_review.py.
    fjc_nid: int | None
    fjc_sequence: int | None
    fjc_commission_date: date | None


class JudicialNominationListOut(BaseModel):
    loaded: bool
    congress: int
    total: int
    limit: int
    offset: int
    statuses: list[FacetCount]
    nominations: list[JudicialNominationItem]


class CourtOpinionListOut(BaseModel):
    loaded: bool
    checkpoint: datetime | None
    backlog_days: int | None
    retention_days: int
    total: int
    limit: int
    offset: int
    court_kinds: list[FacetCount]
    packages: list[CourtOpinionItem]


class DailyCount(BaseModel):
    day: date
    count: int


class CourtOpinionTrendOut(BaseModel):
    loaded: bool
    # What each count measures, stated with the numbers.
    unit: Literal["case packages by date issued"]
    since: date
    days: list[DailyCount]


class SupremeCourtOpinionOut(BaseModel):
    term: int
    r_number: int
    decided: date
    docket: str
    case_name: str
    author_code: str | None
    citation: str | None
    pdf_url: str
    # Text published by the Court with the opinion link; not a GovMap summary.
    holding: str | None


class SupremeCourtListOut(BaseModel):
    loaded: bool
    term: int | None
    terms: list[int]
    opinions: list[SupremeCourtOpinionOut]


class VacancyReportSummary(BaseModel):
    kind: VacancyKind
    as_of: datetime
    stale: bool
    published_total: int


class JudicialOverviewOut(BaseModel):
    generated_at: datetime
    judges_loaded: bool
    judges_total: int
    sitting_by_status: list[FacetCount]
    # Sitting services outside the Supreme Court with no reviewed court link;
    # anything above zero means the manifest needs review.
    unlinked_sitting_services: int
    vacancy_reports: list[VacancyReportSummary]
    nominations_congress: int
    nominations_by_status: list[FacetCount]
    opinion_packages: int
    opinions_checkpoint: datetime | None
    supreme_court_term: int | None
    supreme_court_opinions: int
    sources: list[SourceCoverage]
