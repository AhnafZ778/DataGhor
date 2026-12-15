"""Store source protection policy, export pages and customer rights notices."""

import sqlalchemy as sa
from alembic import op

revision = "main_feature_completion_0009"
down_revision = "main_disclosure_evidence_0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("catalog_findings", sa.Column("token_purpose", sa.String(32)))
    op.add_column("integration_source_links", sa.Column("record_id", sa.Uuid()))
    op.create_table(
        "integration_export_pages",
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("integration_source_jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("page", sa.Integer(), primary_key=True),
        sa.Column("snapshot", sa.String(64), nullable=False),
        sa.Column("nonce", sa.LargeBinary(), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "customer_rights_notices",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("correction_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["company_id", "subject_id"], ["subjects.company_id", "subjects.id"]),
    )
    op.create_index("ix_rights_notice_customer", "customer_rights_notices", ["company_id", "subject_id", "created_at"])


def downgrade():
    op.drop_table("customer_rights_notices")
    op.drop_table("integration_export_pages")
    op.drop_column("integration_source_links", "record_id")
    op.drop_column("catalog_findings", "token_purpose")
