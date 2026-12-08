import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app.core.access import Db, Registry, subject_for_actor, tenant
from app.core.auth import CurrentActor
from app.core.config import settings
from app.core.contracts import Category, Purpose, Role
from app.features.catalog_consent.models import Account, Consent
from app.features.partner_corrections.billing import router as billing
from app.features.partner_corrections.corrections import router as correction
from app.features.partner_corrections.models import Correction, Disclosure, Notice, Partner
from app.features.storage_retention.services import read_key, seal_payload

router = APIRouter(prefix="/partner-corrections", tags=["Partners and corrections"])
router.include_router(billing)
router.include_router(correction)


class PartnerName(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class SharingState(BaseModel):
    state: Literal["active", "paused", "blocked"]


class Share(BaseModel):
    subject_id: UUID
    purpose: Purpose


class Explain(BaseModel):
    language: Literal["en", "bn"]


class Explanation(BaseModel):
    explanation: str = Field(min_length=12, max_length=1000)
    category: Category


def partner_view(partner: Partner) -> dict:
    return {"id": partner.id, "name": partner.name, "state": partner.state}


def company_partner(db: Db, company: UUID, partner_id: UUID, *, lock: bool = False) -> Partner:
    query = select(Partner).where(Partner.company_id == company, Partner.id == partner_id)
    partner = db.scalar(query.with_for_update() if lock else query)
    if partner is None:
        raise HTTPException(404, "Partner not found.")
    return partner


@router.get("/partners")
def partners(actor: CurrentActor, db: Db) -> list[dict]:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.COMPANY_DEVELOPER)
    return [partner_view(row) for row in db.scalars(select(Partner).where(
        Partner.company_id == company,
    ).order_by(Partner.name).limit(100))]


@router.post("/partners", status_code=201)
def add_partner(body: PartnerName, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    name = body.name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Enter the partner's name.")
    with db.begin():
        partner = Partner(id=uuid4(), company_id=company, name=name, state="active")
        db.add(partner)
    return partner_view(partner)


@router.put("/partners/{partner_id}")
def set_sharing(partner_id: UUID, body: SharingState, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        partner = company_partner(db, company, partner_id, lock=True)
        partner.state = body.state
        return partner_view(partner)


@router.post("/partners/{partner_id}/share", status_code=201)
def share(partner_id: UUID, body: Share, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.COMPANY_DEVELOPER)
    with db.begin():
        subject = subject_for_actor(db, company, body.subject_id, lock=True)
        partner = company_partner(db, company, partner_id, lock=True)
        if partner.state != "active":
            raise HTTPException(409, "Sharing with this partner is paused or blocked.")
        consent = db.get(Consent, (company, body.subject_id, body.purpose))
        if consent is None or not consent.granted:
            raise HTTPException(403, "The customer has not granted this permission.")
        disclosed = {"customer_reference": str(subject.id)}
        if body.purpose == Purpose.HOME_DELIVERY:
            disclosed.update(name=subject.display_name, address=subject.address)
        elif body.purpose == Purpose.PROMO_SMS:
            profile = db.scalar(select(Account).where(
                Account.company_id == company, Account.subject_id == subject.id,
            ))
            if profile:
                disclosed["phone"] = profile.phone
        else:
            disclosed["name"] = subject.display_name
        disclosure_id = uuid4()
        nonce, ciphertext = seal_payload(f"disclosure:{company}:{partner_id}:{disclosure_id}", disclosed)
        row = Disclosure(
            id=disclosure_id, company_id=company, subject_id=body.subject_id, partner_id=partner_id,
            purpose=body.purpose, shared_at=datetime.now(UTC),
            payload_nonce=nonce, payload_ciphertext=ciphertext,
        )
        db.add(row)
    return {"id": row.id, "delivery": "partner_inbox", "shared_at": row.shared_at}


@router.get("/disclosures")
def disclosures(actor: CurrentActor, db: Db) -> list[dict]:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.PARTNER_VENDOR)
    q = select(Disclosure, Partner).join(Partner, Disclosure.partner_id == Partner.id).where(
        Disclosure.company_id == company, Partner.company_id == company,
    )
    if actor.role == Role.PARTNER_VENDOR:
        q = q.where(Disclosure.partner_id == actor.partner_id, Partner.state == "active")
    rows = db.execute(q.order_by(Disclosure.shared_at.desc()).limit(100))
    result = []
    for row, partner in rows:
        entry = {
            "id": row.id, "partner": partner.name, "purpose": row.purpose,
            "shared_at": row.shared_at, "customer_reference": str(row.subject_id),
        }
        if actor.role == Role.PARTNER_VENDOR:
            consent = db.get(Consent, (company, row.subject_id, row.purpose))
            if not consent or not consent.granted:
                continue
            if row.payload_nonce and row.payload_ciphertext:
                entry["shared_fields"] = json.loads(AESGCM(read_key("backup_key")).decrypt(
                    row.payload_nonce, row.payload_ciphertext,
                    f"disclosure:{company}:{partner.id}:{row.id}".encode(),
                ))
        result.append(entry)
    return result


@router.get("/notices")
def partner_inbox(actor: CurrentActor, db: Db) -> list[dict]:
    company = tenant(actor, Role.PARTNER_VENDOR)
    rows = db.scalars(select(Notice).where(
        Notice.company_id == company, Notice.partner_id == actor.partner_id,
    ).order_by(Notice.delivered_at.desc()).limit(100))
    result = []
    for row in rows:
        correction = db.get(Correction, row.action_id) if row.action_type == "correction" else None
        result.append({
            "action_id": row.action_id, "action_type": row.action_type,
            "customer_reference": row.subject_id, "delivered_at": row.delivered_at,
            "acknowledged_at": row.acknowledged_at, "field": correction.field if correction else None,
            "corrected_value": correction.proposed_value if correction else None,
        })
    return result


@router.put("/notices/{action_id}/acknowledge")
def acknowledge(action_id: UUID, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.PARTNER_VENDOR)
    with db.begin():
        row = db.scalar(select(Notice).where(
            Notice.company_id == company, Notice.partner_id == actor.partner_id, Notice.action_id == action_id,
        ).with_for_update())
        if row is None:
            raise HTTPException(404, "No action was assigned to your partner account.")
        if row.acknowledged_at is None:
            row.acknowledged_at = datetime.now(UTC)
        return {"acknowledged_at": row.acknowledged_at}


@router.post("/findings/{finding_id}/explain")
def explain(finding_id: UUID, body: Explain, actor: CurrentActor, services: Registry) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    finding = services.catalog_consent.read_scan_finding(company, finding_id)
    if finding is None:
        raise HTTPException(404, "Scan finding not found.")
    allowed = {"nid_candidate", "bangladesh_mobile", "medical_data", "bank_data",
               "contact_column", "public_label", "metadata_only"}
    indicators = sorted(allowed.intersection(finding.indicators))
    config = settings()
    if config.openrouter_api_key:
        prompt = (
            f"Explain these generic scan indicators in {'Bangla' if body.language == 'bn' else 'English'}: "
            f"{', '.join(indicators)}. Only use synthetic examples. "
            'Output JSON with keys explanation and category. Allowed categories are '
            'Public, Internal, Confidential, Restricted.'
        )
        try:
            result = httpx.post(
                "https://openrouter.ai/api/v1/chat/completions", timeout=8,
                headers={"Authorization": "Bearer " + config.openrouter_api_key.get_secret_value()},
                json={"model": config.openrouter_model, "messages": [{"role": "user", "content": prompt}],
                      "max_tokens": 400, "response_format": {"type": "json_object"}},
            )
            result.raise_for_status()
            model = Explanation.model_validate_json(result.json()["choices"][0]["message"]["content"])
            return {**model.model_dump(), "source": "OpenRouter", "requires_review": True}
        except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError, ValidationError):
            pass
    reason = ("স্ক্যানের নিয়ম অনুযায়ী এই শ্রেণি প্রস্তাব করা হয়েছে। কর্মকর্তার পর্যালোচনা প্রয়োজন।"
              if body.language == "bn" else "The scanner suggested this classification. An officer can approve or change it.")
    return {"explanation": reason, "category": finding.suggested_category, "source": "Rules", "requires_review": True}
