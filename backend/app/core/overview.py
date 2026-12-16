from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import Db
from app.core.auth import CurrentActor
from app.core.contracts import Role
from app.core.models import Company, Subject
from app.features.catalog_consent.models import CompanyApplication, Consent, Dispute, Finding
from app.features.incidents import Review
from app.features.integration.models import SourceJob, SourceLink, SourceScan
from app.features.partner_corrections.models import Correction, Notice
from app.features.secure_access.models import ApiKey, ExportRequest
from app.features.storage_retention.models import ErasureRequest, LinkedRecord, Receipt, SyncJob

router = APIRouter(tags=["Overview"])


class Metric(BaseModel):
    label: str
    count: int
    href: str


class Activity(BaseModel):
    label: str
    outcome: str
    tone: Literal["good", "attention"]
    occurred_at: datetime
    href: str | None = None
    reference: str | None = None


class Overview(BaseModel):
    company: str | None = None
    metrics: list[Metric]
    attention: list[Metric]
    activity: list[Activity]
    updated_at: datetime


def count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where))


def item(label: str, total: int, href: str) -> Metric:
    return Metric(label=label, count=total, href=href)


@router.get("/overview")
def read_overview(actor: CurrentActor, db: Db, response: Response) -> Overview:
    response.headers["Cache-Control"] = "no-store"
    company = db.get(Company, actor.company_id) if actor.company_id else None
    company_id = actor.company_id
    metrics, attention, activity = [], [], []
    if actor.role == Role.SYSTEM_ADMIN:
        attention = [item(
            "Company applications", count(db, CompanyApplication, CompanyApplication.state == "pending"),
            "/secure-access",
        )]
        metrics = [item(
            "Approved companies", count(db, CompanyApplication, CompanyApplication.state == "approved"),
            "/secure-access",
        )]
    elif actor.role == Role.CUSTOMER:
        subject = actor.subject_id
        metrics = [
            item("Active permissions", count(
                db, Consent, Consent.company_id == company_id, Consent.subject_id == subject, Consent.granted,
            ), "/catalog-consent"),
            item("Correction requests", count(
                db, Correction, Correction.company_id == company_id, Correction.subject_id == subject,
            ), "/partner-corrections"),
            item("Data exports", count(
                db, ExportRequest, ExportRequest.company_id == company_id, ExportRequest.subject_id == subject,
            ), "/secure-access"),
            item("Erasure requests", count(
                db, ErasureRequest, ErasureRequest.company_id == company_id, ErasureRequest.subject_id == subject,
            ), "/storage-retention"),
        ]
    elif actor.role == Role.PARTNER_VENDOR:
        scope = (Notice.company_id == company_id, Notice.partner_id == actor.partner_id)
        metrics = [item("Assigned notices", count(db, Notice, *scope), "/partner-corrections")]
        attention = [item("Needs acknowledgment", count(
            db, Notice, *scope, Notice.acknowledged_at.is_(None),
        ), "/partner-corrections")]
    elif actor.role in {Role.COMPANY_DEVELOPER, Role.COMPLIANCE_OFFICER} and company_id is not None:
        sync_counts = dict(db.execute(
            select(SyncJob.status, func.count()).join(
                LinkedRecord, (SyncJob.record_id == LinkedRecord.id) & (SyncJob.version == LinkedRecord.version),
            ).where(LinkedRecord.company_id == company_id).group_by(SyncJob.status)
        ).all())
        metrics = [
            item("Synced to Dhaka storage", sync_counts.get("synced", 0), "/storage-retention"),
            item("Linked source customers", count(
                db, SourceLink, SourceLink.company_id == company_id,
                SourceLink.subject_id.in_(select(Subject.id).where(
                    Subject.company_id == company_id, Subject.erased_at.is_(None),
                )),
            ), "/catalog-consent"),
        ]
        attention = [
            item("Failed syncs", sync_counts.get("failed", 0), "/storage-retention"),
            item("Waiting to sync", sync_counts.get("pending", 0), "/storage-retention"),
            item("Source changes awaiting acknowledgment", count(
                db, SourceJob, SourceJob.company_id == company_id,
                SourceJob.acknowledged_at.is_(None), SourceJob.superseded_at.is_(None),
            ), "/#overview-activity"),
        ]
        attention.insert(0, item("Export and incident reviews", count(
            db, Review, Review.company_id == company_id, Review.status.in_(["open", "draft"]),
        ), "/#protection"))
        labels = {"identity_check": "Identity check", "home_delivery": "Home delivery", "promo_sms": "Promotional SMS"}
        outcomes = {
            "approved": "Disclosed to partner inbox",
            "destination_not_approved": "Destination not approved",
            "destination_check_unavailable": "Destination check unavailable",
            "consent_missing": "Blocked by consent",
            "partner_blocked": "Partner blocked",
            "field_not_authorized": "Field unavailable",
            "partner_paused": "Partner paused",
        }
        activity = []
        def latest(model, time_column, *where):
            return db.scalars(select(model).where(
                model.company_id == company_id, *where,
            ).order_by(time_column.desc()).limit(12))

        for review in latest(Review, Review.created_at):
            decision = review.decision
            label = "Incident report" if "nature" in decision else "Staff export"
            if decision.get("route") in {"courier", "sms"}:
                label = labels.get(decision["purpose"], "Partner delivery")
            reason = decision.get("reason") or review.status.title()
            activity.append(Activity(
                label=label, outcome=outcomes.get(reason, reason),
                tone="attention" if review.status in {"open", "draft", "blocked"} else "good",
                occurred_at=review.created_at, href="/?case=" + str(review.request_id) + "#protection",
                reference=str(review.request_id),
            ))
        scan_state = db.get(SourceScan, company_id)
        if scan_state:
            activity.append(Activity(
                label="Source scan",
                outcome=f"{scan_state.findings} findings" if scan_state.status == "complete" else "Scan retry scheduled",
                tone="good" if scan_state.status == "complete" else "attention",
                occurred_at=scan_state.scanned_at, href="/catalog-consent",
            ))
        for linked in latest(SourceLink, SourceLink.linked_at):
            activity.append(Activity(label="Customer link", outcome="Linked", tone="good",
                                     occurred_at=linked.linked_at, href="/catalog-consent"))
        for receipt in latest(Receipt, Receipt.sequence):
            event = receipt.payload
            activity.append(Activity(
                label=labels.get(event.get("purpose"), "Consent"),
                outcome="Consent granted" if event.get("granted") else "Consent withdrawn",
                tone="good", occurred_at=datetime.fromisoformat(event["occurred_at"]),
                href="/storage-retention", reference=f"Receipt {receipt.sequence}",
            ))
        syncs = db.scalars(select(SyncJob).join(
            LinkedRecord, (LinkedRecord.id == SyncJob.record_id) & (LinkedRecord.version == SyncJob.version),
        ).where(
            LinkedRecord.company_id == company_id, SyncJob.synced_at.is_not(None),
        ).order_by(SyncJob.synced_at.desc()).limit(12))
        for job in syncs:
            activity.append(Activity(label="Encrypted backup", outcome=f"Dhaka confirmed v{job.version}",
                                     tone="good", occurred_at=job.synced_at, href="/storage-retention"))
        source_pages = {
            "correction": ("Source correction", "/partner-corrections"),
            "dispute": ("Source dispute", "/catalog-consent"),
            "erase": ("Source erasure", "/storage-retention"),
            "export": ("Source export", "/secure-access"),
        }
        for job in latest(SourceJob, SourceJob.enqueued_at, SourceJob.superseded_at.is_(None)):
            label, page = source_pages[job.kind]
            activity.append(Activity(
                label=label,
                outcome="Storefront confirmed" if job.acknowledged_at else "Awaiting storefront",
                tone="good" if job.acknowledged_at else "attention",
                occurred_at=job.acknowledged_at or job.enqueued_at, href=page,
                reference=str(job.action_id),
            ))
        for row in latest(Correction, Correction.requested_at):
            activity.append(Activity(
                label="Correction", outcome=row.status.replace("_", " ").capitalize(),
                tone="good" if row.status == "approved" else "attention",
                occurred_at=row.corrected_at or row.customer_notified_at or row.requested_at,
                href="/partner-corrections", reference=str(row.id),
            ))
        for row in latest(ErasureRequest, ErasureRequest.requested_at):
            activity.append(Activity(
                label="Erasure", outcome={
                    "awaiting_partners": "Awaiting confirmations", "verified": "Erasure confirmed",
                    "proceeding_hold": "Proceeding hold",
                }.get(row.status, row.status.replace("_", " ").capitalize()),
                tone="good" if row.status == "verified" else "attention",
                occurred_at=row.completed_at or row.approved_at or row.requested_at,
                href="/storage-retention", reference=str(row.id),
            ))
        for row in latest(ExportRequest, ExportRequest.created_at):
            activity.append(Activity(
                label="Data export", outcome=row.state.replace("_", " ").capitalize(),
                tone="good" if row.state in {"approved", "ready"} else "attention",
                occurred_at=row.reviewed_at or row.created_at, href="/secure-access", reference=str(row.id),
            ))
        for row in latest(Notice, Notice.acknowledged_at, Notice.acknowledged_at.is_not(None)):
            activity.append(Activity(
                label="Partner " + row.action_type, outcome="Acknowledged", tone="good",
                occurred_at=row.acknowledged_at, href="/partner-corrections", reference=str(row.action_id),
            ))
        activity = sorted(activity, key=lambda event: event.occurred_at, reverse=True)[:12]
        if actor.role == Role.COMPANY_DEVELOPER:
            metrics.append(item("Unrevoked API keys", count(
                db, ApiKey, ApiKey.company_id == company_id, ApiKey.revoked_at.is_(None),
            ), "/secure-access"))
        else:
            attention.extend([
                item("Classifications to review", count(
                    db, Finding, Finding.company_id == company_id, Finding.reviewed_category.is_(None),
                ), "/catalog-consent"),
                item("Corrections to review", count(
                    db, Correction, Correction.company_id == company_id,
                    Correction.status.in_(["pending", "appealed"]),
                ), "/partner-corrections"),
                item("Exports to review", count(
                    db, ExportRequest, ExportRequest.company_id == company_id, ExportRequest.state == "pending_review",
                ), "/secure-access"),
                item("Erasures to review", count(
                    db, ErasureRequest, ErasureRequest.company_id == company_id,
                    ErasureRequest.status == "pending_review",
                ), "/storage-retention"),
                item("Disputes awaiting Authority reference", count(
                    db, Dispute, Dispute.company_id == company_id, Dispute.authority_requested,
                    Dispute.authority_reference.is_(None),
                ), "/catalog-consent"),
                item("Partner notices awaiting acknowledgment", count(
                    db, Notice, Notice.company_id == company_id, Notice.acknowledged_at.is_(None),
                ), "/partner-corrections"),
            ])
    return Overview(
        company=company.name if company else None, metrics=metrics,
        attention=[metric for metric in attention if metric.count], activity=activity,
        updated_at=datetime.now(UTC),
    )
