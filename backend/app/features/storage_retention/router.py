from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import CurrentActor
from app.core.config import settings
from app.core.contracts import Actor, ConsentChange, Purpose, RecordRef, Role
from app.core.db import main_session
from app.core.demo import COMPANY_ID, SUBJECT_ID
from app.core.models import Subject
from app.features.storage_retention.models import (
    LinkedRecord,
    Receipt,
    SyncJob,
)
from app.features.storage_retention.services import (
    StorageUnavailable,
    append_consent_receipt,
    enqueue_restricted_sync,
    subject_for_update,
    utcnow,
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
def create_record(body: NewRecord, actor: CurrentActor, main: Db) -> RecordStatus:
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
    record_id: UUID, body: UpdateRecord, actor: CurrentActor, main: Db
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
        return verify_receipts(main, company)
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
