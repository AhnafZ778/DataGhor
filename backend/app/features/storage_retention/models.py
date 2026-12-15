# Owner: Ahnaf Zakaria
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import DhakaBase, MainBase


class LinkedRecord(MainBase):
    __tablename__ = "storage_records"
    __table_args__ = (
        ForeignKeyConstraint(["company_id", "subject_id"], ["subjects.company_id", "subjects.id"]),
        Index("ix_storage_records_company_subject", "company_id", "subject_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID]
    subject_id: Mapped[UUID]
    label: Mapped[str] = mapped_column(String(80))
    values: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    version: Mapped[int]


class SyncJob(MainBase):
    __tablename__ = "storage_sync_jobs"
    __table_args__ = (
        UniqueConstraint("record_id", "version", name="uq_storage_sync_record_version"),
        Index("ix_storage_sync_due", "status", "available_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    record_id: Mapped[UUID] = mapped_column(ForeignKey("storage_records.id", ondelete="CASCADE"))
    version: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int]
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BackupRecord(DhakaBase):
    __tablename__ = "storage_encrypted_backups"
    __table_args__ = (Index("ix_backup_company_subject", "company_id", "subject_id"),)

    record_id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID]
    subject_id: Mapped[UUID]
    version: Mapped[int]
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)


class ReceiptHead(MainBase):
    __tablename__ = "storage_receipt_heads"

    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    sequence: Mapped[int]
    digest: Mapped[str] = mapped_column(String(64))
    seal: Mapped[str] = mapped_column(String(64))


class Receipt(MainBase):
    __tablename__ = "storage_consent_receipts"
    __table_args__ = (
        UniqueConstraint("company_id", "event_id", name="uq_storage_receipt_company_event"),
        CheckConstraint(
            "(payload ->> 'event_id') IS NOT DISTINCT FROM event_id::text AND "
            "(payload ->> 'company_id') IS NOT DISTINCT FROM company_id::text",
            name="ck_storage_receipt_signed_identity",
        ),
    )

    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    sequence: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[UUID]
    payload: Mapped[dict] = mapped_column(JSON)
    previous_digest: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64))


class VatInvoice(MainBase):
    __tablename__ = "storage_vat_invoices"
    __table_args__ = (
        ForeignKeyConstraint(["company_id", "subject_id"], ["subjects.company_id", "subjects.id"]),
        Index("ix_vat_invoice_company_subject", "company_id", "subject_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID]
    subject_id: Mapped[UUID]
    invoice_ref: Mapped[str] = mapped_column(String(48))
    issued_on: Mapped[date] = mapped_column(Date)
    amount_bdt: Mapped[int]


class ErasureRequest(MainBase):
    __tablename__ = "storage_erasure_requests"
    __table_args__ = (
        ForeignKeyConstraint(["company_id", "subject_id"], ["subjects.company_id", "subjects.id"]),
        Index("ix_erasure_company_status", "company_id", "status"),
        Index("ix_erasure_work_due", "status", "available_at"),
        Index(
            "uq_erasure_active_subject",
            "company_id",
            "subject_id",
            unique=True,
            postgresql_where=text("status <> 'refused'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID]
    subject_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(String(24))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    hold_reference: Mapped[str | None] = mapped_column(String(80))
    hold_review_on: Mapped[date | None] = mapped_column(Date)
    notices: Mapped[list[dict]] = mapped_column(JSON)
    failure: Mapped[str | None] = mapped_column(String(180))


class ArchivedVat(MainBase):
    __tablename__ = "storage_retained_vat"
    __table_args__ = (Index("ix_retained_vat_company_expiry", "company_id", "expires_on"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"))
    erasure_id: Mapped[UUID] = mapped_column(ForeignKey("storage_erasure_requests.id"))
    invoice_ref: Mapped[str] = mapped_column(String(48))
    legal_basis: Mapped[str] = mapped_column(String(120))
    expires_on: Mapped[date] = mapped_column(Date)
    hold_reference: Mapped[str | None] = mapped_column(String(80))
    hold_review_on: Mapped[date | None] = mapped_column(Date)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)


class ReceiptAnchor(DhakaBase):
    __tablename__ = "storage_receipt_anchors"

    company_id: Mapped[UUID] = mapped_column(primary_key=True)
    sequence: Mapped[int]
    digest: Mapped[str] = mapped_column(String(64))
    seal: Mapped[str] = mapped_column(String(64))


class RetentionException(MainBase):
    __tablename__ = "storage_retention_exceptions"
    __table_args__ = (
        UniqueConstraint("erasure_id", "record_id"),
        Index("ix_retention_exception_company", "company_id", "erasure_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"))
    erasure_id: Mapped[UUID] = mapped_column(ForeignKey("storage_erasure_requests.id"))
    record_id: Mapped[UUID]
    basis: Mapped[str] = mapped_column(String(240))
    expires_on: Mapped[date | None]
    review_on: Mapped[date | None]
    proceeding: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[UUID]
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProcessingEntry(MainBase):
    __tablename__ = "storage_processing_register"
    __table_args__ = (Index("ix_processing_register_company", "company_id", "closed_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"))
    statement: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recorded_by: Mapped[UUID]
    supersedes: Mapped[UUID | None] = mapped_column(ForeignKey("storage_processing_register.id"))
