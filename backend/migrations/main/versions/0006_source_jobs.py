"""Add tenant-scoped storefront linkage and durable source acknowledgments."""

import sqlalchemy as sa
from alembic import op

revision = "main_source_jobs_0006"
down_revision = "main_disclosure_attempts_0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("catalog_disputes", sa.Column("resolved_at", sa.DateTime(timezone=True)))
    op.create_table(
        "integration_source_scans",
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), primary_key=True),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("findings", sa.Integer(), nullable=False),
    )
    op.create_table(
        "integration_source_links",
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), primary_key=True),
        sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id"), primary_key=True),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("reference", sa.String(80), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "source", "reference"),
    )
    op.create_table(
        "integration_source_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("subject_id", sa.Uuid(), sa.ForeignKey("subjects.id"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("enqueued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True)),
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("company_id", "kind", "action_id"),
    )
    op.create_index("ix_integration_source_jobs_subject_id", "integration_source_jobs", ["subject_id"])
    op.create_index(
        "ix_integration_source_jobs_pending", "integration_source_jobs",
        ["company_id", "acknowledged_at", "enqueued_at"],
    )


def downgrade():
    op.drop_column("catalog_disputes", "resolved_at")
    op.drop_table("integration_source_jobs")
    op.drop_table("integration_source_links")
    op.drop_table("integration_source_scans")
