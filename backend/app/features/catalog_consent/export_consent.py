# Owner: Anik Rahman
"""Module 3, Member 1. Customer consent for staff exports and partner sharing.

This file only answers one question: has every customer allowed this purpose?
Keys, recipients, fields and limits belong to partner_corrections/export_policy.py.
"""
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.contracts import Purpose
from app.core.models import Subject
from app.features.catalog_consent.models import Consent


def consent_denial(consent: Consent | None) -> str | None:
    """One customer, used when sharing a single record with a partner."""
    return None if consent and consent.granted else "consent_missing"


def export_consent_denial(db: Session, company: UUID, subjects: list[Subject], purpose: Purpose) -> str | None:
    """A whole export. One missing permission blocks every record."""
    permitted = db.scalar(select(func.count()).select_from(Consent).where(
        Consent.company_id == company, Consent.subject_id.in_([s.id for s in subjects]),
        Consent.purpose == purpose, Consent.granted,
    ))
    return None if permitted == len(subjects) else "Missing delivery permission"
