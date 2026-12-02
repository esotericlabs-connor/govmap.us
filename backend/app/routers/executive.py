"""Executive branch: agencies and spending, Federal Register documents,
civilian nominations, and the Compilation of Presidential Documents.

Read-only over the tables the Executive normalizers load. Every list reports
``loaded=False`` until its source has loaded once, so an empty page is never
mistaken for "no records". Leadership rosters are not served here: no
official machine-readable source covers them yet (see the About page).
"""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import Select, and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.config import settings
from app.db import get_db
from app.models.executive import (
    Agency,
    AgencyBudgetYear,
    AgencyObligationPeriod,
    AgencySubcomponent,
    ExecutiveSourceState,
    FederalRegisterAgency,
    FederalRegisterDocument,
    FederalRegisterDocumentAgency,
    GovInfoPackage,
    Nomination,
    NominationAction,
    NominationPosition,
)
from app.models.pipeline_status import PipelineStatusRow
from app.pipelines import (
    congress_nominations,
    federal_register,
    govinfo_presidential,
    usaspending_agencies,
)
from app.schemas.executive import (
    AgencyDetailOut,
    AgencyListItem,
    AgencyListOut,
    Branch,
    BudgetYearOut,
    CompilationItem,
    CompilationListOut,
    DocumentDetailOut,
    DocumentKind,
    DocumentListItem,
    DocumentListOut,
    ExecutiveOverviewOut,
    FacetCount,
    FrAgencyRef,
    NominationActionOut,
    NominationDetailOut,
    NominationListItem,
    NominationListOut,
    NominationPositionOut,
    NominationStatus,
    NomineeOut,
    ObligationPeriodOut,
    SourceCoverage,
    SubComponentOut,
)
from app.services.executive import (
    congress_gov_nomination_url,
    govinfo_package_url,
    is_complete,
    usaspending_agency_url,
)
from app.services.search import match_words
from app.types import MAX_LIST_OFFSET

router = APIRouter(prefix="/api/executive", tags=["executive"])

ToptierCodePath = Annotated[str, Path(pattern=r"^\d{3,4}$", description="USAspending toptier code")]
DocumentNumberPath = Annotated[
    str, Path(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9-]+$")
]
CitationPath = Annotated[str, Path(pattern=r"^PN\d{1,5}(-\d{1,3})?$", description="e.g. PN12-3")]
SearchText = Annotated[str | None, Query(min_length=1, max_length=200)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=MAX_LIST_OFFSET)]

_SOURCES = (
    usaspending_agencies.SOURCE_NAME,
    federal_register.SOURCE_NAME,
    govinfo_presidential.SOURCE_NAME,
    congress_nominations.SOURCE_NAME,
)
_RECENT_DOCUMENTS = 10


async def _facet(db: AsyncSession, column: ColumnElement, *filters: ColumnElement[bool]) -> list[FacetCount]:
    rows = await db.execute(
        select(column, func.count()).where(*filters).group_by(column).order_by(func.count().desc(), column)
    )
    return [FacetCount(value=str(value), count=count) for value, count in rows]


async def _has_rows(db: AsyncSession, model: type) -> bool:
    return bool(await db.scalar(select(exists().select_from(model))))


async def _reference_fiscal_year(db: AsyncSession) -> int | None:
    """The latest fiscal year any agency has reported in full, else the latest
    year reported at all."""
    complete = await db.scalar(
        select(func.max(AgencyBudgetYear.fiscal_year)).where(AgencyBudgetYear.latest_period == 12)
    )
    if complete is not None:
        return complete
    return await db.scalar(select(func.max(AgencyBudgetYear.fiscal_year)))


def _document_counts() -> Select:
    """FR documents per toptier agency, through the reviewed FR link only."""
    return (
        select(
            FederalRegisterAgency.toptier_code.label("toptier_code"),
            func.count(FederalRegisterDocumentAgency.document_number).label("documents"),
        )
        .join(
            FederalRegisterDocumentAgency,
            FederalRegisterDocumentAgency.agency_id == FederalRegisterAgency.id,
        )
        .where(FederalRegisterAgency.toptier_code.is_not(None))
        .group_by(FederalRegisterAgency.toptier_code)
    )


def _document_item(document: FederalRegisterDocument) -> DocumentListItem:
    return DocumentListItem(
        document_number=document.document_number,
        kind=document.kind,  # type: ignore[arg-type]  # constrained by ck_federal_register_documents_kind
        subtype=document.subtype,
        title=document.title,
        publication_date=document.publication_date,
        signing_date=document.signing_date,
        effective_on=document.effective_on,
        executive_order_number=document.executive_order_number,
        citation=document.citation,
        html_url=document.html_url,
        agency_names=list(document.agency_names),
    )


def _fr_ref(agency: FederalRegisterAgency) -> FrAgencyRef:
    return FrAgencyRef(id=agency.id, name=agency.name, url=agency.url)


@router.get("/overview", response_model=ExecutiveOverviewOut)
async def overview(db: AsyncSession = Depends(get_db)) -> ExecutiveOverviewOut:
    fiscal_year = await _reference_fiscal_year(db)
    totals = (
        await db.execute(
            select(
                func.sum(AgencyBudgetYear.budgetary_resources),
                func.sum(AgencyBudgetYear.obligated),
                func.sum(AgencyBudgetYear.outlayed),
                func.max(AgencyBudgetYear.latest_period),
            ).where(AgencyBudgetYear.fiscal_year == fiscal_year)
        )
    ).one()
    fr_agencies, fr_linked = (
        await db.execute(
            select(func.count(), func.count(FederalRegisterAgency.toptier_code)).select_from(
                FederalRegisterAgency
            )
        )
    ).one()
    states = {
        state.source: state for state in (await db.scalars(select(ExecutiveSourceState))).all()
    }
    nomination_state = states.get(congress_nominations.SOURCE_NAME)
    compilation_state = states.get(govinfo_presidential.SOURCE_NAME)
    succeeded = dict(
        (
            await db.execute(
                select(PipelineStatusRow.source, PipelineStatusRow.last_success).where(
                    PipelineStatusRow.source.in_(_SOURCES)
                )
            )
        ).all()
    )
    return ExecutiveOverviewOut(
        generated_at=datetime.now(UTC),
        agencies_by_branch=await _facet(db, Agency.branch),
        reference_fiscal_year=fiscal_year,
        reference_fiscal_year_complete=is_complete(totals[3]),
        reference_budgetary_resources=totals[0],
        reference_obligated=totals[1],
        reference_outlayed=totals[2],
        fr_agencies=fr_agencies,
        fr_agencies_linked=fr_linked,
        documents_by_kind=await _facet(db, FederalRegisterDocument.kind),
        documents_since=await db.scalar(select(func.min(FederalRegisterDocument.publication_date))),
        nominations_by_status=await _facet(
            db, Nomination.status, Nomination.congress == settings.congress_number
        ),
        nominations_congress=settings.congress_number,
        nominations_backlog=nomination_state.backlog if nomination_state else None,
        compilation_packages=await db.scalar(select(func.count()).select_from(GovInfoPackage)) or 0,
        compilation_loaded=bool(compilation_state and compilation_state.checkpoint),
        sources=[SourceCoverage(source=name, last_success=succeeded.get(name)) for name in _SOURCES],
    )


@router.get("/agencies", response_model=AgencyListOut)
async def list_agencies(
    db: AsyncSession = Depends(get_db),
    q: SearchText = None,
    branch: Branch | None = None,
    fiscal_year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
    sort: Literal["resources", "name"] = "resources",
    limit: Limit = 50,
    offset: Offset = 0,
) -> AgencyListOut:
    if not await _has_rows(db, Agency):
        return AgencyListOut(
            loaded=False,
            fiscal_year=None,
            fiscal_year_complete=False,
            available_fiscal_years=[],
            total=0,
            limit=limit,
            offset=offset,
            agencies=[],
        )
    available = list(
        (
            await db.scalars(
                select(AgencyBudgetYear.fiscal_year)
                .distinct()
                .order_by(AgencyBudgetYear.fiscal_year.desc())
            )
        ).all()
    )
    if fiscal_year is not None and fiscal_year not in available:
        raise HTTPException(status_code=404, detail="no agency reported that fiscal year")
    year = fiscal_year if fiscal_year is not None else await _reference_fiscal_year(db)

    filters: list[ColumnElement[bool]] = []
    if branch is not None:
        filters.append(Agency.branch == branch)
    if q is not None:
        filters.append(match_words(q, Agency.name, Agency.abbreviation))
    counts = _document_counts().subquery()
    order = (
        [AgencyBudgetYear.budgetary_resources.desc().nulls_last(), Agency.name]
        if sort == "resources"
        else [Agency.name]
    )
    rows = await db.execute(
        select(Agency, AgencyBudgetYear, func.coalesce(counts.c.documents, 0))
        .outerjoin(
            AgencyBudgetYear,
            and_(
                AgencyBudgetYear.toptier_code == Agency.toptier_code,
                AgencyBudgetYear.fiscal_year == year,
            ),
        )
        .outerjoin(counts, counts.c.toptier_code == Agency.toptier_code)
        .where(*filters)
        .order_by(*order, Agency.toptier_code)
        .limit(limit)
        .offset(offset)
    )
    total = await db.scalar(select(func.count()).select_from(Agency).where(*filters))
    latest_period = await db.scalar(
        select(func.max(AgencyBudgetYear.latest_period)).where(AgencyBudgetYear.fiscal_year == year)
    )
    return AgencyListOut(
        loaded=True,
        fiscal_year=year,
        fiscal_year_complete=is_complete(latest_period),
        available_fiscal_years=available,
        total=total or 0,
        limit=limit,
        offset=offset,
        agencies=[
            AgencyListItem(
                toptier_code=agency.toptier_code,
                name=agency.name,
                abbreviation=agency.abbreviation,
                branch=agency.branch,  # type: ignore[arg-type]  # constrained by ck_agencies_branch
                fiscal_year=budget.fiscal_year if budget else None,
                budgetary_resources=budget.budgetary_resources if budget else None,
                obligated=budget.obligated if budget else None,
                outlayed=budget.outlayed if budget else None,
                latest_period=budget.latest_period if budget else None,
                documents=documents,
            )
            for agency, budget, documents in rows
        ],
    )


@router.get("/agencies/{code}", response_model=AgencyDetailOut)
async def agency_detail(code: ToptierCodePath, db: AsyncSession = Depends(get_db)) -> AgencyDetailOut:
    agency = await db.get(Agency, code)
    if agency is None:
        raise HTTPException(status_code=404, detail="agency not found")
    years = (
        await db.scalars(
            select(AgencyBudgetYear)
            .where(AgencyBudgetYear.toptier_code == code)
            .order_by(AgencyBudgetYear.fiscal_year.desc())
        )
    ).all()
    periods_year = await db.scalar(
        select(func.max(AgencyObligationPeriod.fiscal_year)).where(
            AgencyObligationPeriod.toptier_code == code
        )
    )
    periods = (
        await db.scalars(
            select(AgencyObligationPeriod)
            .where(
                AgencyObligationPeriod.toptier_code == code,
                AgencyObligationPeriod.fiscal_year == periods_year,
            )
            .order_by(AgencyObligationPeriod.period)
        )
    ).all()
    subcomponent_year = await db.scalar(
        select(func.max(AgencySubcomponent.fiscal_year)).where(AgencySubcomponent.toptier_code == code)
    )
    subcomponents = (
        await db.scalars(
            select(AgencySubcomponent)
            .where(
                AgencySubcomponent.toptier_code == code,
                AgencySubcomponent.fiscal_year == subcomponent_year,
            )
            .order_by(AgencySubcomponent.budgetary_resources.desc().nulls_last(), AgencySubcomponent.name)
        )
    ).all()
    fr_agency = await db.scalar(
        select(FederalRegisterAgency).where(FederalRegisterAgency.toptier_code == code)
    )
    children: list[FederalRegisterAgency] = []
    documents: list[FederalRegisterDocument] = []
    if fr_agency is not None:
        children = list(
            (
                await db.scalars(
                    select(FederalRegisterAgency)
                    .where(FederalRegisterAgency.parent_id == fr_agency.id)
                    .order_by(FederalRegisterAgency.name)
                )
            ).all()
        )
        documents = list(
            (
                await db.scalars(
                    select(FederalRegisterDocument)
                    .join(
                        FederalRegisterDocumentAgency,
                        FederalRegisterDocumentAgency.document_number
                        == FederalRegisterDocument.document_number,
                    )
                    .where(FederalRegisterDocumentAgency.agency_id == fr_agency.id)
                    .order_by(
                        FederalRegisterDocument.publication_date.desc(),
                        FederalRegisterDocument.document_number.desc(),
                    )
                    .limit(_RECENT_DOCUMENTS)
                )
            ).all()
        )
    return AgencyDetailOut(
        toptier_code=agency.toptier_code,
        name=agency.name,
        abbreviation=agency.abbreviation,
        branch=agency.branch,  # type: ignore[arg-type]  # constrained by ck_agencies_branch
        branch_note=agency.branch_note,
        mission=agency.mission,
        website=agency.website,
        congressional_justification_url=agency.congressional_justification_url,
        subtier_agency_count=agency.subtier_agency_count,
        usaspending_url=usaspending_agency_url(agency.slug),
        budget_years=[
            BudgetYearOut(
                fiscal_year=year.fiscal_year,
                budgetary_resources=year.budgetary_resources,
                obligated=year.obligated,
                outlayed=year.outlayed,
                government_budgetary_resources=year.government_budgetary_resources,
                latest_period=year.latest_period,
                complete=is_complete(year.latest_period),
            )
            for year in years
        ],
        periods_fiscal_year=periods_year,
        periods=[
            ObligationPeriodOut(period=row.period, cumulative_obligated=row.cumulative_obligated)
            for row in periods
        ],
        subcomponent_fiscal_year=subcomponent_year,
        subcomponents=[
            SubComponentOut(
                slug=row.slug,
                name=row.name,
                obligations=row.obligations,
                outlays=row.outlays,
                budgetary_resources=row.budgetary_resources,
            )
            for row in subcomponents
        ],
        federal_register_agency=_fr_ref(fr_agency) if fr_agency else None,
        federal_register_link_note=fr_agency.link_note if fr_agency else None,
        federal_register_children=[_fr_ref(child) for child in children],
        recent_documents=[_document_item(document) for document in documents],
    )


@router.get("/documents", response_model=DocumentListOut)
async def list_documents(
    db: AsyncSession = Depends(get_db),
    kind: DocumentKind | None = None,
    agency_id: Annotated[int | None, Query(ge=1, le=1_000_000)] = None,
    q: SearchText = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> DocumentListOut:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must not exceed date_to")
    if not await _has_rows(db, FederalRegisterDocument):
        return DocumentListOut(loaded=False, total=0, limit=limit, offset=offset, kinds=[], documents=[])

    shared: list[ColumnElement[bool]] = []
    if agency_id is not None:
        shared.append(
            exists().where(
                FederalRegisterDocumentAgency.document_number == FederalRegisterDocument.document_number,
                FederalRegisterDocumentAgency.agency_id == agency_id,
            )
        )
    if q is not None:
        shared.append(
            match_words(q, FederalRegisterDocument.title, FederalRegisterDocument.document_number)
        )
    if date_from is not None:
        shared.append(FederalRegisterDocument.publication_date >= date_from)
    if date_to is not None:
        shared.append(FederalRegisterDocument.publication_date <= date_to)
    filters = [*shared, FederalRegisterDocument.kind == kind] if kind is not None else shared

    documents = (
        await db.scalars(
            select(FederalRegisterDocument)
            .where(*filters)
            .order_by(
                FederalRegisterDocument.publication_date.desc(),
                FederalRegisterDocument.document_number.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()
    total = await db.scalar(select(func.count()).select_from(FederalRegisterDocument).where(*filters))
    return DocumentListOut(
        loaded=True,
        total=total or 0,
        limit=limit,
        offset=offset,
        # Kind counts ignore the kind filter so every option shows its size.
        kinds=await _facet(db, FederalRegisterDocument.kind, *shared),
        documents=[_document_item(document) for document in documents],
    )


@router.get("/documents/{number}", response_model=DocumentDetailOut)
async def document_detail(number: DocumentNumberPath, db: AsyncSession = Depends(get_db)) -> DocumentDetailOut:
    document = await db.get(FederalRegisterDocument, number)
    if document is None:
        raise HTTPException(status_code=404, detail="document not found")
    agencies = (
        await db.scalars(
            select(FederalRegisterAgency)
            .join(
                FederalRegisterDocumentAgency,
                FederalRegisterDocumentAgency.agency_id == FederalRegisterAgency.id,
            )
            .where(FederalRegisterDocumentAgency.document_number == number)
            .order_by(FederalRegisterAgency.name)
        )
    ).all()
    corrections = (
        await db.scalars(
            select(FederalRegisterDocument.document_number)
            .where(FederalRegisterDocument.correction_of == number)
            .order_by(FederalRegisterDocument.publication_date, FederalRegisterDocument.document_number)
        )
    ).all()
    return DocumentDetailOut(
        **_document_item(document).model_dump(),
        comments_close_on=document.comments_close_on,
        presidential_document_number=document.presidential_document_number,
        proclamation_number=document.proclamation_number,
        pdf_url=document.pdf_url,
        president_name=document.president_name,
        correction_of=document.correction_of,
        corrections=list(corrections),
        docket_ids=list(document.docket_ids),
        regulation_id_numbers=list(document.regulation_id_numbers),
        significant=document.significant,
        action=document.action,
        abstract=document.abstract,
        agencies=[_fr_ref(agency) for agency in agencies],
    )


def _nomination_item(nomination: Nomination) -> NominationListItem:
    return NominationListItem(
        congress=nomination.congress,
        citation=nomination.citation,
        description=nomination.description,
        organization=nomination.organization,
        received_date=nomination.received_date,
        latest_action_date=nomination.latest_action_date,
        latest_action_text=nomination.latest_action_text,
        status=nomination.status,  # type: ignore[arg-type]  # constrained by ck_nominations_status
        nominee_count=nomination.nominee_count,
    )


@router.get("/nominations", response_model=NominationListOut)
async def list_nominations(
    db: AsyncSession = Depends(get_db),
    status: NominationStatus | None = None,
    q: SearchText = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> NominationListOut:
    current = Nomination.congress == settings.congress_number
    if not await db.scalar(select(exists().where(current))):
        return NominationListOut(loaded=False, total=0, limit=limit, offset=offset, statuses=[], nominations=[])

    shared: list[ColumnElement[bool]] = [current]
    if q is not None:
        shared.append(
            match_words(q, Nomination.citation, Nomination.description, Nomination.organization)
        )
    filters = [*shared, Nomination.status == status] if status is not None else shared
    nominations = (
        await db.scalars(
            select(Nomination)
            .where(*filters)
            .order_by(
                Nomination.received_date.desc().nulls_last(),
                Nomination.number.desc(),
                Nomination.part_number,
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()
    total = await db.scalar(select(func.count()).select_from(Nomination).where(*filters))
    return NominationListOut(
        loaded=True,
        total=total or 0,
        limit=limit,
        offset=offset,
        statuses=await _facet(db, Nomination.status, *shared),
        nominations=[_nomination_item(nomination) for nomination in nominations],
    )


@router.get("/nominations/{congress}/{citation}", response_model=NominationDetailOut)
async def nomination_detail(
    congress: Annotated[int, Path(ge=1, le=200)],
    citation: CitationPath,
    db: AsyncSession = Depends(get_db),
) -> NominationDetailOut:
    nomination = await db.scalar(
        select(Nomination).where(Nomination.congress == congress, Nomination.citation == citation)
    )
    if nomination is None:
        raise HTTPException(status_code=404, detail="nomination not found")
    key = (
        NominationPosition.congress == congress,
        NominationPosition.number == nomination.number,
        NominationPosition.part_number == nomination.part_number,
    )
    positions = (
        await db.scalars(select(NominationPosition).where(*key).order_by(NominationPosition.ordinal))
    ).all()
    actions = (
        await db.scalars(
            select(NominationAction)
            .where(
                NominationAction.congress == congress,
                NominationAction.number == nomination.number,
                NominationAction.part_number == nomination.part_number,
            )
            .order_by(NominationAction.seq)
        )
    ).all()
    return NominationDetailOut(
        **_nomination_item(nomination).model_dump(),
        number=nomination.number,
        part_number=nomination.part_number,
        authority_date=nomination.authority_date,
        is_privileged=nomination.is_privileged,
        is_list=nomination.is_list,
        executive_calendar_number=nomination.executive_calendar_number,
        congress_gov_url=congress_gov_nomination_url(congress, nomination.number),
        positions=[
            NominationPositionOut(
                ordinal=position.ordinal,
                position_title=position.position_title,
                organization=position.organization,
                division=position.division,
                intro_text=position.intro_text,
                nominee_count=position.nominee_count,
                nominee=(
                    NomineeOut(
                        name=position.nominee_name,
                        state=position.nominee_state,
                        predecessor_name=position.predecessor_name,
                        effective_date=position.effective_date,
                    )
                    if position.nominee_name
                    else None
                ),
            )
            for position in positions
        ],
        actions=[
            NominationActionOut(
                action_date=action.action_date,
                action_code=action.action_code,
                action_type=action.action_type,
                text=action.text,
            )
            for action in actions
        ],
    )


@router.get("/presidential-compilation", response_model=CompilationListOut)
async def presidential_compilation(
    db: AsyncSession = Depends(get_db),
    limit: Limit = 25,
    offset: Offset = 0,
) -> CompilationListOut:
    state = await db.get(ExecutiveSourceState, govinfo_presidential.SOURCE_NAME)
    checkpoint = state.checkpoint if state else None
    in_collection = GovInfoPackage.collection == govinfo_presidential.COLLECTION
    packages = (
        await db.scalars(
            select(GovInfoPackage)
            .where(in_collection)
            .order_by(GovInfoPackage.date_issued.desc().nulls_last(), GovInfoPackage.package_id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    total = await db.scalar(select(func.count()).select_from(GovInfoPackage).where(in_collection))
    return CompilationListOut(
        loaded=checkpoint is not None,
        total=total or 0,
        limit=limit,
        offset=offset,
        checkpoint=checkpoint,
        packages=[
            CompilationItem(
                package_id=package.package_id,
                title=package.title,
                doc_class=package.doc_class,
                date_issued=package.date_issued,
                last_modified=package.last_modified,
                govinfo_url=govinfo_package_url(package.package_id),
            )
            for package in packages
        ],
    )
