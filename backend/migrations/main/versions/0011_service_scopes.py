"""Scope new service vault credentials and keep a notification delivery state."""

import sqlalchemy as sa
from alembic import op

revision = "main_service_scopes_0011"
down_revision = "main_retention_register_0010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("integration_source_links", sa.Column("protection_revision", sa.Integer()))
    op.add_column("secure_api_keys", sa.Column("vault_purposes", sa.JSON()))
    op.add_column("customer_rights_notices", sa.Column("email_sent_at", sa.DateTime(timezone=True)))
    op.add_column("customer_rights_notices", sa.Column("email_next_at", sa.DateTime(timezone=True)))
    op.add_column(
        "customer_rights_notices",
        sa.Column("email_attempts", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_column("customer_rights_notices", "email_attempts")
    op.drop_column("customer_rights_notices", "email_next_at")
    op.drop_column("customer_rights_notices", "email_sent_at")
    op.drop_column("secure_api_keys", "vault_purposes")
    op.drop_column("integration_source_links", "protection_revision")
