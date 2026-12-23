# Owner: Tabassum Islam Masratul
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.access import Db, Registry, subject_for_actor, tenant
from app.core.auth import CurrentActor
from app.core.config import settings
from app.core.contracts import Actor, Category, Purpose, RecordRef, Role, Services
from app.core.models import Subject
from app.features.catalog_consent.export_consent import consent_denial
from app.features.catalog_consent.models import Account, Consent
from app.features.gateway import authorize, record, reserve
from app.features.integration import SourceLink, destination_denial
from app.features.partner_corrections.billing import router as billing
from app.features.partner_corrections.corrections import router as correction
from app.features.partner_corrections.evidence import ShareResult, capture_evidence, decision_view
from app.features.partner_corrections.export_policy import partner_denial
from app.features.partner_corrections.models import (
    Correction,
    Disclosure,
    DisclosureAttempt,
    Notice,
    Partner,
)
from app.features.secure_access.access_keys import CompanyCredential
from app.features.storage_retention.models import LinkedRecord
from app.features.storage_retention.services import StorageUnavailable, read_key, seal_payload

router = APIRouter(prefix="/partner-corrections", tags=["Partners and corrections"])
router.include_router(billing)
router.include_router(correction)


class PartnerName(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class SharingState(BaseModel):
    state: Literal["active", "paused", "blocked"]


class Share(BaseModel, extra="forbid"):
    subject_id: UUID
    purpose: Purpose


class CompanyShare(Share):
    request_id: UUID


class Explain(BaseModel):
    language: Literal["en", "bn"]


class Explanation(BaseModel):
    explanation: str = Field(min_length=12, max_length=1000)
    category: Category


def partner_view(partner: Partner) -> dict:
    return {"id": partner.id, "name": partner.name, "state": partner.state}


def company_partner(db: Session, company: UUID, partner_id: UUID, *, lock: bool = False) -> Partner:
    query = select(Partner).where(Partner.company_id == company, Partner.id == partner_id)
    partner = db.scalar(query.with_for_update() if lock else query)
    if partner is None:
        raise HTTPException(404, "Partner not found.")
    return partner


@router.get("/partners")
def partners(actor: CurrentActor, db: Db, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)) -> list[dict]:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.COMPANY_DEVELOPER)
    return [partner_view(row) for row in db.scalars(select(Partner).where(
        Partner.company_id == company,
    ).order_by(Partner.name, Partner.id).offset(offset).limit(limit))]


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


def store_disclosure(
    db: Session, subject: Subject, partner: Partner, purpose: Purpose, actor: Actor, services: Services,
    *, mask_name: bool = False,
) -> tuple[Disclosure, list[str]]:
    company = subject.company_id
    disclosed = {"customer_reference": str(subject.id)}
    if purpose == Purpose.PROMO_SMS:
        profile = db.scalar(select(Account).where(
            Account.company_id == company, Account.subject_id == subject.id,
        ))
        if profile:
            disclosed["phone"] = profile.phone
    else:
        contact = {"name": subject.display_name}
        if purpose == Purpose.HOME_DELIVERY:
            contact["address"] = subject.address
        source = db.get(SourceLink, (company, subject.id))
        record = db.get(LinkedRecord, source.record_id) if source and source.record_id else None
        if record:
            ref = RecordRef(company_id=company, subject_id=subject.id, record_id=record.id, version=record.version)
            for output, field in (("name", "full_name"), ("address", "address")):
                if output not in contact or field not in record.values:
                    continue
                protected = record.values[field]
                contact[output] = services.secure_access.resolve_token(actor, ref, purpose, protected["value"]) \
                    if protected["kind"] == "token" else protected["value"]
        if mask_name:
            disclosed["_mask_name"] = True
        if mask_name and contact.get("name"):
            contact["name"] = contact["name"][:1] + "***"
        disclosed.update(contact)
    disclosure_id = uuid4()
    nonce, ciphertext = seal_payload(f"disclosure:{company}:{partner.id}:{disclosure_id}", disclosed)
    row = Disclosure(
        id=disclosure_id, company_id=company, subject_id=subject.id, partner_id=partner.id,
        purpose=purpose, shared_at=datetime.now(UTC),
        payload_nonce=nonce, payload_ciphertext=ciphertext,
    )
    db.add(row)
    return row, sorted(key for key, value in disclosed.items() if value is not None and not key.startswith("_"))


@router.post("/partners/{partner_id}/disclosures")
def company_share(partner_id: UUID, body: CompanyShare, credentials: CompanyCredential, db: Db, request: Request, services: Registry) -> ShareResult:
    """Submit a disclosure to a partner inbox and return its recorded policy decision."""
    with db.begin():
        actor, scope = authorize(credentials, db, services)
        company = actor.company_id
        mode = "sms" if body.purpose == Purpose.PROMO_SMS else "courier"
        review, created = reserve(db, actor, body, actor.actor_id, route=f"partner:{partner_id}:")
        if not created:
            if "http_status" in review.decision:
                return JSONResponse({**review.decision, "detail": review.decision["reason"]},
                                    status_code=review.decision["http_status"])
            return decision_view(db.get(DisclosureAttempt, (company, body.request_id)))

        policy = {
            "route": mode, "request_id": str(body.request_id), "destination": str(partner_id),
            "source": scope.source if scope else "Unscoped", "service": str(actor.actor_id),
            "purpose": body.purpose, "count": 1, "limit": 1, "policy": "partner-v2",
            "mask_name": bool(scope and scope.mask_name and mode == "courier"),
            "fields": ["customer_reference", "phone"] if mode == "sms" else ["customer_reference", "name", "address"],
        }

        def deny(reason, status=403):
            record(db, review, actor, {**policy, "reason": reason, "allowed": False,
                                      "released": "no", "http_status": status,
                                      "checks": {"partner": "blocked", "consent": "not_checked"}}, high_risk=True)
            return JSONResponse({**review.decision, "detail": reason}, status_code=status)

        if not scope or scope.mode != mode or body.purpose not in {Purpose.HOME_DELIVERY, Purpose.PROMO_SMS}:
            return deny("Credential does not cover this purpose")
        if partner_id != scope.partner_id:
            return deny("Unapproved destination")
        review.partner_id = partner_id
        try:
            subject = subject_for_actor(db, company, body.subject_id, lock=True)
            partner = company_partner(db, company, partner_id, lock=True)
        except HTTPException as exc:
            return deny("Customer or partner unavailable", exc.status_code)
        link = db.get(SourceLink, (company, subject.id))
        if not link or link.source != scope.source:
            return deny("Source outside credential scope")
        consent = db.get(Consent, (company, subject.id, body.purpose))
        partner_reason = partner_denial(partner) or destination_denial(company, partner.id)
        consent_reason = None if partner_reason else consent_denial(consent)
        attempt = DisclosureAttempt(
            company_id=company, request_id=body.request_id, subject_id=subject.id,
            partner_id=partner.id, purpose=body.purpose, occurred_at=review.created_at,
            reason=partner_reason or consent_reason,
        )
        fields = []
        if attempt.reason is None:
            try:
                with db.begin_nested():
                    disclosure, fields = store_disclosure(
                        db, subject, partner, body.purpose, actor, services, mask_name=scope.mask_name,
                    )
                attempt.disclosure_id = disclosure.id
            except StorageUnavailable:
                attempt.reason = "storage_unavailable"
            except HTTPException as exc:
                if exc.status_code != 403:
                    raise
                attempt.reason = "field_not_authorized"
        attempt.evidence = capture_evidence(
            db, subject, partner, body.purpose, consent, method=request.method, path=request.url.path, fields=fields,
        ).model_dump(mode="json")
        attempt.evidence.update(service=str(actor.actor_id), mask_name=policy["mask_name"])
        db.add(attempt)
        allowed = attempt.disclosure_id is not None
        record(db, review, actor, {
            **policy, "allowed": allowed, "reason": attempt.reason or "approved",
            "released": "yes" if allowed else "no", "fields": fields if allowed else policy["fields"],
            # A partner refusal reports no consent result, so the case cannot contradict itself.
            **({} if partner_reason else {
                "receipt": attempt.evidence["receipt_sequence"], "consent": attempt.evidence["consent"],
            }),
            "checks": {
                "partner": "blocked" if partner_reason else "passed",
                "consent": "not_checked" if partner_reason else "blocked" if consent_reason else "passed",
            },
        }, high_risk=attempt.reason in HIGH_RISK_DENIALS)
        return decision_view(attempt)


@router.get("/disclosures")
def disclosures(actor: CurrentActor, db: Db, disclosure_id: UUID | None = None) -> list[dict]:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.PARTNER_VENDOR)
    q = select(Disclosure, Partner).join(Partner, Disclosure.partner_id == Partner.id).where(
        Disclosure.company_id == company, Partner.company_id == company,
    )
    if actor.role == Role.PARTNER_VENDOR:
        q = approved_partner_query(q, company, actor.partner_id)
    if disclosure_id is not None:
        q = q.where(Disclosure.id == disclosure_id)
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
                fields = json.loads(AESGCM(read_key("backup_key")).decrypt(
                    row.payload_nonce, row.payload_ciphertext,
                    f"disclosure:{company}:{partner.id}:{row.id}".encode(),
                ))
                subject = db.get(Subject, row.subject_id)
                if subject is None or subject.erasure_requested_at is not None or subject.erased_at is not None:
                    continue
                corrections = db.scalars(select(Correction).join(Notice, and_(
                    Notice.company_id == company, Notice.action_id == Correction.id,
                    Notice.partner_id == partner.id, Notice.action_type == "correction",
                )).where(
                    Correction.company_id == company, Correction.subject_id == row.subject_id,
                    Correction.status == "approved", Correction.corrected_at > row.shared_at,
                    Correction.field.in_(list(fields)),
                ).order_by(Correction.corrected_at, Correction.id))
                for corrective in corrections:
                    fields[corrective.field] = corrective.proposed_value
                if fields.pop("_mask_name", False) and fields.get("name"):
                    fields["name"] = fields["name"][:1] + "***"
                entry["shared_fields"] = fields
        result.append(entry)
    return result


@router.get("/notices")
def partner_inbox(actor: CurrentActor, db: Db, pending: bool = False, source: str | None = None) -> list[dict]:
    company = tenant(actor, Role.PARTNER_VENDOR)
    query = select(Notice).where(Notice.company_id == company, Notice.partner_id == actor.partner_id)
    if source is not None:
        query = query.join(SourceLink, and_(
            SourceLink.company_id == Notice.company_id, SourceLink.subject_id == Notice.subject_id,
        )).where(SourceLink.source == source)
    if pending:
        query = query.where(Notice.acknowledged_at.is_(None)).order_by(Notice.delivered_at, Notice.action_id)
    else:
        query = query.order_by(Notice.delivered_at.desc(), Notice.action_id)
    rows = visible_notices(db, query, company, actor.partner_id)
    result = []
    for row in rows:
        correction = db.get(Correction, row.action_id) if row.action_type == "correction" else None
        value = None
        if correction:
            partner = db.get(Partner, row.partner_id)
            permitted = select(Disclosure).join(Consent, and_(
                Consent.company_id == Disclosure.company_id, Consent.subject_id == Disclosure.subject_id,
                Consent.purpose == Disclosure.purpose,
            )).where(
                Disclosure.company_id == company, Disclosure.subject_id == row.subject_id,
                Disclosure.partner_id == row.partner_id, Consent.granted,
                Disclosure.payload_ciphertext.is_not(None),
            )
            if partner and partner.state == "active":
                for delivery in db.scalars(permitted):
                    payload = json.loads(AESGCM(read_key("backup_key")).decrypt(
                        delivery.payload_nonce, delivery.payload_ciphertext,
                        f"disclosure:{company}:{delivery.partner_id}:{delivery.id}".encode(),
                    ))
                    if correction.field not in payload:
                        continue
                    value = correction.proposed_value
                    if correction.field == "name" and payload.get("_mask_name"):
                        value = value[:1] + "***"
                        break
        result.append({
            "action_id": row.action_id, "action_type": row.action_type,
            "customer_reference": row.subject_id, "delivered_at": row.delivered_at,
            "acknowledged_at": row.acknowledged_at, "field": correction.field if correction else None,
            "corrected_value": value,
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


INDICATOR_MEANINGS = {
    "nid_candidate": "a possible Bangladesh National ID (NID) number, which is Restricted.",
    "bangladesh_mobile": "a Bangladeshi mobile phone number, which is Confidential.",
    "medical_data": "medical or health information, which is Restricted.",
    "bank_data": "bank or payment account details, which are Restricted.",
    "contact_column": "contact information, which is Confidential.",
    "public_label": "a column the source labels as public.",
    "metadata_only": "no specific sensitivity signal was found.",
}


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
            f"{', '.join(indicators)}. The data is from a company in Bangladesh. "
            f"Meanings: {' '.join(f'{name} = {INDICATOR_MEANINGS[name]}' for name in indicators)} "
            f"The rule-based classification is {finding.suggested_category}. Only use synthetic examples. "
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
    reasons = {
        "nid_candidate": ("The column name or sampled digits match an NID candidate.", "কলামের নাম বা নমুনার সংখ্যা জাতীয় পরিচয়পত্রের সম্ভাব্য নম্বরের সঙ্গে মেলে।"),
        "bangladesh_mobile": ("A sampled value matches the Bangladeshi mobile format.", "নমুনার একটি মান বাংলাদেশের মোবাইল নম্বরের কাঠামোর সঙ্গে মেলে।"),
        "medical_data": ("The column name or sample contains a medical indicator.", "কলামের নাম বা নমুনায় চিকিৎসাসংক্রান্ত তথ্যের ইঙ্গিত আছে।"),
        "bank_data": ("The column name or sample suggests a financial account.", "কলামের নাম বা নমুনায় আর্থিক হিসাবের ইঙ্গিত আছে।"),
        "contact_column": ("The column name suggests contact information.", "কলামের নাম যোগাযোগের তথ্য নির্দেশ করে।"),
        "public_label": ("The source labels the column as public.", "উৎসে কলামটি সর্বজনীন হিসেবে চিহ্নিত।"),
        "metadata_only": ("The bounded sample did not match a specific sensitivity signal.", "সীমিত নমুনায় সংবেদনশীল তথ্যের নির্দিষ্ট ইঙ্গিত পাওয়া যায়নি।"),
    }
    language = int(body.language == "bn")
    reason = " ".join(reasons[indicator][language] for indicator in indicators or ["metadata_only"])
    return {"explanation": reason, "category": finding.suggested_category, "source": "Rules", "requires_review": True}


HIGH_RISK_DENIALS = {
    "storage_unavailable", "field_not_authorized", "partner_blocked",
    "destination_check_unavailable", "destination_not_approved",
}


def approved_partner_query(query, company: UUID, partner: UUID | None):
    """A previous approval is not a permanent grant to retrieve the payload."""
    if partner is None:
        raise HTTPException(403, "Partner required.")
    if denial := destination_denial(company, partner):
        status = 503 if denial == "destination_check_unavailable" else 403
        raise HTTPException(status, denial.replace("_", " ").capitalize())
    return query.where(Disclosure.partner_id == partner, Partner.state == "active")


def visible_notices(db: Session, query, company: UUID, partner: UUID | None):
    """Hold corrections during a denial. Deletion instructions must still reach the partner."""
    rows = list(db.scalars(query.limit(100)))
    if any(row.action_type == "correction" for row in rows):
        if partner is None or destination_denial(company, partner):
            # A null correction would tell the helper to erase its copy, so defer the whole row.
            return db.scalars(query.where(Notice.action_type == "deletion").limit(100))
    return rows
