from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import Subject
from app.features.catalog_consent.models import Consent
from app.features.integration.models import SourceJob, SourceLink, SourceScan
from app.features.partner_corrections.evidence import ShareResult, decision_view
from app.features.partner_corrections.models import Correction, DisclosureAttempt, Notice
from app.features.secure_access.models import ExportRequest
from app.features.storage_retention.models import ErasureRequest, LinkedRecord, Receipt, SyncJob


class Event(BaseModel):
    system: str
    action: str
    status: str
    at: datetime
    reference: str


class Backup(BaseModel):
    version: int
    status: str
    tokenized: bool


class DataRequest(BaseModel):
    id: UUID
    kind: str
    status: str
    source_collected: bool = False


class BulkDecision(BaseModel):
    request_id: UUID
    reason: str
    allowed: bool
    count: int
    policy: str
    fields: list[str]
    mask_name: bool
    bulk_attempt: int
    bulk_limit: int
    staff_key_paused: bool = False
    staff_key_revoked: bool = False
    email_queued: bool = False


class StaffState(BaseModel):
    last_bulk_block: BulkDecision | None = None
    store_generation: UUID | None = None
    staff_access: str | None = None


class Observation(StaffState):
    subject: UUID
    account: str
    source_reference: str | None
    backup: Backup | None
    delivery_consent: bool | None
    scan: str | None
    requests: list[DataRequest]
    events: list[Event]
    delivery_decisions: list[ShareResult]
    observed_at: datetime


def observe(
    db: Session, link: SourceLink, subject: Subject, record_id: UUID | None, partner_id: UUID | None = None,
) -> Observation:
    company, target = link.company_id, link.subject_id
    erased = subject.erased_at is not None
    account = "erased" if erased else "frozen" if subject.erasure_requested_at else "active"
    events: list[Event] = []
    requests: list[DataRequest] = []
    delivery_decisions: list[ShareResult] = []
    backup = None
    consent = None

    def latest(model, time, *filters):
        return db.scalars(select(model).where(
            model.company_id == company, model.subject_id == target, *filters,
        ).order_by(time.desc()).limit(12))

    def event(system: str, action: str, status: str, at: datetime, reference: str):
        events.append(Event(system=system, action=action, status=status, at=at, reference=reference))

    if not erased:
        event("DataGhor", "Storefront connection", "Linked", link.linked_at, str(target))
        if record_id is not None:
            current = db.execute(select(LinkedRecord, SyncJob).join(SyncJob, (
                (SyncJob.record_id == LinkedRecord.id) & (SyncJob.version == LinkedRecord.version)
            )).where(LinkedRecord.company_id == company, LinkedRecord.subject_id == target,
                     LinkedRecord.id == record_id)).one_or_none()
            if current:
                record, sync = current
                backup = Backup(version=sync.version, status=sync.status,
                                tokenized=record.values.get("national_id", {}).get("kind") == "token")
                event("Backup store", "Encrypted backup",
                      f"Version {sync.version} · {sync.status}", sync.synced_at or record.updated_at, str(record.id))

        permission = db.get(Consent, (company, target, "home_delivery"))
        consent = permission.granted if permission else None
        receipts = db.scalars(select(Receipt).where(
            Receipt.company_id == company, Receipt.payload["subject_id"].as_string() == str(target),
            Receipt.payload["purpose"].as_string() == "home_delivery",
            Receipt.payload["notice_version"].as_string() != "demo-v1",
        ).order_by(Receipt.sequence.desc()).limit(8))
        for receipt in receipts:
            granted = receipt.payload["granted"]
            event("DataGhor", "Delivery consent", "Granted" if granted else "Withdrawn",
                  datetime.fromisoformat(receipt.payload["occurred_at"]), f"Receipt {receipt.sequence}")

        reasons = {"destination_not_approved": "Blocked · destination not approved",
                   "destination_check_unavailable": "Blocked · destination check unavailable",
                   "consent_missing": "Blocked · no active consent", "partner_blocked": "Blocked · partner blocked",
                   "partner_paused": "Blocked · partner paused", "field_not_authorized": "Blocked · field purpose mismatch"}
        filters = [DisclosureAttempt.purpose == "home_delivery"]
        if partner_id is not None:
            filters.append(DisclosureAttempt.partner_id == partner_id)
        allowed = DisclosureAttempt.disclosure_id.is_not(None)
        latest_per_outcome = db.scalars(select(DisclosureAttempt).where(
            DisclosureAttempt.company_id == company, DisclosureAttempt.subject_id == target, DisclosureAttempt.purpose == "home_delivery", *filters,
        ).distinct(allowed).order_by(allowed.desc(), DisclosureAttempt.occurred_at.desc(), DisclosureAttempt.request_id.desc()))
        delivery_decisions = [decision_view(attempt) for attempt in latest_per_outcome]
        for attempt in latest(DisclosureAttempt, DisclosureAttempt.occurred_at, *filters):
            status = reasons.get(attempt.reason, "Allowed" if attempt.disclosure_id else "Blocked")
            if attempt.reason == "consent_missing" and (attempt.evidence or {}).get("consent") == "withdrawn":
                status = "Blocked · consent withdrawn"
            event("DataGhor", "Promotional SMS request" if attempt.purpose == "promo_sms" else "Courier request",
                  status, attempt.occurred_at, str(attempt.request_id))
        for row in latest(Correction, Correction.requested_at):
            requests.append(DataRequest(id=row.id, kind="correction", status=row.status))
            event("DataGhor", "Correction", row.status, row.customer_notified_at or row.requested_at, str(row.id))
        for row in latest(ExportRequest, ExportRequest.created_at):
            requests.append(DataRequest(id=row.id, kind="export", status=row.state,
                                        source_collected=row.source_ciphertext is not None))
            event("DataGhor", "Data export", row.state, row.reviewed_at or row.created_at, str(row.id))

    jobs = ("erase",) if erased else ("correction", "dispute", "export", "erase")
    for job in latest(SourceJob, SourceJob.enqueued_at, SourceJob.superseded_at.is_(None), SourceJob.kind.in_(jobs)):
        action = {"erase": "Source erasure", "correction": "Source correction",
                  "dispute": "Source dispute", "export": "Source export"}[job.kind]
        event("Padma Market", action, "Acknowledged" if job.acknowledged_at else "Awaiting storefront",
              job.acknowledged_at or job.enqueued_at, str(job.action_id))

    notice_types = ("deletion",) if erased else ("correction", "deletion")
    notice_filters = [Notice.action_type.in_(notice_types)]
    if partner_id is not None:
        notice_filters.append(Notice.partner_id == partner_id)
    for notice in latest(Notice, Notice.delivered_at, *notice_filters):
        event("Partner" if partner_id is None else "Demo courier", "Receiving copy " + ("erasure" if notice.action_type == "deletion" else "correction"),
              "Acknowledged" if notice.acknowledged_at else "Awaiting courier",
              notice.acknowledged_at or notice.delivered_at, str(notice.action_id))

    for row in latest(ErasureRequest, ErasureRequest.requested_at):
        requests.append(DataRequest(id=row.id, kind="erasure", status=row.status))
        event("DataGhor", "Erasure", row.status, row.completed_at or row.approved_at or row.requested_at, str(row.id))

    scan = db.get(SourceScan, company)
    return Observation(subject=target, account=account, source_reference=None if erased else link.reference,
                       backup=backup, delivery_consent=consent,
                       requests=requests, scan=scan.status if scan else None,
                       events=sorted(events, key=lambda entry: entry.at, reverse=True)[:30],
                       delivery_decisions=delivery_decisions,
                       observed_at=datetime.now(UTC))
