"""GovTrack source contract and the public accountability response shapes."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)

from app.normalize.dates import normalize_date_range

Revision = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
SourceText = Annotated[str, Field(min_length=1, max_length=50_000)]

# Closed vocabularies from the GovTrack README at the pinned revision. An unknown
# tag fails the snapshot so the UI can never show an unlabelled or misread tag.
TOPIC_TAGS = ("corruption", "crime", "elections", "ethics", "sexual-harassment-abuse")
STATUS_TAGS = ("resolved", "unresolved")
# GovTrack: these mark that the allegation was upheld.
UPHELD_OUTCOME_TAGS = (
    "censure",
    "confirmation",
    "contempt",
    "conviction",
    "exclusion",
    "expulsion",
    "fined",
    "plea",
    "reprimand",
)
# GovTrack: used, but explicitly not an indication of guilt.
OTHER_OUTCOME_TAGS = ("resignation", "settlement")
OUTCOME_TAGS = UPHELD_OUTCOME_TAGS + OTHER_OUTCOME_TAGS

TopicTag = Literal["corruption", "crime", "elections", "ethics", "sexual-harassment-abuse"]
OutcomeTag = Literal[
    "censure",
    "confirmation",
    "contempt",
    "conviction",
    "exclusion",
    "expulsion",
    "fined",
    "plea",
    "reprimand",
    "resignation",
    "settlement",
]
# "unspecified" is GovTrack omitting both status tags, which its README says
# should not happen; it is shown as such rather than guessed.
SourceStatus = Literal["resolved", "unresolved", "unspecified"]
CaseStatus = Literal[
    "published", "withheld_review", "withheld_ambiguous", "withheld_identity", "withheld_manual"
]
Lineage = Literal["baseline", "unchanged", "corrected", "new"]
IdentityStatus = Literal["matched", "unmapped", "ambiguous"]


def split_tags(value: str) -> list[str]:
    return value.split()


def source_status(tags: str) -> SourceStatus:
    present = set(split_tags(tags)) & set(STATUS_TAGS)
    if present == {"resolved"}:
        return "resolved"
    if present == {"unresolved"}:
        return "unresolved"
    return "unspecified"


class ConsequenceRaw(BaseModel):
    date: str | date | StrictInt
    body: SourceText | None = None
    action: SourceText | None = None
    text: SourceText | None = None
    link: str | list[str] | None = None
    tags: str = Field(default="", max_length=2000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("date", mode="before")
    @classmethod
    def valid_date(cls, value: object) -> str | date | int:
        if isinstance(value, bool) or not isinstance(value, (str, date, int)):
            raise ValueError("consequence date must be a year, ISO string, or YAML date")
        if normalize_date_range(value) is None:
            raise ValueError("consequence date is required")
        return value

    @field_validator("link")
    @classmethod
    def bounded_links(cls, value: str | list[str] | None) -> str | list[str] | None:
        links = [value] if isinstance(value, str) else value or []
        if len(links) > 20 or any(len(link) > 8000 for link in links):
            raise ValueError("consequence links exceed intake limits")
        return value

    @field_validator("tags")
    @classmethod
    def known_outcome_tags(cls, value: str) -> str:
        unknown = set(split_tags(value)) - set(OUTCOME_TAGS)
        if unknown:
            raise ValueError(f"unknown consequence tag(s): {sorted(unknown)}")
        return value

    @model_validator(mode="after")
    def has_description(self) -> "ConsequenceRaw":
        if self.text is not None and (self.body is not None or self.action is not None):
            raise ValueError("consequence cannot combine text with body or action")
        if not self.text and not (self.body and self.action):
            raise ValueError("consequence needs text or body and action")
        return self

    def links(self) -> list[str]:
        return [self.link] if isinstance(self.link, str) else list(self.link or [])


class GovTrackRecordRaw(BaseModel):
    person: Annotated[StrictInt, Field(gt=0)]
    # GovTrack documents `name` as a debugging aid only; it is never identity.
    name: str = Field(min_length=1, max_length=500)
    allegation: SourceText
    text: SourceText
    consequences: list[ConsequenceRaw] = Field(min_length=1, max_length=500)
    tags: str = Field(min_length=1, max_length=2000)

    model_config = ConfigDict(extra="forbid")

    @field_validator("tags")
    @classmethod
    def known_record_tags(cls, value: str) -> str:
        tags = set(split_tags(value))
        unknown = tags - set(TOPIC_TAGS) - set(STATUS_TAGS)
        if unknown:
            raise ValueError(f"unknown record tag(s): {sorted(unknown)}")
        if set(STATUS_TAGS) <= tags:
            raise ValueError("record cannot be both resolved and unresolved")
        return value


class GovTrackSnapshotRaw(BaseModel):
    source: Literal["govtrack_misconduct"]
    revision: Revision
    source_updated_at: AwareDatetime
    fetched_at: AwareDatetime
    source_sha256: Digest
    content_sha256: Digest
    record_count: int = Field(gt=0, le=5000)
    records: list[GovTrackRecordRaw] = Field(min_length=1, max_length=5000)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def matching_count(self) -> "GovTrackSnapshotRaw":
        if self.record_count != len(self.records):
            raise ValueError("GovTrack snapshot count differs from records")
        if self.fetched_at < self.source_updated_at:
            raise ValueError("GovTrack retrieval predates its revision")
        return self


class AccountabilityCoverageOut(BaseModel):
    """Every source record has exactly one disposition; withheld text is never
    returned, only counted."""

    source: Literal["govtrack_misconduct"] = "govtrack_misconduct"
    loaded: bool
    revision: Revision
    source_updated_at: datetime
    fetched_at: datetime | None = None
    source_sha256: Digest | None = None
    reconciled_at: datetime | None = None
    previous_revision: Revision | None = None
    source_records: int = 0
    published: int = 0
    withheld_review: int = 0
    withheld_ambiguous: int = 0
    withheld_identity: int = 0
    withheld_manual: int = 0
    baseline: int = 0
    unchanged: int = 0
    corrected: int = 0
    new: int = 0
    removed: int = 0
    published_people: int = 0


class CaseDateOut(BaseModel):
    value: str
    precision: Literal["year", "month", "day"]
    earliest: date
    latest: date


class ConsequenceOut(BaseModel):
    date: CaseDateOut
    body: str | None
    action: str | None
    text: str | None
    links: list[str]
    tags: list[OutcomeTag]


class CasePersonOut(BaseModel):
    bioguide_id: str
    name: str
    chamber: Literal["house", "senate"] | None
    state: str | None
    has_profile: bool


class AccountabilityCaseOut(BaseModel):
    case_id: str
    person: CasePersonOut
    allegation: str
    text: str
    topic_tags: list[TopicTag]
    source_status: SourceStatus
    outcome_tags: list[OutcomeTag]
    first_date: date
    last_date: date
    corrected: bool
    consequences: list[ConsequenceOut]


class FacetCount(BaseModel):
    value: str
    count: int


class AccountabilityFacetsOut(BaseModel):
    topics: list[FacetCount]
    outcomes: list[FacetCount]
    statuses: list[FacetCount]


class AccountabilityCaseListOut(BaseModel):
    loaded: bool
    revision: Revision
    source_updated_at: datetime
    # `total` matches the filters; `published_total` is the unfiltered
    # denominator, and facets count across all published cases.
    total: int
    published_total: int
    limit: int
    offset: int
    facets: AccountabilityFacetsOut
    cases: list[AccountabilityCaseOut]


class MemberAccountabilityOut(BaseModel):
    """`loaded` false means the source has not been reconciled, so an empty list
    must not be read as "no matching records"."""

    loaded: bool
    revision: Revision
    source_updated_at: datetime
    total: int
    cases: list[AccountabilityCaseOut]
