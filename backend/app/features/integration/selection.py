"""Manual selection on DataGhor. Only the paired server can submit the selected fields."""
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.access import Db, Registry
from app.core.auth import CurrentActor, issue_session
from app.core.config import settings
from app.core.contracts import Actor, Purpose, RecordRef, Role
from app.core.demo import COMPANY_ID
from app.core.models import Subject
from app.features.catalog_consent.models import Finding
from app.features.integration.inventory import discover, refresh, selected
from app.features.integration.models import SourceLink, StoreConnection, StoreSync
from app.features.integration.padma_source import direct, pull_rows, view_name
from app.features.integration.pairing import admin, presentation
from app.features.secure_access.access_keys import (
    CompanyActor,
    require_store_unpaused,
    require_subscription,
)
from app.features.secure_access.models import ApiKey
from app.features.storage_retention.models import LinkedRecord, SyncJob
from app.features.storage_retention.router import job_for_record, queue_record

router = APIRouter(prefix="/integration/padma/sync", tags=["Padma synchronization"])
Column = Literal["address", "national_id", "full_name", "city", "email"]
SOURCE = "padma-market"


def active(db, services, generation=None, credential=None):
    connection = db.get(StoreConnection, COMPANY_ID, with_for_update=True)
    if not connection or not connection.key_ids or (generation and connection.generation != generation):
        raise HTTPException(409, "The connection changed. Check the current store before continuing.")
    key = db.get(ApiKey, UUID(connection.key_ids["company"]), with_for_update=True)
    if not key or key.revoked_at or key.company_id != COMPANY_ID or (credential and credential != key.id):
        raise HTTPException(403, "This installation is no longer active.")
    require_store_unpaused(db, connection)
    require_subscription(COMPANY_ID, db, services)
    plan = db.get(StoreSync, COMPANY_ID)
    if not plan or plan.generation != connection.generation:
        plan = db.merge(discover(connection.generation))
    return connection, plan


class Selection(BaseModel, extra="forbid"):
    scope: Literal["all", "future", "selected"]
    fields: list[Column] = Field(min_length=1, max_length=5)
    ids: list[int] = Field(default_factory=list, max_length=9999)
    previous: UUID | None = None


def focus(connection, plan):
    targets = selected(plan)
    if not targets:
        connection.reference = None
    elif connection.reference not in {f"PM-{n:04d}" for n in targets}:
        connection.reference = f"PM-{targets[0]:04d}"


@router.post("/{generation}/start")
def start(generation: UUID, body: Selection, actor: CurrentActor, response: Response, db: Db, services: Registry):
    admin(actor, response)
    with db.begin():
        connection, plan = active(db, services, generation)
        if plan.run != body.previous:
            raise HTTPException(409, "The selection changed. Refresh before starting another sync.")
        refresh(plan)
        if not set(body.fields).issubset(plan.headings):
            raise HTTPException(422, "Choose columns available in the source view.")
        if body.scope == "selected":
            if not body.ids or not set(body.ids).issubset(plan.ids):
                raise HTTPException(422, "Choose customers currently in the store.")
        elif body.ids:
            raise HTTPException(422, "Only a custom selection accepts customer numbers.")
        plan.filter_ids = plan.ids if body.scope == "future" else sorted(set(body.ids))
        plan.scope, plan.fields = body.scope, sorted(set(body.fields))
        plan.run, plan.paused, plan.warning = uuid4(), False, None
        focus(connection, plan)
        return {"run": plan.run, "target": len(selected(plan))}


@router.post("/{generation}/refresh")
def recount(generation: UUID, actor: CurrentActor, response: Response, db: Db, services: Registry):
    admin(actor, response)
    with db.begin():
        connection, plan = active(db, services, generation)
        refresh(plan)
        if plan.run:
            focus(connection, plan)
        return {"total": plan.total}


@router.post("/{generation}/{run}/{action}")
def control(generation: UUID, run: UUID, action: Literal["pause", "resume", "retry"],
            actor: CurrentActor, response: Response, db: Db, services: Registry):
    admin(actor, response)
    with db.begin():
        _, plan = active(db, services, generation)
        if plan.run != run:
            raise HTTPException(409, "This sync has been replaced.")
        plan.paused = action == "pause"
        if action == "retry":
            db.query(SyncJob).filter(
                SyncJob.status == "failed",
                SyncJob.record_id.in_(select(SourceLink.record_id).filter_by(company_id=COMPANY_ID, sync_run=run)),
            ).update({"available_at": datetime.now(UTC)}, synchronize_session=False)
            plan.warning = None
        return {"paused": plan.paused}


@router.post("/work")
def work(actor: CompanyActor, db: Db, services: Registry, response: Response):
    presentation(response)
    with db.begin():
        connection, plan = active(db, services, credential=actor.actor_id)
        now = datetime.now(UTC)
        plan.heartbeat = now
        if not plan.run or plan.paused:
            return {"run": None}
        if now - plan.checked_at > timedelta(seconds=12):
            try:
                refresh(plan)
                focus(connection, plan)
            except HTTPException:
                plan.warning = "Store count unavailable. Retrying automatically."
                return {"run": None}
        if plan.warning and plan.warning.startswith("Store count"):
            plan.warning = None
        return {"run": plan.run, "pull": direct(), "ids": selected(plan), "fields": plan.fields, "reference": connection.reference}


class Incoming(BaseModel, extra="forbid"):
    customer: int = Field(ge=1, le=9999)
    revision: int = Field(ge=0)
    values: dict[Column, str]


class Pull(BaseModel, extra="forbid"):
    run: UUID
    ids: list[int] = Field(min_length=1, max_length=40)


class Batch(BaseModel, extra="forbid"):
    run: UUID
    rows: list[Incoming] = Field(min_length=1, max_length=40)


def store_record(db, plan, row, actor, services, rules):
    ref = f"PM-{row.customer:04d}"
    link = db.scalar(select(SourceLink).filter_by(company_id=COMPANY_ID, source=SOURCE, reference=ref))
    if link:
        subject = db.get(Subject, link.subject_id, with_for_update=True)
        if not subject or subject.company_id != COMPANY_ID or subject.erasure_requested_at or subject.erased_at:
            return {"customer": row.customer, "skipped": True}
    else:
        subject = Subject(id=uuid4(), company_id=COMPANY_ID)
        db.add(subject)
        db.flush()
        link = SourceLink(company_id=COMPANY_ID, subject_id=subject.id, source=SOURCE,
                          reference=ref, linked_at=datetime.now(UTC))
        db.add(link)
    record = db.get(LinkedRecord, link.record_id) if link.record_id else None
    if record and (record.subject_id != subject.id or record.company_id != COMPANY_ID):
        raise HTTPException(409, "The source mapping changed.")
    if record and link.protection_revision is not None and row.revision < link.protection_revision:
        raise HTTPException(409, "The store submitted an older revision.")
    repeat = record and link.sync_run == plan.run and row.revision == link.protection_revision
    changed = False
    if not repeat:
        record_id = record.id if record else uuid4()
        version = record.version + 1 if record else 1
        record_ref = RecordRef(company_id=COMPANY_ID, subject_id=subject.id, record_id=record_id, version=version)
        values = {}
        for field, raw in row.values.items():
            purpose = Purpose.IDENTITY_CHECK if field == "national_id" else rules.get(field)
            if purpose:
                old = record.values.get(field, {}) if record else {}
                token = services.secure_access.store_source_token(actor, record_ref, purpose, raw, old)
                values[field] = {"kind": "token", "value": token}
            else:
                values[field] = {"kind": "restricted", "value": raw}
        # Only non-tokenized, selected contact fields can be disclosed to an approved courier.
        for field, attr in (("address", "address"), ("full_name", "display_name")):
            cell = values.get(field, {})
            setattr(subject, attr, cell.get("value") if cell.get("kind") == "restricted" else None)
        link.protection_revision, link.policy_fields, link.sync_run = row.revision, plan.fields, plan.run
        link.record_id = record_id
        if not record:
            record = LinkedRecord(id=record_id, subject_id=subject.id, company_id=COMPANY_ID,
                                  label=f"Padma Market / {ref}", version=version, values=values)
            db.add(record)
            changed = True
        elif record.values != values:
            record.values, record.version = values, version
            changed = True
    status = queue_record(db, record).status if changed else job_for_record(db, record).status
    return {"customer": row.customer, "subject": subject.id, "record": record.id,
            "version": record.version, "revision": row.revision, "status": status}


@router.post("/batch")
def submit(body: Batch | Pull, actor: CompanyActor, db: Db, services: Registry, response: Response):
    presentation(response)
    with db.begin():
        _, plan = active(db, services, credential=actor.actor_id)
        if body.run != plan.run or plan.paused:
            raise HTTPException(409, "Sync paused or superseded.")
        targets = set(selected(plan))
        if direct() != isinstance(body, Pull):
            raise HTTPException(403, "This installation uses a different source transfer mode.")
        if isinstance(body, Pull):
            if len(set(body.ids)) != len(body.ids) or not set(body.ids).issubset(targets):
                raise HTTPException(403, "A customer is outside the selected scope.")
            rows = [Incoming(**r) for r in pull_rows(plan.fields, body.ids)]
        else:
            rows = body.rows
        lengths = {"address": 240, "full_name": 120, "national_id": 17, "email": 254, "city": 120}
        seen = set()
        for row in rows:
            if row.customer not in targets or row.customer in seen or set(row.values) != set(plan.fields):
                raise HTTPException(403, "A record or field is outside the selected scope.")
            if any(not value or len(value) > lengths[name] for name, value in row.values.items()):
                raise HTTPException(422, "Check the selected source values.")
            seen.add(row.customer)
        rules = dict(db.execute(select(Finding.column_label, Finding.token_purpose).filter_by(
            company_id=COMPANY_ID, source=view_name(),
        )).all())
        if not set(plan.fields).issubset(rules):
            raise HTTPException(409, "Scan the source again before synchronizing.")
        plan.warning = None
        return [store_record(db, plan, row, actor, services, rules) for row in rows]


@router.post("/issue/{run}")
def issue(run: UUID, actor: CompanyActor, db: Db, services: Registry, response: Response):
    presentation(response)
    with db.begin():
        _, plan = active(db, services, credential=actor.actor_id)
        if plan.run == run and not plan.paused:
            plan.warning = "The store could not finish a batch. Check the connection and selected fields. Retrying."
        return {"received": True}


@router.post("/preview/{customer}")
def preview(customer: int, response: Response, actor: CompanyActor, db: Db, services: Registry,
            x_padma_installation: str = Header(default="")):
    """Synthetic presentation customer session. Never accept a subject ID from the browser."""
    presentation(response)
    if not secrets.compare_digest(x_padma_installation.encode(), settings().pairing_secret.get_secret_value().encode()):
        raise HTTPException(403, "Use the configured Padma demo server.")
    with db.begin():
        _, plan = active(db, services, credential=actor.actor_id)
        link = db.scalar(select(SourceLink).filter_by(company_id=COMPANY_ID, source=SOURCE,
                                                     reference=f"PM-{customer:04d}"))
        if not plan.run or not link or link.sync_run != plan.run:
            raise HTTPException(409, "Select this customer in DataGhor and wait for synchronization.")
        subject = db.get(Subject, link.subject_id)
        if not subject or subject.erased_at:
            raise HTTPException(404, "This customer was erased.")
        issue_session(response, Actor(actor_id=subject.id, role=Role.CUSTOMER,
                                      company_id=COMPANY_ID, subject_id=subject.id))
        return {"subject_id": subject.id}


@router.get("/focus")
def current_selection(actor: CompanyActor, response: Response, db: Db):
    presentation(response)
    connection = db.get(StoreConnection, actor.company_id)
    plan = db.get(StoreSync, actor.company_id)
    if not plan or not connection or not plan.run or plan.generation != connection.generation:
        return {"run": None}
    return {"run": plan.run, "scope": plan.scope, "paused": plan.paused, "reference": connection.reference}
