"""Store the authorized partner disclosure snapshot as encrypted data."""

import sqlalchemy as sa
from alembic import op

revision = "main_disclosure_0004"
down_revision = "main_coursework_0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("partner_disclosures", sa.Column("payload_nonce", sa.LargeBinary(), nullable=True))
    op.add_column("partner_disclosures", sa.Column("payload_ciphertext", sa.LargeBinary(), nullable=True))


def downgrade():
    op.drop_column("partner_disclosures", "payload_ciphertext")
    op.drop_column("partner_disclosures", "payload_nonce")
