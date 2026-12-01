from datetime import date

from sqlalchemy import CheckConstraint, Date, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class LegislatorIdentity(Base):
    """Historical Bioguide <-> GovTrack reference for former members.

    Deliberately separate from `members`/`id_crosswalk`: loading it never adds,
    updates, or departs anyone on the current roster. It exists so third-party
    records keyed by a GovTrack person ID resolve to a Bioguide ID by exact
    identifier, never by name.
    """

    __tablename__ = "legislator_identities"

    bioguide_id: Mapped[str] = mapped_column(String(7), primary_key=True)
    govtrack: Mapped[int] = mapped_column(Integer, nullable=False)
    first_name: Mapped[str] = mapped_column(String(200), nullable=False)
    last_name: Mapped[str] = mapped_column(String(200), nullable=False)
    official_full_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    first_served: Mapped[date] = mapped_column(Date, nullable=False)
    last_served: Mapped[date] = mapped_column(Date, nullable=False)
    last_chamber: Mapped[str] = mapped_column(String(6), nullable=False)
    last_state: Mapped[str] = mapped_column(String(2), nullable=False)
    source_revision: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "last_chamber IN ('house', 'senate') AND first_served <= last_served",
            name="ck_legislator_identities_shape",
        ),
        Index("ix_legislator_identities_govtrack", "govtrack"),
    )
