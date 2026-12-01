"""Reconciled GovTrack accountability records. Only published cases are ever
returned; withheld records are counted in coverage, never shown."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.accountability import (
    AccountabilityIntake,
    AccountabilityReconciliation,
    AccountabilityRecord,
)
from app.pipelines.govtrack_misconduct import SOURCE_REVISION, SOURCE_UPDATED_AT
from app.schemas.accountability import (
    AccountabilityCaseListOut,
    AccountabilityCoverageOut,
    AccountabilityFacetsOut,
    FacetCount,
    OutcomeTag,
    SourceStatus,
    TopicTag,
)
from app.services.accountability_cases import (
    case_select,
    is_reconciled,
    published_filter,
    serialize_case,
)
from app.types import MAX_LIST_OFFSET

router = APIRouter(prefix="/api/accountability", tags=["accountability"])

Year = Annotated[int | None, Query(ge=1789, le=2100)]


@router.get("/coverage", response_model=AccountabilityCoverageOut)
async def coverage(db: AsyncSession = Depends(get_db)) -> AccountabilityCoverageOut:
    # The raw intake JSON is never selected here.
    row = (
        await db.execute(
            select(
                AccountabilityIntake.fetched_at,
                AccountabilityIntake.source_sha256,
                AccountabilityReconciliation,
            )
            .join(
                AccountabilityReconciliation,
                AccountabilityReconciliation.revision == AccountabilityIntake.revision,
            )
            .where(AccountabilityIntake.revision == SOURCE_REVISION)
        )
    ).one_or_none()
    if row is None:
        return AccountabilityCoverageOut(
            loaded=False, revision=SOURCE_REVISION, source_updated_at=SOURCE_UPDATED_AT
        )
    counts: AccountabilityReconciliation = row.AccountabilityReconciliation
    people = await db.scalar(
        select(func.count(func.distinct(AccountabilityRecord.bioguide_id))).where(
            *published_filter()
        )
    )
    return AccountabilityCoverageOut(
        loaded=True,
        revision=SOURCE_REVISION,
        source_updated_at=SOURCE_UPDATED_AT,
        fetched_at=row.fetched_at,
        source_sha256=row.source_sha256,
        reconciled_at=counts.reconciled_at,
        previous_revision=counts.previous_revision,
        source_records=counts.source_records,
        published=counts.published,
        withheld_review=counts.withheld_review,
        withheld_ambiguous=counts.withheld_ambiguous,
        withheld_identity=counts.withheld_identity,
        withheld_manual=counts.withheld_manual,
        baseline=counts.baseline,
        unchanged=counts.unchanged,
        corrected=counts.corrected,
        new=counts.new,
        removed=counts.removed,
        published_people=people or 0,
    )


async def _facet(db: AsyncSession, column) -> list[FacetCount]:
    values = select(column.label("value")).where(*published_filter()).subquery()
    rows = await db.execute(
        select(values.c.value, func.count().label("count"))
        .group_by(values.c.value)
        .order_by(func.count().desc(), values.c.value)
    )
    return [FacetCount(value=row.value, count=row.count) for row in rows]


@router.get("/cases", response_model=AccountabilityCaseListOut)
async def list_cases(
    db: AsyncSession = Depends(get_db),
    bioguide: str | None = Query(default=None, pattern=r"^[A-Z]\d{6}$"),
    topic: TopicTag | None = None,
    outcome: OutcomeTag | None = None,
    status: SourceStatus | None = None,
    year_from: Year = None,
    year_to: Year = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=MAX_LIST_OFFSET),
) -> AccountabilityCaseListOut:
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(status_code=422, detail="year_from must not exceed year_to")
    empty = AccountabilityFacetsOut(topics=[], outcomes=[], statuses=[])
    if not await is_reconciled(db):
        return AccountabilityCaseListOut(
            loaded=False,
            revision=SOURCE_REVISION,
            source_updated_at=SOURCE_UPDATED_AT,
            total=0,
            published_total=0,
            limit=limit,
            offset=offset,
            facets=empty,
            cases=[],
        )

    filters = []
    if bioguide is not None:
        filters.append(AccountabilityRecord.bioguide_id == bioguide)
    if topic is not None:
        filters.append(AccountabilityRecord.topic_tags.contains([topic]))
    if outcome is not None:
        filters.append(AccountabilityRecord.outcome_tags.contains([outcome]))
    if status is not None:
        filters.append(AccountabilityRecord.source_status == status)
    if year_from is not None:
        filters.append(AccountabilityRecord.first_date >= date(year_from, 1, 1))
    if year_to is not None:
        filters.append(AccountabilityRecord.first_date <= date(year_to, 12, 31))

    rows = (await db.execute(case_select().where(*filters).limit(limit).offset(offset))).all()
    total = await db.scalar(
        select(func.count()).select_from(AccountabilityRecord).where(*published_filter(), *filters)
    )
    published_total = await db.scalar(
        select(func.count()).select_from(AccountabilityRecord).where(*published_filter())
    )
    facets = AccountabilityFacetsOut(
        topics=await _facet(db, func.unnest(AccountabilityRecord.topic_tags)),
        outcomes=await _facet(db, func.unnest(AccountabilityRecord.outcome_tags)),
        statuses=await _facet(db, AccountabilityRecord.source_status),
    )
    return AccountabilityCaseListOut(
        loaded=True,
        revision=SOURCE_REVISION,
        source_updated_at=SOURCE_UPDATED_AT,
        total=total or 0,
        published_total=published_total or 0,
        limit=limit,
        offset=offset,
        facets=facets,
        cases=[serialize_case(row) for row in rows],
    )
