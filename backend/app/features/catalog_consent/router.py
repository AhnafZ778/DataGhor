# Owner: Anik Rahman
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.core.access import Db, Registry, subject_for_actor, tenant
from app.core.auth import CurrentActor
from app.core.contracts import Category, ConsentChange, Purpose, Role
from app.features.catalog_consent.identity import router as identity
from app.features.catalog_consent.models import Consent, Dispute, Finding
from app.features.catalog_consent.notices import NOTICE_VERSION, notice_text
from app.features.catalog_consent.scanner import finding_view, scan
from app.features.integration.source import enqueue
from app.features.storage_retention.services import StorageUnavailable

router = APIRouter()
router.include_router(identity)
catalog = APIRouter(prefix="/catalog-consent", tags=["Catalog and consent"])


class Review(BaseModel):
    category: Category
    token_purpose: Purpose | None = None


class Permission(BaseModel):
    granted: bool
    language: Literal["en", "bn"] | None = None
    notice_version: str | None = None


class DisputeRequest(BaseModel):
    notify_authority: bool = True


class AuthorityReport(BaseModel):
    reference: str = Field(min_length=4, max_length=120)


@catalog.get("/findings")
def findings(actor: CurrentActor, db: Db, offset: int = Query(0, ge=0), limit: int = Query(300, ge=1, le=300)) -> list[dict]:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.COMPANY_DEVELOPER)
    rows = db.scalars(select(Finding).where(Finding.company_id == company).order_by(
        Finding.source, Finding.column_label, Finding.id,
    ).offset(offset).limit(limit))
    return [{**finding_view(row).model_dump(), "source": row.source, "token_purpose": row.token_purpose} for row in rows]


@catalog.post("/scans", status_code=201)
def start_scan(actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPANY_DEVELOPER, Role.COMPLIANCE_OFFICER)
    try:
        with db.begin():
            count = scan(company, db)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(502, "The scan source could not be read. Check its connection and permissions.") from exc
    return {"findings": count}


@catalog.put("/findings/{finding_id}")
def review(finding_id: UUID, body: Review, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    if body.token_purpose and body.category != Category.RESTRICTED:
        raise HTTPException(422, "Tokenize only fields reviewed as Restricted.")
    with db.begin():
        row = db.scalar(select(Finding).where(Finding.company_id == company, Finding.id == finding_id).with_for_update())
        if row is None:
            raise HTTPException(404, "Scan finding not found.")
        row.reviewed_category, row.reviewed_by = body.category, actor.actor_id
        row.reviewed_at, row.token_purpose = datetime.now(UTC), body.token_purpose
        return {**finding_view(row).model_dump(), "source": row.source, "token_purpose": row.token_purpose}


@catalog.get("/notices/{purpose}")
def current_notice(purpose: Purpose):
    return {"version": NOTICE_VERSION, "text": {lang: notice_text(purpose, lang) for lang in ("en", "bn")}}


@catalog.get("/permissions")
def permissions(actor: CurrentActor, db: Db) -> list[dict]:
    company = tenant(actor, Role.CUSTOMER)
    subject = subject_for_actor(db, company, actor.subject_id)
    rows = {row.purpose: row for row in db.scalars(select(Consent).where(
        Consent.company_id == company, Consent.subject_id == subject.id,
    ))}
    return [{
        "purpose": purpose,
        "granted": bool(rows.get(purpose) and rows[purpose].granted),
        "notice_version": NOTICE_VERSION,
        "decision_notice_version": rows[purpose].notice_version if purpose in rows else None,
        "notice": {lang: notice_text(purpose, lang) for lang in ("en", "bn")},
        "updated_at": rows[purpose].updated_at if purpose in rows else None,
    } for purpose in Purpose]


@catalog.put("/permissions/{purpose}")
def set_permission(purpose: Purpose, body: Permission, actor: CurrentActor, db: Db, services: Registry) -> dict:
    company = tenant(actor, Role.CUSTOMER)
    if body.language and body.notice_version != NOTICE_VERSION:
        raise HTTPException(409, "The notice changed. Reload the current consent text before continuing.")
    try:
        with db.begin():
            subject = subject_for_actor(db, company, actor.subject_id, lock=True)
            change = ConsentChange(
                event_id=uuid4(), company_id=company, subject_id=subject.id, purpose=purpose,
                granted=body.granted, notice_version=NOTICE_VERSION, occurred_at=datetime.now(UTC),
                notice_language=body.language, notice_text=notice_text(purpose, body.language) if body.language else None,
            )
            row = db.get(Consent, (company, subject.id, purpose))
            if row is None or row.granted != body.granted or row.notice_version != NOTICE_VERSION:
                record = insert(Consent).values(
                    company_id=company, subject_id=subject.id, purpose=purpose, granted=change.granted,
                    notice_version=change.notice_version, updated_at=change.occurred_at,
                )
                db.execute(record.on_conflict_do_update(
                    index_elements=["company_id", "subject_id", "purpose"],
                    set_={"granted": change.granted, "notice_version": NOTICE_VERSION,
                          "updated_at": change.occurred_at},
                ))
                services.storage_retention.append_consent_receipt(db, change)
    except StorageUnavailable as exc:
        raise HTTPException(503, "The permission was not saved because its receipt could not be recorded.") from exc
    return {"purpose": purpose, "granted": body.granted}


def dispute_view(row: Dispute) -> dict:
    return {
        "correction_id": row.correction_id, "status": "Resolved" if row.resolved_at else "Disputed by Customer", "reason": row.reason,
        "requested_at": row.requested_at, "authority_requested": row.authority_requested,
        "authority_reference": row.authority_reference,
    }


@catalog.get("/disputes")
def disputes(actor: CurrentActor, db: Db) -> list[dict]:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.CUSTOMER)
    query = select(Dispute).where(Dispute.company_id == company)
    if actor.role == Role.CUSTOMER:
        query = query.where(Dispute.subject_id == actor.subject_id)
    return [dispute_view(row) for row in db.scalars(query.order_by(Dispute.requested_at.desc()).limit(100))]


@catalog.put("/disputes/{correction_id}")
def dispute(correction_id: UUID, body: DisputeRequest, actor: CurrentActor, db: Db, services: Registry) -> dict:
    company = tenant(actor, Role.CUSTOMER)
    with db.begin():
        subject = subject_for_actor(db, company, actor.subject_id, lock=True)
        decision = services.partner_corrections.get_correction_decision(company, correction_id)
        if decision is None or decision.subject_id != subject.id:
            raise HTTPException(404, "Correction request not found.")
        if decision.status not in {"refused", "appealed"}:
            raise HTTPException(409, "Only refused corrections can be disputed.")
        row = db.get(Dispute, correction_id)
        if row is None:
            row = Dispute(
                correction_id=correction_id, company_id=company, subject_id=subject.id,
                reason=decision.refusal_reason or "", requested_at=datetime.now(UTC),
                authority_requested=body.notify_authority,
            )
            db.add(row)
            enqueue(db, company, subject.id, "dispute", correction_id)
        elif body.notify_authority:
            row.authority_requested = True
        return dispute_view(row)


@catalog.put("/disputes/{correction_id}/authority")
def record_authority_report(correction_id: UUID, body: AuthorityReport, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        row = db.scalar(select(Dispute).where(
            Dispute.company_id == company, Dispute.correction_id == correction_id,
        ).with_for_update())
        if row is None or not row.authority_requested:
            raise HTTPException(404, "Authority notification request not found.")
        row.authority_reference = body.reference
        return dispute_view(row)


@catalog.get("/disputes/{correction_id}/authority-packet")
def authority_packet(correction_id: UUID, actor: CurrentActor, db: Db, response: Response):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    row = db.scalar(select(Dispute).where(
        Dispute.company_id == company, Dispute.correction_id == correction_id,
        Dispute.authority_requested.is_(True),
    ))
    if row is None:
        raise HTTPException(404, "Authority notification request not found.")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Disposition"] = f'attachment; filename="dispute-{row.correction_id}.json"'
    return {**dispute_view(row), "company_id": company, "subject_reference": row.subject_id,
            "intended_recipient": "National Data Management Authority",
            "reporting_status": "Reference recorded" if row.authority_reference else "Awaiting external submission"}


router.include_router(catalog)
