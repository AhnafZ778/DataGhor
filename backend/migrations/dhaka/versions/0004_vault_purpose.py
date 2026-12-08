"""Bind protected values to the purpose authorized at tokenization."""

import sqlalchemy as sa
from alembic import op

revision = "dhaka_vault_purpose_0004"
down_revision = "dhaka_coursework_0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("secure_vault_tokens", sa.Column("purpose", sa.String(32), nullable=True))
    op.execute("UPDATE secure_vault_tokens SET purpose = 'legacy_requires_retokenization'")
    op.alter_column("secure_vault_tokens", "purpose", nullable=False)


def downgrade():
    op.drop_column("secure_vault_tokens", "purpose")
