"""Track which linked fields belong to the reviewed source policy."""

import sqlalchemy as sa
from alembic import op

revision = "main_source_policy_fields_0012"
down_revision = "main_service_scopes_0011"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("integration_source_links", sa.Column("policy_fields", sa.JSON()))


def downgrade():
    op.drop_column("integration_source_links", "policy_fields")
