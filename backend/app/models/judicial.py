"""Judicial-branch tables: FJC Article III judges and their service records,
the U.S. Courts vacancy listings, GovInfo court-opinion case packages and the
Supreme Court's slip opinions.

Court identity is the GovInfo court code from app/judicial_review.py, assigned
only by reviewed exact-name links. The Supreme Court has no such code.
"""

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

COURT_CODE = String(8)


class JudicialJudge(Base):
    """One FJC judge (``nid``) — a person, however many service terms."""

    __tablename__ = "judicial_judges"

    nid: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    jid: Mapped[int | None] = mapped_column(Integer)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    first_name: Mapped[str | None] = mapped_column(String(100))
    middle_name: Mapped[str | None] = mapped_column(String(100))
    suffix: Mapped[str | None] = mapped_column(String(20))
    birth_year: Mapped[int | None] = mapped_column(SmallInteger)
    birth_year_approximate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    death_year: Mapped[int | None] = mapped_column(SmallInteger)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (Index("ix_judicial_judges_name", "last_name", "first_name"),)


class JudicialService(Base):
    """One FJC service record. Chief-judge service is published as years."""

    __tablename__ = "judicial_service"

    nid: Mapped[int] = mapped_column(
        Integer, ForeignKey("judicial_judges.nid", ondelete="CASCADE"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    court_type: Mapped[str] = mapped_column(String(100), nullable=False)
    court_name: Mapped[str] = mapped_column(String(200), nullable=False)
    court_code: Mapped[str | None] = mapped_column(COURT_CODE)
    appointment_title: Mapped[str | None] = mapped_column(String(100))
    appointing_president: Mapped[str | None] = mapped_column(String(100))
    appointing_party: Mapped[str | None] = mapped_column(String(50))
    reappointing_president: Mapped[str | None] = mapped_column(String(100))
    reappointing_party: Mapped[str | None] = mapped_column(String(50))
    aba_rating: Mapped[str | None] = mapped_column(String(100))
    seat_id: Mapped[str | None] = mapped_column(String(50))
    statute: Mapped[str | None] = mapped_column(String(100))
    recess_appointment_date: Mapped[date | None] = mapped_column(Date)
    nomination_date: Mapped[date | None] = mapped_column(Date)
    committee_referral_date: Mapped[date | None] = mapped_column(Date)
    hearing_date: Mapped[date | None] = mapped_column(Date)
    committee_action: Mapped[str | None] = mapped_column(String(100))
    committee_action_date: Mapped[date | None] = mapped_column(Date)
    senate_vote_type: Mapped[str | None] = mapped_column(String(50))
    ayes_nays: Mapped[str | None] = mapped_column(String(50))
    confirmation_date: Mapped[date | None] = mapped_column(Date)
    commission_date: Mapped[date | None] = mapped_column(Date)
    chief_judge_begin: Mapped[int | None] = mapped_column(SmallInteger)
    chief_judge_end: Mapped[int | None] = mapped_column(SmallInteger)
    second_chief_judge_begin: Mapped[int | None] = mapped_column(SmallInteger)
    second_chief_judge_end: Mapped[int | None] = mapped_column(SmallInteger)
    senior_status_date: Mapped[date | None] = mapped_column(Date)
    termination: Mapped[str | None] = mapped_column(String(100))
    termination_date: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint("sequence >= 1", name="ck_judicial_service_sequence"),
        Index("ix_judicial_service_court", "court_code"),
    )


class JudicialVacancyReport(Base):
    """The headline of one U.S. Courts listing as of its published date."""

    __tablename__ = "judicial_vacancy_reports"

    kind: Mapped[str] = mapped_column(String(12), primary_key=True)
    congress: Mapped[int | None] = mapped_column(SmallInteger)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    published_total: Mapped[int] = mapped_column(Integer, nullable=False)
    nominees_pending: Mapped[int | None] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "kind IN ('current', 'future', 'emergency', 'confirmation')",
            name="ck_judicial_vacancy_reports_kind",
        ),
        CheckConstraint("published_total >= 0", name="ck_judicial_vacancy_reports_total"),
    )


class JudicialVacancy(Base):
    """One listing row in published order. ``court_index`` is kept as published;
    ``court_code`` is set only when it parses to a manifest court."""

    __tablename__ = "judicial_vacancies"

    kind: Mapped[str] = mapped_column(
        String(12), ForeignKey("judicial_vacancy_reports.kind", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    court_index: Mapped[str] = mapped_column(String(40), nullable=False)
    circuit: Mapped[str | None] = mapped_column(String(10))
    court_code: Mapped[str | None] = mapped_column(COURT_CODE)
    incumbent: Mapped[str | None] = mapped_column(String(200))
    reason: Mapped[str | None] = mapped_column(String(200))
    notice_date: Mapped[date | None] = mapped_column(Date)
    opening_date: Mapped[date | None] = mapped_column(Date)
    opening_date_text: Mapped[str | None] = mapped_column(String(40))
    nominee: Mapped[str | None] = mapped_column(String(200))
    nomination_date: Mapped[date | None] = mapped_column(Date)
    confirmation_date: Mapped[date | None] = mapped_column(Date)
    days_pending: Mapped[int | None] = mapped_column(Integer)
    weighted: Mapped[int | None] = mapped_column(Integer)
    adjusted: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (Index("ix_judicial_vacancies_court", "court_code"),)


class CourtOpinionPackage(Base):
    """One GovInfo USCOURTS case package (metadata only). The package ID embeds
    the court code, so equal docket numbers in different courts never collide."""

    __tablename__ = "court_opinion_packages"

    package_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    court_code: Mapped[str] = mapped_column(COURT_CODE, nullable=False)
    case_number: Mapped[str] = mapped_column(String(90), nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    date_issued: Mapped[date | None] = mapped_column(Date)
    last_modified: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index("ix_court_opinion_packages_court_issued", "court_code", "date_issued"),
        Index("ix_court_opinion_packages_issued", "date_issued"),
        Index("ix_court_opinion_packages_modified", "last_modified"),
    )


class SupremeCourtOpinion(Base):
    """One slip opinion row of a term, keyed by the Court's R-number."""

    __tablename__ = "supreme_court_opinions"

    term: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    r_number: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    decided: Mapped[date] = mapped_column(Date, nullable=False)
    docket: Mapped[str] = mapped_column(String(40), nullable=False)
    case_name: Mapped[str] = mapped_column(String(500), nullable=False)
    author_code: Mapped[str | None] = mapped_column(String(3))
    citation: Mapped[str | None] = mapped_column(String(60))
    pdf_path: Mapped[str] = mapped_column(String(200), nullable=False)
    holding: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (Index("ix_supreme_court_opinions_decided", "decided"),)
