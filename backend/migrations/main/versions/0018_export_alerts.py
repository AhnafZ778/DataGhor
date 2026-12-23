"""Count blocked bulk exports per credential and queue a single alert on revocation."""
import sqlalchemy as sa
from alembic import op

revision = "main_export_alerts_0018"
down_revision = "main_source_columns_0017"


def upgrade():
    op.add_column("secure_api_keys", sa.Column("bulk_blocks", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "export_alerts",
        sa.Column("key_id", sa.Uuid(), sa.ForeignKey("secure_api_keys.id"), primary_key=True),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["company_id", "request_id"], ["export_reviews.company_id", "export_reviews.request_id"]),
    )


def downgrade():
    op.drop_table("export_alerts")
    op.drop_column("secure_api_keys", "bulk_blocks")
