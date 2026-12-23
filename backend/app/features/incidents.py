"""Tenant-scoped staff export decisions and incident response."""
import hmac
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select

from app.core.access import Db, Registry, tenant
from app.core.auth import CurrentActor
from app.core.config import settings
from app.core.contracts import Purpose, Role
from app.features.catalog_consent.export_consent import export_consent_denial
from app.features.catalog_consent.models import CompanyApplication
from app.features.export_alerts import (
    BLOCK_LIMIT,
    ExportAlert,
    can_resend,
    channel_for,
    count_bulk_block,
    expired,
    recovery_proof,
)
from app.features.gateway import Review, authorize, event, record, reserve
from app.features.integration import SourceLink, destination_denial
from app.features.integration.router import Source
from app.features.partner_corrections.export_policy import (
    active_partner,
    scope_denial,
    source_records,
)
from app.features.partner_corrections.models import Partner
from app.features.partner_corrections.router import store_disclosure
from app.features.secure_access.access_keys import CompanyCredential
from app.features.secure_access.models import ApiKey
from app.features.storage_retention.services import StorageUnavailable

router = APIRouter(prefix="/protection", tags=["Export protection and incidents"])


Reference = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._:-]{1,80}$")]
Category = Literal["customer_reference", "name", "address", "national_id", "phone", "email"]


class Export(BaseModel, extra="forbid"):
    request_id: UUID
    source: Source
    destination: UUID | Literal["external"]
    purpose: Purpose
    fields: list[Category] = Field(min_length=1, max_length=6)
    references: list[Reference] = Field(min_length=1, max_length=5000)


class Report(BaseModel, extra="forbid"):
    request_id: UUID
    nature: Literal["Unauthorized access", "Unintended disclosure", "Loss or alteration"]
    fields: list[Category] = Field(min_length=1, max_length=6)
    released: Literal["yes", "no", "unknown"]
    count: int | None = Field(default=None, ge=0)
    occurred_at: datetime
    partner_id: UUID | None = None
    service_id: UUID | None = None


def evaluate(db, actor, body, scope, services):
    """Run each member's check separately. Return the reason and both results for the case."""
    checks = {"partner": "not_checked", "consent": "not_checked"}

    # Member 4: key scope, source records and recipient.
    reason = scope_denial(body, scope)
    if reason is None:
        subjects = source_records(db, actor.company_id, body.source, body.references)
        if subjects is None:
            reason = "Unavailable or duplicate source records"
        elif (partner := active_partner(db, actor.company_id, scope.partner_id)) is None:
            reason = "Partner unavailable"
        elif denial := destination_denial(actor.company_id, partner.id):
            reason = denial.replace("_", " ").capitalize()
    checks["partner"] = "blocked" if reason else "passed"
    if reason:
        return reason, checks

    # Member 1: every customer's consent for this purpose.
    reason = export_consent_denial(db, actor.company_id, subjects, body.purpose)
    checks["consent"] = "blocked" if reason else "passed"
    if reason:
        return reason, checks

    try:
        with db.begin_nested():
            for subject in subjects:
                store_disclosure(db, subject, partner, body.purpose, actor, services, mask_name=scope.mask_name)
    except StorageUnavailable:
        return "Protected storage unavailable", checks
    except HTTPException as error:
        return disclosure_failure(error), checks
    return None, checks


@router.post("/exports")
def staff_export(body: Export, credentials: CompanyCredential, db: Db, services: Registry):
    with db.begin():
        actor, scope = authorize(credentials, db, services)
        row, created = reserve(db, actor, body, actor.actor_id)
        valid = scope and scope.mode == "staff"
        if created:
            if valid and body.destination == scope.partner_id:
                row.partner_id = scope.partner_id
            if valid:
                reason, checks = evaluate(db, actor, body, scope, services)
            else:
                reason, checks = "Staff key required", {"partner": "blocked", "consent": "not_checked"}
            record(db, row, actor, {
                "request_id": str(body.request_id), "source": body.source, "route": "staff",
                "destination": str(body.destination), "purpose": body.purpose, "fields": body.fields,
                "count": len(body.references), "policy": "delivery-v1", "limit": scope.limit if valid else None,
                "mask_name": bool(valid and scope.mask_name), "allowed": reason is None,
                "reason": reason or "Approved delivery fields and consent verified",
                "released": "no" if reason else "yes", "service": str(actor.actor_id),
                "checks": checks,
            }, high_risk=True)
            outage = reason in ("Protected storage unavailable", "Destination check unavailable")
            if valid and reason and not outage and len(set(body.references)) > 1:
                count_bulk_block(db, row, actor)
        if not valid:
            return JSONResponse({**row.decision, "detail": row.decision["reason"]}, status_code=403)
        return row.decision


def review_view(row):
    return {"id": row.request_id, "created_at": row.created_at, "status": row.status,
            "key_id": row.key_id, "partner_id": row.partner_id, "decision": row.decision,
            "events": row.events, "notice": row.notice, "assessment": row.assessment}


@router.get("/reviews")
def reviews(actor: CurrentActor, db: Db, response: Response, request_id: UUID | None = None,
            offset: int = 0, pending: bool = False):
    company = tenant(actor, Role.COMPANY_DEVELOPER, Role.COMPLIANCE_OFFICER)
    response.headers["Cache-Control"] = "no-store"
    query = select(Review).where(Review.company_id == company)
    if request_id:
        query = query.where(Review.request_id == request_id)
    elif pending:
        query = query.where(Review.status.in_(["open", "draft"]))
    rows = db.scalars(query.order_by(Review.created_at.desc(), Review.request_id).offset(max(0, offset)).limit(26)).all()
    alerts = {a.request_id: a for a in db.scalars(select(ExportAlert).where(
        ExportAlert.company_id == company, ExportAlert.request_id.in_([r.request_id for r in rows[:25]]),
    ))}
    keys = db.scalars(select(ApiKey).where(ApiKey.company_id == company, ApiKey.revoked_at.is_(None))).all()
    current_keys = {key.id: key for key in keys}
    items = []
    for row in rows[:25]:
        item = review_view(row)
        if row.decision.get("staff_key_paused"):
            # Keep the original decision for audit, even after the counter restarts.
            current = current_keys.get(row.key_id)
            item["can_reactivate"] = current is not None and current.paused_case_id == row.request_id
            item["current_staff_key"] = {
                "state": "revoked" if not current else "paused" if current.paused_case_id else "active",
                "blocks": current.bulk_blocks if current else None,
                "limit": BLOCK_LIMIT,
            }
        if alert := alerts.get(row.request_id):
            item["alert"] = {"status": alert.status, "attempts": alert.attempts,
                             "accepted_at": alert.accepted_at}
            if can_resend(alert) and item.get("can_reactivate"):
                item["alert"]["retry"] = True
            if expired(alert):
                item["alert"]["expired"] = True
            if alert.status == "failed" and alert.failure:
                item["alert"]["failure"] = alert.failure
            if alert.status == "local" and channel_for(company) == "local" and settings().demo_mode and settings().demo_inbox_port:
                item["alert"]["inbox"] = f"http://localhost:{settings().demo_inbox_port}/"
        items.append(item)
    scopes = [key.export_scope for key in keys if key.export_scope and not key.paused_case_id]
    sources = db.execute(select(SourceLink.source, func.count(), func.count(SourceLink.record_id))
                         .where(SourceLink.company_id == company).group_by(SourceLink.source)).all()
    partners = db.scalars(select(Partner).where(Partner.company_id == company).order_by(Partner.name))
    counts = {name: (total, protected) for name, total, protected in sources}
    for scope in scopes:
        counts.setdefault(scope["source"], (0, 0))
    routes = {}
    for scope in scopes:
        key = (scope["source"], scope["partner_id"])
        routes.setdefault(key, set()).add(scope["mode"])
    return {"routes": [{"source": source, "partner_id": recipient, "modes": sorted(modes)}
                       for (source, recipient), modes in sorted(routes.items())],
            "rows": items, "more": len(rows) > 25,
            "keys": [{"id": key.id, "hint": key.hint} for key in keys],
            "sources": [{"source": name, "linked": total, "protected": protected,
                         "scoped": any(s["source"] == name for s in scopes)}
                        for name, (total, protected) in sorted(counts.items())],
            "partners": [{"id": p.id, "name": p.name, "state": p.state,
                          "scoped": any(s["partner_id"] == str(p.id) for s in scopes)} for p in partners]}


def current_pause(db, company, request_id):
    row = db.get(Review, (company, request_id), with_for_update=True)
    if not row or not row.key_id or not row.decision.get("staff_key_paused"):
        raise HTTPException(404, "Staff pause not found.")
    key = db.get(ApiKey, row.key_id, with_for_update=True)
    if (not key or key.company_id != company or key.revoked_at or
            key.paused_case_id != request_id or (key.export_scope or {}).get("mode", "staff") != "staff"):
        raise HTTPException(409, "This case no longer controls the key. Refresh to see its status.")
    job = db.get(ExportAlert, (key.id, request_id), with_for_update=True)
    if not job or job.company_id != company:
        raise HTTPException(409, "No matching recovery email.")
    return row, key, job


@router.post("/reviews/{request_id}/resend")
def resend_recovery(request_id: UUID, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    with db.begin():
        row, _, job = current_pause(db, company, request_id)
        if not can_resend(job):
            raise HTTPException(409, "Check the email settings or wait one minute before retrying.")
        job.channel = channel_for(company)
        job.mail_id, job.status, job.attempts = uuid4(), "pending", 0
        job.accepted_at, job.failure, job.due_at = None, None, datetime.now(UTC)
        row.events = [*row.events, event("New recovery link requested", actor)]
    return {"queued": True}


class Recovery(BaseModel):
    proof: str = Field(max_length=128)


@router.post("/reviews/{request_id}/reactivate")
def reactivate_staff_key(request_id: UUID, actor: CurrentActor, db: Db, body: Recovery | None = None):
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    with db.begin():
        row, key, job = current_pause(db, company, request_id)
        if (not body or job.channel != channel_for(company)
                or job.status not in {"local", "accepted"} or not job.accepted_at or expired(job)
                or not hmac.compare_digest(body.proof.encode(), recovery_proof(job).encode())):
            raise HTTPException(403, "Use the latest unexpired link from the administrator email.")
        key.paused_case_id = None
        key.bulk_blocks = 0
        row.events = [*row.events, event("Staff key reactivated by company admin", actor)]
    return {"reactivated": True, "id": request_id}


@router.post("/reports")
def report(body: Report, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    if body.occurred_at.tzinfo is None or body.occurred_at > datetime.now(UTC):
        raise HTTPException(422, "Provide a past incident time including the time zone.")
    with db.begin():
        if body.service_id:
            key = db.get(ApiKey, body.service_id)
            if not key or key.company_id != company:
                raise HTTPException(404, "Service not found.")
        row, created = reserve(db, actor, body, body.service_id)
        if created:
            if body.partner_id:
                partner = db.get(Partner, body.partner_id)
                if not partner or partner.company_id != company:
                    raise HTTPException(404, "Partner not found.")
                row.partner_id = partner.id
            row.decision = body.model_dump(mode="json")
            row.events = [event("Reported incident", actor)]
        return review_view(row)


class Action(BaseModel, extra="forbid"):
    category: Literal["unknown", "rights", "safeguards", "both"] | None = None
    designation: Literal["unknown", "ordinary", "significant"] = "unknown"
    repeated: bool = False
    action: Literal["assess", "revoke", "pause", "draft", "file", "close"]
    reference: Reference | None = None
    mitigation: Literal["Access suspended", "Recipient contacted", "Investigation ongoing",
                        "Data recovered", "Removal confirmed"] | None = None
    nature: Literal["Unauthorized access", "Unintended disclosure", "Loss or alteration"] | None = None
    affected: int | None = Field(default=None, ge=0)


@router.post("/reviews/{request_id}")
def respond(request_id: UUID, body: Action, actor: CurrentActor, db: Db):
    company = tenant(actor, Role.COMPLIANCE_OFFICER)
    with db.begin():
        row = db.get(Review, (company, request_id), with_for_update=True)
        if not row:
            raise HTTPException(404, "Case not found.")
        if row.status in {"delivered", "closed", "filed"}:
            raise HTTPException(409, "This review has finished.")
        if body.action == "assess" and body.category:
            rights = body.category in {"rights", "both"}
            caps = {}
            if rights and body.designation != "unknown":
                caps["32"] = 5_000_000 if body.designation == "significant" else 2_500_000
            if body.category in {"safeguards", "both"}:
                caps["33"] = 2_500_000
            prior = db.scalar(select(func.count()).select_from(Review).where(
                Review.company_id == company, Review.request_id != request_id,
                Review.assessment["category"].as_string().in_(["rights", "both"]),
            )) if rights else 0
            row.assessment = {
                "category": body.category, "designation": body.designation if rights else None,
                "review_needed": body.category == "unknown" or (rights and "32" not in caps),
                "caps_bdt": caps, "prior_rights_cases": prior,
                "reported_repeat": rights and body.repeated,
                "repeat_review": rights and (body.repeated or prior > 0),
            }
            label = "Officer reviewed statutory caps"
        elif body.action == "revoke" and row.key_id:
            key = db.get(ApiKey, row.key_id, with_for_update=True)
            if not key or key.company_id != company:
                raise HTTPException(404, "Service key unavailable.")
            key.revoked_at = key.revoked_at or datetime.now(UTC)
            label = "Service key revoked"
        elif body.action == "pause" and row.partner_id:
            partner = db.get(Partner, row.partner_id, with_for_update=True)
            if not partner or partner.company_id != company:
                raise HTTPException(404, "Partner unavailable.")
            if partner.state == "active":
                partner.state = "paused"
            label = "Partner sharing suspended"
        elif body.action == "draft" and body.mitigation and body.nature:
            application = db.get(CompanyApplication, company)
            row.notice = {
                "estimated_records": row.decision["count"] if row.decision["released"] != "no" else 0,
                "case": str(request_id), "nature": body.nature, "estimated_people": body.affected,
                "categories": row.decision["fields"], "mitigation": body.mitigation,
                "company_contact": application.officer_email if application else None,
                "event_time": row.decision.get("occurred_at", row.created_at.isoformat()),
                "assessment": "Significant harm likely", "authority": "National Data Management Authority",
            }
            row.status = "draft"
            label = "Officer assessed likely significant harm and prepared notice"
        elif body.action == "file" and row.status == "draft" and body.reference:
            row.notice = {**row.notice, "filing_reference": body.reference}
            row.status = "filed"
            label = "Officer recorded external filing"
        elif body.action == "close" and row.status == "open":
            row.status = "closed"
            label = "Reviewed and closed without filing a notice"
        else:
            raise HTTPException(409, "Action unavailable or missing required information.")
        entry = event(label, actor)
        if body.action == "assess":
            entry["assessment"] = row.assessment
        row.events = [*row.events, entry]
        return review_view(row)


def disclosure_failure(error: HTTPException) -> str:
    if error.status_code == 403:
        return "Protected field unavailable for this purpose"
    raise error
