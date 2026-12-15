"""Store the encrypted source snapshot for reviewed exports."""

import sqlalchemy as sa
from alembic import op

revision = "main_source_exports_0007"
down_revision = "main_source_jobs_0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("secure_export_requests", sa.Column("source_nonce", sa.LargeBinary(), nullable=True))
    op.add_column("secure_export_requests", sa.Column("source_ciphertext", sa.LargeBinary(), nullable=True))
    op.add_column("secure_export_requests", sa.Column("snapshot_digest", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("secure_export_requests", "snapshot_digest")
    op.drop_column("secure_export_requests", "source_ciphertext")
    op.drop_column("secure_export_requests", "source_nonce")
