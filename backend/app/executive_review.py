"""Reviewed Executive-branch reference decisions.

USAspending lists every toptier budget agency, including a few bodies outside the
Executive branch, and the Federal Register (FR) publishes its own agency ids
with no CGAC/FREC code. Neither gap is closed by name matching at runtime.
Every decision below was made offline against the published lists (USAspending
``references/toptier_agencies`` and FR ``/api/v1/agencies``, both retrieved
2026-11-30) and carries a note. Unlisted agencies keep the default branch;
unlinked FR agencies stay unlinked and are counted in coverage.
"""

from __future__ import annotations

from typing import Literal

Branch = Literal["executive", "legislative", "judicial"]

# Toptier code -> (branch, reason). The default for every other agency is
# "executive".
BRANCH_OVERRIDES: dict[str, tuple[Branch, str]] = {
    "005": ("legislative", "GAO is a legislative-branch agency (31 U.S.C. 702)."),
    "345": (
        "judicial",
        "Article I court; the U.S. Government Manual lists it with the judicial branch.",
    ),
    "349": ("judicial", "District of Columbia Courts are the judicial branch of the District."),
}

_EXACT = "Exact name match in both published lists."
_FR_DEPARTMENT = "FR names departments 'X Department'; same department."


def _exact(*pairs: tuple[int, str]) -> dict[int, tuple[str, str]]:
    return {fr_id: (code, _EXACT) for fr_id, code in pairs}


# FR agency id -> (toptier code, reason). One FR agency per toptier code.
FR_TOPTIER_LINKS: dict[int, tuple[str, str]] = {
    **_exact(
        (213, "005"), (335, "025"), (161, "027"), (470, "028"), (192, "029"),
        (383, "031"), (262, "034"), (147, "045"), (210, "047"), (366, "049"),
        (466, "050"), (164, "051"), (176, "054"), (444, "060"), (84, "061"),
        (178, "065"), (145, "068"), (397, "071"), (6, "072"), (468, "073"),
        (20, "074"), (606, "077"), (301, "080"), (30, "084"), (304, "088"),
        (467, "090"), (179, "093"), (538, "1100"), (403, "1125"), (405, "1602"),
        (250, "164"), (605, "290"), (566, "302"), (225, "306"), (25, "309"),
        (57, "323"), (74, "338"), (77, "339"), (109, "347"), (165, "360"),
        (168, "362"), (180, "368"), (220, "372"), (263, "381"), (264, "382"),
        (281, "387"), (285, "389"), (308, "394"), (331, "413"), (588, "417"),
        (589, "418"), (355, "420"), (357, "421"), (374, "424"), (385, "431"),
        (387, "432"), (583, "471"), (481, "472"), (595, "473"), (591, "474"),
        (91, "485"), (296, "487"), (436, "512"), (113, "513"), (608, "514"),
        (624, "517"), (287, "524"), (127, "525"), (438, "535"), (578, "542"),
        (616, "573"), (573, "581"), (156, "7802"),
    ),
    12: ("012", _FR_DEPARTMENT),
    54: ("013", _FR_DEPARTMENT),
    253: ("014", _FR_DEPARTMENT),
    268: ("015", _FR_DEPARTMENT),
    476: ("019", _FR_DEPARTMENT),
    497: ("020", _FR_DEPARTMENT),
    520: ("036", _FR_DEPARTMENT),
    492: ("069", _FR_DEPARTMENT),
    227: ("070", _FR_DEPARTMENT),
    221: ("075", _FR_DEPARTMENT),
    228: ("086", _FR_DEPARTMENT),
    136: ("089", _FR_DEPARTMENT),
    126: ("091", _FR_DEPARTMENT),
    103: ("097", _FR_DEPARTMENT),
    271: ("1601", _FR_DEPARTMENT),
    406: ("024", "FR 'Personnel Management Office' is OPM."),
    473: ("062", "FR 'Special Counsel Office' is the Office of Special Counsel."),
    151: ("083", "FR 'Export-Import Bank' is the Export-Import Bank of the United States."),
    142: (
        "096",
        "FR 'Engineers Corps' covers the whole Corps; USAspending's toptier is Civil Works.",
    ),
    490: ("1133", "FR 'Trade and Development Agency' is USTDA."),
    4: ("166", "FR 'United States African Development Foundation' is USADF."),
    28: (
        "310",
        "The Access Board's legal name is the Architectural and Transportation "
        "Barriers Compliance Board.",
    ),
    36: ("313", "FR uses the full 'Barry M. Goldwater' foundation name."),
    52: ("326", "FR 'Civil Rights Commission' is the U.S. Commission on Civil Rights."),
    215: ("434", "FR 'Government Ethics Office' is OGE."),
    377: ("435", "FR 'Navajo and Hopi Indian Relocation Office' is ONHIR."),
    47: ("510", "FR uses the board's full name (Chemical Safety and Hazard Investigation)."),
    94: ("9553", "FR uses the agency's full name (for the District of Columbia)."),
}


def branch_for(toptier_code: str) -> tuple[Branch, str | None]:
    override = BRANCH_OVERRIDES.get(toptier_code)
    return override if override is not None else ("executive", None)


def validate_manifest() -> None:
    """Refuse a manifest that maps two FR agencies onto one toptier code or uses
    a malformed code; checked by the test suite and before every load."""
    codes = [code for code, _note in FR_TOPTIER_LINKS.values()]
    if len(codes) != len(set(codes)):
        raise ValueError("two FR agencies link to the same toptier code")
    for code in [*codes, *BRANCH_OVERRIDES]:
        if not (code.isdigit() and len(code) in (3, 4)):
            raise ValueError(f"malformed toptier code {code!r}")
    for fr_id, (_code, note) in FR_TOPTIER_LINKS.items():
        if fr_id < 1 or not note:
            raise ValueError(f"FR link {fr_id} needs a positive id and a note")
