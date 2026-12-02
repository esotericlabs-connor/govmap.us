"""Layer 1: GovInfo United States Courts Opinions (collection USCOURTS).

Lists case-package metadata by last-modified time in one-day slices, starting
at the stored checkpoint (minus a one-day overlap) or, on the first run,
``INITIAL_LOOKBACK`` before now. A run walks at most ``MAX_SLICES`` slices and
reports the whole days still behind as ``backlog_days``; the checkpoint moves
only to the end of the last slice walked, so an interrupted run resumes where
it stopped instead of skipping a gap.

Only package metadata is stored, linked to its official GovInfo page; opinion
text, granules and PACER dockets are out of scope. The api.data.gov key travels
in the X-Api-Key header, never in a URL.
"""

from __future__ import annotations

import logging
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.config import settings
from app.pipelines.batch import BatchResult
from app.pipelines.govinfo_presidential import (
    GovInfoNotConfiguredError,
    GovInfoSnapshotInvalidError,
    govinfo_time,
    walk_listing,
)
from app.pipelines.staging import write_json_atomic
from app.schemas.executive import GovInfoPackageRaw
from app.schemas.judicial import CourtPackageSnapshot
from app.services.judicial import parse_package_id

logger = logging.getLogger(__name__)

SOURCE_NAME = "govinfo_uscourts"
COLLECTION = "USCOURTS"
STAGING_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "staging" / "govinfo_uscourts_raw.json"
)
INITIAL_LOOKBACK = timedelta(days=30)
OVERLAP = timedelta(days=1)
SLICE = timedelta(days=1)
# Slices per run; about 750 packages are modified per weekday, one page each.
MAX_SLICES = 150
# Pages per slice; a day needing more is not an ordinary day of opinions.
MAX_PAGES_PER_SLICE = 20


def window_start(checkpoint: datetime | None, now: datetime) -> datetime:
    return now - INITIAL_LOOKBACK if checkpoint is None else checkpoint - OVERLAP


def slices(start: datetime, now: datetime) -> tuple[list[tuple[datetime, datetime]], int]:
    """Up to ``MAX_SLICES`` consecutive [start, end) windows ending no later
    than ``now``, and the whole days left after the last one."""
    windows: list[tuple[datetime, datetime]] = []
    cursor = start
    while cursor < now and len(windows) < MAX_SLICES:
        end = min(cursor + SLICE, now)
        windows.append((cursor, end))
        cursor = end
    backlog = math.ceil((now - cursor) / SLICE) if cursor < now else 0
    return windows, backlog


def _check(package: GovInfoPackageRaw) -> None:
    if parse_package_id(package.packageId) is None:
        raise GovInfoSnapshotInvalidError(f"unexpected package ID {package.packageId!r}")
    if package.docClass not in (None, COLLECTION):
        raise GovInfoSnapshotInvalidError(f"{package.packageId} has docClass {package.docClass!r}")


def run(*, checkpoint: datetime | None) -> BatchResult:
    if not settings.govinfo_api_key:
        raise GovInfoNotConfiguredError("GOVINFO_API_KEY is not set")
    fetched_at = datetime.now(UTC)
    start = window_start(checkpoint, fetched_at)
    windows, backlog = slices(start, fetched_at)
    packages: dict[str, GovInfoPackageRaw] = {}
    for slice_start, slice_end in windows:
        path = f"collections/{COLLECTION}/{govinfo_time(slice_start)}/{govinfo_time(slice_end)}"
        for package_id, package in walk_listing(path, max_pages=MAX_PAGES_PER_SLICE).items():
            _check(package)
            packages[package_id] = package
    snapshot = CourtPackageSnapshot(
        fetched_at=fetched_at,
        window_start=start,
        window_end=windows[-1][1] if windows else start,
        backlog_days=backlog,
        packages=list(packages.values()),
    )
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info(
        "govinfo %s: staged %d packages from %d slices since %s (%d days behind)",
        COLLECTION, len(packages), len(windows), start, backlog,
    )
    return BatchResult(total=len(packages), succeeded=len(packages), failed=0)
