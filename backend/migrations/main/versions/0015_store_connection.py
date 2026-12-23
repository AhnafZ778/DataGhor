"""One pending invitation or installation per company."""
import sqlalchemy as sa
from alembic import op

revision = "main_store_connection_0015"
down_revision = "main_gateway_0014"


def upgrade():
    op.create_table(
        "integration_store_connections",
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), primary_key=True),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("digest", sa.String(64)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reference", sa.String(80)),
        sa.Column("key_ids", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("integration_store_connections")
