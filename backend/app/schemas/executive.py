"""Executive-branch source contracts, staged snapshots, and API response shapes.

Raw models validate the upstream JSON exactly as fetched; ``*Row``/``*Snapshot``
models are what a pipeline stages and a normalizer reads back. Dates stay
strings until the normalizer runs them through ``normalize_date``. Money is
``Decimal`` end to end (pipelines parse JSON with ``parse_float=Decimal``) and a
missing amount stays ``None`` — "not reported", never zero.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field

ToptierCode = Annotated[str, Field(pattern=r"^\d{3,4}$")]
ShortText = Annotated[str, Field(min_length=1, max_length=500)]
LongText = Annotated[str, Field(max_length=20_000)]
Money = Annotated[Decimal, Field(allow_inf_nan=False)]
Url = Annotated[str, Field(max_length=2000, pattern=r"^https://")]

Branch = Literal["executive", "legislative", "judicial"]
DocumentKind = Literal["presidential_document", "rule", "proposed_rule"]
NominationStatus = Literal[
    "confirmed", "withdrawn", "returned", "rejected", "reported", "pending"
]

# --- USAspending ----------------------------------------------------------


class ToptierAgencyRaw(BaseModel):
    agency_id: int
    toptier_code: ToptierCode
    abbreviation: str | None = Field(default=None, max_length=50)
    agency_name: ShortText
    agency_slug: str | None = Field(default=None, max_length=200)
    congressional_justification_url: str | None = Field(default=None, max_length=2000)


class AgencyDetailRaw(BaseModel):
    mission: str | None = Field(default=None, max_length=20_000)
    website: str | None = Field(default=None, max_length=2000)
    subtier_agency_count: int | None = Field(default=None, ge=0)


class ObligationPeriodRaw(BaseModel):
    period: int = Field(ge=1, le=12)
    obligated: Money | None = None


class BudgetYearRaw(BaseModel):
    fiscal_year: int = Field(ge=2000, le=2100)
    agency_budgetary_resources: Money | None = None
    agency_total_obligated: Money | None = None
    agency_total_outlayed: Money | None = None
    total_budgetary_resources: Money | None = None
    agency_obligation_by_period: list[ObligationPeriodRaw] = Field(default_factory=list)


class SubComponentRaw(BaseModel):
    id: Annotated[str, Field(min_length=1, max_length=200)]
    name: ShortText
    total_obligations: Money | None = None
    total_outlays: Money | None = None
    total_budgetary_resources: Money | None = None


class BudgetYearRow(BaseModel):
    fiscal_year: int
    budgetary_resources: Money | None
    obligated: Money | None
    outlayed: Money | None
    government_budgetary_resources: Money | None
    # Cumulative year-to-date obligations by period; never summed.
    periods: list[ObligationPeriodRaw]


class SubComponentRow(BaseModel):
    slug: str
    name: str
    obligations: Money | None
    outlays: Money | None
    budgetary_resources: Money | None


class AgencyRow(BaseModel):
    toptier_code: ToptierCode
    agency_id: int
    name: ShortText
    abbreviation: str | None
    slug: str | None
    mission: str | None
    website: str | None
    congressional_justification_url: str | None
    subtier_agency_count: int | None
    budget_years: list[BudgetYearRow]
    subcomponent_fiscal_year: int | None
    subcomponents: list[SubComponentRow]


class AgencySnapshot(BaseModel):
    fetched_at: AwareDatetime
    # Every toptier code USAspending listed. Agencies whose detail failed are
    # listed but absent from ``agencies``; the normalizer keeps their old rows.
    listed_codes: list[ToptierCode] = Field(min_length=1)
    agencies: list[AgencyRow] = Field(min_length=1)


# --- Federal Register -----------------------------------------------------


class FrAgencyRaw(BaseModel):
    id: int = Field(ge=1)
    name: ShortText
    short_name: str | None = Field(default=None, max_length=100)
    slug: str | None = Field(default=None, max_length=200)
    parent_id: int | None = None
    description: str | None = Field(default=None, max_length=20_000)
    agency_url: str | None = Field(default=None, max_length=2000)
    url: str | None = Field(default=None, max_length=2000)


class FrDocumentAgencyRaw(BaseModel):
    id: int | None = None
    name: str | None = Field(default=None, max_length=500)
    raw_name: str | None = Field(default=None, max_length=500)


class FrPresidentRaw(BaseModel):
    identifier: str | None = Field(default=None, max_length=100)
    name: str | None = Field(default=None, max_length=200)


class FrDocumentRaw(BaseModel):
    document_number: Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{1,40}$")]
    type: Literal["Presidential Document", "Rule", "Proposed Rule"]
    subtype: str | None = Field(default=None, max_length=100)
    title: Annotated[str, Field(min_length=1, max_length=5000)]
    publication_date: str
    signing_date: str | None = None
    effective_on: str | None = None
    comments_close_on: str | None = None
    executive_order_number: int | None = None
    presidential_document_number: str | None = Field(default=None, max_length=40)
    proclamation_number: str | None = Field(default=None, max_length=40)
    agencies: list[FrDocumentAgencyRaw] = Field(default_factory=list)
    html_url: Url
    pdf_url: str | None = Field(default=None, max_length=2000)
    citation: str | None = Field(default=None, max_length=100)
    correction_of: str | None = Field(default=None, max_length=2000)
    president: FrPresidentRaw | None = None
    docket_ids: list[Annotated[str, Field(max_length=500)]] = Field(default_factory=list)
    regulation_id_numbers: list[Annotated[str, Field(max_length=100)]] = Field(
        default_factory=list
    )
    significant: bool | None = None
    action: str | None = Field(default=None, max_length=5000)
    abstract: str | None = Field(default=None, max_length=20_000)


class FederalRegisterSnapshot(BaseModel):
    fetched_at: AwareDatetime
    full_sweep: bool
    # Earliest publication date the sweep covered (inclusive).
    swept_from: date
    agencies: list[FrAgencyRaw] = Field(min_length=1)
    documents: list[FrDocumentRaw]


# --- GovInfo --------------------------------------------------------------


class GovInfoPackageRaw(BaseModel):
    packageId: Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,100}$")]
    title: str | None = Field(default=None, max_length=5000)
    docClass: str | None = Field(default=None, max_length=50)
    dateIssued: str | None = None
    lastModified: str
    congress: str | int | None = None


class GovInfoSnapshot(BaseModel):
    collection: Annotated[str, Field(pattern=r"^[A-Z]{2,12}$")]
    fetched_at: AwareDatetime
    window_start: AwareDatetime
    packages: list[GovInfoPackageRaw]


# --- Congress.gov nominations ---------------------------------------------


class NominationTypeRaw(BaseModel):
    isCivilian: bool | None = None
    isMilitary: bool | None = None


class NominationListItemRaw(BaseModel):
    citation: Annotated[str, Field(pattern=r"^PN\d{1,5}(-\d{1,3})?$")]
    congress: int = Field(ge=1, le=200)
    number: int = Field(ge=1)
    partNumber: Annotated[str, Field(pattern=r"^\d{1,3}$")] = "00"
    updateDate: str
    nominationType: NominationTypeRaw | None = None


class NominationLatestActionRaw(BaseModel):
    actionDate: str | None = None
    text: str | None = Field(default=None, max_length=5000)


class NominationPositionRaw(BaseModel):
    ordinal: int = Field(ge=0)
    introText: str | None = Field(default=None, max_length=5000)
    organization: str | None = Field(default=None, max_length=500)
    positionTitle: str | None = Field(default=None, max_length=1000)
    division: str | None = Field(default=None, max_length=500)
    nomineeCount: int | None = Field(default=None, ge=0)


class NominationDetailRaw(BaseModel):
    citation: Annotated[str, Field(pattern=r"^PN\d{1,5}(-\d{1,3})?$")]
    congress: int
    number: int
    partNumber: Annotated[str, Field(pattern=r"^\d{1,3}$")] = "00"
    description: str | None = Field(default=None, max_length=20_000)
    organization: str | None = Field(default=None, max_length=500)
    receivedDate: str | None = None
    authorityDate: str | None = None
    isPrivileged: bool | None = None
    isList: bool | None = None
    executiveCalendarNumber: str | None = Field(default=None, max_length=20)
    latestAction: NominationLatestActionRaw | None = None
    nominees: list[NominationPositionRaw] = Field(default_factory=list)
    updateDate: str


class NomineeRaw(BaseModel):
    ordinal: int | None = None
    firstName: str | None = Field(default=None, max_length=200)
    middleName: str | None = Field(default=None, max_length=200)
    lastName: str | None = Field(default=None, max_length=200)
    prefix: str | None = Field(default=None, max_length=50)
    suffix: str | None = Field(default=None, max_length=50)
    state: str | None = Field(default=None, max_length=2)
    effectiveDate: str | None = None
    predecessorName: str | None = Field(default=None, max_length=500)


class NominationActionRaw(BaseModel):
    actionCode: str | None = Field(default=None, max_length=20)
    actionDate: str | None = None
    text: Annotated[str, Field(min_length=1, max_length=10_000)]
    type: str | None = Field(default=None, max_length=50)


class NominationPositionRow(BaseModel):
    position: NominationPositionRaw
    # Present only for a single-nominee position; lists keep the count only.
    nominee: NomineeRaw | None = None


class NominationRow(BaseModel):
    # The list's updateDate, which the next run compares against; stored
    # instead of the detail's so a mismatch can't force endless re-fetches.
    listed_update_date: str
    detail: NominationDetailRaw
    positions: list[NominationPositionRow]
    actions: list[NominationActionRaw]


class NominationSnapshot(BaseModel):
    congress: int
    fetched_at: AwareDatetime
    listed_civilian: int = Field(ge=0)
    # Civilian nominations still waiting for detail after this run's cap.
    backlog: int = Field(ge=0)
    # Every civilian citation the complete list named; stored nominations of
    # this Congress outside it (e.g. a parent since partitioned) are removed.
    # None (an older staging file) skips that pruning.
    listed_citations: list[str] | None = None
    nominations: list[NominationRow]


# --- API responses --------------------------------------------------------


class AgencyListItem(BaseModel):
    toptier_code: str
    name: str
    abbreviation: str | None
    branch: Branch
    fiscal_year: int | None
    budgetary_resources: Decimal | None
    obligated: Decimal | None
    outlayed: Decimal | None
    latest_period: int | None
    documents: int


class AgencyListOut(BaseModel):
    loaded: bool
    # Every row's amounts are for this one fiscal year so agencies compare.
    fiscal_year: int | None
    fiscal_year_complete: bool
    available_fiscal_years: list[int]
    total: int
    limit: int
    offset: int
    agencies: list[AgencyListItem]


class BudgetYearOut(BaseModel):
    fiscal_year: int
    budgetary_resources: Decimal | None
    obligated: Decimal | None
    outlayed: Decimal | None
    government_budgetary_resources: Decimal | None
    latest_period: int | None
    complete: bool


class ObligationPeriodOut(BaseModel):
    period: int
    cumulative_obligated: Decimal | None


class SubComponentOut(BaseModel):
    slug: str
    name: str
    obligations: Decimal | None
    outlays: Decimal | None
    budgetary_resources: Decimal | None


class FrAgencyRef(BaseModel):
    id: int
    name: str
    url: str | None


class DocumentListItem(BaseModel):
    document_number: str
    kind: DocumentKind
    subtype: str | None
    title: str
    publication_date: date
    signing_date: date | None
    effective_on: date | None
    executive_order_number: int | None
    citation: str | None
    html_url: str
    agency_names: list[str]


class AgencyDetailOut(BaseModel):
    toptier_code: str
    name: str
    abbreviation: str | None
    branch: Branch
    branch_note: str | None
    mission: str | None
    website: str | None
    congressional_justification_url: str | None
    subtier_agency_count: int | None
    usaspending_url: str | None
    budget_years: list[BudgetYearOut]
    periods_fiscal_year: int | None
    periods: list[ObligationPeriodOut]
    subcomponent_fiscal_year: int | None
    subcomponents: list[SubComponentOut]
    federal_register_agency: FrAgencyRef | None
    federal_register_link_note: str | None
    federal_register_children: list[FrAgencyRef]
    recent_documents: list[DocumentListItem]


class FacetCount(BaseModel):
    value: str
    count: int


class DocumentListOut(BaseModel):
    loaded: bool
    total: int
    limit: int
    offset: int
    kinds: list[FacetCount]
    documents: list[DocumentListItem]


class DocumentDetailOut(DocumentListItem):
    comments_close_on: date | None
    presidential_document_number: str | None
    proclamation_number: str | None
    pdf_url: str | None
    president_name: str | None
    correction_of: str | None
    corrections: list[str]
    docket_ids: list[str]
    regulation_id_numbers: list[str]
    significant: bool | None
    action: str | None
    abstract: str | None
    agencies: list[FrAgencyRef]


class NominationListItem(BaseModel):
    congress: int
    citation: str
    description: str | None
    organization: str | None
    received_date: date | None
    latest_action_date: date | None
    latest_action_text: str | None
    status: NominationStatus
    nominee_count: int


class NominationListOut(BaseModel):
    loaded: bool
    total: int
    limit: int
    offset: int
    statuses: list[FacetCount]
    nominations: list[NominationListItem]


class NomineeOut(BaseModel):
    name: str
    state: str | None
    predecessor_name: str | None
    effective_date: date | None


class NominationPositionOut(BaseModel):
    ordinal: int
    position_title: str | None
    organization: str | None
    division: str | None
    intro_text: str | None
    nominee_count: int | None
    nominee: NomineeOut | None


class NominationActionOut(BaseModel):
    action_date: date | None
    action_code: str | None
    action_type: str | None
    text: str


class NominationDetailOut(NominationListItem):
    number: int
    part_number: str
    authority_date: date | None
    is_privileged: bool | None
    is_list: bool | None
    executive_calendar_number: str | None
    congress_gov_url: str
    positions: list[NominationPositionOut]
    actions: list[NominationActionOut]


class CompilationItem(BaseModel):
    package_id: str
    title: str | None
    doc_class: str | None
    date_issued: date | None
    last_modified: datetime
    govinfo_url: str


class CompilationListOut(BaseModel):
    # False until the first successful GovInfo load (the worker holds the key).
    loaded: bool
    total: int
    limit: int
    offset: int
    checkpoint: datetime | None
    packages: list[CompilationItem]


class SourceCoverage(BaseModel):
    # Error detail stays internal; only the last good load is public.
    source: str
    last_success: datetime | None


class ExecutiveOverviewOut(BaseModel):
    # Reference time for judging each source's freshness.
    generated_at: datetime
    agencies_by_branch: list[FacetCount]
    reference_fiscal_year: int | None
    reference_fiscal_year_complete: bool
    reference_budgetary_resources: Decimal | None
    reference_obligated: Decimal | None
    reference_outlayed: Decimal | None
    fr_agencies: int
    fr_agencies_linked: int
    documents_by_kind: list[FacetCount]
    documents_since: date | None
    nominations_by_status: list[FacetCount]
    nominations_congress: int
    nominations_backlog: int | None
    compilation_packages: int
    compilation_loaded: bool
    sources: list[SourceCoverage]
