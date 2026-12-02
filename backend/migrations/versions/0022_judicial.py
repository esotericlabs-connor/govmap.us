"""Judicial branch: FJC judges and service records, U.S. Courts vacancy
listings, GovInfo court-opinion case packages and Supreme Court slip opinions.

Revision ID: 0022
Revises: 0021
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: Union[str, None] = "0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COURT_CODE = sa.String(8)
_SOURCES = "'federal_register', 'govinfo_presidential', 'congress_nominations'"


def _source_check(sources: str) -> None:
    op.drop_constraint("ck_executive_source_state_source", "executive_source_state", type_="check")
    op.create_check_constraint(
        "ck_executive_source_state_source", "executive_source_state", f"source IN ({sources})"
    )


def upgrade() -> None:
    op.create_table(
        "judicial_judges",
        sa.Column("nid", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("jid", sa.Integer(), nullable=True),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("first_name", sa.String(100), nullable=True),
        sa.Column("middle_name", sa.String(100), nullable=True),
        sa.Column("suffix", sa.String(20), nullable=True),
        sa.Column("birth_year", sa.SmallInteger(), nullable=True),
        sa.Column("birth_year_approximate", sa.Boolean(), nullable=False),
        sa.Column("death_year", sa.SmallInteger(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_judicial_judges_name", "judicial_judges", ["last_name", "first_name"])

    op.create_table(
        "judicial_service",
        sa.Column(
            "nid",
            sa.Integer(),
            sa.ForeignKey("judicial_judges.nid", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("sequence", sa.SmallInteger(), primary_key=True),
        sa.Column("court_type", sa.String(100), nullable=False),
        sa.Column("court_name", sa.String(200), nullable=False),
        sa.Column("court_code", _COURT_CODE, nullable=True),
        sa.Column("appointment_title", sa.String(100), nullable=True),
        sa.Column("appointing_president", sa.String(100), nullable=True),
        sa.Column("appointing_party", sa.String(50), nullable=True),
        sa.Column("reappointing_president", sa.String(100), nullable=True),
        sa.Column("reappointing_party", sa.String(50), nullable=True),
        sa.Column("aba_rating", sa.String(100), nullable=True),
        sa.Column("seat_id", sa.String(50), nullable=True),
        sa.Column("statute", sa.String(100), nullable=True),
        sa.Column("recess_appointment_date", sa.Date(), nullable=True),
        sa.Column("nomination_date", sa.Date(), nullable=True),
        sa.Column("committee_referral_date", sa.Date(), nullable=True),
        sa.Column("hearing_date", sa.Date(), nullable=True),
        sa.Column("committee_action", sa.String(100), nullable=True),
        sa.Column("committee_action_date", sa.Date(), nullable=True),
        sa.Column("senate_vote_type", sa.String(50), nullable=True),
        sa.Column("ayes_nays", sa.String(50), nullable=True),
        sa.Column("confirmation_date", sa.Date(), nullable=True),
        sa.Column("commission_date", sa.Date(), nullable=True),
        sa.Column("chief_judge_begin", sa.SmallInteger(), nullable=True),
        sa.Column("chief_judge_end", sa.SmallInteger(), nullable=True),
        sa.Column("second_chief_judge_begin", sa.SmallInteger(), nullable=True),
        sa.Column("second_chief_judge_end", sa.SmallInteger(), nullable=True),
        sa.Column("senior_status_date", sa.Date(), nullable=True),
        sa.Column("termination", sa.String(100), nullable=True),
        sa.Column("termination_date", sa.Date(), nullable=True),
        sa.CheckConstraint("sequence >= 1", name="ck_judicial_service_sequence"),
    )
    op.create_index("ix_judicial_service_court", "judicial_service", ["court_code"])

    op.create_table(
        "judicial_vacancy_reports",
        sa.Column("kind", sa.String(12), primary_key=True),
        sa.Column("congress", sa.SmallInteger(), nullable=True),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_total", sa.Integer(), nullable=False),
        sa.Column("nominees_pending", sa.Integer(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('current', 'future', 'emergency', 'confirmation')",
            name="ck_judicial_vacancy_reports_kind",
        ),
        sa.CheckConstraint("published_total >= 0", name="ck_judicial_vacancy_reports_total"),
    )

    op.create_table(
        "judicial_vacancies",
        sa.Column(
            "kind",
            sa.String(12),
            sa.ForeignKey("judicial_vacancy_reports.kind", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("court_index", sa.String(40), nullable=False),
        sa.Column("circuit", sa.String(10), nullable=True),
        sa.Column("court_code", _COURT_CODE, nullable=True),
        sa.Column("incumbent", sa.String(200), nullable=True),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("notice_date", sa.Date(), nullable=True),
        sa.Column("opening_date", sa.Date(), nullable=True),
        sa.Column("opening_date_text", sa.String(40), nullable=True),
        sa.Column("nominee", sa.String(200), nullable=True),
        sa.Column("nomination_date", sa.Date(), nullable=True),
        sa.Column("confirmation_date", sa.Date(), nullable=True),
        sa.Column("days_pending", sa.Integer(), nullable=True),
        sa.Column("weighted", sa.Integer(), nullable=True),
        sa.Column("adjusted", sa.Integer(), nullable=True),
    )
    op.create_index("ix_judicial_vacancies_court", "judicial_vacancies", ["court_code"])

    op.create_table(
        "court_opinion_packages",
        sa.Column("package_id", sa.String(100), primary_key=True),
        sa.Column("court_code", _COURT_CODE, nullable=False),
        sa.Column("case_number", sa.String(90), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("date_issued", sa.Date(), nullable=True),
        sa.Column("last_modified", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_court_opinion_packages_court_issued",
        "court_opinion_packages",
        ["court_code", "date_issued"],
    )
    op.create_index("ix_court_opinion_packages_issued", "court_opinion_packages", ["date_issued"])
    op.create_index(
        "ix_court_opinion_packages_modified", "court_opinion_packages", ["last_modified"]
    )

    op.create_table(
        "supreme_court_opinions",
        sa.Column("term", sa.SmallInteger(), primary_key=True),
        sa.Column("r_number", sa.SmallInteger(), primary_key=True),
        sa.Column("decided", sa.Date(), nullable=False),
        sa.Column("docket", sa.String(40), nullable=False),
        sa.Column("case_name", sa.String(500), nullable=False),
        sa.Column("author_code", sa.String(3), nullable=True),
        sa.Column("citation", sa.String(60), nullable=True),
        sa.Column("pdf_path", sa.String(200), nullable=False),
        sa.Column("holding", sa.Text(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_supreme_court_opinions_decided", "supreme_court_opinions", ["decided"])

    _source_check(f"{_SOURCES}, 'govinfo_uscourts'")


def downgrade() -> None:
    state = sa.table("executive_source_state", sa.column("source", sa.String()))
    op.execute(state.delete().where(state.c.source == "govinfo_uscourts"))
    _source_check(_SOURCES)
    op.drop_table("supreme_court_opinions")
    op.drop_table("court_opinion_packages")
    op.drop_table("judicial_vacancies")
    op.drop_table("judicial_vacancy_reports")
    op.drop_table("judicial_service")
    op.drop_table("judicial_judges")
