"""Add scoped retention exceptions and a separate processing register."""

import sqlalchemy as sa
from alembic import op

revision = "main_retention_register_0010"
down_revision = "main_feature_completion_0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "storage_retention_exceptions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("erasure_id", sa.Uuid(), sa.ForeignKey("storage_erasure_requests.id"), nullable=False),
        sa.Column("record_id", sa.Uuid(), nullable=False),
        sa.Column("basis", sa.String(240), nullable=False),
        sa.Column("expires_on", sa.Date()),
        sa.Column("review_on", sa.Date()),
        sa.Column("proceeding", sa.String(120)),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True)),
        sa.Column("nonce", sa.LargeBinary()),
        sa.Column("ciphertext", sa.LargeBinary()),
        sa.Column("purged_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("erasure_id", "record_id"),
    )
    op.create_index("ix_retention_exception_company", "storage_retention_exceptions", ["company_id", "erasure_id"])
    op.create_table(
        "storage_processing_register",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("statement", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("recorded_by", sa.Uuid(), nullable=False),
        sa.Column("supersedes", sa.Uuid(), sa.ForeignKey("storage_processing_register.id")),
    )
    op.create_index("ix_processing_register_company", "storage_processing_register", ["company_id", "closed_at"])

    # Prior archives stored invoice anniversaries. Move their purge date forward
    # to the fiscal boundary used by the new retention policy.
    op.execute("""
        UPDATE storage_retained_vat
        SET expires_on = make_date(
            extract(year from expires_on)::integer + CASE WHEN extract(month from expires_on) >= 7 THEN 1 ELSE 0 END,
            7, 1
        )
    """)


def downgrade():
    op.drop_table("storage_processing_register")
    op.drop_table("storage_retention_exceptions")
