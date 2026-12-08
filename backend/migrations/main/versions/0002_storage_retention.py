"""Add the storage and retention feature tables."""

import sqlalchemy as sa
from alembic import op

revision = "main_storage_0002"
down_revision = "main_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "storage_consent_receipts",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("previous_digest", sa.String(length=64), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.CheckConstraint(
            "(payload ->> 'event_id') IS NOT DISTINCT FROM event_id::text AND (payload ->> 'company_id') IS NOT DISTINCT FROM company_id::text",
            name="ck_storage_receipt_signed_identity",
        ),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("company_id", "sequence"),
        sa.UniqueConstraint("company_id", "event_id", name="uq_storage_receipt_company_event"),
    )
    op.create_table(
        "storage_receipt_heads",
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("seal", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.PrimaryKeyConstraint("company_id"),
    )
    op.create_table(
        "storage_erasure_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hold_reference", sa.String(length=80), nullable=True),
        sa.Column("hold_review_on", sa.Date(), nullable=True),
        sa.Column("notices", sa.JSON(), nullable=False),
        sa.Column("failure", sa.String(length=180), nullable=True),
        sa.ForeignKeyConstraint(
            ["company_id", "subject_id"],
            ["subjects.company_id", "subjects.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_erasure_company_status",
        "storage_erasure_requests",
        ["company_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_erasure_work_due", "storage_erasure_requests", ["status", "available_at"], unique=False
    )
    op.create_index(
        "uq_erasure_active_subject",
        "storage_erasure_requests",
        ["company_id", "subject_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'refused'"),
    )
    op.create_table(
        "storage_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id", "subject_id"],
            ["subjects.company_id", "subjects.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_storage_records_company_subject",
        "storage_records",
        ["company_id", "subject_id"],
        unique=False,
    )
    op.create_table(
        "storage_vat_invoices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_ref", sa.String(length=48), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("amount_bdt", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id", "subject_id"],
            ["subjects.company_id", "subjects.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_vat_invoice_company_subject",
        "storage_vat_invoices",
        ["company_id", "subject_id"],
        unique=False,
    )
    op.create_table(
        "storage_retained_vat",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("erasure_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_ref", sa.String(length=48), nullable=False),
        sa.Column("legal_basis", sa.String(length=120), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=False),
        sa.Column("hold_reference", sa.String(length=80), nullable=True),
        sa.Column("hold_review_on", sa.Date(), nullable=True),
        sa.Column("nonce", sa.LargeBinary(), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.id"],
        ),
        sa.ForeignKeyConstraint(
            ["erasure_id"],
            ["storage_erasure_requests.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_retained_vat_company_expiry",
        "storage_retained_vat",
        ["company_id", "expires_on"],
        unique=False,
    )
    op.create_table(
        "storage_sync_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("record_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["record_id"], ["storage_records.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("record_id", "version", name="uq_storage_sync_record_version"),
    )
    op.create_index(
        "ix_storage_sync_due", "storage_sync_jobs", ["status", "available_at"], unique=False
    )


def downgrade():
    op.drop_index("ix_storage_sync_due", table_name="storage_sync_jobs")
    op.drop_table("storage_sync_jobs")
    op.drop_index("ix_retained_vat_company_expiry", table_name="storage_retained_vat")
    op.drop_table("storage_retained_vat")
    op.drop_index("ix_vat_invoice_company_subject", table_name="storage_vat_invoices")
    op.drop_table("storage_vat_invoices")
    op.drop_index("ix_storage_records_company_subject", table_name="storage_records")
    op.drop_table("storage_records")
    op.drop_index(
        "uq_erasure_active_subject",
        table_name="storage_erasure_requests",
        postgresql_where=sa.text("status <> 'refused'"),
    )
    op.drop_index("ix_erasure_work_due", table_name="storage_erasure_requests")
    op.drop_index("ix_erasure_company_status", table_name="storage_erasure_requests")
    op.drop_table("storage_erasure_requests")
    op.drop_table("storage_receipt_heads")
    op.drop_table("storage_consent_receipts")
