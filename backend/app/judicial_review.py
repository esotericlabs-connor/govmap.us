"""Reviewed Judicial-branch reference decisions.

Court identity follows GovInfo's USCOURTS court codes (the official list at
https://www.govinfo.gov/help/uscourts, retrieved 2026-12-01). The FJC Biographical
Directory, the U.S. Courts vacancy listings and GovInfo name courts differently,
and none of those gaps is closed by fuzzy name matching at runtime: every link
below is an exact, reviewed decision made offline. A court the manifest does not
link stays unlinked and is counted as such in coverage.

The Supreme Court has no GovInfo court code; it is served from its own source
and pages and is never given an invented code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

CourtKind = Literal["appellate", "district", "bankruptcy", "national"]


@dataclass(frozen=True)
class Court:
    code: str
    kind: CourtKind
    name: str
    circuit: str
    state: str | None


# District prefix -> (district label, state or territory, circuit). Each prefix
# is the GovInfo district code without its trailing "d"; the bankruptcy court of
# the same district is the prefix plus "b". Labels match the FJC directory's
# "U.S. District Court for the <label>" naming exactly.
_DISTRICTS: tuple[tuple[str, str, str, str], ...] = (
    ("ak", "District of Alaska", "Alaska", "9th"),
    ("alm", "Middle District of Alabama", "Alabama", "11th"),
    ("aln", "Northern District of Alabama", "Alabama", "11th"),
    ("als", "Southern District of Alabama", "Alabama", "11th"),
    ("are", "Eastern District of Arkansas", "Arkansas", "8th"),
    ("arw", "Western District of Arkansas", "Arkansas", "8th"),
    ("az", "District of Arizona", "Arizona", "9th"),
    ("cac", "Central District of California", "California", "9th"),
    ("cae", "Eastern District of California", "California", "9th"),
    ("can", "Northern District of California", "California", "9th"),
    ("cas", "Southern District of California", "California", "9th"),
    ("co", "District of Colorado", "Colorado", "10th"),
    ("ct", "District of Connecticut", "Connecticut", "2nd"),
    ("dc", "District of Columbia", "District of Columbia", "DC"),
    ("de", "District of Delaware", "Delaware", "3rd"),
    ("flm", "Middle District of Florida", "Florida", "11th"),
    ("fln", "Northern District of Florida", "Florida", "11th"),
    ("fls", "Southern District of Florida", "Florida", "11th"),
    ("gam", "Middle District of Georgia", "Georgia", "11th"),
    ("gan", "Northern District of Georgia", "Georgia", "11th"),
    ("gas", "Southern District of Georgia", "Georgia", "11th"),
    ("gu", "District of Guam", "Guam", "9th"),
    ("hi", "District of Hawaii", "Hawaii", "9th"),
    ("ian", "Northern District of Iowa", "Iowa", "8th"),
    ("ias", "Southern District of Iowa", "Iowa", "8th"),
    ("id", "District of Idaho", "Idaho", "9th"),
    ("ilc", "Central District of Illinois", "Illinois", "7th"),
    ("iln", "Northern District of Illinois", "Illinois", "7th"),
    ("ils", "Southern District of Illinois", "Illinois", "7th"),
    ("inn", "Northern District of Indiana", "Indiana", "7th"),
    ("ins", "Southern District of Indiana", "Indiana", "7th"),
    ("ks", "District of Kansas", "Kansas", "10th"),
    ("kye", "Eastern District of Kentucky", "Kentucky", "6th"),
    ("kyw", "Western District of Kentucky", "Kentucky", "6th"),
    ("lae", "Eastern District of Louisiana", "Louisiana", "5th"),
    ("lam", "Middle District of Louisiana", "Louisiana", "5th"),
    ("law", "Western District of Louisiana", "Louisiana", "5th"),
    ("ma", "District of Massachusetts", "Massachusetts", "1st"),
    ("md", "District of Maryland", "Maryland", "4th"),
    ("me", "District of Maine", "Maine", "1st"),
    ("mie", "Eastern District of Michigan", "Michigan", "6th"),
    ("miw", "Western District of Michigan", "Michigan", "6th"),
    ("mn", "District of Minnesota", "Minnesota", "8th"),
    ("moe", "Eastern District of Missouri", "Missouri", "8th"),
    ("mow", "Western District of Missouri", "Missouri", "8th"),
    ("msn", "Northern District of Mississippi", "Mississippi", "5th"),
    ("mss", "Southern District of Mississippi", "Mississippi", "5th"),
    ("mt", "District of Montana", "Montana", "9th"),
    ("nce", "Eastern District of North Carolina", "North Carolina", "4th"),
    ("ncm", "Middle District of North Carolina", "North Carolina", "4th"),
    ("ncw", "Western District of North Carolina", "North Carolina", "4th"),
    ("nd", "District of North Dakota", "North Dakota", "8th"),
    ("ne", "District of Nebraska", "Nebraska", "8th"),
    ("nh", "District of New Hampshire", "New Hampshire", "1st"),
    ("nj", "District of New Jersey", "New Jersey", "3rd"),
    ("nm", "District of New Mexico", "New Mexico", "10th"),
    ("nmi", "District of Northern Mariana Islands", "Northern Mariana Islands", "9th"),
    ("nv", "District of Nevada", "Nevada", "9th"),
    ("nye", "Eastern District of New York", "New York", "2nd"),
    ("nyn", "Northern District of New York", "New York", "2nd"),
    ("nys", "Southern District of New York", "New York", "2nd"),
    ("nyw", "Western District of New York", "New York", "2nd"),
    ("ohn", "Northern District of Ohio", "Ohio", "6th"),
    ("ohs", "Southern District of Ohio", "Ohio", "6th"),
    ("oke", "Eastern District of Oklahoma", "Oklahoma", "10th"),
    ("okn", "Northern District of Oklahoma", "Oklahoma", "10th"),
    ("okw", "Western District of Oklahoma", "Oklahoma", "10th"),
    ("or", "District of Oregon", "Oregon", "9th"),
    ("pae", "Eastern District of Pennsylvania", "Pennsylvania", "3rd"),
    ("pam", "Middle District of Pennsylvania", "Pennsylvania", "3rd"),
    ("paw", "Western District of Pennsylvania", "Pennsylvania", "3rd"),
    ("pr", "District of Puerto Rico", "Puerto Rico", "1st"),
    ("ri", "District of Rhode Island", "Rhode Island", "1st"),
    ("sc", "District of South Carolina", "South Carolina", "4th"),
    ("sd", "District of South Dakota", "South Dakota", "8th"),
    ("tne", "Eastern District of Tennessee", "Tennessee", "6th"),
    ("tnm", "Middle District of Tennessee", "Tennessee", "6th"),
    ("tnw", "Western District of Tennessee", "Tennessee", "6th"),
    ("txe", "Eastern District of Texas", "Texas", "5th"),
    ("txn", "Northern District of Texas", "Texas", "5th"),
    ("txs", "Southern District of Texas", "Texas", "5th"),
    ("txw", "Western District of Texas", "Texas", "5th"),
    ("ut", "District of Utah", "Utah", "10th"),
    ("vae", "Eastern District of Virginia", "Virginia", "4th"),
    ("vaw", "Western District of Virginia", "Virginia", "4th"),
    ("vi", "District of the Virgin Islands", "Virgin Islands", "3rd"),
    ("vt", "District of Vermont", "Vermont", "2nd"),
    ("wae", "Eastern District of Washington", "Washington", "9th"),
    ("waw", "Western District of Washington", "Washington", "9th"),
    ("wie", "Eastern District of Wisconsin", "Wisconsin", "7th"),
    ("wiw", "Western District of Wisconsin", "Wisconsin", "7th"),
    ("wvn", "Northern District of West Virginia", "West Virginia", "4th"),
    ("wvs", "Southern District of West Virginia", "West Virginia", "4th"),
    ("wy", "District of Wyoming", "Wyoming", "10th"),
)

# Territorial (Article IV) district courts. The FJC directory covers Article III
# judges only, so these have no FJC judges by design, not by omission.
TERRITORIAL_DISTRICTS = frozenset({"gu", "nmi", "vi"})

_CIRCUIT_NAMES = {
    "1st": "First", "2nd": "Second", "3rd": "Third", "4th": "Fourth", "5th": "Fifth",
    "6th": "Sixth", "7th": "Seventh", "8th": "Eighth", "9th": "Ninth", "10th": "Tenth",
    "11th": "Eleventh",
}

# GovInfo code -> (name, circuit) for the regional circuits, the D.C. Circuit and
# the Federal Circuit (GovInfo's "ca13").
_APPELLATE: dict[str, tuple[str, str]] = {
    **{
        f"ca{label[:-2]}": (f"U.S. Court of Appeals for the {name} Circuit", label)
        for label, name in _CIRCUIT_NAMES.items()
    },
    "caDC": ("U.S. Court of Appeals for the District of Columbia Circuit", "DC"),
    "ca13": ("U.S. Court of Appeals for the Federal Circuit", "Federal"),
}

_NATIONAL: dict[str, str] = {
    "cit": "U.S. Court of International Trade",
    "cofc": "U.S. Court of Federal Claims",
    "jpml": "Judicial Panel on Multidistrict Litigation",
    "tc": "U.S. Tax Court",
}


def _build_courts() -> dict[str, Court]:
    courts: dict[str, Court] = {}
    for code, (name, circuit) in _APPELLATE.items():
        courts[code] = Court(code, "appellate", name, circuit, None)
    for prefix, label, state, circuit in _DISTRICTS:
        courts[f"{prefix}d"] = Court(
            f"{prefix}d", "district", f"U.S. District Court for the {label}", circuit, state
        )
        courts[f"{prefix}b"] = Court(
            f"{prefix}b", "bankruptcy", f"U.S. Bankruptcy Court for the {label}", circuit, state
        )
    for code, name in _NATIONAL.items():
        courts[code] = Court(code, "national", name, "Federal", None)
    return courts


COURTS: dict[str, Court] = _build_courts()

# Where the published GovInfo table was corrected rather than copied.
GOVINFO_CORRECTIONS: dict[str, str] = {
    "cob": "GovInfo's table lists 'cob' with a blank name; it is the Colorado "
    "bankruptcy court by the code pattern shared with 'cod'.",
    "txnb": "GovInfo's table spells the name 'nited States Bankruptcy Court'.",
    "nynd": "GovInfo's table names it 'District of Northern District of New York'.",
    "vaed": "GovInfo's table spells the state 'Virgina' for both Virginia districts.",
}

# FJC court name -> GovInfo court code. Only courts that still exist under the
# same name are linked. Historical courts (the 1801-1802 and 1869-1911 circuit
# courts, pre-split single-state districts, the Court of Claims, the Customs
# Court and the CCPA) have no successor code and stay unlinked rather than being
# assigned to a court that did not exist at the time.
FJC_COURT_CODES: dict[str, str] = {
    **{name: code for code, (name, _circuit) in _APPELLATE.items()},
    **{
        f"U.S. District Court for the {label}": f"{prefix}d"
        for prefix, label, _state, _circuit in _DISTRICTS
        if prefix not in TERRITORIAL_DISTRICTS
    },
    "U.S. Court of International Trade": "cit",
}

# (congress, citation) of a Congress.gov judicial nomination -> (FJC nid, FJC
# service sequence, reason). Each entry is reviewed with `python -m
# app.judicial_report`; nothing links on name similarity alone.
JUDICIAL_NOMINATION_LINKS: dict[tuple[int, str], tuple[int, int, str]] = {}

_INDEX = re.compile(r"^(?P<circuit>\d{2}|DC|FED|IT)\s*-\s*(?P<court>[A-Z]{2,3}(?:-?[A-Z])?)?$")


@dataclass(frozen=True)
class CourtIndex:
    circuit: str | None
    court_code: str | None


def _circuit_label(part: str) -> str | None:
    if part.isdigit():
        number = int(part)
        return next((label for label in _CIRCUIT_NAMES if label[:-2] == str(number)), None)
    return {"DC": "DC", "FED": "Federal"}.get(part)


def parse_court_index(raw: str) -> CourtIndex:
    """U.S. Courts vacancy court index -> circuit label and GovInfo court code.

    "02 - NY-S" and "03 - PAE" are districts (the district prefix with the hyphen
    removed), "05 - CCA" is a circuit's court of appeals and "IT -" is the Court
    of International Trade. A district must sit in the circuit the index names.
    Anything else stays unlinked with its raw text kept.
    """
    match = _INDEX.fullmatch(" ".join(raw.split()))
    if match is None:
        return CourtIndex(None, None)
    part, court = match["circuit"], (match["court"] or "").replace("-", "")
    if part == "IT":
        return CourtIndex("Federal", "cit" if not court else None)
    circuit = _circuit_label(part)
    if circuit is None:
        return CourtIndex(None, None)
    if court == "CCA":
        code = next((c for c, (_n, label) in _APPELLATE.items() if label == circuit), None)
        return CourtIndex(circuit, code)
    district = COURTS.get(f"{court.lower()}d")
    if district is None or district.circuit != circuit:
        return CourtIndex(circuit, None)
    return CourtIndex(circuit, district.code)


def court_for_fjc(name: str) -> str | None:
    return FJC_COURT_CODES.get(name)


def validate_manifest() -> None:
    """Refuse an inconsistent manifest; checked by the test suite and before
    every judicial load."""
    if len(COURTS) != len(_APPELLATE) + 2 * len(_DISTRICTS) + len(_NATIONAL):
        raise ValueError("two courts share a GovInfo code")
    for code in [*FJC_COURT_CODES.values(), *GOVINFO_CORRECTIONS]:
        if code not in COURTS:
            raise ValueError(f"unknown GovInfo court code {code!r}")
    if len(set(FJC_COURT_CODES.values())) != len(FJC_COURT_CODES):
        raise ValueError("two FJC court names link to the same court")
    if not TERRITORIAL_DISTRICTS <= {prefix for prefix, *_rest in _DISTRICTS}:
        raise ValueError("a territorial district is not in the district table")
    for (congress, citation), (nid, sequence, note) in JUDICIAL_NOMINATION_LINKS.items():
        if congress < 1 or not re.fullmatch(r"PN\d{1,5}(-\d{1,3})?", citation):
            raise ValueError(f"malformed nomination key {(congress, citation)!r}")
        if nid < 1 or sequence < 1 or not note:
            raise ValueError(f"nomination link {citation} needs an FJC key and a note")
    targets = list(JUDICIAL_NOMINATION_LINKS.values())
    if len({(nid, seq) for nid, seq, _note in targets}) != len(targets):
        raise ValueError("two nominations link to the same FJC service")
