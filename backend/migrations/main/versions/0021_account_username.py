"""Give each account a login independent of its verification inbox."""
import sqlalchemy as sa
from alembic import op

revision = "main_account_username_0021"
down_revision = "main_staff_recovery_0020"


def upgrade():
    op.add_column("catalog_accounts", sa.Column("username", sa.String(64)))
    # Keep helper aliases stable. Reserve staff usernames for the seeded identities.
    op.execute("""
        WITH names AS (
            SELECT id, lower(split_part(email, '@', 1)) AS candidate,
                   email IN ('admin@gmail.com', 'reviewer@gmail.com') AS staff,
                   email LIKE '%@example.test' AS fixture
            FROM catalog_accounts
        ), ranked AS (
            SELECT *, row_number() OVER (PARTITION BY candidate ORDER BY staff DESC, fixture DESC, id) AS pos
            FROM names
        )
        UPDATE catalog_accounts AS a SET username =
            CASE WHEN pos = 1 AND candidate ~ '^[a-z0-9._-]{1,64}$'
                      AND candidate !~ '^account-[0-9a-f]{32}$'
                      AND (staff OR candidate NOT IN ('admin', 'reviewer'))
                 THEN candidate ELSE 'account-' || replace(a.id::text, '-', '') END
        FROM ranked WHERE ranked.id = a.id
    """)
    op.alter_column("catalog_accounts", "username", nullable=False)
    op.create_unique_constraint("catalog_accounts_username_key", "catalog_accounts", ["username"])
    op.drop_constraint("catalog_accounts_email_key", "catalog_accounts", type_="unique")


def downgrade():
    # Reject rollback if shared inboxes exist. Never merge or delete accounts.
    op.create_unique_constraint("catalog_accounts_email_key", "catalog_accounts", ["email"])
    op.drop_column("catalog_accounts", "username")
