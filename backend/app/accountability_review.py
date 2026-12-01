"""Reviewed correction manifest for GovTrack accountability records.

GovTrack publishes no stable case IDs, so GovMap assigns `case_id`s and carries
them forward only for byte-identical records. Everything a machine cannot
decide safely is decided here, in reviewed code, with a note for each entry
(AGENTS.md: manual matches are documented, never assumed). Changes take effect
on the next `python -m app.pipelines.refresh accountability_intake`.

`python -m app.accountability_report` lists every withheld record with the
fingerprint and reason needed to fill these in.

- BASELINE_REVISION: the reviewed revision whose records publish without
  per-record approval (when its identity is matched). Later revisions only
  inherit review for unchanged records.
- CASE_LINKS: an edited record (new fingerprint) that continues an existing
  case from the previous revision. Its old wording leaves the current view;
  the earlier revision stays stored as evidence.
- APPROVED_NEW: a record first seen after the baseline that was reviewed and
  may publish under a newly minted case ID.
- WITHHELD_CASES: a case kept out of the current view regardless of source.
- IDENTITY_OVERRIDES: a GovTrack person ID whose exact-ID resolution is
  replaced: a Bioguide ID to resolve an ambiguity, or None to withhold.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass

BASELINE_REVISION = "87a4a9e72c779f0fd1f755222f771cde23fe9ac9"


@dataclass(frozen=True)
class CaseLink:
    case_id: str
    note: str


@dataclass(frozen=True)
class IdentityOverride:
    bioguide_id: str | None
    note: str


# record_sha256 of the corrected record -> case it continues.
CASE_LINKS: dict[str, CaseLink] = {}
# record_sha256 -> review note.
APPROVED_NEW: dict[str, str] = {}
# case_id -> reason.
WITHHELD_CASES: dict[str, str] = {}
# GovTrack person ID -> override.
IDENTITY_OVERRIDES: dict[int, IdentityOverride] = {}

_SHA = re.compile(r"^[0-9a-f]{64}$")
CASE_ID = re.compile(r"^gtm-[0-9a-f]{16}$")
_BIOGUIDE = re.compile(r"^[A-Z]\d{6}$")


@dataclass(frozen=True)
class ReviewManifest:
    baseline_revision: str
    case_links: dict[str, CaseLink]
    approved_new: dict[str, str]
    withheld_cases: dict[str, str]
    identity_overrides: dict[int, IdentityOverride]

    def validate(self) -> None:
        def noted(note: str, where: str) -> None:
            # 500 is the stored identity_note width.
            if not note.strip() or len(note) > 500:
                raise ValueError(f"accountability manifest entry {where} needs a short note")

        if not re.fullmatch(r"[0-9a-f]{40}", self.baseline_revision):
            raise ValueError("accountability manifest baseline must be a commit SHA")
        for sha, link in self.case_links.items():
            if not _SHA.fullmatch(sha) or not CASE_ID.fullmatch(link.case_id):
                raise ValueError(f"accountability case link {sha!r} is malformed")
            noted(link.note, sha)
        for sha, note in self.approved_new.items():
            if not _SHA.fullmatch(sha):
                raise ValueError(f"accountability approval {sha!r} is malformed")
            noted(note, sha)
        overlap = set(self.case_links) & set(self.approved_new)
        if overlap:
            raise ValueError(f"records both linked and approved as new: {sorted(overlap)}")
        for case_id, reason in self.withheld_cases.items():
            if not CASE_ID.fullmatch(case_id):
                raise ValueError(f"accountability withheld case {case_id!r} is malformed")
            noted(reason, case_id)
        for person, override in self.identity_overrides.items():
            if person <= 0 or (
                override.bioguide_id is not None and not _BIOGUIDE.fullmatch(override.bioguide_id)
            ):
                raise ValueError(f"accountability identity override {person!r} is malformed")
            noted(override.note, str(person))

    def digest(self) -> str:
        payload = {
            "baseline_revision": self.baseline_revision,
            "case_links": {sha: asdict(link) for sha, link in self.case_links.items()},
            "approved_new": self.approved_new,
            "withheld_cases": self.withheld_cases,
            "identity_overrides": {
                str(person): asdict(override)
                for person, override in self.identity_overrides.items()
            },
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def current_manifest() -> ReviewManifest:
    manifest = ReviewManifest(
        baseline_revision=BASELINE_REVISION,
        case_links=dict(CASE_LINKS),
        approved_new=dict(APPROVED_NEW),
        withheld_cases=dict(WITHHELD_CASES),
        identity_overrides=dict(IDENTITY_OVERRIDES),
    )
    manifest.validate()
    return manifest
