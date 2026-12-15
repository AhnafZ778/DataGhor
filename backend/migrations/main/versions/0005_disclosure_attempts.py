"""Persist the outcomes of company disclosure requests."""

import sqlalchemy as sa
from alembic import op

revision = "main_disclosure_attempts_0005"
down_revision = "main_disclosure_0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "partner_disclosure_attempts",
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), primary_key=True),
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id"), nullable=False),
        sa.Column("partner_id", sa.Uuid(), sa.ForeignKey("partner_directory.id"), nullable=False),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(32), nullable=True),
        sa.Column("disclosure_id", sa.Uuid(), sa.ForeignKey("partner_disclosures.id"), nullable=True),
    )
    op.create_index(
        "ix_partner_disclosure_attempts_subject_id", "partner_disclosure_attempts", ["subject_id"],
    )
    op.create_index(
        "ix_disclosure_attempts_company_time", "partner_disclosure_attempts", ["company_id", "occurred_at", "request_id"],
    )


def downgrade():
    op.drop_table("partner_disclosure_attempts")
