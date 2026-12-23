from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import DateTime, select
from sqlalchemy.orm import Session

from app.core.models import Subject
from app.features.catalog_consent.models import Consent
from app.features.partner_corrections.models import DisclosureAttempt, Partner
from app.features.storage_retention.models import Receipt


class DecisionEvidence(BaseModel):
    policy_version: str | None = None
    method: str
    path: str
    partner: str
    partner_state: str
    consent: Literal["granted", "withdrawn", "missing"]
    receipt_sequence: int | None
    notice_version: str | None
    fields: list[str]


class ShareResult(BaseModel):
    request_id: UUID
    allowed: bool
    # The two destination reasons only appear on decisions saved before that check was removed.
    reason: Literal["destination_not_approved", "destination_check_unavailable", "partner_paused", "partner_blocked", "consent_missing", "field_not_authorized", "storage_unavailable", "approved"]
    disclosure_id: UUID | None
    occurred_at: datetime
    purpose: str
    evidence: DecisionEvidence | None


def decision_view(row: DisclosureAttempt) -> ShareResult:
    return ShareResult(
        request_id=row.request_id, allowed=row.disclosure_id is not None, reason=row.reason or "approved",
        disclosure_id=row.disclosure_id, occurred_at=row.occurred_at, purpose=row.purpose,
        evidence=DecisionEvidence.model_validate(row.evidence) if row.evidence else None,
    )


def capture_evidence(
    db: Session, subject: Subject, partner: Partner, purpose: str, consent: Consent | None,
    *, method: str, path: str, fields: list[str],
) -> DecisionEvidence:
    sequence = None
    if consent is not None:
        sequence = db.scalar(select(Receipt.sequence).where(
            Receipt.company_id == subject.company_id,
            Receipt.payload["subject_id"].as_string() == str(subject.id),
            Receipt.payload["purpose"].as_string() == purpose,
            Receipt.payload["occurred_at"].as_string().cast(DateTime(timezone=True)) == consent.updated_at,
            Receipt.payload["granted"].as_boolean() == consent.granted,
            Receipt.payload["notice_version"].as_string() == consent.notice_version,
        ).order_by(Receipt.sequence.desc()).limit(1))
    return DecisionEvidence(
        policy_version="partner-v2",
        method=method, path=path, partner=partner.name, partner_state=partner.state,
        consent=("granted" if consent.granted else "withdrawn") if consent else "missing",
        receipt_sequence=sequence, notice_version=consent.notice_version if consent else None, fields=fields,
    )
