from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, Text, UniqueConstraint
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
