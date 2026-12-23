# Owner: Anik Rahman
from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import MainBase


class Account(MainBase):
    __tablename__ = "catalog_accounts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID | None] = mapped_column(ForeignKey("companies.id"))
    subject_id: Mapped[UUID | None] = mapped_column(ForeignKey("subjects.id"), index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str] = mapped_column(String(254))
    phone: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(180))
    role: Mapped[str] = mapped_column(String(32))
    identity_nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    identity_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)


class CompanyApplication(MainBase):
    __tablename__ = "catalog_company_applications"

    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    trade_license: Mapped[str] = mapped_column(String(100))
    registration_number: Mapped[str] = mapped_column(String(35))
    officer_email: Mapped[str] = mapped_column(String(254))
    state: Mapped[str] = mapped_column(String(16), index=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[UUID | None]


class Consent(MainBase):
    __tablename__ = "catalog_consents"

    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(32), primary_key=True)
    granted: Mapped[bool]
    notice_version: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Finding(MainBase):
    __tablename__ = "catalog_findings"
    __table_args__ = (UniqueConstraint("company_id", "source", "column_label"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    source: Mapped[str] = mapped_column(String(260))
    column_label: Mapped[str] = mapped_column(String(128))
    column_type: Mapped[str] = mapped_column(String(128))
    indicators: Mapped[list] = mapped_column(JSON)
    suggested_category: Mapped[str] = mapped_column(String(16))
    reviewed_category: Mapped[str | None] = mapped_column(String(16))
    reviewed_by: Mapped[UUID | None]
    token_purpose: Mapped[str | None] = mapped_column(String(32))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Dispute(MainBase):
    __tablename__ = "catalog_disputes"

    correction_id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    authority_requested: Mapped[bool]
    authority_reference: Mapped[str | None] = mapped_column(String(120))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScannerFixture(MainBase):
    __tablename__ = "catalog_demo_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    national_id: Mapped[str] = mapped_column(String(17))
    mobile: Mapped[str] = mapped_column(String(16))
    diagnosis: Mapped[str] = mapped_column(String(80))
    bank_account: Mapped[str] = mapped_column(String(35))
    public_title: Mapped[str] = mapped_column(String(80))
