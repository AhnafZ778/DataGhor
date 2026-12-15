"""Keep the policy inputs and disclosed field names for recorded decisions."""

import sqlalchemy as sa
from alembic import op

revision = "main_disclosure_evidence_0008"
down_revision = "main_source_exports_0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("partner_disclosure_attempts", sa.Column("evidence", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("partner_disclosure_attempts", "evidence")
