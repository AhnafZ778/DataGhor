import io
import json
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
from app.features.partner_corrections.models import Correction, Notice, Partner
from app.features.partner_corrections.runtime import recipients
from app.features.storage_retention.models import LinkedRecord
from app.features.storage_retention.services import read_key, seal_payload

router = APIRouter(tags=["Corrections and partner notices"])
MAX_IMAGE_BYTES = 2 * 1024 * 1024


class Decision(BaseModel):
    approve: bool
    refusal_reason: str | None = Field(None, min_length=5, max_length=400)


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
def corrections(actor: CurrentActor, db: Db) -> list[dict]:
    company = tenant(actor, Role.CUSTOMER, Role.COMPLIANCE_OFFICER)
    query = select(Correction).where(Correction.company_id == company)
    if actor.role == Role.CUSTOMER:
        query = query.where(Correction.subject_id == actor.subject_id)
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


@router.get("/corrections/{request_id}/evidence")
def evidence(request_id: UUID, actor: CurrentActor, db: Db) -> Response:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    row = own_correction(db, company, request_id)
    subject_for_actor(db, company, row.subject_id)
    data = json.loads(AESGCM(read_key("backup_key")).decrypt(
        row.document_nonce, row.document_ciphertext, f"correction:{company}:{request_id}".encode(),
    ))
    return Response(b64decode(data["image"]), media_type=data["media"],
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.put("/corrections/{request_id}/decision")
def decide(request_id: UUID, body: Decision, actor: CurrentActor, db: Db, services: Registry) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        original = own_correction(db, company, request_id)
        subject = subject_for_actor(db, company, original.subject_id, lock=True)
        row = own_correction(db, company, request_id, lock=True)
        if row.status != "pending":
            raise HTTPException(409, "This correction already has a decision.")
        now = datetime.now(UTC)
        row.reviewed_by = actor.actor_id
        row.customer_notified_at = now
        if not body.approve:
            if not body.refusal_reason or len(body.refusal_reason.strip()) < 5:
                raise HTTPException(422, "Write a reason the customer can review.")
            row.status, row.refusal_reason = "refused", body.refusal_reason.strip()
            return correction_view(row, db)
        if row.field == "name":
            subject.display_name = row.proposed_value
        else:
            subject.address = row.proposed_value
        row.status, row.corrected_at = "approved", now
        records = db.scalars(select(LinkedRecord).where(
            LinkedRecord.company_id == company, LinkedRecord.subject_id == subject.id,
        ).with_for_update())
        for linked in records:
            if row.field not in linked.values:
                continue
            current = linked.values[row.field]
            ref = RecordRef(
                company_id=company, subject_id=subject.id, record_id=linked.id, version=linked.version + 1,
            )
            value = row.proposed_value
            if current["kind"] == "token":
                value = services.secure_access.replace_token(actor, ref, current["value"], value)
            linked.values = {**linked.values, row.field: {"kind": current["kind"], "value": value}}
            linked.version, linked.updated_at = ref.version, now
            db.flush()
            services.storage_retention.enqueue_restricted_sync(db, ref)
        for recipient in recipients(db, company, subject.id):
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
