import json
from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import and_, delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

from app.core.access import Db, subject_for_actor, tenant
from app.core.auth import CurrentActor
from app.core.config import settings
from app.core.contracts import Role
from app.core.health import WORKER_HEARTBEAT
from app.core.models import Subject
from app.features.catalog_consent.models import Dispute
from app.features.gateway import Review
from app.features.integration.models import (
    ExportPage,
    SourceJob,
    SourceLink,
    SourceScan,
    StoreConnection,
)
from app.features.integration.observation import BulkDecision, Observation, StaffState, observe
from app.features.partner_corrections.models import Correction
from app.features.secure_access.access_keys import CompanyActor
from app.features.secure_access.models import ApiKey, ExportRequest
from app.features.storage_retention.services import read_key, seal_payload

router = APIRouter(prefix="/integration", tags=["Source integration"])
Source = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,49}$")]


class LinkInput(BaseModel):
    initial_address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=240)] | None = None
    reference: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._:-]{1,80}$")]


@router.put("/sources/{source}/customers/{subject_id}", status_code=204)
def link_customer(source: Source, subject_id: UUID, data: LinkInput, actor: CompanyActor, db: Db):
    if settings().pairing_secret:
        raise HTTPException(403, "Select customers and fields on the DataGhor overview.")
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    with db.begin():
        subject = subject_for_actor(db, company, subject_id, lock=True)
        created = db.scalar(insert(SourceLink).values(
            company_id=company, subject_id=subject_id, source=source,
            reference=data.reference, linked_at=datetime.now(UTC),
        ).on_conflict_do_nothing().returning(SourceLink.subject_id))
        linked = db.get(SourceLink, (company, subject_id))
        if linked is None or (linked.source, linked.reference) != (source, data.reference):
            raise HTTPException(409, "This customer or source reference is already linked.")
        if created is not None and subject.address is None:
            subject.address = data.initial_address


@router.get("/walkthrough-readiness")
def walkthrough_readiness(actor: CompanyActor, db: Db, response: Response) -> dict[str, bool]:
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    if not settings().demo_mode:
        raise HTTPException(404, "The walkthrough is only available in demo mode.")
    state = db.get(SourceScan, company)
    with Redis.from_url(settings().redis_url, socket_connect_timeout=1, socket_timeout=1) as heartbeat:
        try:
            worker = bool(heartbeat.exists(WORKER_HEARTBEAT))
        except RedisError:
            worker = False
    response.headers["Cache-Control"] = "no-store"
    return {"worker": worker, "source_scan": state is not None and state.status == "complete"}


def observation(
    db: Db, company: UUID, subject_id: UUID, response: Response,
    source: str | None = None, record_id: UUID | None = None, partner_id: UUID | None = None,
) -> Observation:
    if not settings().demo_mode:
        raise HTTPException(404, "The walkthrough is only available in demo mode.")
    link = db.get(SourceLink, (company, subject_id))
    subject = db.get(Subject, subject_id)
    if link is None or subject is None or subject.company_id != company or (source is not None and source != link.source):
        raise HTTPException(404, "This customer is not linked to the source.")
    response.headers["Cache-Control"] = "no-store"
    return observe(db, link, subject, record_id, partner_id)


@router.get("/sources/{source}/customers/{subject_id}/observation")
def source_observation(
    source: Source, subject_id: UUID, actor: CompanyActor, db: Db, response: Response,
    record_id: UUID | None = None, partner_id: UUID | None = None,
) -> Observation:
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    result = observation(db, company, subject_id, response, source, record_id, partner_id)
    if source == "padma-market":
        staff = staff_state(actor, db, response)
        result.store_generation = staff.store_generation
        result.staff_access = staff.staff_access
        result.last_bulk_block = staff.last_bulk_block
    return result


@router.get("/walkthrough-staff")
def staff_state(actor: CompanyActor, db: Db, response: Response) -> StaffState:
    # Unlinked customers can also open the demo. Only the current installation's
    # company credential can recover this store-wide counter and case reference.
    if not settings().demo_mode:
        raise HTTPException(404, "The walkthrough is only available in demo mode.")
    response.headers["Cache-Control"] = "no-store"
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    result = StaffState()
    store = db.get(StoreConnection, company)
    if store and store.key_ids.get("company") == str(actor.actor_id) and store.key_ids.get("staff"):
        result.store_generation = store.generation
        key = db.get(ApiKey, UUID(store.key_ids["staff"]))
        if not key or key.company_id != company:
            return result
        result.staff_access = "revoked" if key.revoked_at else "paused" if key.paused_case_id else "active"
        if not key.bulk_blocks:
            return result
        last = db.scalar(select(Review.decision).where(
            Review.company_id == company, Review.key_id == key.id,
            Review.decision["bulk_attempt"].as_integer().is_not(None),
        ).order_by(Review.created_at.desc()).limit(1))
        if last:
            result.last_bulk_block = BulkDecision.model_validate(last)
    return result


@router.get("/review/{subject_id}/observation")
def review_observation(subject_id: UUID, actor: CurrentActor, db: Db, response: Response) -> Observation:
    return observation(db, tenant(actor, Role.COMPLIANCE_OFFICER), subject_id, response)


@router.get("/sources/{source}/jobs")
def pending_jobs(source: Source, actor: CompanyActor, db: Db, response: Response, after: UUID | None = None):
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    response.headers["Cache-Control"] = "no-store"
    earlier = aliased(SourceJob)
    position = tuple_(SourceJob.enqueued_at, SourceJob.id)
    first_for_subject = ~select(earlier.id).where(
        earlier.company_id == SourceJob.company_id, earlier.subject_id == SourceJob.subject_id,
        earlier.acknowledged_at.is_(None), earlier.superseded_at.is_(None),
        tuple_(earlier.enqueued_at, earlier.id) < position,
    ).exists()
    disputed = select(Dispute.correction_id).where(
        Dispute.company_id == SourceJob.company_id, Dispute.subject_id == SourceJob.subject_id,
        Dispute.resolved_at.is_(None),
    ).exists()
    query = select(SourceJob, SourceLink.reference, Correction.field, Correction.proposed_value, disputed).join(
        SourceLink, and_(SourceLink.company_id == SourceJob.company_id, SourceLink.subject_id == SourceJob.subject_id),
    ).outerjoin(Correction, and_(
        Correction.company_id == SourceJob.company_id, Correction.id == SourceJob.action_id,
        SourceJob.kind == "correction",
    )).where(
        SourceJob.company_id == company, SourceLink.source == source,
        SourceJob.acknowledged_at.is_(None), SourceJob.superseded_at.is_(None), first_for_subject,
    )
    if after:
        cursor = db.execute(select(SourceJob.enqueued_at, SourceJob.id).join(SourceLink, and_(
            SourceLink.company_id == SourceJob.company_id, SourceLink.subject_id == SourceJob.subject_id,
        )).where(SourceJob.company_id == company, SourceLink.source == source, SourceJob.id == after)).one_or_none()
        if cursor is None:
            raise HTTPException(404, "Source queue cursor was not found.")
        query = query.where(position > tuple_(*cursor))
    rows = db.execute(query.order_by(SourceJob.enqueued_at, SourceJob.id).limit(50))
    return [{
        "id": job.id, "action_id": job.action_id, "subject_id": job.subject_id,
        "kind": job.kind, "reference": reference, "field": field, "value": value,
        "disputed": has_dispute,
    } for job, reference, field, value, has_dispute in rows]


@router.put("/sources/{source}/jobs/{job_id}/acknowledgment", status_code=204)
def acknowledge(source: Source, job_id: UUID, actor: CompanyActor, db: Db):
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    with db.begin():
        job = db.scalar(select(SourceJob).join(
            SourceLink, and_(SourceLink.company_id == SourceJob.company_id, SourceLink.subject_id == SourceJob.subject_id),
        ).where(
            SourceJob.company_id == company, SourceJob.id == job_id, SourceLink.source == source,
        ).with_for_update(of=SourceJob))
        if job is None:
            raise HTTPException(404, "Source job was not found.")
        if job.kind == "export":
            raise HTTPException(409, "Submit the encrypted export snapshot through the export endpoint.")
        if job.acknowledged_at is None and job.superseded_at is None:
            job.acknowledged_at = datetime.now(UTC)
        if job.kind == "erase":
            # After acknowledgment the external identifier is no longer needed by DataGhor.
            link = db.get(SourceLink, (company, job.subject_id))
            link.reference = str(job.id)


class SourceOrder(BaseModel):
    id: int = Field(gt=0)
    amount: int = Field(ge=0)
    ordered_on: date


class SourceProfile(BaseModel):
    name: str = Field(max_length=160)
    email: str = Field(max_length=254)
    city: str = Field(max_length=80)
    address: str | None = Field(default=None, max_length=240)


class SourceExport(BaseModel):
    profile: SourceProfile
    orders: list[SourceOrder] = Field(max_length=500)


class ExportBatch(BaseModel):
    snapshot: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    page_count: int = Field(ge=1, le=200)
    profile: SourceProfile | None = None
    orders: list[SourceOrder] = Field(max_length=500)


@router.put("/sources/{source}/jobs/{job_id}/export", status_code=204)
def submit_source_export(source: Source, job_id: UUID, data: SourceExport, actor: CompanyActor, db: Db):
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    with db.begin():
        job = db.scalar(select(SourceJob).join(
            SourceLink, and_(SourceLink.company_id == SourceJob.company_id, SourceLink.subject_id == SourceJob.subject_id),
        ).where(
            SourceJob.company_id == company, SourceJob.id == job_id, SourceLink.source == source, SourceJob.kind == "export",
        ).with_for_update(of=SourceJob))
        if job is None:
            raise HTTPException(404, "Source export was not found.")
        if job.superseded_at or job.acknowledged_at:
            return
        row = db.scalar(select(ExportRequest).where(
            ExportRequest.id == job.action_id, ExportRequest.company_id == company,
            ExportRequest.subject_id == job.subject_id,
        ).with_for_update())
        if row is None:
            raise HTTPException(404, "Export request was not found.")
        if row.state == "pending_review":
            row.source_nonce, row.source_ciphertext = seal_payload(
                f"export-source:{company}:{row.id}", data.model_dump(mode="json"),
            )
        job.acknowledged_at = datetime.now(UTC)



@router.put("/sources/{source}/jobs/{job_id}/export/pages/{page}", status_code=204)
def export_page(source: Source, job_id: UUID, page: int, data: ExportBatch, actor: CompanyActor, db: Db):
    if page < 0 or page >= data.page_count or (page == 0) != (data.profile is not None):
        raise HTTPException(422, "Submit the profile on page zero and use sequential page numbers.")
    if data.page_count > 1 and not data.orders:
        raise HTTPException(422, "The final page must contain at least one order.")
    if page < data.page_count - 1 and len(data.orders) != 500:
        raise HTTPException(422, "Every non-final page requires 500 orders.")
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    with db.begin():
        job = db.scalar(select(SourceJob).join(
            SourceLink, and_(SourceLink.company_id == SourceJob.company_id, SourceLink.subject_id == SourceJob.subject_id),
        ).where(
            SourceJob.company_id == company, SourceJob.id == job_id, SourceJob.kind == "export", SourceLink.source == source,
        ).with_for_update(of=SourceJob))
        if job is None:
            raise HTTPException(404, "Source export was not found.")
        if job.superseded_at or job.acknowledged_at:
            return
        row = db.scalar(select(ExportRequest).where(
            ExportRequest.id == job.action_id, ExportRequest.company_id == company,
            ExportRequest.subject_id == job.subject_id,
        ).with_for_update())
        if row is None or row.state != "pending_review":
            raise HTTPException(409, "The export is no longer collecting data.")
        first = db.get(ExportPage, (job.id, 0))
        if first is not None and first.snapshot != data.snapshot and page == 0:
            db.execute(delete(ExportPage).where(ExportPage.job_id == job.id))
            first = None
        if page and (first is None or first.snapshot != data.snapshot):
            raise HTTPException(409, "Restart this export from page zero.")
        scope = f"export-page:{company}:{job.id}:{page}"
        part = data.model_dump(mode="json")
        saved = db.get(ExportPage, (job.id, page))
        if saved is not None:
            current = json.loads(AESGCM(read_key("backup_key")).decrypt(saved.nonce, saved.ciphertext, scope.encode()))
            if current != part:
                raise HTTPException(409, "This export page was already saved with different data.")
        else:
            nonce, ciphertext = seal_payload(scope, part)
            db.add(ExportPage(job_id=job.id, page=page, snapshot=data.snapshot, nonce=nonce, ciphertext=ciphertext))
            db.flush()
        if page != data.page_count - 1:
            return
        pages = list(db.scalars(select(ExportPage).where(ExportPage.job_id == job.id).order_by(ExportPage.page)))
        if [item.page for item in pages] != list(range(data.page_count)):
            raise HTTPException(409, "Some export pages have not arrived.")
        cipher = AESGCM(read_key("backup_key"))
        parts = [
            json.loads(cipher.decrypt(item.nonce, item.ciphertext, f"export-page:{company}:{job.id}:{item.page}".encode()))
            for item in pages
        ]
        if any(part["snapshot"] != data.snapshot or part["page_count"] != data.page_count for part in parts):
            raise HTTPException(409, "The export pages belong to different snapshots.")
        orders = [order for part in parts for order in part["orders"]]
        if len({order["id"] for order in orders}) != len(orders):
            raise HTTPException(422, "The export contains a duplicate order.")
        row.source_nonce, row.source_ciphertext = seal_payload(
            f"export-source:{company}:{row.id}", {"profile": parts[0]["profile"], "orders": orders},
        )
        job.acknowledged_at = datetime.now(UTC)
        db.execute(delete(ExportPage).where(ExportPage.job_id == job.id))
