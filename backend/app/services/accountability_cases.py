"""Published accountability cases, shared by the dashboard and member profiles
so both surfaces always show the same reconciled records."""

from __future__ import annotations

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.accountability import AccountabilityReconciliation, AccountabilityRecord
from app.models.legislator_identity import LegislatorIdentity
from app.models.member import Member
from app.pipelines.govtrack_misconduct import SOURCE_REVISION, SOURCE_UPDATED_AT
from app.schemas.accountability import (
    AccountabilityCaseOut,
    CasePersonOut,
    ConsequenceOut,
    MemberAccountabilityOut,
)

# More than any one person has in the source; keeps a profile response bounded.
MEMBER_CASE_LIMIT = 100


def published_filter() -> tuple:
    return (
        AccountabilityRecord.revision == SOURCE_REVISION,
        AccountabilityRecord.case_status == "published",
    )


def case_select() -> Select:
    """Published rows plus the display name. Identity is the matched Bioguide
    ID; the current roster's name wins, then the historical reference."""
    historical_name = func.coalesce(
        LegislatorIdentity.official_full_name,
        LegislatorIdentity.first_name + " " + LegislatorIdentity.last_name,
    )
    return (
        select(
            AccountabilityRecord.case_id,
            AccountabilityRecord.bioguide_id,
            AccountabilityRecord.lineage,
            AccountabilityRecord.source_status,
            AccountabilityRecord.topic_tags,
            AccountabilityRecord.outcome_tags,
            AccountabilityRecord.first_date,
            AccountabilityRecord.last_date,
            AccountabilityRecord.record,
            func.coalesce(Member.official_full_name, historical_name).label("name"),
            func.coalesce(Member.chamber, LegislatorIdentity.last_chamber).label("chamber"),
            func.coalesce(Member.state, LegislatorIdentity.last_state).label("state"),
            Member.bioguide_id.is_not(None).label("has_profile"),
        )
        .outerjoin(Member, Member.bioguide_id == AccountabilityRecord.bioguide_id)
        .outerjoin(
            LegislatorIdentity,
            LegislatorIdentity.bioguide_id == AccountabilityRecord.bioguide_id,
        )
        .where(*published_filter())
        .order_by(AccountabilityRecord.first_date.desc(), AccountabilityRecord.case_id)
    )


def serialize_case(row) -> AccountabilityCaseOut:
    record = row.record
    return AccountabilityCaseOut(
        case_id=row.case_id,
        person=CasePersonOut(
            bioguide_id=row.bioguide_id,
            # A matched ID always exists in one of the two identity tables; the
            # fallback only guards a reference reloaded mid-cycle.
            name=row.name or row.bioguide_id,
            chamber=row.chamber,
            state=row.state,
            has_profile=bool(row.has_profile),
        ),
        allegation=record["allegation"],
        text=record["text"],
        topic_tags=row.topic_tags,
        source_status=row.source_status,
        outcome_tags=row.outcome_tags,
        first_date=row.first_date,
        last_date=row.last_date,
        corrected=row.lineage == "corrected",
        consequences=[ConsequenceOut.model_validate(event) for event in record["consequences"]],
    )


async def is_reconciled(db: AsyncSession) -> bool:
    revision = await db.scalar(
        select(AccountabilityReconciliation.revision).where(
            AccountabilityReconciliation.revision == SOURCE_REVISION
        )
    )
    return revision is not None


async def member_accountability(db: AsyncSession, bioguide_id: str) -> MemberAccountabilityOut:
    loaded = await is_reconciled(db)
    cases: list[AccountabilityCaseOut] = []
    total = 0
    if loaded:
        rows = (
            await db.execute(
                case_select()
                .where(AccountabilityRecord.bioguide_id == bioguide_id)
                .limit(MEMBER_CASE_LIMIT)
            )
        ).all()
        cases = [serialize_case(row) for row in rows]
        total = (
            await db.scalar(
                select(func.count())
                .select_from(AccountabilityRecord)
                .where(*published_filter(), AccountabilityRecord.bioguide_id == bioguide_id)
            )
        ) or 0
    return MemberAccountabilityOut(
        loaded=loaded,
        revision=SOURCE_REVISION,
        source_updated_at=SOURCE_UPDATED_AT,
        total=total,
        cases=cases,
    )
