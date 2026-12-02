"""Bounded GET for keyless, official sources (USAspending, Federal Register,
the FJC, U.S. Courts and the Supreme Court).

These sources have no GovMap-side request budget, so this adds only what every
upstream call needs: a fixed host chosen by the caller, no redirects, a size
and time bound on the body, and backoff on 429/5xx. Errors name the caller's
label, never the URL or query.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

import requests

from app.services.bounded_http import read_body
from app.services.upstream import UpstreamUnavailableError

logger = logging.getLogger(__name__)

_MAX_RETRIES = 4
_TIMEOUT = (10, 60)
_session = requests.Session()

ParamValue = str | int | Sequence[str]


class PublicSourceUnavailableError(UpstreamUnavailableError):
    """A keyless source timed out, refused the connection, or kept answering
    429/5xx. Subclasses UpstreamUnavailableError so OutageBreaker and the
    refresh layer's no-retry rule treat it like any other upstream outage."""

    def __init__(self, label: str, detail: str) -> None:
        RuntimeError.__init__(self, f"{label} unavailable: {detail}")


class PublicSourceStatusError(RuntimeError):
    """The source answered with a non-200, non-retryable status."""

    def __init__(self, label: str, status: int) -> None:
        super().__init__(f"{label} returned HTTP {status}")
        self.status = status


def get_bytes(
    url: str,
    *,
    params: Mapping[str, ParamValue] | None = None,
    label: str,
    max_bytes: int,
    deadline_s: float = 60,
) -> bytes:
    """One response body, read within the size and time bounds."""
    last_status = 0
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            resp = _session.get(
                url, params=params, timeout=_TIMEOUT, stream=True, allow_redirects=False
            )
            try:
                status = resp.status_code
                body = (
                    read_body(resp, max_bytes=max_bytes, deadline_s=deadline_s, label=label)
                    if status == 200
                    else None
                )
            finally:
                resp.close()
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise PublicSourceUnavailableError(label, type(exc).__name__) from None
        last_status = status
        if status == 429 or status >= 500:
            wait = min(2**attempt, 30)
            logger.warning(
                "%s -> HTTP %d; backoff %ds (attempt %d/%d)",
                label, status, wait, attempt, _MAX_RETRIES,
            )
            time.sleep(wait)
            continue
        if body is None:
            raise PublicSourceStatusError(label, status)
        return body
    raise PublicSourceUnavailableError(
        label, f"still failing after {_MAX_RETRIES} attempts (HTTP {last_status})"
    )


def get_json(
    url: str,
    *,
    params: Mapping[str, ParamValue] | None = None,
    label: str,
    max_bytes: int,
    deadline_s: float = 60,
    decimal: bool = False,
) -> Any:
    """One JSON document. ``decimal=True`` parses JSON floats as ``Decimal`` so
    money is never rounded through a binary float."""
    body = get_bytes(url, params=params, label=label, max_bytes=max_bytes, deadline_s=deadline_s)
    if decimal:
        return json.loads(body, parse_float=Decimal)
    return json.loads(body)
