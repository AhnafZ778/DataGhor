"""Transaction-bound authorization and decision ledger for outgoing disclosures."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import MainBase
from app.features.secure_access.access_keys import ExportScope, service_actor
from app.features.secure_access.models import ApiKey


class Review(MainBase):
    __tablename__ = "export_reviews"
    __table_args__ = (Index("ix_reviews_time", "company_id", "created_at"),)

    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    key_id: Mapped[UUID | None]
    partner_id: Mapped[UUID | None]
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    decision: Mapped[dict] = mapped_column(JSON)
    events: Mapped[list] = mapped_column(JSON)
    assessment: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    notice: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


def event(label, actor):
    return {"at": datetime.now(UTC).isoformat(), "action": label, "actor": str(actor.actor_id)}


def reserve(db, actor, body, key_id=None, route=""):
    identity = (actor.company_id, body.request_id)
    fingerprint = sha256((route + body.model_dump_json()).encode()).hexdigest()
    created = db.scalar(insert(Review).values(
        company_id=actor.company_id, request_id=body.request_id, created_at=datetime.now(UTC),
        fingerprint=fingerprint, status="open", key_id=key_id, decision={}, events=[],
    ).on_conflict_do_nothing().returning(Review.request_id))
    row = db.get(Review, identity)
    if row.fingerprint != fingerprint or row.key_id != key_id:
        raise HTTPException(409, "Request ID already used for another operation.")
    return row, created is not None


def authorize(credentials, db, services):
    # Authenticate before associating a request with any tenant. A valid key
    # with the wrong mode still produces an auditable refusal in that tenant.
    authorization = f"Bearer {credentials.credentials}" if credentials else None
    actor = service_actor(authorization, db, services, operation="gateway")
    key = db.get(ApiKey, actor.actor_id, with_for_update=True, populate_existing=True)
    if not key or key.revoked_at or key.paused_case_id:
        raise HTTPException(401, "Service key is inactive.")
    scope = ExportScope.model_validate(key.export_scope) if key.export_scope else None
    return actor, scope


def record(db, row, actor, decision, *, high_risk=False):
    row.decision = decision
    row.status = "delivered" if decision["allowed"] else "blocked"
    row.events = [event(decision["reason"], actor)]
    if decision["allowed"]:
        return
    # The service key lock serializes decisions. Replayed IDs never reach here.
    prior = db.scalar(select(func.count()).select_from(Review).where(
        Review.company_id == actor.company_id, Review.key_id == actor.actor_id,
        Review.request_id != row.request_id,
        Review.created_at >= datetime.now(UTC) - timedelta(minutes=10),
        Review.decision["allowed"].as_boolean().is_(False),
    ))
    if prior >= 2:
        high_risk = True
        row.events = [*row.events, event("At least 3 denials on this key in 10 minutes", actor)]
    if high_risk:
        row.status = "open"
