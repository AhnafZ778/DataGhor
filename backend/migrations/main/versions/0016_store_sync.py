"""Persist a connection-specific inventory and the administrator's selection."""
import sqlalchemy as sa
from alembic import op

revision = "main_store_sync_0016"
down_revision = "main_store_connection_0015"


def upgrade():
    op.add_column("integration_source_links", sa.Column("sync_run", sa.Uuid()))
    op.create_table(
        "integration_store_sync",
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), primary_key=True),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("ids", sa.JSON(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("run", sa.Uuid()),
        sa.Column("scope", sa.String(12), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("filter_ids", sa.JSON(), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("heartbeat", sa.DateTime(timezone=True)),
        sa.Column("warning", sa.String(180)),
    )


def downgrade():
    op.drop_table("integration_store_sync")
    op.drop_column("integration_source_links", "sync_run")
