from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import MainBase


class SourceLink(MainBase):
    __tablename__ = "integration_source_links"
    __table_args__ = (UniqueConstraint("company_id", "source", "reference"),)

    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), primary_key=True)
    source: Mapped[str] = mapped_column(String(50))
    reference: Mapped[str] = mapped_column(String(80))
    record_id: Mapped[UUID | None]
    policy_fields: Mapped[list | None] = mapped_column(JSON)
    protection_revision: Mapped[int | None]
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SourceJob(MainBase):
    __tablename__ = "integration_source_jobs"
    __table_args__ = (
        UniqueConstraint("company_id", "kind", "action_id"),
        Index("ix_integration_source_jobs_pending", "company_id", "acknowledged_at", "enqueued_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"))
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    action_id: Mapped[UUID]
    enqueued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class SourceScan(MainBase):
    __tablename__ = "integration_source_scans"

    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    scanned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))
    findings: Mapped[int] = mapped_column(Integer)


class ExportPage(MainBase):
    __tablename__ = "integration_export_pages"

    job_id: Mapped[UUID] = mapped_column(ForeignKey("integration_source_jobs.id", ondelete="CASCADE"), primary_key=True)
    page: Mapped[int] = mapped_column(primary_key=True)
    snapshot: Mapped[str] = mapped_column(String(64))
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
