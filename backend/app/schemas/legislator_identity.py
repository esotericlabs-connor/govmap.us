"""Historical congress-legislators identity reference: source and staging shapes."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt, model_validator

BioguideCode = Annotated[str, Field(pattern=r"^[A-Z]\d{6}$")]
PersonName = Annotated[str, Field(min_length=1, max_length=200)]
StateCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]


# Source models ignore fields GovTrack-to-Bioguide resolution does not use, so
# an unrelated upstream addition cannot block the identity reference.
class HistoricalIdRaw(BaseModel):
    bioguide: BioguideCode
    govtrack: Annotated[StrictInt, Field(gt=0)]

    model_config = ConfigDict(extra="ignore")


class HistoricalNameRaw(BaseModel):
    first: PersonName
    last: PersonName
    official_full: PersonName | None = None

    model_config = ConfigDict(extra="ignore")


class HistoricalTermRaw(BaseModel):
    type: Literal["rep", "sen"]
    start: date
    end: date
    state: StateCode

    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="after")
    def ordered(self) -> "HistoricalTermRaw":
        if self.end < self.start:
            raise ValueError("term ends before it starts")
        return self


class HistoricalLegislatorRaw(BaseModel):
    id: HistoricalIdRaw
    name: HistoricalNameRaw
    terms: list[HistoricalTermRaw] = Field(min_length=1, max_length=200)

    model_config = ConfigDict(extra="ignore")


class LegislatorIdentityRow(BaseModel):
    bioguide_id: BioguideCode
    govtrack: Annotated[StrictInt, Field(gt=0)]
    first_name: PersonName
    last_name: PersonName
    official_full_name: PersonName | None
    first_served: date
    last_served: date
    last_chamber: Literal["house", "senate"]
    last_state: StateCode

    model_config = ConfigDict(extra="forbid")


class LegislatorIdentitySnapshot(BaseModel):
    source: Literal["legislators_historical"]
    revision: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    fetched_at: AwareDatetime
    source_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    record_count: int = Field(gt=0, le=50_000)
    identities: list[LegislatorIdentityRow] = Field(min_length=1, max_length=50_000)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def consistent(self) -> "LegislatorIdentitySnapshot":
        if self.record_count != len(self.identities):
            raise ValueError("identity snapshot count differs from rows")
        if len({row.bioguide_id for row in self.identities}) != len(self.identities):
            raise ValueError("identity snapshot repeats a Bioguide ID")
        return self
