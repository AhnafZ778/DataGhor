"""Create shared company and subject identifiers."""
import sqlalchemy as sa
from alembic import op

revision = "main_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("companies", sa.Column("id", sa.Uuid(), primary_key=True),
                    sa.Column("name", sa.String(120), nullable=False))
    op.create_table(
        "subjects",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id"), nullable=False),
        sa.Column("display_name", sa.String(120)),
        sa.Column("erasure_requested_at", sa.DateTime(timezone=True)),
        sa.Column("erased_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("company_id", "id", name="subjects_company_id_id_key"),
    )
    op.create_index("ix_subjects_company_id", "subjects", ["company_id"])


def downgrade():
    op.drop_table("subjects")
    op.drop_table("companies")
