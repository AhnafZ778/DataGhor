"""Rotate the recovery link independently of worker delivery retries."""
import sqlalchemy as sa
from alembic import op

revision = "main_staff_recovery_0020"
down_revision = "main_staff_pause_0019"


def upgrade():
    op.add_column("export_alerts", sa.Column("mail_id", sa.Uuid(), nullable=False,
                                           server_default=sa.text("gen_random_uuid()")))
    op.add_column("export_alerts", sa.Column("failure", sa.String(160), nullable=True))


def downgrade():
    op.drop_column("export_alerts", "failure")
    op.drop_column("export_alerts", "mail_id")
