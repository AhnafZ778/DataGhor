# Owner: Tabassum Islam Masratul
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import MainBase


class Partner(MainBase):
    __tablename__ = "partner_directory"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(16))


class Disclosure(MainBase):
    __tablename__ = "partner_disclosures"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), index=True)
    partner_id: Mapped[UUID] = mapped_column(ForeignKey("partner_directory.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(32))
    shared_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload_nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    payload_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)


class DisclosureAttempt(MainBase):
    __tablename__ = "partner_disclosure_attempts"
    __table_args__ = (Index("ix_disclosure_attempts_company_time", "company_id", "occurred_at", "request_id"),)

    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), index=True)
    partner_id: Mapped[UUID] = mapped_column(ForeignKey("partner_directory.id"))
    purpose: Mapped[str] = mapped_column(String(32))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(32))
    disclosure_id: Mapped[UUID | None] = mapped_column(ForeignKey("partner_disclosures.id"))
    evidence: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class Correction(MainBase):
    __tablename__ = "partner_corrections"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), index=True)
    field: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    document_kind: Mapped[str] = mapped_column(String(12))
    document_nonce: Mapped[bytes] = mapped_column(LargeBinary)
    document_ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    proposed_value: Mapped[str] = mapped_column(String(240))
    reviewed_by: Mapped[UUID | None]
    refusal_reason: Mapped[str | None] = mapped_column(Text)
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    customer_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reporting_reference: Mapped[str | None] = mapped_column(String(120))


class Notice(MainBase):
    __tablename__ = "partner_notices"

    action_id: Mapped[UUID] = mapped_column(primary_key=True)
    partner_id: Mapped[UUID] = mapped_column(ForeignKey("partner_directory.id"), primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), index=True)
    action_type: Mapped[str] = mapped_column(String(16))
    delivered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Checkout(MainBase):
    __tablename__ = "partner_checkout_attempts"
    __table_args__ = (UniqueConstraint("session_id"), UniqueConstraint("stripe_subscription"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    plan: Mapped[str] = mapped_column(String(16))
    price_id: Mapped[str] = mapped_column(String(80))
    session_id: Mapped[str | None] = mapped_column(String(120))
    stripe_subscription: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    current_payment: Mapped[bool]
    access_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentEvent(MainBase):
    __tablename__ = "partner_payment_events"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CustomerRightsNotice(MainBase):
    __tablename__ = "customer_rights_notices"
    __table_args__ = (
        ForeignKeyConstraint(["company_id", "subject_id"], ["subjects.company_id", "subjects.id"]),
        Index("ix_rights_notice_customer", "company_id", "subject_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID]
    subject_id: Mapped[UUID]
    correction_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
