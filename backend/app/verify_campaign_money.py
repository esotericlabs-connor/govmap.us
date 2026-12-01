"""Operator check for one candidate and cycle against the matching FEC archives."""

import argparse
import asyncio
import sys

import requests
from pydantic import AwareDatetime, BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import async_session_factory, begin_consistent_read
from app.models.campaign_money import (
    CampaignMoneyCoverage,
    CandidateCommitteeLink,
    CandidateFinanceSummary,
)
from app.pipelines.fec_candidate_totals import fetch_snapshot
from app.schemas.campaign_money import (
    FecBulkFinanceCycle,
    FecCampaignMoneySnapshotRaw,
    FecCandidateFinanceRaw,
    FecCandidateId,
    FecCommitteeLinkRaw,
)
from app.services.upstream import UpstreamCapacityError


class VerificationScope(BaseModel):
    candidate_id: FecCandidateId
    finance_cycle: FecBulkFinanceCycle


class VerifiedCandidate(BaseModel):
    finance_cycle: FecBulkFinanceCycle
    snapshot_revision: str
    summary_sha256: str
    linkage_sha256: str
    snapshot_fetched_at: AwareDatetime
    candidate: FecCandidateFinanceRaw
    linkages: list[FecCommitteeLinkRaw]


class CandidateVerificationError(ValueError):
    """Missing evidence or a mismatch in the specified candidate snapshot."""


async def verify_candidate(
    db: AsyncSession, source: FecCampaignMoneySnapshotRaw, candidate_id: str
) -> VerifiedCandidate:
    if not source.complete:
        raise CandidateVerificationError("The source snapshot is incomplete.")
    cycle = source.finance_cycle
    await begin_consistent_read(db)
    coverage = await db.get(CampaignMoneyCoverage, cycle)
    if coverage is None:
        raise CandidateVerificationError(f"No candidate-finance snapshot is loaded for {cycle}.")
    if (
        coverage.summary_sha256 != source.summary_file.sha256
        or coverage.linkage_sha256 != source.linkage_file.sha256
    ):
        raise CandidateVerificationError(
            "The FEC archive hashes differ from the loaded snapshot. "
            "Different archive versions cannot be compared."
        )
    if (
        not coverage.complete
        or coverage.snapshot_revision != source.snapshot_revision
        or coverage.candidate_count != source.candidate_count
        or coverage.linkage_count != source.linkage_count
    ):
        raise CandidateVerificationError(
            "Loaded snapshot metadata disagrees with the parsed FEC archives."
        )
    expected = next((row for row in source.candidates if row.candidate_id == candidate_id), None)
    if expected is None:
        raise CandidateVerificationError(
            f"{candidate_id} is absent from the source summary for {cycle}; that is not zero activity."
        )
    candidate = await db.get(CandidateFinanceSummary, (cycle, candidate_id))
    if candidate is None:
        raise CandidateVerificationError("The source candidate is missing from the loaded snapshot.")
    reported = expected.model_dump()
    stored = FecCandidateFinanceRaw.model_validate(candidate, from_attributes=True).model_dump()
    changed = [field for field, value in reported.items() if stored[field] != value]
    if changed:
        raise CandidateVerificationError(f"Candidate field mismatch: {', '.join(changed)}.")

    expected_links = {row.linkage_id: row for row in source.linkages if row.subject_id == candidate_id}
    loaded_links = (
        await db.scalars(
            select(CandidateCommitteeLink)
            .where(
                CandidateCommitteeLink.finance_cycle == cycle,
                CandidateCommitteeLink.subject_id == candidate_id,
            )
            .order_by(CandidateCommitteeLink.linkage_id)
            .limit(len(expected_links) + 1)
        )
    ).all()
    if {row.linkage_id for row in loaded_links} != expected_links.keys():
        raise CandidateVerificationError("Loaded linkage IDs differ from the source linkage IDs.")
    for row in loaded_links:
        stored_link = FecCommitteeLinkRaw.model_validate(row, from_attributes=True)
        if stored_link != expected_links[row.linkage_id]:
            raise CandidateVerificationError(f"Committee linkage {row.linkage_id} differs from the source.")

    return VerifiedCandidate(
        finance_cycle=cycle,
        snapshot_revision=coverage.snapshot_revision,
        summary_sha256=coverage.summary_sha256,
        linkage_sha256=coverage.linkage_sha256,
        snapshot_fetched_at=coverage.fetched_at,
        candidate=expected,
        linkages=[expected_links[row.linkage_id] for row in loaded_links],
    )


async def _verify(source: FecCampaignMoneySnapshotRaw, candidate_id: str) -> VerifiedCandidate:
    async with async_session_factory() as session:
        return await verify_candidate(session, source, candidate_id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate_id", help="FEC candidate ID")
    parser.add_argument("--cycle", type=int, required=True, help="even FEC finance cycle (2000-2098)")
    args = parser.parse_args(argv)
    try:
        scope = VerificationScope(candidate_id=args.candidate_id, finance_cycle=args.cycle)
    except ValidationError:
        parser.error("provide a valid FEC candidate ID and even finance cycle from 2000 through 2098")

    try:
        source = fetch_snapshot(scope.finance_cycle)
    except UpstreamCapacityError as exc:
        print(f"FEC request budget unavailable; retry after {exc.retry_after}s.", file=sys.stderr)
        return 1
    except (requests.RequestException, RuntimeError, ValidationError) as exc:
        print(f"Could not fetch and validate the FEC archives ({type(exc).__name__}).", file=sys.stderr)
        return 1
    try:
        result = asyncio.run(_verify(source, scope.candidate_id))
    except CandidateVerificationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (SQLAlchemyError, OSError, ValidationError) as exc:
        print(f"Loaded candidate data could not be verified ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
