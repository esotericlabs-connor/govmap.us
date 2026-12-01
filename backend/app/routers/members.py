from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, nullslast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models.bill import Bill
from app.models.committee import Committee, CommitteeMembership
from app.models.crosswalk import IdCrosswalk
from app.models.finance import MemberFinance
from app.models.member import Member
from app.models.vote import Vote, VotePosition
from app.schemas.member import MemberOut
from app.services.accountability_cases import member_accountability
from app.types import MAX_LIST_OFFSET, BioguideId, Chamber

router = APIRouter(prefix="/api/members", tags=["members"])


@router.get("", response_model=list[MemberOut])
async def list_members(
    db: AsyncSession = Depends(get_db),
    chamber: Chamber | None = None,
    state: str | None = Query(default=None, min_length=2, max_length=2),
    party: str | None = Query(default=None, max_length=40),
    # Cap comfortably above the ~535 voting members + non-voting delegates so
    # the full roster is returnable in one request without silently dropping
    # records (the House delegates + PR resident commissioner push the real
    # count past 535).
    limit: int = Query(default=100, ge=1, le=600),
    offset: int = Query(default=0, ge=0, le=MAX_LIST_OFFSET),
) -> list[Member]:
    stmt = (
        select(Member)
        .where(Member.in_office.is_(True))
        .order_by(Member.state, Member.last_name)
    )
    if chamber:
        stmt = stmt.where(Member.chamber == chamber)
    if state:
        stmt = stmt.where(Member.state == state.upper())
    if party:
        stmt = stmt.where(Member.party == party)
    stmt = stmt.limit(limit).offset(offset)

    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.get("/{bioguide_id}")
async def member_detail(bioguide_id: BioguideId, db: AsyncSession = Depends(get_db)) -> dict:
    """Full member profile: core fields + cross-source IDs + committee seats.
    The backing endpoint for the member detail page (Increment 5); bills/votes/
    finance/disclosures get folded in as those tables land."""
    member = (
        await db.execute(select(Member).where(Member.bioguide_id == bioguide_id))
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")

    ids = (
        await db.execute(select(IdCrosswalk).where(IdCrosswalk.bioguide_id == bioguide_id))
    ).scalar_one_or_none()

    committees = (
        await db.execute(
            select(
                Committee.committee_id,
                Committee.name,
                Committee.parent_committee_id,
                CommitteeMembership.role,
                CommitteeMembership.side,
            )
            .join(CommitteeMembership, CommitteeMembership.committee_id == Committee.committee_id)
            .where(CommitteeMembership.bioguide_id == bioguide_id)
            .order_by(Committee.name)
        )
    ).all()

    # Bills this member sponsored, most-recent first. The full sponsored set is
    # loaded by the per-member sponsored-legislation pipeline (so the count is
    # complete for the current Congress); we show the 20 most recent + the true
    # total.
    sponsored = (
        await db.execute(
            select(
                Bill.bill_id, Bill.bill_type, Bill.number, Bill.title,
                Bill.introduced_date, Bill.latest_action,
            )
            .where(Bill.sponsor_bioguide_id == bioguide_id)
            .order_by(nullslast(Bill.introduced_date.desc()))
            .limit(20)
        )
    ).all()

    sponsored_total = (
        await db.execute(
            select(func.count())
            .select_from(Bill)
            .where(Bill.sponsor_bioguide_id == bioguide_id)
        )
    ).scalar_one()

    # Campaign-finance totals (Increment 4). Latest cycle shown; stays null until
    # the FEC pipeline has run (needs FEC_API_KEY).
    finance_row = (
        await db.execute(
            select(MemberFinance)
            .where(MemberFinance.bioguide_id == bioguide_id)
            .order_by(MemberFinance.cycle.desc())
        )
    ).scalars().first()

    # Recent votes this member cast (most-recent first). Only loaded votes
    # appear — coverage grows as the vote pipelines walk the session.
    voting = (
        await db.execute(
            select(
                Vote.vote_id, Vote.chamber, Vote.date, Vote.question,
                Vote.result, Vote.bill_id, VotePosition.position,
            )
            .join(VotePosition, VotePosition.vote_id == Vote.vote_id)
            .where(VotePosition.bioguide_id == bioguide_id)
            .order_by(nullslast(Vote.date.desc()), Vote.roll_number.desc())
            .limit(20)
        )
    ).all()

    accountability = await member_accountability(db, member.bioguide_id)

    return {
        "bioguide_id": member.bioguide_id,
        "first_name": member.first_name,
        "last_name": member.last_name,
        "official_full_name": member.official_full_name,
        "chamber": member.chamber,
        "state": member.state,
        "district": member.district,
        "party": member.party,
        "term_start": member.term_start.isoformat() if member.term_start else None,
        "served_since": member.served_since.isoformat() if member.served_since else None,
        "photo_url": member.photo_url,
        "birthday": member.birthday.isoformat() if member.birthday else None,
        "gender": member.gender,
        "contact": member.contact,
        "leadership_role": member.leadership_role,
        "in_office": member.in_office,
        "finance": {
            "cycle": finance_row.cycle,
            "fec_candidate_id": finance_row.fec_candidate_id,
            "receipts": finance_row.receipts,
            "disbursements": finance_row.disbursements,
            "cash_on_hand": finance_row.cash_on_hand,
            "debts": finance_row.debts,
            "contributions": finance_row.contributions,
            "individual_contributions": finance_row.individual_contributions,
            "individual_itemized": finance_row.individual_itemized,
            "individual_unitemized": finance_row.individual_unitemized,
            "pac_contributions": finance_row.pac_contributions,
            "party_contributions": finance_row.party_contributions,
            "transfers": finance_row.transfers,
            "candidate_contribution": finance_row.candidate_contribution,
            "other_receipts": finance_row.other_receipts,
            "loans": finance_row.loans,
            "operating_expenditures": finance_row.operating_expenditures,
            "refunded_individual": finance_row.refunded_individual,
            "coverage_start": finance_row.coverage_start.isoformat() if finance_row.coverage_start else None,
            "coverage_end": finance_row.coverage_end.isoformat() if finance_row.coverage_end else None,
        }
        if finance_row
        else None,
        "ids": {
            "fec": ids.fec_ids if ids else [],
            "govtrack": ids.govtrack if ids else None,
            "opensecrets": ids.opensecrets if ids else None,
            "thomas": ids.thomas if ids else None,
            "lis": ids.lis if ids else None,
        },
        "committees": [
            {
                "committee_id": c.committee_id,
                "name": c.name,
                "parent_committee_id": c.parent_committee_id,
                "role": c.role,
                "side": c.side,
            }
            for c in committees
        ],
        "sponsored_bills_total": sponsored_total,
        "sponsored_bills": [
            {
                "bill_id": b.bill_id,
                "bill_type": b.bill_type,
                "number": b.number,
                "title": b.title,
                "introduced_date": b.introduced_date.isoformat() if b.introduced_date else None,
                "latest_action": b.latest_action,
            }
            for b in sponsored
        ],
        "voting_record": [
            {
                "vote_id": v.vote_id,
                "chamber": v.chamber,
                "date": v.date.isoformat() if v.date else None,
                "question": v.question,
                "result": v.result,
                "bill_id": v.bill_id,
                "position": v.position,
            }
            for v in voting
        ],
        # Same published cases and serializer as /api/accountability/cases.
        "accountability": accountability.model_dump(mode="json"),
    }


@router.get("/{bioguide_id}/card")
async def member_card(
    bioguide_id: BioguideId,
    days: int = Query(default=90, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Compact card for the map's info panel: identity + tenure + a rolling
    activity pulse (bills sponsored / votes cast in the last `days`). Kept to a
    few light queries so it can be fetched on every map selection."""
    member = (
        await db.execute(select(Member).where(Member.bioguide_id == bioguide_id))
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")

    cutoff = date.today() - timedelta(days=days)

    recent_bills = (
        await db.execute(
            select(func.count())
            .select_from(Bill)
            .where(Bill.sponsor_bioguide_id == bioguide_id, Bill.introduced_date >= cutoff)
        )
    ).scalar_one()

    recent_votes = (
        await db.execute(
            select(func.count())
            .select_from(VotePosition)
            .join(Vote, Vote.vote_id == VotePosition.vote_id)
            .where(VotePosition.bioguide_id == bioguide_id, Vote.date >= cutoff)
        )
    ).scalar_one()

    return {
        "bioguide_id": member.bioguide_id,
        "official_full_name": member.official_full_name,
        "last_name": member.last_name,
        "party": member.party,
        "state": member.state,
        "district": member.district,
        "chamber": member.chamber,
        "photo_url": member.photo_url,
        "served_since": member.served_since.isoformat() if member.served_since else None,
        "leadership_role": member.leadership_role,
        "in_office": member.in_office,
        "recent_bills": int(recent_bills),
        "recent_votes": int(recent_votes),
        "activity_window_days": days,
    }
