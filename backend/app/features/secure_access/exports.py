# Owner: Noshin Anjum Nijhum
import io
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4
from xml.sax.saxutils import escape

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy import delete, select

from app.core.access import Db, Registry, subject_for_actor, tenant
from app.core.auth import CurrentActor
from app.core.contracts import RecordRef, Role
from app.features.catalog_consent.models import Account, Consent
from app.features.integration.models import ExportPage, SourceJob, SourceLink
from app.features.integration.source import enqueue
from app.features.partner_corrections.models import Disclosure
from app.features.secure_access.models import ExportRequest
from app.features.storage_retention.models import LinkedRecord, ProcessingEntry
from app.features.storage_retention.services import canonical, read_key

router = APIRouter(tags=["Personal data exports"])


def view(row: ExportRequest) -> dict:
    return {"id": row.id, "state": row.state, "created_at": row.created_at, "source_collected": row.source_ciphertext is not None}


@router.get("/exports")
def exports(actor: CurrentActor, db: Db, subject_id: UUID | None = None) -> list[dict]:
    company = tenant(actor, Role.CUSTOMER, Role.COMPLIANCE_OFFICER)
    query = select(ExportRequest).where(ExportRequest.company_id == company)
    if actor.role == Role.COMPLIANCE_OFFICER and subject_id is not None:
        query = query.where(ExportRequest.subject_id == subject_id)
    if actor.role == Role.CUSTOMER:
        query = query.where(ExportRequest.subject_id == actor.subject_id)
    return [view(row) for row in db.scalars(query.order_by(ExportRequest.created_at.desc()).limit(100))]


@router.post("/exports", status_code=201)
def request_export(actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.CUSTOMER)
    with db.begin():
        subject = subject_for_actor(db, company, actor.subject_id, lock=True)
        protected = db.scalar(select(LinkedRecord.id).where(
            LinkedRecord.company_id == company, LinkedRecord.subject_id == subject.id,
        ).limit(1))
        identity = db.scalar(select(Account.id).where(
            Account.company_id == company, Account.subject_id == subject.id,
            Account.identity_ciphertext.is_not(None),
        ).limit(1))
        source = db.get(SourceLink, (company, subject.id))
        row = ExportRequest(
            id=uuid4(), company_id=company, subject_id=subject.id,
            state="pending_review" if protected or identity or source else "ready", created_at=datetime.now(UTC),
        )
        db.add(row)
        if source:
            enqueue(db, company, subject.id, "export", row.id)
    return view(row)


class Decision(BaseModel):
    approve: bool


@router.put("/exports/{request_id}/review")
def review_export(request_id: UUID, body: Decision, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        source_job = None
        if not body.approve:
            # Source collection also locks the job before locking the export row.
            source_job = db.scalar(select(SourceJob).where(
                SourceJob.company_id == company, SourceJob.kind == "export", SourceJob.action_id == request_id,
            ).with_for_update())
        row = db.scalar(select(ExportRequest).where(
            ExportRequest.company_id == company, ExportRequest.id == request_id,
        ).with_for_update())
        if row is None:
            raise HTTPException(404, "Export request not found.")
        if row.state != "pending_review":
            raise HTTPException(409, "This export no longer needs a decision.")
        if body.approve:
            if db.get(SourceLink, (company, row.subject_id)) is not None and row.source_ciphertext is None:
                raise HTTPException(409, "The storefront export has not arrived yet.")
            row.snapshot_digest = inventory_digest(db, company, row.subject_id)
        row.state = "approved" if body.approve else "refused"
        row.reviewed_at = datetime.now(UTC)
        if not body.approve:
            row.source_nonce = row.source_ciphertext = None
            if source_job:
                source_job.superseded_at = row.reviewed_at
                db.execute(delete(ExportPage).where(ExportPage.job_id == source_job.id))
        return view(row)


def inventory_digest(db: Db, company: UUID, subject_id: UUID) -> str:
    from app.core.models import Subject

    subject = db.get(Subject, subject_id)
    records = list(db.execute(select(LinkedRecord.id, LinkedRecord.version).where(
        LinkedRecord.company_id == company, LinkedRecord.subject_id == subject_id,
    ).order_by(LinkedRecord.id)))
    permissions = list(db.execute(select(Consent.purpose, Consent.notice_version, Consent.granted, Consent.updated_at).where(
        Consent.company_id == company, Consent.subject_id == subject_id,
    ).order_by(Consent.purpose)))
    disclosures = list(db.scalars(select(Disclosure.id).where(
        Disclosure.company_id == company, Disclosure.subject_id == subject_id,
    ).order_by(Disclosure.id)))
    entries = list(db.scalars(select(ProcessingEntry.id).where(
        ProcessingEntry.company_id == company, ProcessingEntry.closed_at.is_(None),
    ).order_by(ProcessingEntry.id)))
    return sha256(canonical({
        **({"processing_register": [str(entry) for entry in entries]} if entries else {}),
        "name": subject.display_name, "address": subject.address,
        "records": [(str(record_id), version) for record_id, version in records],
        "permissions": [(purpose, version, granted, changed.isoformat()) for purpose, version, granted, changed in permissions],
        "disclosures": [str(item) for item in disclosures],
    })).hexdigest()


def make_pdf(data: dict) -> bytes:
    stream = io.BytesIO()
    font = "Helvetica"
    bengali_font = Path("/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf")
    if bengali_font.is_file():
        pdfmetrics.registerFont(TTFont("DataGhorBengali", str(bengali_font)))
    title = ParagraphStyle("Export Title", fontName="Helvetica-Bold", fontSize=22, leading=28,
                           textColor=colors.HexColor("#145c4a"))
    normal = ParagraphStyle("Export Body", fontName=font, fontSize=11, leading=16)
    story = [Paragraph("DataGhor personal data report", title), Spacer(1, 15)]

    def paragraph(value: str) -> Paragraph:
        text = escape(value)
        if bengali_font.is_file():
            import re
            text = re.sub(r"[\u0980-\u09ff]+", r'<font name="DataGhorBengali">\g<0></font>', text)
        return Paragraph(text, normal)

    for heading, entries in (
        ("Personal data", [f"{name}: {value}" for name, value in data["profile"].items() if value]),
        ("Active permissions", [f'{item["purpose"]} ({item["notice_version"]})' for item in data["active_permissions"]]),
        ("Recipients", [item["name"] for item in data["recipients"]]),
        ("Linked records", [f'{row["name"]} · {field}: {value}' for row in data["records"] for field, value in row["fields"].items()]),
        ("Storefront profile", [f"{name}: {value}" for name, value in (data.get("storefront") or {}).get("profile", {}).items() if value]),
        ("Data sources", data.get("data_sources", [])),
        ("Processing information", [
            f"{entry['activity']} · Purpose: {entry['purpose']} · Source: {entry['source']} · "
            f"Retention: {entry['retention_policy']} · Transfers: {entry['transfer_safeguards']} · "
            f"Automated decisions: {entry['automated_decisions']}"
            for entry in data.get("processing_register", [])
        ]),
        ("Storefront orders", [
            f'Order {item["id"]} · BDT {item["amount"]} · {item["ordered_on"]}'
            for item in (data.get("storefront") or {}).get("orders", [])
        ]),
    ):
        story.append(Paragraph(heading, ParagraphStyle("Section", parent=normal, fontName="Helvetica-Bold")))
        story.extend(paragraph(entry) for entry in (entries or ["None recorded."]))
        story.append(Spacer(1, 12))
    SimpleDocTemplate(stream, title="DataGhor personal data report", author="DataGhor").build(story)
    return stream.getvalue()


@router.get("/exports/{request_id}/{file_format}")
def download(request_id: UUID, file_format: str, actor: CurrentActor, db: Db, services: Registry) -> Response:
    company = tenant(actor, Role.CUSTOMER)
    if file_format not in {"pdf", "json"}:
        raise HTTPException(404, "Export format not found.")
    with db.begin():
        subject = subject_for_actor(db, company, actor.subject_id, lock=True)
        row = db.scalar(select(ExportRequest).where(
            ExportRequest.company_id == company, ExportRequest.id == request_id,
            ExportRequest.subject_id == subject.id,
        ))
        if row is None:
            raise HTTPException(404, "Export request not found.")
        if row.state not in {"ready", "approved"}:
            raise HTTPException(409, "This file has not been cleared for release.")
        if row.snapshot_digest and row.snapshot_digest != inventory_digest(db, company, subject.id):
            raise HTTPException(409, "The data changed after review. Request a fresh export.")
        storefront = None
        if row.source_nonce and row.source_ciphertext:
            storefront = json.loads(AESGCM(read_key("backup_key")).decrypt(
                row.source_nonce, row.source_ciphertext, f"export-source:{company}:{row.id}".encode(),
            ))
        if db.get(SourceLink, (company, subject.id)) and (
            row.snapshot_digest is None or not storefront or "profile" not in storefront
        ):
            raise HTTPException(409, "Request a fresh reviewed export with the storefront profile.")
        profile = {"name": subject.display_name, "address": subject.address}
        account = db.scalar(select(Account).where(
            Account.company_id == company, Account.id == actor.actor_id, Account.subject_id == subject.id,
        ))
        if account:
            profile.update(email=account.email, phone=account.phone)
            if account.identity_nonce and account.identity_ciphertext:
                profile.update(json.loads(AESGCM(read_key("backup_key")).decrypt(
                    account.identity_nonce, account.identity_ciphertext, f"account-identity:{account.id}".encode(),
                )))
        records = list(db.scalars(select(LinkedRecord).where(
            LinkedRecord.company_id == company, LinkedRecord.subject_id == subject.id,
        )))
        if records and (row.state != "approved" or any(
            record.updated_at > row.reviewed_at for record in records
        )):
            raise HTTPException(409, "The record changed. Request a fresh export for officer review.")
        exported = []
        for record in records:
            ref = RecordRef(company_id=company, subject_id=subject.id, record_id=record.id, version=record.version)
            exported.append({"name": record.label, "fields": {
                key: services.secure_access.resolve_token(actor, ref, "data_export", value["value"])
                if value["kind"] == "token" else value["value"]
                for key, value in record.values.items()
            }})
        consents = db.scalars(select(Consent).where(
            Consent.company_id == company, Consent.subject_id == subject.id, Consent.granted.is_(True),
        ))
        source_link = db.get(SourceLink, (company, subject.id))
        policies = list(db.scalars(select(ProcessingEntry).where(
            ProcessingEntry.company_id == company, ProcessingEntry.closed_at.is_(None),
        ).order_by(ProcessingEntry.created_at, ProcessingEntry.id)))
        data = {
            "data_sources": ["DataGhor customer account", *([source_link.source] if storefront and source_link else [])],
            "processing_register": [entry.statement for entry in policies],
            "profile": profile, "records": exported, "storefront": storefront,
            "active_permissions": [
                {"purpose": state.purpose, "notice_version": state.notice_version,
                 "updated_at": state.updated_at.isoformat()} for state in consents
            ],
            "recipients": [recipient.model_dump(mode="json") for recipient in
                           services.partner_corrections.get_recipients(company, subject.id)],
        }
    return Response(
        make_pdf(data) if file_format == "pdf" else json.dumps(data, ensure_ascii=False, indent=2),
        media_type="application/pdf" if file_format == "pdf" else "application/json",
        headers={"Content-Disposition": f'attachment; filename="dataghor-data.{file_format}"',
                 "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
