"""Executive-branch tables: agencies and spending (USAspending), the Federal
Register agency hierarchy and documents, the GovInfo presidential compilation,
and civilian nominations (Congress.gov).

``toptier_code`` is USAspending's toptier agency code — the 3-digit CGAC code,
or a 4-digit FREC code for agencies that share a CGAC — and is stored on both
sides of the agency/spending join (AGENTS.md).
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

_MONEY = Numeric(20, 2)


class Agency(Base):
    __tablename__ = "agencies"

    toptier_code: Mapped[str] = mapped_column(String(4), primary_key=True)
    agency_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    abbreviation: Mapped[str | None] = mapped_column(String(50))
    slug: Mapped[str | None] = mapped_column(String(200))
    branch: Mapped[str] = mapped_column(String(11), nullable=False)
    branch_note: Mapped[str | None] = mapped_column(String(500))
    mission: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(String(2000))
    congressional_justification_url: Mapped[str | None] = mapped_column(String(2000))
    subtier_agency_count: Mapped[int | None] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "branch IN ('executive', 'legislative', 'judicial')", name="ck_agencies_branch"
        ),
        Index("ix_agencies_branch_name", "branch", "name"),
    )


class AgencyBudgetYear(Base):
    """One fiscal year of an agency's budgetary resources, obligations and
    outlays. ``latest_period`` is the last reported fiscal period (12 = the
    year is complete); NULL amounts were not reported."""

    __tablename__ = "agency_budget_years"

    toptier_code: Mapped[str] = mapped_column(
        String(4), ForeignKey("agencies.toptier_code", ondelete="CASCADE"), primary_key=True
    )
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    budgetary_resources: Mapped[Decimal | None] = mapped_column(_MONEY)
    obligated: Mapped[Decimal | None] = mapped_column(_MONEY)
    outlayed: Mapped[Decimal | None] = mapped_column(_MONEY)
    government_budgetary_resources: Mapped[Decimal | None] = mapped_column(_MONEY)
    latest_period: Mapped[int | None] = mapped_column(SmallInteger)

    __table_args__ = (
        CheckConstraint(
            "latest_period IS NULL OR latest_period BETWEEN 1 AND 12",
            name="ck_agency_budget_years_period",
        ),
    )


class AgencyObligationPeriod(Base):
    """Cumulative year-to-date obligations as of a fiscal period, exactly as
    published. Periods are never summed: each value already includes the
    earlier periods of the same fiscal year."""

    __tablename__ = "agency_obligation_periods"

    toptier_code: Mapped[str] = mapped_column(String(4), primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    period: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    cumulative_obligated: Mapped[Decimal | None] = mapped_column(_MONEY)

    __table_args__ = (
        ForeignKeyConstraint(
            ["toptier_code", "fiscal_year"],
            ["agency_budget_years.toptier_code", "agency_budget_years.fiscal_year"],
            ondelete="CASCADE",
            name="fk_agency_obligation_periods_year",
        ),
        CheckConstraint("period BETWEEN 1 AND 12", name="ck_agency_obligation_periods_period"),
    )


class AgencySubcomponent(Base):
    __tablename__ = "agency_subcomponents"

    toptier_code: Mapped[str] = mapped_column(
        String(4), ForeignKey("agencies.toptier_code", ondelete="CASCADE"), primary_key=True
    )
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    slug: Mapped[str] = mapped_column(String(200), primary_key=True)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    obligations: Mapped[Decimal | None] = mapped_column(_MONEY)
    outlays: Mapped[Decimal | None] = mapped_column(_MONEY)
    budgetary_resources: Mapped[Decimal | None] = mapped_column(_MONEY)


class FederalRegisterAgency(Base):
    """FR agency hierarchy. Upserted, never deleted, so document links stay
    valid. ``toptier_code`` comes only from app/executive_review.py."""

    __tablename__ = "federal_register_agencies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(100))
    slug: Mapped[str | None] = mapped_column(String(200))
    parent_id: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    agency_url: Mapped[str | None] = mapped_column(String(2000))
    url: Mapped[str | None] = mapped_column(String(2000))
    toptier_code: Mapped[str | None] = mapped_column(String(4))
    link_note: Mapped[str | None] = mapped_column(String(500))

    __table_args__ = (
        Index("ix_federal_register_agencies_parent", "parent_id"),
        UniqueConstraint("toptier_code", name="uq_federal_register_agencies_toptier"),
    )


class FederalRegisterDocument(Base):
    __tablename__ = "federal_register_documents"

    document_number: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(25), nullable=False)
    subtype: Mapped[str | None] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(Text, nullable=False)
    publication_date: Mapped[date] = mapped_column(Date, nullable=False)
    signing_date: Mapped[date | None] = mapped_column(Date)
    effective_on: Mapped[date | None] = mapped_column(Date)
    comments_close_on: Mapped[date | None] = mapped_column(Date)
    executive_order_number: Mapped[int | None] = mapped_column(Integer)
    presidential_document_number: Mapped[str | None] = mapped_column(String(40))
    proclamation_number: Mapped[str | None] = mapped_column(String(40))
    citation: Mapped[str | None] = mapped_column(String(100))
    html_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    pdf_url: Mapped[str | None] = mapped_column(String(2000))
    president_name: Mapped[str | None] = mapped_column(String(200))
    correction_of: Mapped[str | None] = mapped_column(String(40))
    docket_ids: Mapped[list[str]] = mapped_column(ARRAY(String(500)), nullable=False)
    regulation_id_numbers: Mapped[list[str]] = mapped_column(ARRAY(String(100)), nullable=False)
    significant: Mapped[bool | None] = mapped_column(Boolean)
    action: Mapped[str | None] = mapped_column(Text)
    abstract: Mapped[str | None] = mapped_column(Text)
    agency_names: Mapped[list[str]] = mapped_column(ARRAY(String(500)), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "kind IN ('presidential_document', 'rule', 'proposed_rule')",
            name="ck_federal_register_documents_kind",
        ),
        Index("ix_federal_register_documents_kind_date", "kind", "publication_date"),
        Index("ix_federal_register_documents_date", "publication_date"),
        Index("ix_federal_register_documents_eo", "executive_order_number"),
        Index("ix_federal_register_documents_correction_of", "correction_of"),
    )


class FederalRegisterDocumentAgency(Base):
    __tablename__ = "federal_register_document_agencies"

    document_number: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("federal_register_documents.document_number", ondelete="CASCADE"),
        primary_key=True,
    )
    agency_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("federal_register_agencies.id"), primary_key=True
    )

    __table_args__ = (Index("ix_federal_register_document_agencies_agency", "agency_id"),)


class GovInfoPackage(Base):
    """One GovInfo package listing (metadata only; content is linked, not stored)."""

    __tablename__ = "govinfo_packages"

    package_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    collection: Mapped[str] = mapped_column(String(12), nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    doc_class: Mapped[str | None] = mapped_column(String(50))
    date_issued: Mapped[date | None] = mapped_column(Date)
    last_modified: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index("ix_govinfo_packages_collection_issued", "collection", "date_issued"),
    )


class ExecutiveSourceState(Base):
    """Per-source incremental state, advanced only after a successful load.
    Shared by the incremental GovInfo court-opinion listing (Judicial)."""

    __tablename__ = "executive_source_state"

    source: Mapped[str] = mapped_column(String(40), primary_key=True)
    checkpoint: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    full_sweep_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    backlog: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "source IN ('federal_register', 'govinfo_presidential', 'congress_nominations', "
            "'govinfo_uscourts')",
            name="ck_executive_source_state_source",
        ),
        CheckConstraint("backlog IS NULL OR backlog >= 0", name="ck_executive_source_backlog"),
    )


class Nomination(Base):
    """One civilian nomination (or one partition of a partitioned nomination)."""

    __tablename__ = "nominations"

    congress: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    part_number: Mapped[str] = mapped_column(String(3), primary_key=True)
    citation: Mapped[str] = mapped_column(String(12), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    organization: Mapped[str | None] = mapped_column(String(500))
    received_date: Mapped[date | None] = mapped_column(Date)
    authority_date: Mapped[date | None] = mapped_column(Date)
    is_privileged: Mapped[bool | None] = mapped_column(Boolean)
    is_list: Mapped[bool | None] = mapped_column(Boolean)
    executive_calendar_number: Mapped[str | None] = mapped_column(String(20))
    latest_action_date: Mapped[date | None] = mapped_column(Date)
    latest_action_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    nominee_count: Mapped[int] = mapped_column(Integer, nullable=False)
    update_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("congress", "citation", name="uq_nominations_citation"),
        CheckConstraint(
            "status IN ('confirmed', 'withdrawn', 'returned', 'rejected', 'reported', 'pending')",
            name="ck_nominations_status",
        ),
        CheckConstraint("nominee_count >= 0", name="ck_nominations_nominee_count"),
        Index("ix_nominations_congress_status", "congress", "status"),
        Index("ix_nominations_congress_received", "congress", "received_date"),
    )


class NominationPosition(Base):
    __tablename__ = "nomination_positions"

    congress: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    part_number: Mapped[str] = mapped_column(String(3), primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    position_title: Mapped[str | None] = mapped_column(String(1000))
    organization: Mapped[str | None] = mapped_column(String(500))
    division: Mapped[str | None] = mapped_column(String(500))
    intro_text: Mapped[str | None] = mapped_column(Text)
    nominee_count: Mapped[int | None] = mapped_column(Integer)
    # Single-nominee positions only; a list nomination keeps its count only.
    nominee_name: Mapped[str | None] = mapped_column(String(700))
    nominee_state: Mapped[str | None] = mapped_column(String(2))
    predecessor_name: Mapped[str | None] = mapped_column(String(500))
    effective_date: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        ForeignKeyConstraint(
            ["congress", "number", "part_number"],
            ["nominations.congress", "nominations.number", "nominations.part_number"],
            ondelete="CASCADE",
            name="fk_nomination_positions_nomination",
        ),
    )


class NominationAction(Base):
    __tablename__ = "nomination_actions"

    congress: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    part_number: Mapped[str] = mapped_column(String(3), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    action_date: Mapped[date | None] = mapped_column(Date)
    action_code: Mapped[str | None] = mapped_column(String(20))
    action_type: Mapped[str | None] = mapped_column(String(50))
    text: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["congress", "number", "part_number"],
            ["nominations.congress", "nominations.number", "nominations.part_number"],
            ondelete="CASCADE",
            name="fk_nomination_actions_nomination",
        ),
    )
