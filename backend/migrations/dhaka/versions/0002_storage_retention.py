"""Add the storage and retention feature tables."""

import sqlalchemy as sa
from alembic import op

revision = "dhaka_storage_0002"
down_revision = "dhaka_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "storage_encrypted_backups",
        sa.Column("record_id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("nonce", sa.LargeBinary(), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("record_id"),
    )
    op.create_index(
        "ix_backup_company_subject",
        "storage_encrypted_backups",
        ["company_id", "subject_id"],
        unique=False,
    )


def downgrade():
    op.drop_index("ix_backup_company_subject", table_name="storage_encrypted_backups")
    op.drop_table("storage_encrypted_backups")
