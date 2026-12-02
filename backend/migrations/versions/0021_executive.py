"""Executive branch: agencies and spending, Federal Register agencies and
documents, the GovInfo presidential compilation, and civilian nominations.

Revision ID: 0021
Revises: 0020
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0021"
down_revision: Union[str, None] = "0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_MONEY = sa.Numeric(20, 2)
_NOMINATION_COLUMNS = ["congress", "number", "part_number"]
_NOMINATION_REFS = ["nominations.congress", "nominations.number", "nominations.part_number"]


def _nomination_key() -> list[sa.Column]:
    return [
        sa.Column("congress", sa.SmallInteger(), primary_key=True),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("part_number", sa.String(3), primary_key=True),
    ]


def upgrade() -> None:
    op.create_table(
        "agencies",
        sa.Column("toptier_code", sa.String(4), primary_key=True),
        sa.Column("agency_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("abbreviation", sa.String(50), nullable=True),
        sa.Column("slug", sa.String(200), nullable=True),
        sa.Column("branch", sa.String(11), nullable=False),
        sa.Column("branch_note", sa.String(500), nullable=True),
        sa.Column("mission", sa.Text(), nullable=True),
        sa.Column("website", sa.String(2000), nullable=True),
        sa.Column("congressional_justification_url", sa.String(2000), nullable=True),
        sa.Column("subtier_agency_count", sa.Integer(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "branch IN ('executive', 'legislative', 'judicial')", name="ck_agencies_branch"
        ),
    )
    op.create_index("ix_agencies_branch_name", "agencies", ["branch", "name"])

    op.create_table(
        "agency_budget_years",
        sa.Column(
            "toptier_code",
            sa.String(4),
            sa.ForeignKey("agencies.toptier_code", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("fiscal_year", sa.SmallInteger(), primary_key=True),
        sa.Column("budgetary_resources", _MONEY, nullable=True),
        sa.Column("obligated", _MONEY, nullable=True),
        sa.Column("outlayed", _MONEY, nullable=True),
        sa.Column("government_budgetary_resources", _MONEY, nullable=True),
        sa.Column("latest_period", sa.SmallInteger(), nullable=True),
        sa.CheckConstraint(
            "latest_period IS NULL OR latest_period BETWEEN 1 AND 12",
            name="ck_agency_budget_years_period",
        ),
    )

    op.create_table(
        "agency_obligation_periods",
        sa.Column("toptier_code", sa.String(4), primary_key=True),
        sa.Column("fiscal_year", sa.SmallInteger(), primary_key=True),
        sa.Column("period", sa.SmallInteger(), primary_key=True),
        sa.Column("cumulative_obligated", _MONEY, nullable=True),
        sa.ForeignKeyConstraint(
            ["toptier_code", "fiscal_year"],
            ["agency_budget_years.toptier_code", "agency_budget_years.fiscal_year"],
            ondelete="CASCADE",
            name="fk_agency_obligation_periods_year",
        ),
        sa.CheckConstraint("period BETWEEN 1 AND 12", name="ck_agency_obligation_periods_period"),
    )

    op.create_table(
        "agency_subcomponents",
        sa.Column(
            "toptier_code",
            sa.String(4),
            sa.ForeignKey("agencies.toptier_code", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("fiscal_year", sa.SmallInteger(), primary_key=True),
        sa.Column("slug", sa.String(200), primary_key=True),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("obligations", _MONEY, nullable=True),
        sa.Column("outlays", _MONEY, nullable=True),
        sa.Column("budgetary_resources", _MONEY, nullable=True),
    )

    op.create_table(
        "federal_register_agencies",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("short_name", sa.String(100), nullable=True),
        sa.Column("slug", sa.String(200), nullable=True),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("agency_url", sa.String(2000), nullable=True),
        sa.Column("url", sa.String(2000), nullable=True),
        sa.Column("toptier_code", sa.String(4), nullable=True),
        sa.Column("link_note", sa.String(500), nullable=True),
        sa.UniqueConstraint("toptier_code", name="uq_federal_register_agencies_toptier"),
    )
    op.create_index(
        "ix_federal_register_agencies_parent", "federal_register_agencies", ["parent_id"]
    )

    op.create_table(
        "federal_register_documents",
        sa.Column("document_number", sa.String(40), primary_key=True),
        sa.Column("kind", sa.String(25), nullable=False),
        sa.Column("subtype", sa.String(100), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("publication_date", sa.Date(), nullable=False),
        sa.Column("signing_date", sa.Date(), nullable=True),
        sa.Column("effective_on", sa.Date(), nullable=True),
        sa.Column("comments_close_on", sa.Date(), nullable=True),
        sa.Column("executive_order_number", sa.Integer(), nullable=True),
        sa.Column("presidential_document_number", sa.String(40), nullable=True),
        sa.Column("proclamation_number", sa.String(40), nullable=True),
        sa.Column("citation", sa.String(100), nullable=True),
        sa.Column("html_url", sa.String(2000), nullable=False),
        sa.Column("pdf_url", sa.String(2000), nullable=True),
        sa.Column("president_name", sa.String(200), nullable=True),
        sa.Column("correction_of", sa.String(40), nullable=True),
        sa.Column("docket_ids", postgresql.ARRAY(sa.String(500)), nullable=False),
        sa.Column("regulation_id_numbers", postgresql.ARRAY(sa.String(100)), nullable=False),
        sa.Column("significant", sa.Boolean(), nullable=True),
        sa.Column("action", sa.Text(), nullable=True),
        sa.Column("abstract", sa.Text(), nullable=True),
        sa.Column("agency_names", postgresql.ARRAY(sa.String(500)), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('presidential_document', 'rule', 'proposed_rule')",
            name="ck_federal_register_documents_kind",
        ),
    )
    op.create_index(
        "ix_federal_register_documents_kind_date",
        "federal_register_documents",
        ["kind", "publication_date"],
    )
    op.create_index(
        "ix_federal_register_documents_date", "federal_register_documents", ["publication_date"]
    )
    op.create_index(
        "ix_federal_register_documents_eo", "federal_register_documents", ["executive_order_number"]
    )
    op.create_index(
        "ix_federal_register_documents_correction_of",
        "federal_register_documents",
        ["correction_of"],
    )

    op.create_table(
        "federal_register_document_agencies",
        sa.Column(
            "document_number",
            sa.String(40),
            sa.ForeignKey("federal_register_documents.document_number", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "agency_id",
            sa.Integer(),
            sa.ForeignKey("federal_register_agencies.id"),
            primary_key=True,
        ),
    )
    op.create_index(
        "ix_federal_register_document_agencies_agency",
        "federal_register_document_agencies",
        ["agency_id"],
    )

    op.create_table(
        "govinfo_packages",
        sa.Column("package_id", sa.String(100), primary_key=True),
        sa.Column("collection", sa.String(12), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("doc_class", sa.String(50), nullable=True),
        sa.Column("date_issued", sa.Date(), nullable=True),
        sa.Column("last_modified", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_govinfo_packages_collection_issued",
        "govinfo_packages",
        ["collection", "date_issued"],
    )

    op.create_table(
        "executive_source_state",
        sa.Column("source", sa.String(40), primary_key=True),
        sa.Column("checkpoint", sa.DateTime(timezone=True), nullable=True),
        sa.Column("full_sweep_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("backlog", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source IN ('federal_register', 'govinfo_presidential', 'congress_nominations')",
            name="ck_executive_source_state_source",
        ),
        sa.CheckConstraint("backlog IS NULL OR backlog >= 0", name="ck_executive_source_backlog"),
    )

    op.create_table(
        "nominations",
        *_nomination_key(),
        sa.Column("citation", sa.String(12), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("organization", sa.String(500), nullable=True),
        sa.Column("received_date", sa.Date(), nullable=True),
        sa.Column("authority_date", sa.Date(), nullable=True),
        sa.Column("is_privileged", sa.Boolean(), nullable=True),
        sa.Column("is_list", sa.Boolean(), nullable=True),
        sa.Column("executive_calendar_number", sa.String(20), nullable=True),
        sa.Column("latest_action_date", sa.Date(), nullable=True),
        sa.Column("latest_action_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("nominee_count", sa.Integer(), nullable=False),
        sa.Column("update_date", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("congress", "citation", name="uq_nominations_citation"),
        sa.CheckConstraint(
            "status IN ('confirmed', 'withdrawn', 'returned', 'rejected', 'reported', 'pending')",
            name="ck_nominations_status",
        ),
        sa.CheckConstraint("nominee_count >= 0", name="ck_nominations_nominee_count"),
    )
    op.create_index("ix_nominations_congress_status", "nominations", ["congress", "status"])
    op.create_index(
        "ix_nominations_congress_received", "nominations", ["congress", "received_date"]
    )

    op.create_table(
        "nomination_positions",
        *_nomination_key(),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("position_title", sa.String(1000), nullable=True),
        sa.Column("organization", sa.String(500), nullable=True),
        sa.Column("division", sa.String(500), nullable=True),
        sa.Column("intro_text", sa.Text(), nullable=True),
        sa.Column("nominee_count", sa.Integer(), nullable=True),
        sa.Column("nominee_name", sa.String(700), nullable=True),
        sa.Column("nominee_state", sa.String(2), nullable=True),
        sa.Column("predecessor_name", sa.String(500), nullable=True),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            _NOMINATION_COLUMNS,
            _NOMINATION_REFS,
            ondelete="CASCADE",
            name="fk_nomination_positions_nomination",
        ),
    )

    op.create_table(
        "nomination_actions",
        *_nomination_key(),
        sa.Column("seq", sa.Integer(), primary_key=True),
        sa.Column("action_date", sa.Date(), nullable=True),
        sa.Column("action_code", sa.String(20), nullable=True),
        sa.Column("action_type", sa.String(50), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            _NOMINATION_COLUMNS,
            _NOMINATION_REFS,
            ondelete="CASCADE",
            name="fk_nomination_actions_nomination",
        ),
    )


def downgrade() -> None:
    op.drop_table("nomination_actions")
    op.drop_table("nomination_positions")
    op.drop_table("nominations")
    op.drop_table("executive_source_state")
    op.drop_table("govinfo_packages")
    op.drop_table("federal_register_document_agencies")
    op.drop_table("federal_register_documents")
    op.drop_table("federal_register_agencies")
    op.drop_table("agency_subcomponents")
    op.drop_table("agency_obligation_periods")
    op.drop_table("agency_budget_years")
    op.drop_table("agencies")
