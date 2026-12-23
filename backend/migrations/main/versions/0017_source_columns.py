"""Keep the approved source's discovered headings with the inventory."""
import sqlalchemy as sa
from alembic import op

revision = "main_source_columns_0017"
down_revision = "main_store_sync_0016"


def upgrade():
    op.add_column("integration_store_sync", sa.Column("headings", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("integration_store_sync", "headings")
