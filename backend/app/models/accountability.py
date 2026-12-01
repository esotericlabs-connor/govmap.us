from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AccountabilityIntake(Base):
    """Immutable raw source revision, retained as evidence after it is superseded."""

    __tablename__ = "accountability_intake"

    revision: Mapped[str] = mapped_column(String(40), primary_key=True)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False)
    records: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        CheckConstraint("record_count > 0", name="ck_accountability_intake_count"),
    )


class AccountabilityReconciliation(Base):
    """Per-revision disposition totals. Each source record is counted exactly
    once by case status and once by lineage."""

    __tablename__ = "accountability_reconciliations"

    revision: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("accountability_intake.revision", ondelete="CASCADE"),
        primary_key=True,
    )
    previous_revision: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reconciled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_records: Mapped[int] = mapped_column(Integer, nullable=False)
    published: Mapped[int] = mapped_column(Integer, nullable=False)
    withheld_review: Mapped[int] = mapped_column(Integer, nullable=False)
    withheld_ambiguous: Mapped[int] = mapped_column(Integer, nullable=False)
    withheld_identity: Mapped[int] = mapped_column(Integer, nullable=False)
    withheld_manual: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline: Mapped[int] = mapped_column(Integer, nullable=False)
    unchanged: Mapped[int] = mapped_column(Integer, nullable=False)
    corrected: Mapped[int] = mapped_column(Integer, nullable=False)
    new: Mapped[int] = mapped_column(Integer, nullable=False)
    removed: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "source_records > 0 AND published >= 0 AND withheld_review >= 0 "
            "AND withheld_ambiguous >= 0 AND withheld_identity >= 0 AND withheld_manual >= 0 "
            "AND baseline >= 0 AND unchanged >= 0 AND corrected >= 0 AND new >= 0 "
            "AND removed >= 0 "
            "AND source_records = published + withheld_review + withheld_ambiguous "
            "+ withheld_identity + withheld_manual "
            "AND source_records = baseline + unchanged + corrected + new",
            name="ck_accountability_reconciliation_counts",
        ),
    )


class AccountabilityRecord(Base):
    """One distinct source record (by exact content) in one revision, with its
    reconciled case identity and publication decision."""

    __tablename__ = "accountability_records"

    revision: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("accountability_reconciliations.revision", ondelete="CASCADE"),
        primary_key=True,
    )
    record_sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(20), nullable=False)
    source_occurrences: Mapped[int] = mapped_column(Integer, nullable=False)
    person: Mapped[int] = mapped_column(Integer, nullable=False)
    bioguide_id: Mapped[str | None] = mapped_column(String(7), nullable=True)
    identity_status: Mapped[str] = mapped_column(String(10), nullable=False)
    identity_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    lineage: Mapped[str] = mapped_column(String(10), nullable=False)
    reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    case_status: Mapped[str] = mapped_column(String(20), nullable=False)
    source_status: Mapped[str] = mapped_column(String(12), nullable=False)
    topic_tags: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False)
    outcome_tags: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False)
    first_date: Mapped[date] = mapped_column(Date, nullable=False)
    last_date: Mapped[date] = mapped_column(Date, nullable=False)
    record: Mapped[dict] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "case_status IN ('published', 'withheld_review', 'withheld_ambiguous', "
            "'withheld_identity', 'withheld_manual')",
            name="ck_accountability_records_case_status",
        ),
        CheckConstraint(
            "lineage IN ('baseline', 'unchanged', 'corrected', 'new')",
            name="ck_accountability_records_lineage",
        ),
        CheckConstraint(
            "identity_status IN ('matched', 'unmapped', 'ambiguous') "
            "AND (identity_status = 'matched') = (bioguide_id IS NOT NULL)",
            name="ck_accountability_records_identity",
        ),
        CheckConstraint(
            "source_status IN ('resolved', 'unresolved', 'unspecified')",
            name="ck_accountability_records_source_status",
        ),
        CheckConstraint(
            "source_occurrences >= 1 AND first_date <= last_date",
            name="ck_accountability_records_shape",
        ),
        # Last line of defence: nothing uncertain can be marked published.
        CheckConstraint(
            "case_status <> 'published' OR (identity_status = 'matched' AND reviewed "
            "AND source_occurrences = 1)",
            name="ck_accountability_records_publishable",
        ),
        Index(
            "ix_accountability_records_published",
            "revision",
            "case_status",
            "first_date",
        ),
        Index("ix_accountability_records_member", "revision", "bioguide_id"),
        Index("ix_accountability_records_case_id", "case_id"),
    )
