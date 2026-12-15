"""Reserve vault nonces beyond token deletion and store receipt anchors off Main."""

import sqlalchemy as sa
from alembic import op

revision = "dhaka_independent_evidence_0005"
down_revision = "dhaka_vault_purpose_0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("secure_vault_nonces", sa.Column("nonce", sa.LargeBinary(), primary_key=True))
    op.execute("INSERT INTO secure_vault_nonces (nonce) SELECT nonce FROM secure_vault_tokens")
    op.create_table(
        "storage_receipt_anchors",
        sa.Column("company_id", sa.Uuid(), primary_key=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("seal", sa.String(64), nullable=False),
    )


def downgrade():
    op.drop_table("storage_receipt_anchors")
    op.drop_table("secure_vault_nonces")
