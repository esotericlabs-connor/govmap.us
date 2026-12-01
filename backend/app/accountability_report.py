"""Operator report: every GovTrack record withheld at the pinned revision, with
the fingerprint and reason needed for a reviewed entry in
app/accountability_review.py. Prints to the console only; never served."""

import asyncio
import sys

from sqlalchemy import select

from app.db import async_session_factory
from app.models.accountability import AccountabilityReconciliation, AccountabilityRecord
from app.pipelines.govtrack_misconduct import SOURCE_REVISION


async def report() -> int:
    async with async_session_factory() as session:
        counts = await session.get(AccountabilityReconciliation, SOURCE_REVISION)
        if counts is None:
            print(f"GovTrack {SOURCE_REVISION} has not been reconciled.", file=sys.stderr)
            return 1
        rows = (
            await session.execute(
                select(
                    AccountabilityRecord.record_sha256,
                    AccountabilityRecord.case_id,
                    AccountabilityRecord.person,
                    AccountabilityRecord.bioguide_id,
                    AccountabilityRecord.identity_status,
                    AccountabilityRecord.case_status,
                    AccountabilityRecord.lineage,
                    AccountabilityRecord.source_status,
                    AccountabilityRecord.source_occurrences,
                )
                .where(
                    AccountabilityRecord.revision == SOURCE_REVISION,
                    (AccountabilityRecord.case_status != "published")
                    | (AccountabilityRecord.source_status == "unspecified"),
                )
                .order_by(AccountabilityRecord.case_status, AccountabilityRecord.person)
            )
        ).all()

    print(
        f"revision {SOURCE_REVISION} (previous {counts.previous_revision or 'none'}): "
        f"{counts.source_records} source records, {counts.published} published, "
        f"{counts.withheld_review} review, {counts.withheld_ambiguous} ambiguous, "
        f"{counts.withheld_identity} identity, {counts.withheld_manual} manual; "
        f"{counts.removed} case(s) removed since the previous revision"
    )
    for row in rows:
        print(
            "\t".join(
                str(value)
                for value in (
                    row.case_status,
                    row.record_sha256,
                    row.case_id,
                    f"govtrack:{row.person}",
                    row.bioguide_id or "-",
                    row.identity_status,
                    row.lineage,
                    f"source_status:{row.source_status}",
                    f"occurrences:{row.source_occurrences}",
                )
            )
        )
    return 0


def main() -> int:
    return asyncio.run(report())


if __name__ == "__main__":
    raise SystemExit(main())
