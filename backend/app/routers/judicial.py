"""Judicial branch: FJC Article III judges, courts, U.S. Courts vacancy
listings, judicial nominations, GovInfo court-opinion packages and Supreme
Court slip opinions.

Read-only over the tables the Judicial normalizers load. Every list reports
``loaded=False`` until its source has loaded once, so an empty page is never
mistaken for "no records". Court identity comes only from the reviewed manifest
in app/judicial_review.py; nothing here joins records by name.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import Select, and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.config import settings
from app.db import get_db
from app.judicial_review import COURTS, JUDICIAL_NOMINATION_LINKS, TERRITORIAL_DISTRICTS, Court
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
from app.normalize.court_opinions import RETENTION_DAYS
from app.pipelines import (
    congress_nominations,
    fjc_judges,
    govinfo_uscourts,
    supreme_court_opinions,
    uscourts_vacancies,
)
from app.schemas.executive import FacetCount, NominationStatus, SourceCoverage
from app.schemas.judicial import (
    CourtDetailOut,
    CourtKind,
    CourtListItem,
    CourtListOut,
    CourtOpinionItem,
    CourtOpinionListOut,
    CourtOpinionTrendOut,
    CourtRef,
    DailyCount,
    JudgeDetailOut,
    JudgeListItem,
    JudgeListOut,
    JudicialNominationItem,
    JudicialNominationListOut,
    JudicialOverviewOut,
    ServiceOut,
    ServiceStatus,
    SupremeCourtListOut,
    SupremeCourtOpinionOut,
    VacancyKind,
    VacancyListOut,
    VacancyOut,
    VacancyReportOut,
    VacancyReportSummary,
)
from app.services.executive import congress_gov_nomination_url, govinfo_package_url
from app.services.judicial import (
    VACANCY_URLS,
    fjc_judge_url,
    is_stale,
    supreme_court_pdf_url,
)
from app.services.search import match_words
from app.types import MAX_LIST_OFFSET

router = APIRouter(prefix="/api/judicial", tags=["judicial"])

CourtCode = Annotated[str, Path(pattern=r"^[A-Za-z0-9]{2,6}$", description="GovInfo court code")]
CourtFilter = Annotated[str | None, Query(pattern=r"^[A-Za-z0-9]{2,6}$")]
SearchText = Annotated[str | None, Query(min_length=1, max_length=200)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=MAX_LIST_OFFSET)]

SUPREME_COURT_TYPE = "Supreme Court"
JUDICIARY = "the judiciary"
TREND_DAYS = 30
_RECENT_OPINIONS = 10
_SOURCES = (
    fjc_judges.SOURCE_NAME,
    uscourts_vacancies.SOURCE_NAME,
    congress_nominations.SOURCE_NAME,
    govinfo_uscourts.SOURCE_NAME,
    supreme_court_opinions.SOURCE_NAME,
)


def _today() -> date:
    return datetime.now(UTC).date()


def _status(today: date) -> ColumnElement[str]:
    """SQL form of app.services.judicial.service_status."""
    return case(
        (
            or_(
                JudicialService.termination.is_not(None),
                JudicialService.termination_date.is_not(None),
            ),
            "former",
        ),
        (
            and_(
                JudicialService.senior_status_date.is_not(None),
                JudicialService.senior_status_date <= today,
            ),
            "senior",
        ),
        else_="active",
    )


def _latest_service() -> Select:
    """Each judge's most recent FJC service record."""
    latest = (
        select(JudicialService.nid, func.max(JudicialService.sequence).label("sequence"))
        .group_by(JudicialService.nid)
        .subquery()
    )
    return (
        select(JudicialJudge, JudicialService)
        .join(JudicialService, JudicialService.nid == JudicialJudge.nid)
        .join(
            latest,
            and_(latest.c.nid == JudicialService.nid, latest.c.sequence == JudicialService.sequence),
        )
    )


def _court_ref(code: str | None) -> CourtRef | None:
    court = COURTS.get(code) if code else None
    if court is None:
        return None
    return CourtRef(
        code=court.code, name=court.name, kind=court.kind, circuit=court.circuit, state=court.state
    )


def _is_territorial(court: Court) -> bool:
    return court.kind in ("district", "bankruptcy") and court.code[:-1] in TERRITORIAL_DISTRICTS


def _judge_name(judge: JudicialJudge) -> str:
    name = " ".join(part for part in (judge.first_name, judge.middle_name, judge.last_name) if part)
    return f"{name}, {judge.suffix}" if judge.suffix else name


def _judge_item(judge: JudicialJudge, service: JudicialService, status: str) -> JudgeListItem:
    return JudgeListItem(
        nid=judge.nid,
        name=_judge_name(judge),
        birth_year=judge.birth_year,
        death_year=judge.death_year,
        court_name=service.court_name,
        court=_court_ref(service.court_code),
        appointing_president=service.appointing_president,
        commission_date=service.commission_date,
        status=status,  # type: ignore[arg-type]  # one of the _status CASE values
    )


def _chief_years(service: JudicialService) -> list[str]:
    spans = (
        (service.chief_judge_begin, service.chief_judge_end),
        (service.second_chief_judge_begin, service.second_chief_judge_end),
    )
    return [f"{begin}–{end}" if end else f"{begin}–" for begin, end in spans if begin]


def _service_out(service: JudicialService, status: str) -> ServiceOut:
    return ServiceOut(
        sequence=service.sequence,
        court_type=service.court_type,
        court_name=service.court_name,
        court=_court_ref(service.court_code),
        appointment_title=service.appointment_title,
        appointing_president=service.appointing_president,
        appointing_party=service.appointing_party,
        reappointing_president=service.reappointing_president,
        reappointing_party=service.reappointing_party,
        aba_rating=service.aba_rating,
        recess_appointment_date=service.recess_appointment_date,
        nomination_date=service.nomination_date,
        committee_referral_date=service.committee_referral_date,
        hearing_date=service.hearing_date,
        committee_action=service.committee_action,
        committee_action_date=service.committee_action_date,
        senate_vote_type=service.senate_vote_type,
        ayes_nays=service.ayes_nays,
        confirmation_date=service.confirmation_date,
        commission_date=service.commission_date,
        chief_judge_years=_chief_years(service),
        senior_status_date=service.senior_status_date,
        termination=service.termination,
        termination_date=service.termination_date,
        status=status,  # type: ignore[arg-type]  # one of the _status CASE values
    )


def _vacancy_out(vacancy: JudicialVacancy) -> VacancyOut:
    return VacancyOut(
        kind=vacancy.kind,  # type: ignore[arg-type]  # constrained by the reports' kind check
        ordinal=vacancy.ordinal,
        court_index=vacancy.court_index,
        circuit=vacancy.circuit,
        court=_court_ref(vacancy.court_code),
        incumbent=vacancy.incumbent,
        reason=vacancy.reason,
        notice_date=vacancy.notice_date,
        opening_date=vacancy.opening_date,
        opening_date_text=vacancy.opening_date_text,
        nominee=vacancy.nominee,
        nomination_date=vacancy.nomination_date,
        confirmation_date=vacancy.confirmation_date,
        days_pending=vacancy.days_pending,
        weighted=vacancy.weighted,
        adjusted=vacancy.adjusted,
    )


def _report_out(report: JudicialVacancyReport, now: datetime) -> VacancyReportOut:
    kind: VacancyKind = report.kind  # type: ignore[assignment]  # constrained by its check
    return VacancyReportOut(
        kind=kind,
        congress=report.congress,
        as_of=report.as_of,
        stale=is_stale(report.as_of, now),
        published_total=report.published_total,
        nominees_pending=report.nominees_pending,
        source_url=VACANCY_URLS[kind],
    )


def _opinion_item(package: CourtOpinionPackage) -> CourtOpinionItem:
    return CourtOpinionItem(
        package_id=package.package_id,
        court=_court_ref(package.court_code),
        court_code=package.court_code,
        case_number=package.case_number,
        title=package.title,
        date_issued=package.date_issued,
        last_modified=package.last_modified,
        govinfo_url=govinfo_package_url(package.package_id),
    )


def _supreme_out(opinion: SupremeCourtOpinion) -> SupremeCourtOpinionOut:
    return SupremeCourtOpinionOut(
        term=opinion.term,
        r_number=opinion.r_number,
        decided=opinion.decided,
        docket=opinion.docket,
        case_name=opinion.case_name,
        author_code=opinion.author_code,
        citation=opinion.citation,
        pdf_url=supreme_court_pdf_url(opinion.pdf_path),
        holding=opinion.holding,
    )


def _judicial_nominations() -> list[ColumnElement[bool]]:
    return [
        Nomination.congress == settings.congress_number,
        func.lower(Nomination.organization) == JUDICIARY,
    ]


async def _has_rows(db: AsyncSession, model: type) -> bool:
    return bool(await db.scalar(select(exists().select_from(model))))


async def _status_facet(
    db: AsyncSession, query: Select, status: ColumnElement[str]
) -> list[FacetCount]:
    # Group over a subquery so the GROUP BY names a plain column instead of
    # repeating the CASE expression (and its bound date).
    counted = query.add_columns(status.label("service_status")).subquery()
    rows = await db.execute(
        select(counted.c.service_status, func.count())
        .group_by(counted.c.service_status)
        .order_by(func.count().desc(), counted.c.service_status)
    )
    return [FacetCount(value=str(value), count=count) for value, count in rows]


@router.get("/overview", response_model=JudicialOverviewOut)
async def overview(db: AsyncSession = Depends(get_db)) -> JudicialOverviewOut:
    now = datetime.now(UTC)
    status = _status(now.date())
    judges_total = await db.scalar(select(func.count()).select_from(JudicialJudge)) or 0
    sitting = _latest_service().where(status != "former")
    unlinked = await db.scalar(
        select(func.count())
        .select_from(JudicialService)
        .where(
            status != "former",
            JudicialService.court_code.is_(None),
            JudicialService.court_type != SUPREME_COURT_TYPE,
        )
    )
    reports = (
        await db.scalars(select(JudicialVacancyReport).order_by(JudicialVacancyReport.kind))
    ).all()
    nomination_status = await db.execute(
        select(Nomination.status, func.count())
        .where(*_judicial_nominations())
        .group_by(Nomination.status)
        .order_by(func.count().desc(), Nomination.status)
    )
    state = await db.get(ExecutiveSourceState, govinfo_uscourts.SOURCE_NAME)
    term = await db.scalar(select(func.max(SupremeCourtOpinion.term)))
    term_opinions = (
        await db.scalar(
            select(func.count())
            .select_from(SupremeCourtOpinion)
            .where(SupremeCourtOpinion.term == term)
        )
        if term is not None
        else 0
    )
    succeeded = dict(
        (
            await db.execute(
                select(PipelineStatusRow.source, PipelineStatusRow.last_success).where(
                    PipelineStatusRow.source.in_(_SOURCES)
                )
            )
        ).all()
    )
    return JudicialOverviewOut(
        generated_at=now,
        judges_loaded=judges_total > 0,
        judges_total=judges_total,
        sitting_by_status=await _status_facet(db, sitting, status),
        unlinked_sitting_services=unlinked or 0,
        vacancy_reports=[
            VacancyReportSummary(
                kind=report.kind,  # type: ignore[arg-type]  # constrained by its check
                as_of=report.as_of,
                stale=is_stale(report.as_of, now),
                published_total=report.published_total,
            )
            for report in reports
        ],
        nominations_congress=settings.congress_number,
        nominations_by_status=[
            FacetCount(value=str(value), count=count) for value, count in nomination_status
        ],
        opinion_packages=await db.scalar(select(func.count()).select_from(CourtOpinionPackage))
        or 0,
        opinions_checkpoint=state.checkpoint if state else None,
        supreme_court_term=term,
        supreme_court_opinions=term_opinions or 0,
        sources=[SourceCoverage(source=name, last_success=succeeded.get(name)) for name in _SOURCES],
    )


@router.get("/judges", response_model=JudgeListOut)
async def list_judges(
    db: AsyncSession = Depends(get_db),
    q: SearchText = None,
    status: ServiceStatus | None = None,
    court: CourtFilter = None,
    supreme_court: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> JudgeListOut:
    if not await _has_rows(db, JudicialJudge):
        return JudgeListOut(loaded=False, total=0, limit=limit, offset=offset, statuses=[], judges=[])
    status_expr = _status(_today())
    shared: list[ColumnElement[bool]] = []
    if q is not None:
        shared.append(
            match_words(q, JudicialJudge.last_name, JudicialJudge.first_name, JudicialJudge.middle_name)
        )
    if court is not None:
        shared.append(JudicialService.court_code == court)
    if supreme_court:
        shared.append(JudicialService.court_type == SUPREME_COURT_TYPE)
    base = _latest_service().where(*shared)
    filtered = base.where(status_expr == status) if status is not None else base
    rows = await db.execute(
        filtered.add_columns(status_expr)
        .order_by(JudicialJudge.last_name, JudicialJudge.first_name, JudicialJudge.nid)
        .limit(limit)
        .offset(offset)
    )
    total = await db.scalar(select(func.count()).select_from(filtered.subquery()))
    return JudgeListOut(
        loaded=True,
        total=total or 0,
        limit=limit,
        offset=offset,
        statuses=await _status_facet(db, base, status_expr),
        judges=[_judge_item(judge, service, value) for judge, service, value in rows],
    )


@router.get("/judges/{nid}", response_model=JudgeDetailOut)
async def judge_detail(
    nid: Annotated[int, Path(ge=1, le=2_147_483_647)],
    db: AsyncSession = Depends(get_db),
) -> JudgeDetailOut:
    judge = await db.get(JudicialJudge, nid)
    if judge is None:
        raise HTTPException(status_code=404, detail="judge not found")
    status_expr = _status(_today())
    services = await db.execute(
        select(JudicialService, status_expr)
        .where(JudicialService.nid == nid)
        .order_by(JudicialService.sequence)
    )
    return JudgeDetailOut(
        nid=judge.nid,
        name=_judge_name(judge),
        birth_year=judge.birth_year,
        birth_year_approximate=judge.birth_year_approximate,
        death_year=judge.death_year,
        fjc_url=fjc_judge_url(judge.nid),
        services=[_service_out(service, value) for service, value in services],
    )


async def _counts_by_court(db: AsyncSession, query: Select) -> dict[tuple[str, str], int]:
    return {(code, key): count for code, key, count in await db.execute(query)}


@router.get("/courts", response_model=CourtListOut)
async def list_courts(
    db: AsyncSession = Depends(get_db),
    kind: CourtKind | None = None,
) -> CourtListOut:
    status_expr = _status(_today())
    sitting = (
        select(JudicialService.court_code, status_expr.label("service_status"))
        .where(JudicialService.court_code.is_not(None), status_expr != "former")
        .subquery()
    )
    judges = await _counts_by_court(
        db,
        select(sitting.c.court_code, sitting.c.service_status, func.count()).group_by(
            sitting.c.court_code, sitting.c.service_status
        ),
    )
    vacancies = await _counts_by_court(
        db,
        select(JudicialVacancy.court_code, JudicialVacancy.kind, func.count())
        .where(JudicialVacancy.court_code.is_not(None))
        .group_by(JudicialVacancy.court_code, JudicialVacancy.kind),
    )
    packages = dict(
        (
            await db.execute(
                select(CourtOpinionPackage.court_code, func.count()).group_by(
                    CourtOpinionPackage.court_code
                )
            )
        ).all()
    )
    state = await db.get(ExecutiveSourceState, govinfo_uscourts.SOURCE_NAME)
    courts = [
        court
        for court in COURTS.values()
        if kind is None or court.kind == kind
    ]
    return CourtListOut(
        judges_loaded=await _has_rows(db, JudicialJudge),
        vacancies_loaded=await _has_rows(db, JudicialVacancyReport),
        opinions_loaded=bool(state and state.checkpoint),
        courts=[
            CourtListItem(
                code=court.code,
                name=court.name,
                kind=court.kind,
                circuit=court.circuit,
                state=court.state,
                active_judges=judges.get((court.code, "active"), 0),
                senior_judges=judges.get((court.code, "senior"), 0),
                current_vacancies=vacancies.get((court.code, "current"), 0),
                future_vacancies=vacancies.get((court.code, "future"), 0),
                emergencies=vacancies.get((court.code, "emergency"), 0),
                opinion_packages=packages.get(court.code, 0),
                territorial=_is_territorial(court),
            )
            for court in sorted(courts, key=lambda c: (c.kind, c.name))
        ],
    )


@router.get("/courts/{code}", response_model=CourtDetailOut)
async def court_detail(code: CourtCode, db: AsyncSession = Depends(get_db)) -> CourtDetailOut:
    court = COURTS.get(code)
    ref = _court_ref(code)
    if court is None or ref is None:
        raise HTTPException(status_code=404, detail="court not found")
    status_expr = _status(_today())
    judges = await db.execute(
        select(JudicialJudge, JudicialService, status_expr)
        .join(JudicialService, JudicialService.nid == JudicialJudge.nid)
        .where(JudicialService.court_code == code, status_expr != "former")
        .order_by(status_expr, JudicialService.commission_date, JudicialJudge.nid)
    )
    vacancies = await db.scalars(
        select(JudicialVacancy)
        .where(JudicialVacancy.court_code == code)
        .order_by(JudicialVacancy.kind, JudicialVacancy.ordinal)
    )
    opinions = await db.scalars(
        select(CourtOpinionPackage)
        .where(CourtOpinionPackage.court_code == code)
        .order_by(
            CourtOpinionPackage.date_issued.desc().nulls_last(),
            CourtOpinionPackage.package_id.desc(),
        )
        .limit(_RECENT_OPINIONS)
    )
    return CourtDetailOut(
        court=ref,
        territorial=_is_territorial(court),
        judges_loaded=await _has_rows(db, JudicialJudge),
        judges=[_judge_item(judge, service, value) for judge, service, value in judges],
        vacancies=[_vacancy_out(vacancy) for vacancy in vacancies],
        recent_opinions=[_opinion_item(package) for package in opinions],
    )


@router.get("/vacancies", response_model=VacancyListOut)
async def list_vacancies(
    db: AsyncSession = Depends(get_db),
    kind: VacancyKind = "current",
) -> VacancyListOut:
    report = await db.get(JudicialVacancyReport, kind)
    if report is None:
        return VacancyListOut(loaded=False, report=None, total=0, vacancies=[])
    vacancies = (
        await db.scalars(
            select(JudicialVacancy)
            .where(JudicialVacancy.kind == kind)
            .order_by(JudicialVacancy.ordinal)
        )
    ).all()
    return VacancyListOut(
        loaded=True,
        report=_report_out(report, datetime.now(UTC)),
        total=len(vacancies),
        vacancies=[_vacancy_out(vacancy) for vacancy in vacancies],
    )


@router.get("/nominations", response_model=JudicialNominationListOut)
async def list_nominations(
    db: AsyncSession = Depends(get_db),
    status: NominationStatus | None = None,
    q: SearchText = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> JudicialNominationListOut:
    congress = settings.congress_number
    loaded = await db.scalar(select(exists().where(Nomination.congress == congress)))
    if not loaded:
        return JudicialNominationListOut(
            loaded=False, congress=congress, total=0, limit=limit, offset=offset,
            statuses=[], nominations=[],
        )
    shared = _judicial_nominations()
    if q is not None:
        shared.append(match_words(q, Nomination.citation, Nomination.description))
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
    statuses = await db.execute(
        select(Nomination.status, func.count())
        .where(*shared)
        .group_by(Nomination.status)
        .order_by(func.count().desc(), Nomination.status)
    )
    links = {
        (nomination.congress, nomination.citation): JUDICIAL_NOMINATION_LINKS[
            (nomination.congress, nomination.citation)
        ][:2]
        for nomination in nominations
        if (nomination.congress, nomination.citation) in JUDICIAL_NOMINATION_LINKS
    }
    commissions: dict[tuple[int, int], date | None] = {}
    if links:
        rows = await db.execute(
            select(JudicialService.nid, JudicialService.sequence, JudicialService.commission_date)
            .where(
                or_(
                    *(
                        and_(JudicialService.nid == nid, JudicialService.sequence == sequence)
                        for nid, sequence in links.values()
                    )
                )
            )
        )
        commissions = {(nid, sequence): commission for nid, sequence, commission in rows}
    items: list[JudicialNominationItem] = []
    for nomination in nominations:
        link = links.get((nomination.congress, nomination.citation))
        # A reviewed link whose FJC record is not loaded is shown unlinked.
        linked = link if link is not None and link in commissions else None
        items.append(
            JudicialNominationItem(
                congress=nomination.congress,
                citation=nomination.citation,
                description=nomination.description,
                received_date=nomination.received_date,
                latest_action_date=nomination.latest_action_date,
                latest_action_text=nomination.latest_action_text,
                status=nomination.status,  # type: ignore[arg-type]  # constrained by ck_nominations_status
                congress_gov_url=congress_gov_nomination_url(nomination.congress, nomination.number),
                fjc_nid=linked[0] if linked else None,
                fjc_sequence=linked[1] if linked else None,
                fjc_commission_date=commissions[linked] if linked else None,
            )
        )
    return JudicialNominationListOut(
        loaded=True,
        congress=congress,
        total=total or 0,
        limit=limit,
        offset=offset,
        statuses=[FacetCount(value=str(value), count=count) for value, count in statuses],
        nominations=items,
    )


def _codes_of_kind(kind: CourtKind) -> list[str]:
    return [court.code for court in COURTS.values() if court.kind == kind]


@router.get("/opinions", response_model=CourtOpinionListOut)
async def list_opinions(
    db: AsyncSession = Depends(get_db),
    q: SearchText = None,
    court: CourtFilter = None,
    kind: CourtKind | None = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> CourtOpinionListOut:
    state = await db.get(ExecutiveSourceState, govinfo_uscourts.SOURCE_NAME)
    checkpoint = state.checkpoint if state else None
    shared: list[ColumnElement[bool]] = []
    if q is not None:
        shared.append(match_words(q, CourtOpinionPackage.title, CourtOpinionPackage.case_number))
    if court is not None:
        shared.append(CourtOpinionPackage.court_code == court)
    filters = (
        [*shared, CourtOpinionPackage.court_code.in_(_codes_of_kind(kind))]
        if kind is not None
        else shared
    )
    packages = (
        await db.scalars(
            select(CourtOpinionPackage)
            .where(*filters)
            .order_by(
                CourtOpinionPackage.date_issued.desc().nulls_last(),
                CourtOpinionPackage.package_id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()
    total = await db.scalar(select(func.count()).select_from(CourtOpinionPackage).where(*filters))
    by_code = await db.execute(
        select(CourtOpinionPackage.court_code, func.count())
        .where(*shared)
        .group_by(CourtOpinionPackage.court_code)
    )
    kinds: dict[str, int] = {}
    for code, count in by_code:
        ref = COURTS.get(code)
        key = ref.kind if ref is not None else "unlisted"
        kinds[key] = kinds.get(key, 0) + count
    return CourtOpinionListOut(
        loaded=checkpoint is not None,
        checkpoint=checkpoint,
        backlog_days=state.backlog if state else None,
        retention_days=RETENTION_DAYS,
        total=total or 0,
        limit=limit,
        offset=offset,
        court_kinds=[
            FacetCount(value=key, count=count)
            for key, count in sorted(kinds.items(), key=lambda item: (-item[1], item[0]))
        ],
        packages=[_opinion_item(package) for package in packages],
    )


@router.get("/opinions/trends", response_model=CourtOpinionTrendOut)
async def opinion_trends(
    db: AsyncSession = Depends(get_db),
    days: Annotated[int, Query(ge=7, le=TREND_DAYS)] = TREND_DAYS,
) -> CourtOpinionTrendOut:
    state = await db.get(ExecutiveSourceState, govinfo_uscourts.SOURCE_NAME)
    today = _today()
    since = today - timedelta(days=days - 1)
    counts = dict(
        (
            await db.execute(
                select(CourtOpinionPackage.date_issued, func.count())
                .where(
                    CourtOpinionPackage.date_issued >= since,
                    CourtOpinionPackage.date_issued <= today,
                )
                .group_by(CourtOpinionPackage.date_issued)
            )
        ).all()
    )
    window = [since + timedelta(days=offset) for offset in range(days)]
    return CourtOpinionTrendOut(
        loaded=bool(state and state.checkpoint),
        unit="case packages by date issued",
        since=since,
        days=[DailyCount(day=day, count=counts.get(day, 0)) for day in window],
    )


@router.get("/supreme-court", response_model=SupremeCourtListOut)
async def supreme_court(
    db: AsyncSession = Depends(get_db),
    term: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> SupremeCourtListOut:
    terms = list(
        (
            await db.scalars(
                select(SupremeCourtOpinion.term).distinct().order_by(SupremeCourtOpinion.term.desc())
            )
        ).all()
    )
    if not terms:
        return SupremeCourtListOut(loaded=False, term=None, terms=[], opinions=[])
    if term is not None and term not in terms:
        raise HTTPException(status_code=404, detail="no slip opinions loaded for that term")
    selected = term if term is not None else terms[0]
    opinions = (
        await db.scalars(
            select(SupremeCourtOpinion)
            .where(SupremeCourtOpinion.term == selected)
            .order_by(SupremeCourtOpinion.r_number.desc())
        )
    ).all()
    return SupremeCourtListOut(
        loaded=True,
        term=selected,
        terms=terms,
        opinions=[_supreme_out(opinion) for opinion in opinions],
    )
