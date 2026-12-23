# Owner: Ahnaf Zakaria
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import CurrentActor
from app.core.config import settings
from app.core.contracts import Actor, ConsentChange, Purpose, RecordRef, Role, Services
from app.core.db import main_session
from app.core.demo import COMPANY_ID, SUBJECT_ID, demo_actor
from app.core.models import Subject
from app.features.catalog_consent.models import Account
from app.features.integration.models import SourceLink
from app.features.integration.source import erasure_waiting
from app.features.secure_access.access_keys import OperatorActor
from app.features.storage_retention.models import (
    ArchivedVat,
    ErasureRequest,
    LinkedRecord,
    Receipt,
    SyncJob,
)
from app.features.storage_retention.retention import DEMO_PARTNER, refresh_partner_acknowledgments
from app.features.storage_retention.services import (
    StorageUnavailable,
    append_consent_receipt,
    enqueue_restricted_sync,
    subject_for_update,
    utcnow,
    verify_external_anchor,
    verify_receipts,
)

router = APIRouter(prefix="/storage-retention", tags=["Storage & retention"])
Db = Annotated[Session, Depends(main_session)]
OFFICER = Role.COMPLIANCE_OFFICER
DEVELOPER = Role.COMPANY_DEVELOPER
CUSTOMER = Role.CUSTOMER
FieldName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]


def require(actor: Actor, *roles: Role) -> UUID:
    if actor.role not in roles or actor.company_id is None:
        raise HTTPException(403, "Your role cannot perform this action.")
    return actor.company_id


class ProtectedValue(BaseModel):
    kind: Literal["restricted", "token"]
    value: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def token_shape(self):
        if self.kind == "token":
            suffix = self.value.removeprefix("tkn_")
            if (
                not self.value.startswith("tkn_")
                or len(suffix) != 22
                or any(not (char.isascii() and (char.isalnum() or char in "-_")) for char in suffix)
            ):
                raise ValueError("Supply an existing vault token for a tokenized field.")
        return self


class RecordContent(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    fields: dict[FieldName, ProtectedValue] = Field(min_length=1, max_length=12)


class NewRecord(RecordContent):
    subject_id: UUID


class UpdateRecord(RecordContent):
    version: int = Field(ge=1)


class RecordStatus(BaseModel):
    id: UUID
    subject_id: UUID
    label: str
    version: int
    field_count: int
    field_names: list[str]
    status: str
    attempts: int
    synced_at: datetime | None


class DemoConsent(BaseModel):
    purpose: Purpose
    granted: bool


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hold_reference: str | None = Field(None, min_length=1, max_length=80)
    hold_review_on: date | None = None
    defer_for_proceeding: bool = False

    @model_validator(mode="after")
    def both_hold_fields(self):
        if bool(self.hold_reference) != bool(self.hold_review_on):
            raise ValueError("Enter both the proceeding reference and its review date.")
        if self.defer_for_proceeding and not self.hold_reference:
            raise ValueError("A proceeding reference and review date are required for this hold.")
        if self.hold_review_on and self.hold_review_on < utcnow().date():
            raise ValueError("Choose a review date today or later.")
        return self


class Refusal(BaseModel):
    reason: str = Field(min_length=1, max_length=180)


class NoticeState(BaseModel):
    name: str
    demo: bool
    acknowledged: bool


class ErasureStatus(BaseModel):
    id: UUID
    subject_hint: str
    account_reference: str | None = None
    status: str
    requested_at: datetime
    approved_at: datetime | None
    completed_at: datetime | None
    failure: str | None
    notices: list[NoticeState]
    hold_reference: str | None = None
    hold_review_on: date | None = None
    source_pending: bool = False


def subject_hint(subject_id: UUID) -> str:
    return "…" + str(subject_id)[-8:]


def job_for_record(main: Session, record: LinkedRecord) -> SyncJob:
    job = main.scalar(
        select(SyncJob).where(
            SyncJob.record_id == record.id,
            SyncJob.version == record.version,
        )
    )
    if job is None:
        raise HTTPException(503, "Sync status is unavailable for this record.")
    return job


def show_record(record: LinkedRecord, job: SyncJob) -> RecordStatus:
    return RecordStatus(
        id=record.id,
        subject_id=record.subject_id,
        label=record.label,
        version=record.version,
        field_count=len(record.values),
        field_names=sorted(record.values),
        status=job.status,
        attempts=job.attempts,
        synced_at=job.synced_at,
    )


def show_erasure(row: ErasureRequest, db: Session | None = None,
                 account_reference: str | None = None) -> ErasureStatus:
    return ErasureStatus(
        id=row.id,
        subject_hint=subject_hint(row.subject_id),
        account_reference=account_reference,
        status=row.status,
        requested_at=row.requested_at,
        approved_at=row.approved_at,
        completed_at=row.completed_at,
        failure=row.failure,
        hold_reference=row.hold_reference,
        hold_review_on=row.hold_review_on,
        source_pending=bool(db and row.status == "awaiting_partners" and erasure_waiting(db, row.company_id, row.id)),
        notices=[NoticeState.model_validate(notice) for notice in row.notices],
    )


@router.get("/subjects")
def subjects(actor: CurrentActor, main: Db) -> list[dict]:
    company = require(actor, OFFICER, DEVELOPER)
    return [
        {"id": subject.id, "label": subject.display_name or subject_hint(subject.id)}
        for subject in main.scalars(
            select(Subject)
            .where(
                Subject.company_id == company,
                Subject.erasure_requested_at.is_(None),
                Subject.erased_at.is_(None),
            )
            .order_by(Subject.display_name)
            .limit(100)
        )
    ]


@router.get("/records")
def records(actor: CurrentActor, main: Db) -> list[RecordStatus]:
    company = require(actor, OFFICER, DEVELOPER)
    rows = main.execute(
        select(LinkedRecord, SyncJob)
        .join(
            SyncJob,
            (SyncJob.record_id == LinkedRecord.id) & (SyncJob.version == LinkedRecord.version),
        )
        .where(LinkedRecord.company_id == company)
        .order_by(LinkedRecord.label)
        .limit(100)
    )
    return [show_record(record, job) for record, job in rows]


def lock_live_subject(main: Session, company: UUID, subject_id: UUID) -> Subject:
    subject = subject_for_update(main, company, subject_id)
    if subject is None:
        raise HTTPException(404, "Subject not found.")
    if subject.erasure_requested_at is not None or subject.erased_at is not None:
        raise HTTPException(409, "The subject has an approved erasure request.")
    return subject


def queue_record(main: Session, record: LinkedRecord) -> RecordStatus:
    main.flush()
    enqueue_restricted_sync(
        main,
        RecordRef(
            company_id=record.company_id,
            subject_id=record.subject_id,
            record_id=record.id,
            version=record.version,
        ),
    )
    return show_record(record, job_for_record(main, record))


@router.post("/records", status_code=201)
def create_record(body: NewRecord, actor: OperatorActor, main: Db) -> RecordStatus:
    company = require(actor, OFFICER, DEVELOPER)
    with main.begin():
        lock_live_subject(main, company, body.subject_id)
        if any(field.kind == "token" for field in body.fields.values()):
            raise HTTPException(422, "Use the vault to add tokenized fields to the linked record.")
        record = LinkedRecord(
            id=uuid4(),
            company_id=company,
            subject_id=body.subject_id,
            label=body.label,
            values=body.model_dump()["fields"],
            version=1,
        )
        main.add(record)
        result = queue_record(main, record)
    return result


@router.put("/records/{record_id}")
def update_record(
    record_id: UUID, body: UpdateRecord, actor: OperatorActor, main: Db
) -> RecordStatus:
    company = require(actor, OFFICER, DEVELOPER)
    with main.begin():
        subject_id = main.scalar(
            select(LinkedRecord.subject_id).where(
                LinkedRecord.id == record_id,
                LinkedRecord.company_id == company,
            )
        )
        if subject_id is None:
            raise HTTPException(404, "Linked record not found.")
        lock_live_subject(main, company, subject_id)
        record = main.get(LinkedRecord, record_id)
        if record is None or record.version != body.version:
            raise HTTPException(409, "The record changed. Reload before updating.")
        for name, field in body.fields.items():
            if field.kind == "token" or record.values.get(name, {}).get("kind") == "token":
                raise HTTPException(422, "Use the vault to change a tokenized field.")
        record.label = body.label
        fields = {**record.values, **body.model_dump()["fields"]}
        if len(fields) > 12:
            raise HTTPException(422, "A record may contain at most 12 protected fields.")
        record.values = fields
        record.version += 1
        result = queue_record(main, record)
    return result


@router.get("/records/{record_id}")
def record_status(record_id: UUID, actor: OperatorActor, main: Db) -> RecordStatus:
    company = require(actor, OFFICER, DEVELOPER)
    row = main.scalar(select(LinkedRecord).where(LinkedRecord.id == record_id, LinkedRecord.company_id == company))
    if row is None:
        raise HTTPException(404, "Linked record not found.")
    return show_record(row, job_for_record(main, row))


@router.post("/records/{record_id}/retry")
def retry_record(record_id: UUID, actor: CurrentActor, main: Db) -> RecordStatus:
    company = require(actor, OFFICER, DEVELOPER)
    with main.begin():
        subject_id = main.scalar(
            select(LinkedRecord.subject_id).where(
                LinkedRecord.id == record_id,
                LinkedRecord.company_id == company,
            )
        )
        if subject_id is None:
            raise HTTPException(404, "Linked record not found.")
        lock_live_subject(main, company, subject_id)
        record = main.get(LinkedRecord, record_id)
        if record is None:
            raise HTTPException(404, "Linked record not found.")
        job = job_for_record(main, record)
        if job.status == "failed":
            job.status = "pending"
            job.available_at = utcnow()
        result = show_record(record, job)
    return result


@router.get("/receipts")
def receipts(actor: CurrentActor, main: Db) -> list[dict]:
    company = require(actor, OFFICER)
    return [
        {
            "sequence": row.sequence,
            "subject_hint": subject_hint(UUID(row.payload["subject_id"])),
            "purpose": row.payload["purpose"],
            "granted": row.payload["granted"],
            "notice_version": row.payload["notice_version"],
            "notice_language": row.payload.get("notice_language"),
            "notice_text": row.payload.get("notice_text"),
            "occurred_at": row.payload["occurred_at"],
        }
        for row in main.scalars(
            select(Receipt)
            .where(
                Receipt.company_id == company,
            )
            .order_by(Receipt.sequence.desc())
            .limit(100)
        )
    ]


@router.get("/receipts/verification")
def verify(actor: CurrentActor, main: Db) -> dict:
    company = require(actor, OFFICER)
    try:
        result = verify_receipts(main, company)
        anchor = verify_external_anchor(main, company)
        if result["valid"] and anchor["anchor_valid"] is False:
            result.update(valid=False, broken_at=anchor["anchored_through"])
        return {**result, **anchor} if anchor["anchor_valid"] is not None else result
    except StorageUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/receipts/demo", status_code=201)
def demo_consent(body: DemoConsent, actor: CurrentActor, main: Db) -> dict:
    company = require(actor, CUSTOMER)
    if not settings().demo_mode or company != COMPANY_ID or actor.subject_id != SUBJECT_ID:
        raise HTTPException(404, "The consent fixture is unavailable.")
    try:
        with main.begin():
            append_consent_receipt(
                main,
                ConsentChange(
                    event_id=uuid4(),
                    company_id=company,
                    subject_id=SUBJECT_ID,
                    purpose=body.purpose,
                    granted=body.granted,
                    notice_version="demo-v1",
                    occurred_at=utcnow(),
                ),
            )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except StorageUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"demo": True, "recorded": True}


@router.get("/erasures")
def erasures(actor: CurrentActor, main: Db, subject_id: UUID | None = None) -> list[ErasureStatus]:
    company = require(actor, OFFICER, CUSTOMER, Role.PARTNER_VENDOR)
    query = select(ErasureRequest).where(ErasureRequest.company_id == company)
    if actor.role == Role.COMPLIANCE_OFFICER and subject_id is not None:
        query = query.where(ErasureRequest.subject_id == subject_id)
    if actor.role == CUSTOMER:
        query = query.where(ErasureRequest.subject_id == actor.subject_id)
    if actor.role == Role.PARTNER_VENDOR:
        if not settings().demo_mode or company != COMPANY_ID:
            raise HTTPException(403, "Use your assigned partner notice.")
        query = query.where(ErasureRequest.subject_id == SUBJECT_ID)
    def label(row: ErasureRequest, reference: str | None) -> str | None:
        if actor.role != OFFICER:
            return None
        if not reference and settings().demo_mode and company == COMPANY_ID and row.subject_id == SUBJECT_ID:
            return "Demo customer"
        return reference

    result = [
        show_erasure(row, main, label(row, reference))
        for row, reference in main.execute(
            query.add_columns(SourceLink.reference).outerjoin(SourceLink, (
                (SourceLink.subject_id == ErasureRequest.subject_id) & (SourceLink.company_id == company) &
                (SourceLink.source == "padma-market") & SourceLink.reference.regexp_match("^PM-[0-9]{4}$")
            )).order_by(ErasureRequest.requested_at.desc()).limit(100)
        )
        if actor.role != Role.PARTNER_VENDOR
        or any(
            notice["demo"] and notice["partner_id"] == str(DEMO_PARTNER) for notice in row.notices
        )
    ]
    return result


def create_erasure_request(main: Session, company: UUID, subject: Subject) -> ErasureStatus:
    """Caller holds the subject lock and has verified ownership or demo eligibility."""
    row = main.scalar(
        select(ErasureRequest).where(
            ErasureRequest.company_id == company,
            ErasureRequest.subject_id == subject.id,
            ErasureRequest.status != "refused",
        )
    )
    if row is None:
        if subject.erased_at or subject.erasure_requested_at:
            raise HTTPException(409, "The account is no longer available for erasure.")
        now = utcnow()
        row = ErasureRequest(
            id=uuid4(), company_id=company, subject_id=subject.id,
            status="pending_review", requested_at=now, available_at=now, notices=[],
        )
        main.add(row)
    return show_erasure(row)


@router.post("/erasures", status_code=201)
def request_erasure(actor: CurrentActor, main: Db) -> ErasureStatus:
    company = require(actor, CUSTOMER)
    if actor.subject_id is None:
        raise HTTPException(403, "A customer identity is required.")
    with main.begin():
        subject = subject_for_update(main, company, actor.subject_id)
        if subject is None:
            raise HTTPException(404, "Subject not found.")
        return create_erasure_request(main, company, subject)


class DemoAccount(BaseModel):
    id: UUID
    reference: str
    name: str | None
    status: str | None


class DemoSelection(BaseModel, extra="forbid"):
    reference: str = Field(pattern=r"^(PM-[0-9]{4}|Demo customer)$")


def demo_operator(actor: Actor) -> UUID:
    company = require(actor, DEVELOPER, OFFICER)
    if not settings().demo_mode or company != COMPANY_ID or actor != demo_actor(actor.role):
        raise HTTPException(403, "Use the local company demo to choose a sample account.")
    return company


def demo_accounts(company: UUID):
    # Presentation sync creates synthetic subjects without login accounts.
    registered = select(Account.id).where(Account.subject_id == Subject.id)
    if not settings().pairing_secret:
        # The original automatic walkthrough creates a reserved helper login per PM number.
        helper_alias = Account.email.regexp_match(r"^helper-[a-z0-9_-]{12}-[0-9]{1,4}@example[.]test$")
        registered = registered.where(~helper_alias)
    return (
        select(Subject.id, SourceLink.reference, Subject.display_name, ErasureRequest.status)
        .outerjoin(SourceLink, (SourceLink.company_id == company) & (SourceLink.subject_id == Subject.id))
        .outerjoin(ErasureRequest, (ErasureRequest.company_id == company) &
                   (ErasureRequest.subject_id == Subject.id) & (ErasureRequest.status != "refused"))
        .where(
            Subject.company_id == company, Subject.erased_at.is_(None), ~registered.exists(),
            ((Subject.id == SUBJECT_ID) & SourceLink.reference.is_(None)) |
            ((SourceLink.source == "padma-market") & SourceLink.reference.regexp_match("^PM-[0-9]{4}$")),
        )
    )


@router.get("/demo-erasure-accounts")
def erasure_accounts(actor: CurrentActor, main: Db, response: Response,
                     q: str = Query("", max_length=120), page: int = Query(1, ge=1, le=2000)) -> list[DemoAccount]:
    company = demo_operator(actor)
    response.headers["Cache-Control"] = "no-store"
    query = demo_accounts(company)
    if term := q.strip():
        query = query.where(Subject.display_name.icontains(term, autoescape=True) |
                            SourceLink.reference.icontains(term, autoescape=True))
    # Return one extra result to signal a next page without a second count query.
    rows = main.execute(query.order_by(SourceLink.reference, Subject.id).offset((page - 1) * 6).limit(7))
    return [DemoAccount(id=i, reference=ref or "Demo customer", name=name, status=status)
            for i, ref, name, status in rows]


@router.post("/demo-erasure-accounts/{subject_id}", status_code=201)
def request_demo_erasure(subject_id: UUID, body: DemoSelection, actor: CurrentActor, main: Db) -> ErasureStatus:
    company = demo_operator(actor)
    with main.begin():
        subject = subject_for_update(main, company, subject_id)
        selected = main.execute(demo_accounts(company).where(Subject.id == subject_id)).one_or_none()
        if not subject or not selected or (selected.reference or "Demo customer") != body.reference:
            raise HTTPException(409, "This account is unavailable or has changed. Choose the account again.")
        return create_erasure_request(main, company, subject)


def find_request(
    main: Session, company: UUID, request_id: UUID, lock: bool = True
) -> ErasureRequest:
    query = select(ErasureRequest).where(
        ErasureRequest.company_id == company, ErasureRequest.id == request_id
    )
    row = main.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Erasure request not found.")
    return row


@router.post("/erasures/{request_id}/approve")
def approve_erasure(
    request_id: UUID, body: Approval, actor: CurrentActor, main: Db
) -> ErasureStatus:
    company = require(actor, OFFICER)
    with main.begin():
        preview = find_request(main, company, request_id, lock=False)
        subject = subject_for_update(main, company, preview.subject_id)
        row = main.scalar(
            select(ErasureRequest)
            .where(ErasureRequest.id == request_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None or row.status != "pending_review" or subject is None or subject.erased_at:
            raise HTTPException(409, "The request is no longer awaiting approval.")
        now = utcnow()
        subject.erasure_requested_at = now
        row.approved_at = now
        row.status = "proceeding_hold" if body.defer_for_proceeding else "processing"
        row.available_at = now
        row.hold_reference = body.hold_reference
        row.hold_review_on = body.hold_review_on
        result = show_erasure(row)
    return result


@router.post("/erasures/{request_id}/release-proceeding", status_code=204)
def release_proceeding(request_id: UUID, actor: CurrentActor, main: Db) -> None:
    company = require(actor, OFFICER)
    with main.begin():
        row = find_request(main, company, request_id)
        if row.status != "proceeding_hold":
            raise HTTPException(409, "This request is not on a proceeding hold.")
        row.status = "processing"
        row.available_at = utcnow()
        row.hold_reference = None
        row.hold_review_on = None


@router.post("/erasures/{request_id}/refuse")
def refuse_erasure(request_id: UUID, body: Refusal, actor: CurrentActor, main: Db) -> ErasureStatus:
    company = require(actor, OFFICER)
    with main.begin():
        row = find_request(main, company, request_id)
        if row.status != "pending_review":
            raise HTTPException(409, "The request is no longer awaiting review.")
        row.status = "refused"
        row.failure = body.reason
        result = show_erasure(row)
    return result


@router.post("/erasures/{request_id}/demo-ack")
def demo_acknowledge(request_id: UUID, actor: CurrentActor, main: Db) -> ErasureStatus:
    company = require(actor, Role.PARTNER_VENDOR)
    if not settings().demo_mode or company != COMPANY_ID:
        raise HTTPException(404, "The demo notice is unavailable.")
    with main.begin():
        row = find_request(main, company, request_id)
        if row.subject_id != SUBJECT_ID or not any(
            item["demo"] and item["partner_id"] == str(DEMO_PARTNER) for item in row.notices
        ):
            raise HTTPException(404, "The demo notice is unavailable.")
        row.notices = [
            {**item, "acknowledged": True}
            if item["demo"] and item["partner_id"] == str(DEMO_PARTNER)
            else item
            for item in row.notices
        ]
        refresh_partner_acknowledgments(
            row, Services(), source_pending=erasure_waiting(main, company, row.id),
        )
        result = show_erasure(row)
    return result


@router.get("/archive")
def archive(actor: CurrentActor, main: Db) -> list[dict]:
    company = require(actor, OFFICER)
    return [
        {
            "id": row.id,
            "invoice_ref": row.invoice_ref,
            "legal_basis": row.legal_basis,
            "expires_on": row.expires_on,
            "hold_reference": row.hold_reference,
            "hold_review_on": row.hold_review_on,
        }
        for row in main.scalars(
            select(ArchivedVat)
            .where(ArchivedVat.company_id == company)
            .order_by(ArchivedVat.expires_on)
            .limit(100)
        )
    ]


@router.post("/archive/{record_id}/release-hold", status_code=204)
def release_hold(record_id: UUID, actor: CurrentActor, main: Db) -> None:
    company = require(actor, OFFICER)
    with main.begin():
        row = main.scalar(
            select(ArchivedVat)
            .where(ArchivedVat.id == record_id, ArchivedVat.company_id == company)
            .with_for_update()
        )
        if row is None:
            raise HTTPException(404, "Retained record not found.")
        row.hold_reference = None
        row.hold_review_on = None
        if row.expires_on <= utcnow().date():
            main.delete(row)
