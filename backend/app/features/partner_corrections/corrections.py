# Owner: Tabassum Islam Masratul
import io
import json
import subprocess
from base64 import b64decode, b64encode
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.access import Db, Registry, subject_for_actor, tenant
from app.core.auth import CurrentActor
from app.core.contracts import PartnerNotice, RecordRef, Role
from app.features.catalog_consent.models import Dispute
from app.features.integration.models import SourceLink
from app.features.integration.source import enqueue
from app.features.partner_corrections.models import (
    Correction,
    CustomerRightsNotice,
    Notice,
    Partner,
)
from app.features.partner_corrections.runtime import recipients
from app.features.storage_retention.models import LinkedRecord
from app.features.storage_retention.services import read_key, seal_payload

router = APIRouter(tags=["Corrections and partner notices"])
MAX_IMAGE_BYTES = 2 * 1024 * 1024


class Decision(BaseModel):
    approve: bool
    refusal_reason: str | None = Field(None, min_length=5, max_length=400)
    appeal_refused_at: datetime | None = None


class Appeal(BaseModel):
    refused_at: datetime | None


class ReportReference(BaseModel):
    reference: str = Field(min_length=4, max_length=120)


def correction_view(row: Correction, db: Db) -> dict:
    deadline = row.corrected_at + timedelta(days=30) if row.corrected_at else None
    return {
        "id": row.id, "field": row.field, "status": row.status,
        "proposed_value": row.proposed_value, "document_kind": row.document_kind,
        "evidence_review": "manual review", "refusal_reason": row.refusal_reason,
        "requested_at": row.requested_at, "corrected_at": row.corrected_at,
        "customer_notified_at": row.customer_notified_at, "notification_due_at": deadline,
        "reporting_reference": row.reporting_reference,
        "notices": [{
            "partner": partner.name, "delivered_at": notice.delivered_at,
            "acknowledged_at": notice.acknowledged_at,
        } for notice, partner in db.execute(select(Notice, Partner).join(
            Partner, Notice.partner_id == Partner.id,
        ).where(Notice.company_id == row.company_id, Notice.action_id == row.id))],
    }


@router.get("/corrections")
def corrections(actor: CurrentActor, db: Db, subject_id: UUID | None = None) -> list[dict]:
    company = tenant(actor, Role.CUSTOMER, Role.COMPLIANCE_OFFICER)
    query = select(Correction).where(Correction.company_id == company)
    if actor.role == Role.COMPLIANCE_OFFICER and subject_id is not None:
        query = query.where(Correction.subject_id == subject_id)
    if actor.role == Role.CUSTOMER:
        query = query.where(Correction.subject_id == actor.subject_id)
    else:
        query = query.order_by((Correction.status == "appealed").desc())
    return [correction_view(row, db) for row in db.scalars(query.order_by(Correction.requested_at.desc()).limit(50))]


def verify_image(data: bytes) -> tuple[bytes, str]:
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Choose a PNG or JPEG image up to 2 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
            if image.width * image.height > 12_000_000:
                raise HTTPException(422, "Choose an image under 12 megapixels.")
            image.load()
            clean = io.BytesIO()
            image.convert("RGB").save(clean, "JPEG", quality=85)
            return clean.getvalue(), "image/jpeg"
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(422, "The uploaded file must be a valid PNG or JPEG image.") from exc


@router.post("/corrections", status_code=201)
def submit(
    actor: CurrentActor, db: Db,
    field: Annotated[Literal["name", "address"], Form()],
    value: Annotated[str, Form(min_length=2, max_length=240)],
    document_kind: Annotated[Literal["nid", "passport"], Form()],
    evidence: Annotated[UploadFile, File()],
) -> dict:
    company = tenant(actor, Role.CUSTOMER)
    value = value.strip()
    if len(value) < 2 or (field == "name" and len(value) > 120):
        raise HTTPException(422, "Enter a valid new name or address.")
    cleaned, media_type = verify_image(evidence.file.read(MAX_IMAGE_BYTES + 1))
    request_id = uuid4()
    nonce, ciphertext = seal_payload(
        f"correction:{company}:{request_id}", {"image": b64encode(cleaned).decode(), "media": media_type},
    )
    with db.begin():
        subject = subject_for_actor(db, company, actor.subject_id, lock=True)
        row = Correction(
            id=request_id, company_id=company, subject_id=subject.id, field=field,
            proposed_value=value, document_kind=document_kind,
            document_nonce=nonce, document_ciphertext=ciphertext,
            status="pending", requested_at=datetime.now(UTC),
        )
        db.add(row)
        return correction_view(row, db)


def own_correction(db: Db, company: UUID, request_id: UUID, *, lock: bool = False) -> Correction:
    query = select(Correction).where(Correction.company_id == company, Correction.id == request_id)
    row = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if row is None:
        raise HTTPException(404, "Correction request not found.")
    return row


@router.put("/corrections/{request_id}/appeal")
def appeal(request_id: UUID, body: Appeal, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.CUSTOMER)
    with db.begin():
        subject = subject_for_actor(db, company, actor.subject_id, lock=True)
        row = own_correction(db, company, request_id, lock=True)
        if row.subject_id != subject.id:
            raise HTTPException(404, "Correction request not found.")
        if row.status not in {"refused", "appealed"} or row.customer_notified_at != body.refused_at:
            raise HTTPException(409, "Only the current refusal can be appealed. Refresh the correction and try again.")
        row.status = "appealed"
        return correction_view(row, db)


def decrypt_evidence(row: Correction) -> tuple[bytes, str]:
    data = json.loads(AESGCM(read_key("backup_key")).decrypt(
        row.document_nonce, row.document_ciphertext, f"correction:{row.company_id}:{row.id}".encode(),
    ))
    return b64decode(data["image"]), data["media"]


@router.get("/corrections/{request_id}/evidence")
def evidence(request_id: UUID, actor: CurrentActor, db: Db) -> Response:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    row = own_correction(db, company, request_id)
    subject_for_actor(db, company, row.subject_id)
    image, media = decrypt_evidence(row)
    return Response(image, media_type=media,
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/corrections/{request_id}/evidence/read")
def extract_evidence_text(request_id: UUID, actor: CurrentActor, db: Db, response: Response):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    row = own_correction(db, company, request_id)
    subject_for_actor(db, company, row.subject_id)
    image, _ = decrypt_evidence(row)
    try:
        process = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "eng+ben", "--psm", "6"],
            input=image, capture_output=True, check=True, timeout=12,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Local text extraction is temporarily unavailable. Review the evidence image.") from exc
    response.headers["Cache-Control"] = "no-store"
    return {"text": process.stdout.decode("utf-8", errors="replace").strip()[:5000], "verification": "manual"}


@router.put("/corrections/{request_id}/decision")
def decide(request_id: UUID, body: Decision, actor: CurrentActor, db: Db, services: Registry) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        original = own_correction(db, company, request_id)
        subject = subject_for_actor(db, company, original.subject_id, lock=True)
        row = own_correction(db, company, request_id, lock=True)
        if row.status not in {"pending", "appealed"}:
            raise HTTPException(409, "This correction already has a decision.")
        if row.status == "appealed" and row.customer_notified_at != body.appeal_refused_at:
            raise HTTPException(409, "This correction has an appeal. Refresh it before making a decision.")
        now = datetime.now(UTC)
        row.reviewed_by = actor.actor_id
        row.customer_notified_at = now
        if not body.approve:
            if not body.refusal_reason or len(body.refusal_reason.strip()) < 5:
                raise HTTPException(422, "Write a reason the customer can review.")
            row.status, row.refusal_reason = "refused", body.refusal_reason.strip()
            publish_decision(db, row, now)
            return correction_view(row, db)
        link = db.get(SourceLink, (company, subject.id))
        protected = db.get(LinkedRecord, link.record_id) if link and link.record_id else None
        profile_field = "full_name" if row.field == "name" else "address"
        is_tokenized = protected and protected.values.get(profile_field, {}).get("kind") == "token"
        setattr(subject, "display_name" if row.field == "name" else "address", None if is_tokenized else row.proposed_value)
        row.status, row.corrected_at = "approved", now
        publish_decision(db, row, now)
        enqueue(db, company, subject.id, "correction", row.id)
        disputed = db.get(Dispute, row.id)
        if disputed is not None and disputed.resolved_at is None:
            disputed.resolved_at = now
        records = db.scalars(select(LinkedRecord).where(
            LinkedRecord.company_id == company, LinkedRecord.subject_id == subject.id,
        ).with_for_update())
        for linked in records:
            field = profile_field if protected and linked.id == protected.id and profile_field in linked.values else row.field
            if field not in linked.values:
                continue
            current = linked.values[field]
            ref = RecordRef(
                company_id=company, subject_id=subject.id, record_id=linked.id, version=linked.version + 1,
            )
            value = row.proposed_value
            if current["kind"] == "token":
                value = services.secure_access.replace_token(actor, ref, current["value"], value)
            linked.values = {**linked.values, field: {"kind": current["kind"], "value": value}}
            linked.version, linked.updated_at = ref.version, now
            db.flush()
            services.storage_retention.enqueue_restricted_sync(db, ref)
        for recipient in recipients(db, company, subject.id, row.field):
            services.partner_corrections.enqueue_partner_notice(db, PartnerNotice(
                action_id=row.id, company_id=company, subject_id=subject.id,
                partner_id=recipient.partner_id, action_type="correction",
            ))
        return correction_view(row, db)


@router.put("/corrections/{request_id}/reporting")
def record_reporting(request_id: UUID, body: ReportReference, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        row = own_correction(db, company, request_id, lock=True)
        if row.status != "approved":
            raise HTTPException(409, "Only approved corrections have a reporting record.")
        row.reporting_reference = body.reference
        return correction_view(row, db)


def publish_decision(db: Db, correction: Correction, now: datetime) -> None:
    db.add(CustomerRightsNotice(
        id=uuid4(), company_id=correction.company_id, subject_id=correction.subject_id,
        correction_id=correction.id, status=correction.status, reason=correction.refusal_reason
        if correction.status == "refused" else None, created_at=now,
    ))


@router.get("/customer-notices")
def customer_notices(actor: CurrentActor, db: Db):
    company = tenant(actor, Role.CUSTOMER)
    return [{
        "id": notice.id, "correction_id": notice.correction_id, "status": notice.status, "reason": notice.reason,
        "created_at": notice.created_at, "read_at": notice.read_at, "email_sent_at": notice.email_sent_at,
    } for notice in db.scalars(select(CustomerRightsNotice).where(
        CustomerRightsNotice.company_id == company, CustomerRightsNotice.subject_id == actor.subject_id,
    ).order_by(CustomerRightsNotice.created_at.desc()).limit(100))]


@router.put("/customer-notices/{notice_id}/read", status_code=204)
def acknowledge_customer_notice(notice_id: UUID, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.CUSTOMER)
    with db.begin():
        notice = db.scalar(select(CustomerRightsNotice).where(
            CustomerRightsNotice.id == notice_id, CustomerRightsNotice.company_id == company,
            CustomerRightsNotice.subject_id == actor.subject_id,
        ).with_for_update())
        if notice is None:
            raise HTTPException(404, "Notice not found.")
        if notice.read_at is None:
            notice.read_at = datetime.now(UTC)


@router.get("/corrections/{request_id}/reporting-packet")
def correction_packet(request_id: UUID, actor: CurrentActor, db: Db, response: Response):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    row = own_correction(db, company, request_id)
    if row.status != "approved":
        raise HTTPException(409, "Only approved corrections have a reporting packet.")
    view = correction_view(row, db)
    view.pop("proposed_value")
    view.pop("refusal_reason")
    response.headers["Content-Disposition"] = f'attachment; filename="correction-{row.id}.json"'
    response.headers["Cache-Control"] = "no-store"
    return {**view, "company_id": company, "subject_reference": row.subject_id,
            "reporting_status": "Reference recorded" if row.reporting_reference else "Awaiting external submission"}
