"""Keep scoped staff export decisions and their incident history together."""
import sqlalchemy as sa
from alembic import op

revision = "main_export_cases_0013"
down_revision = "main_source_policy_fields_0012"


def upgrade():
    op.add_column("secure_api_keys", sa.Column("export_scope", sa.JSON()))
    op.create_table(
        "export_reviews",
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), primary_key=True),
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("key_id", sa.Uuid()),
        sa.Column("partner_id", sa.Uuid()),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("decision", sa.JSON(), nullable=False),
        sa.Column("events", sa.JSON(), nullable=False),
        sa.Column("notice", sa.JSON()),
    )
    op.create_index("ix_reviews_time", "export_reviews", ["company_id", "created_at"])


def downgrade():
    op.drop_table("export_reviews")
    op.drop_column("secure_api_keys", "export_scope")
