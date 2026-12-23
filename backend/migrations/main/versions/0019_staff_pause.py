"""Allow repeatable staff key pauses without changing permanent revocations."""
import sqlalchemy as sa
from alembic import op

revision = "main_staff_pause_0019"
down_revision = "main_export_alerts_0018"


def upgrade():
    op.add_column("secure_api_keys", sa.Column("paused_case_id", sa.Uuid(), nullable=True))
    op.drop_constraint("export_alerts_pkey", "export_alerts", type_="primary")
    op.create_primary_key("export_alerts_pkey", "export_alerts", ["key_id", "request_id"])


def downgrade():
    # The old schema cannot represent a pause. Never silently re-enable a key.
    conn = op.get_bind()
    if conn.scalar(sa.text("SELECT EXISTS (SELECT FROM secure_api_keys WHERE paused_case_id IS NOT NULL)")):
        raise RuntimeError("Resolve active staff pauses before downgrade.")
    if conn.scalar(sa.text("SELECT EXISTS (SELECT key_id FROM export_alerts GROUP BY key_id HAVING count(*) > 1)")):
        raise RuntimeError("Downgrade would discard earlier alerts.")
    op.drop_constraint("export_alerts_pkey", "export_alerts", type_="primary")
    op.create_primary_key("export_alerts_pkey", "export_alerts", ["key_id"])
    op.drop_column("secure_api_keys", "paused_case_id")
