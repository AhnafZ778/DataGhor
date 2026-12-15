import json
import logging
from datetime import date, timedelta
from typing import Annotated
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, StringConstraints, model_validator
from sqlalchemy import select

from app.core.access import Db, tenant
from app.core.auth import CurrentActor
from app.core.contracts import RecordRef, Role, Services
from app.features.storage_retention.models import (
    ErasureRequest,
    LinkedRecord,
    ProcessingEntry,
    RetentionException,
)
from app.features.storage_retention.services import StorageUnavailable, read_key, utcnow

router = APIRouter(prefix="/storage-retention", tags=["Retention and processing register"])
Statement = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]


class RegisterInput(BaseModel):
    activity: Statement
    purpose: Statement
    legal_basis: Statement
    data_categories: Statement
    source: Statement
    recipients: Statement
    retention_policy: Statement
    safeguards: Statement
    transfer_safeguards: Statement
    automated_decisions: Statement
    supersedes: UUID | None = None


def entry_view(row: ProcessingEntry) -> dict:
    return {**row.statement, "id": row.id, "recorded_at": row.created_at, "closed_at": row.closed_at}


@router.get("/processing-register")
def processing_register(actor: CurrentActor, db: Db, response: Response, offset: int = Query(0, ge=0)):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    response.headers["Cache-Control"] = "no-store"
    return [entry_view(row) for row in db.scalars(select(ProcessingEntry).where(
        ProcessingEntry.company_id == company,
    ).order_by(ProcessingEntry.created_at.desc(), ProcessingEntry.id).offset(offset).limit(100))]


@router.post("/processing-register", status_code=201)
def register_processing(data: RegisterInput, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    now = utcnow()
    with db.begin():
        if data.supersedes:
            previous = db.scalar(select(ProcessingEntry).where(
                ProcessingEntry.id == data.supersedes, ProcessingEntry.company_id == company,
            ).with_for_update())
            if previous is None or previous.closed_at:
                raise HTTPException(409, "Select an active entry from this company.")
            previous.closed_at = now
        row = ProcessingEntry(
            id=uuid4(), company_id=company, statement=data.model_dump(exclude={"supersedes"}),
            recorded_by=actor.actor_id, created_at=now, supersedes=data.supersedes,
        )
        db.add(row)
        return entry_view(row)


@router.post("/processing-register/{entry_id}/close", status_code=204)
def close_entry(entry_id: UUID, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        row = db.scalar(select(ProcessingEntry).where(
            ProcessingEntry.id == entry_id, ProcessingEntry.company_id == company,
        ).with_for_update())
        if row is None:
            raise HTTPException(404, "Register entry not found.")
        if not row.closed_at:
            row.closed_at = utcnow()


class RetentionInput(BaseModel):
    record_id: UUID
    basis: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=240)]
    expires_on: date | None = None
    review_on: date | None = None
    proceeding: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)] | None = None

    @model_validator(mode="after")
    def review_dates(self):
        today = utcnow().date()
        if self.proceeding:
            if not self.review_on or self.review_on < today:
                raise ValueError("Choose a review date for the proceeding.")
        elif not self.expires_on or self.expires_on <= today:
            raise ValueError("A future expiry or a proceeding with a review date is required.")
        return self


@router.get("/erasures/{erasure_id}/retainable-records")
def retainable_records(erasure_id: UUID, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    erasure = db.get(ErasureRequest, erasure_id)
    if erasure is None or erasure.company_id != company:
        raise HTTPException(404, "Erasure request not found.")
    return [{"id": record.id, "label": record.label} for record in db.scalars(select(LinkedRecord).where(
        LinkedRecord.company_id == company, LinkedRecord.subject_id == erasure.subject_id,
    ).order_by(LinkedRecord.label, LinkedRecord.id))]


def exception_view(row: RetentionException) -> dict:
    return {
        "id": row.id, "record_id": row.record_id, "basis": row.basis, "expires_on": row.expires_on,
        "review_on": row.review_on, "proceeding": row.proceeding, "released_at": row.released_at,
        "archived": row.ciphertext is not None, "purged_at": row.purged_at,
    }


@router.get("/erasures/{erasure_id}/retention-exceptions")
def list_exceptions(erasure_id: UUID, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    return [exception_view(row) for row in db.scalars(select(RetentionException).where(
        RetentionException.company_id == company, RetentionException.erasure_id == erasure_id,
    ).order_by(RetentionException.id))]


@router.put("/erasures/{erasure_id}/retention-exceptions")
def retain_record(erasure_id: UUID, data: RetentionInput, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        erasure = db.scalar(select(ErasureRequest).where(
            ErasureRequest.id == erasure_id, ErasureRequest.company_id == company,
        ).with_for_update())
        if erasure is None or erasure.status != "pending_review":
            raise HTTPException(409, "This erasure is no longer awaiting review.")
        record = db.get(LinkedRecord, data.record_id)
        if record is None or (record.company_id, record.subject_id) != (company, erasure.subject_id):
            raise HTTPException(404, "Record is outside the erasure request.")
        row = db.scalar(select(RetentionException).where(
            RetentionException.erasure_id == erasure_id, RetentionException.record_id == record.id,
        ))
        if row is None:
            row = RetentionException(id=uuid4(), erasure_id=erasure_id, company_id=company, record_id=record.id)
            db.add(row)
        row.basis, row.expires_on, row.review_on, row.proceeding = data.basis, data.expires_on, data.review_on, data.proceeding
        row.created_by = actor.actor_id
        return exception_view(row)


@router.delete("/erasures/{erasure_id}/retention-exceptions/{exception_id}", status_code=204)
def remove_or_release_exception(erasure_id: UUID, exception_id: UUID, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        request = db.scalar(select(ErasureRequest).where(
            ErasureRequest.id == erasure_id, ErasureRequest.company_id == company,
        ).with_for_update())
        if request is None:
            raise HTTPException(404, "Erasure request not found.")
        row = db.scalar(select(RetentionException).where(
            RetentionException.id == exception_id, RetentionException.company_id == company,
            RetentionException.erasure_id == request.id,
        ).with_for_update())
        if row is None:
            raise HTTPException(404, "Retention exception not found.")
        if request.status == "pending_review":
            db.delete(row)
        elif row.proceeding and row.released_at is None:
            row.released_at = utcnow()
        else:
            raise HTTPException(409, "This exception has no open proceeding to release.")


@router.get("/erasures/{erasure_id}/retention-exceptions/{exception_id}/document")
def retained_document(erasure_id: UUID, exception_id: UUID, actor: CurrentActor, db: Db, response: Response):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    row = db.scalar(select(RetentionException).where(
        RetentionException.id == exception_id, RetentionException.erasure_id == erasure_id,
        RetentionException.company_id == company,
    ))
    active_proceeding = row and row.proceeding and row.released_at is None
    active_period = row and row.expires_on and row.expires_on > utcnow().date()
    if not row or not row.ciphertext or not row.nonce or not (active_proceeding or active_period):
        raise HTTPException(404, "No retained record is available.")
    result = json.loads(AESGCM(read_key("backup_key")).decrypt(
        row.nonce, row.ciphertext, f"retained-record:{company}:{row.id}".encode(),
    ))
    logging.getLogger("uvicorn.error").info("Retention archive read company=%s actor=%s exception=%s", company, actor.actor_id, row.id)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Disposition"] = f'attachment; filename="retained-record-{row.id}.json"'
    return result


def clear_for_archive(services: Services, record: LinkedRecord) -> dict:
    ref = RecordRef(company_id=record.company_id, subject_id=record.subject_id, record_id=record.id, version=record.version)
    if services.secure_access is None and any(entry["kind"] == "token" for entry in record.values.values()):
        raise StorageUnavailable("The vault is required to prepare this retention exception.")
    return {
        name: services.secure_access.read_for_retention(ref, entry["value"])
        if entry["kind"] == "token" else entry["value"]
        for name, entry in record.values.items()
    }


def vat_fiscal_expiry(issued_on: date) -> date:
    fiscal_end_year = issued_on.year + int(issued_on.month >= 7)
    return date(fiscal_end_year + 5, 6, 30) + timedelta(days=1)
