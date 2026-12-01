"""GovTrack accountability intake, reconciliation, and historical identities.

Revision ID: 0020
Revises: 0019
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020"
down_revision: Union[str, None] = "0019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "legislator_identities",
        sa.Column("bioguide_id", sa.String(7), primary_key=True),
        sa.Column("govtrack", sa.Integer(), nullable=False),
        sa.Column("first_name", sa.String(200), nullable=False),
        sa.Column("last_name", sa.String(200), nullable=False),
        sa.Column("official_full_name", sa.String(200), nullable=True),
        sa.Column("first_served", sa.Date(), nullable=False),
        sa.Column("last_served", sa.Date(), nullable=False),
        sa.Column("last_chamber", sa.String(6), nullable=False),
        sa.Column("last_state", sa.String(2), nullable=False),
        sa.Column("source_revision", sa.String(40), nullable=False),
        sa.CheckConstraint(
            "last_chamber IN ('house', 'senate') AND first_served <= last_served",
            name="ck_legislator_identities_shape",
        ),
    )
    op.create_index("ix_legislator_identities_govtrack", "legislator_identities", ["govtrack"])

    op.create_table(
        "accountability_intake",
        sa.Column("revision", sa.String(40), primary_key=True),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("records", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("record_count > 0", name="ck_accountability_intake_count"),
    )

    op.create_table(
        "accountability_reconciliations",
        sa.Column(
            "revision",
            sa.String(40),
            sa.ForeignKey("accountability_intake.revision", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("previous_revision", sa.String(40), nullable=True),
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("manifest_sha256", sa.String(64), nullable=False),
        sa.Column("source_records", sa.Integer(), nullable=False),
        sa.Column("published", sa.Integer(), nullable=False),
        sa.Column("withheld_review", sa.Integer(), nullable=False),
        sa.Column("withheld_ambiguous", sa.Integer(), nullable=False),
        sa.Column("withheld_identity", sa.Integer(), nullable=False),
        sa.Column("withheld_manual", sa.Integer(), nullable=False),
        sa.Column("baseline", sa.Integer(), nullable=False),
        sa.Column("unchanged", sa.Integer(), nullable=False),
        sa.Column("corrected", sa.Integer(), nullable=False),
        sa.Column("new", sa.Integer(), nullable=False),
        sa.Column("removed", sa.Integer(), nullable=False),
        sa.CheckConstraint(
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

    op.create_table(
        "accountability_records",
        sa.Column(
            "revision",
            sa.String(40),
            sa.ForeignKey("accountability_reconciliations.revision", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("record_sha256", sa.String(64), primary_key=True),
        sa.Column("case_id", sa.String(20), nullable=False),
        sa.Column("source_occurrences", sa.Integer(), nullable=False),
        sa.Column("person", sa.Integer(), nullable=False),
        sa.Column("bioguide_id", sa.String(7), nullable=True),
        sa.Column("identity_status", sa.String(10), nullable=False),
        sa.Column("identity_note", sa.String(500), nullable=True),
        sa.Column("lineage", sa.String(10), nullable=False),
        sa.Column("reviewed", sa.Boolean(), nullable=False),
        sa.Column("case_status", sa.String(20), nullable=False),
        sa.Column("source_status", sa.String(12), nullable=False),
        sa.Column("topic_tags", postgresql.ARRAY(sa.String(40)), nullable=False),
        sa.Column("outcome_tags", postgresql.ARRAY(sa.String(40)), nullable=False),
        sa.Column("first_date", sa.Date(), nullable=False),
        sa.Column("last_date", sa.Date(), nullable=False),
        sa.Column("record", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint(
            "case_status IN ('published', 'withheld_review', 'withheld_ambiguous', "
            "'withheld_identity', 'withheld_manual')",
            name="ck_accountability_records_case_status",
        ),
        sa.CheckConstraint(
            "lineage IN ('baseline', 'unchanged', 'corrected', 'new')",
            name="ck_accountability_records_lineage",
        ),
        sa.CheckConstraint(
            "identity_status IN ('matched', 'unmapped', 'ambiguous') "
            "AND (identity_status = 'matched') = (bioguide_id IS NOT NULL)",
            name="ck_accountability_records_identity",
        ),
        sa.CheckConstraint(
            "source_status IN ('resolved', 'unresolved', 'unspecified')",
            name="ck_accountability_records_source_status",
        ),
        sa.CheckConstraint(
            "source_occurrences >= 1 AND first_date <= last_date",
            name="ck_accountability_records_shape",
        ),
        sa.CheckConstraint(
            "case_status <> 'published' OR (identity_status = 'matched' AND reviewed "
            "AND source_occurrences = 1)",
            name="ck_accountability_records_publishable",
        ),
    )
    op.create_index(
        "ix_accountability_records_published",
        "accountability_records",
        ["revision", "case_status", "first_date"],
    )
    op.create_index(
        "ix_accountability_records_member", "accountability_records", ["revision", "bioguide_id"]
    )
    op.create_index("ix_accountability_records_case_id", "accountability_records", ["case_id"])


def downgrade() -> None:
    op.drop_table("accountability_records")
    op.drop_table("accountability_reconciliations")
    op.drop_table("accountability_intake")
    op.drop_table("legislator_identities")
