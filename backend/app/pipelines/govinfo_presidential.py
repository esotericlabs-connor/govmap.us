"""Layer 1: GovInfo Compilation of Presidential Documents (collection CPD).

Lists package metadata modified since the last successful checkpoint (minus a
one-day overlap); the first run walks the whole collection. Only metadata is
stored — every package links to its official GovInfo page. The api.data.gov key
travels in the X-Api-Key header, never in a URL, and the continuation cursor is
rebuilt from ``offsetMark`` alone instead of following an upstream URL.

Any failure — a missing key, an HTTP error, a malformed page, a stalled cursor —
raises before staging, so the checkpoint only advances past a complete walk.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests
from pydantic import ValidationError

from app.config import settings
from app.pipelines.batch import BatchResult
from app.pipelines.staging import write_json_atomic
from app.schemas.executive import GovInfoPackageRaw, GovInfoSnapshot
from app.services.bounded_http import read_json
from app.services.upstream import UpstreamUnavailableError, request_slot

logger = logging.getLogger(__name__)

SOURCE_NAME = "govinfo_presidential"
COLLECTION = "CPD"
API_BASE = "https://api.govinfo.gov"
STAGING_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "staging" / "govinfo_presidential_raw.json"
)
INITIAL_START = datetime(1990, 1, 1, tzinfo=UTC)
OVERLAP = timedelta(days=1)

_PAGE_SIZE = 1000
_MAX_PAGES = 100
_MAX_RETRIES = 4
_TIMEOUT = (10, 60)
_MAX_BYTES = 16 * 1024 * 1024
_session = requests.Session()


class GovInfoNotConfiguredError(RuntimeError):
    """GOVINFO_API_KEY is empty; the compilation listing stays unloaded."""


class GovInfoSnapshotInvalidError(RuntimeError):
    """A listing page broke the expected shape; the checkpoint must not move."""


def window_start(checkpoint: datetime | None) -> datetime:
    return INITIAL_START if checkpoint is None else max(INITIAL_START, checkpoint - OVERLAP)


def next_offset_mark(next_page: Any) -> str | None:
    """The cursor from ``nextPage``, or None at the end of the listing."""
    if next_page is None:
        return None
    if not isinstance(next_page, str):
        raise GovInfoSnapshotInvalidError("nextPage is not a string")
    marks = parse_qs(urlsplit(next_page).query).get("offsetMark", [])
    if len(marks) != 1 or not marks[0] or len(marks[0]) > 500:
        raise GovInfoSnapshotInvalidError("nextPage has no usable offsetMark")
    return marks[0]


def govinfo_time(moment: datetime) -> str:
    return f"{moment.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"


def get_listing(path: str, offset_mark: str) -> Any:
    """One GovInfo listing page for ``path`` (relative to API_BASE)."""
    headers = {"X-Api-Key": settings.govinfo_api_key}
    params = {"pageSize": _PAGE_SIZE, "offsetMark": offset_mark}
    last_status = 0
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            with request_slot("govinfo"):
                resp = _session.get(
                    f"{API_BASE}/{path}", params=params, headers=headers, timeout=_TIMEOUT,
                    stream=True, allow_redirects=False,
                )
                try:
                    status = resp.status_code
                    payload = (
                        read_json(
                            resp, max_bytes=_MAX_BYTES, deadline_s=120, label=f"govinfo {path}"
                        )
                        if status == 200
                        else None
                    )
                finally:
                    resp.close()
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise UpstreamUnavailableError("govinfo", f"{path}: {type(exc).__name__}") from None
        last_status = status
        if status == 429 or status >= 500:
            wait = min(2**attempt, 30)
            logger.warning("govinfo %s -> HTTP %d; backoff %ds", path, status, wait)
            time.sleep(wait)
            continue
        if payload is None:
            raise RuntimeError(f"govinfo {path} -> HTTP {status}")
        return payload
    raise UpstreamUnavailableError(
        "govinfo", f"{path} still failing after {_MAX_RETRIES} attempts (HTTP {last_status})"
    )


def parse_page(payload: Any) -> tuple[list[GovInfoPackageRaw], str | None]:
    packages = payload.get("packages") if isinstance(payload, dict) else None
    if not isinstance(packages, list) or len(packages) > _PAGE_SIZE:
        raise GovInfoSnapshotInvalidError("listing page has no bounded packages list")
    try:
        parsed = [GovInfoPackageRaw.model_validate(item) for item in packages]
    except ValidationError as exc:
        raise GovInfoSnapshotInvalidError("a package failed validation") from exc
    return parsed, next_offset_mark(payload.get("nextPage"))


def walk_listing(path: str, *, max_pages: int = _MAX_PAGES) -> dict[str, GovInfoPackageRaw]:
    """Every package in a listing, following ``offsetMark`` to the end."""
    packages: dict[str, GovInfoPackageRaw] = {}
    offset_mark = "*"
    for _ in range(max_pages):
        page, following = parse_page(get_listing(path, offset_mark))
        for package in page:
            packages[package.packageId] = package
        if following is None or not page:
            return packages
        if following == offset_mark:
            raise GovInfoSnapshotInvalidError("listing cursor did not advance")
        offset_mark = following
    raise GovInfoSnapshotInvalidError(f"listing exceeded {max_pages} pages")


def run(*, checkpoint: datetime | None) -> BatchResult:
    if not settings.govinfo_api_key:
        raise GovInfoNotConfiguredError("GOVINFO_API_KEY is not set")
    fetched_at = datetime.now(UTC)
    start = window_start(checkpoint)
    packages = walk_listing(f"collections/{COLLECTION}/{govinfo_time(start)}")
    snapshot = GovInfoSnapshot(
        collection=COLLECTION,
        fetched_at=fetched_at,
        window_start=start,
        packages=list(packages.values()),
    )
    write_json_atomic(STAGING_PATH, snapshot.model_dump(mode="json"))
    logger.info("govinfo %s: staged %d packages modified since %s", COLLECTION, len(packages), start)
    return BatchResult(total=len(packages), succeeded=len(packages), failed=0)
