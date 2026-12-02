"""Operator report: candidate links between Congress.gov judicial nominations and
FJC service records, for review into JUDICIAL_NOMINATION_LINKS in
app/judicial_review.py. Prints to the console only; never served, and nothing
it prints is linked until a reviewer records it.

A candidate is an FJC service whose nomination date equals the nomination's
received date and whose judge's surname appears in the nominee's name. That
heuristic only narrows the review; it is never applied at runtime.
"""

import argparse
import asyncio
import sys
from datetime import date

from sqlalchemy import func, select

from app.config import settings
from app.db import async_session_factory
from app.judicial_review import JUDICIAL_NOMINATION_LINKS, validate_manifest
from app.models.executive import Nomination, NominationPosition
from app.models.judicial import JudicialJudge, JudicialService
from app.services.executive import ordinal

JUDICIARY = "the judiciary"


async def report(congress: int) -> int:
    validate_manifest()
    async with async_session_factory() as session:
        nominations = (
            await session.execute(
                select(Nomination, NominationPosition.nominee_name)
                .join(
                    NominationPosition,
                    (NominationPosition.congress == Nomination.congress)
                    & (NominationPosition.number == Nomination.number)
                    & (NominationPosition.part_number == Nomination.part_number),
                )
                .where(
                    Nomination.congress == congress,
                    func.lower(Nomination.organization) == JUDICIARY,
                    NominationPosition.nominee_name.is_not(None),
                )
                .order_by(Nomination.number, Nomination.part_number, NominationPosition.ordinal)
            )
        ).all()
        dates = {nomination.received_date for nomination, _name in nominations}
        services = (
            await session.execute(
                select(JudicialService, JudicialJudge.last_name, JudicialJudge.first_name)
                .join(JudicialJudge, JudicialJudge.nid == JudicialService.nid)
                .where(JudicialService.nomination_date.in_([d for d in dates if d]))
            )
        ).all()

    by_date: dict[date | None, list[tuple[JudicialService, str, str | None]]] = {}
    for service, last, first in services:
        by_date.setdefault(service.nomination_date, []).append((service, last, first))
    unlinked = 0
    for nomination, nominee in nominations:
        if (nomination.congress, nomination.citation) in JUDICIAL_NOMINATION_LINKS:
            continue
        unlinked += 1
        candidates = [
            (service, last, first)
            for service, last, first in by_date.get(nomination.received_date, [])
            if last.lower() in nominee.lower()
        ]
        shown = "; ".join(
            f"nid {s.nid} seq {s.sequence} {first or ''} {last} — {s.court_name}"
            for s, last, first in candidates
        ) or "no candidate"
        print(
            "\t".join(
                (
                    f"{nomination.congress}",
                    nomination.citation,
                    nomination.status,
                    str(nomination.received_date or "-"),
                    nominee,
                    shown,
                )
            )
        )
    print(
        f"{unlinked} unlinked judicial nomination(s) in the {ordinal(congress)} Congress",
        file=sys.stderr,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--congress", type=int, default=settings.congress_number)
    return asyncio.run(report(parser.parse_args().congress))


if __name__ == "__main__":
    raise SystemExit(main())
