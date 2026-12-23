# Owner: Tabassum Islam Masratul
"""Module 3, Member 4. Key scope, source, recipient, field and limit checks.

This file never reads consent. That decision belongs to catalog_consent/export_consent.py.
"""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.contracts import Purpose
from app.core.models import Subject
from app.features.integration.models import SourceLink
from app.features.partner_corrections.models import Partner

DELIVERY_FIELDS = ["address", "customer_reference", "name"]


def scope_denial(body, scope) -> str | None:
    """Compare the request with what this staff key is allowed to do."""
    if body.destination != scope.partner_id:
        return "Unapproved destination"
    if body.source != scope.source or body.purpose != Purpose.HOME_DELIVERY:
        return "Source or purpose outside key scope"
    if sorted(body.fields) != DELIVERY_FIELDS:
        return "Fields outside delivery policy"
    if len(body.references) > scope.limit:
        return "Record limit exceeded"
    return None


def source_records(db: Session, company: UUID, source: str, references: list[str]) -> list[Subject] | None:
    """Lock the linked customers. None means a reference is unknown, repeated or erased."""
    subjects = list(db.scalars(select(Subject).join(SourceLink, SourceLink.subject_id == Subject.id).where(
        Subject.company_id == company, SourceLink.company_id == company,
        SourceLink.source == source, SourceLink.reference.in_(references),
        Subject.erasure_requested_at.is_(None), Subject.erased_at.is_(None),
    ).order_by(Subject.id).with_for_update(of=Subject)))
    return subjects if len(subjects) == len(references) else None


def active_partner(db: Session, company: UUID, partner_id: UUID) -> Partner | None:
    partner = db.scalar(select(Partner).where(
        Partner.company_id == company, Partner.id == partner_id,
    ).with_for_update())
    return partner if partner and partner_denial(partner) is None else None


def partner_denial(partner: Partner) -> str | None:
    if partner.state == "active":
        return None
    return "partner_paused" if partner.state == "paused" else "partner_blocked"
