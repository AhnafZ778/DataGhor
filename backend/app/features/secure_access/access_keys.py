# Owner: Noshin Anjum Nijhum
import hashlib
import secrets
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import Db, Registry, subject_for_actor, tenant
from app.core.auth import CurrentActor, current_actor
from app.core.config import settings
from app.core.contracts import Actor, Purpose, RecordRef, Role
from app.core.db import sessions
from app.core.models import Company
from app.features.catalog_consent.models import CompanyApplication, Consent
from app.features.integration.models import StoreConnection
from app.features.partner_corrections.models import Partner
from app.features.secure_access.models import ApiKey
from app.features.storage_retention.models import LinkedRecord

router = APIRouter(tags=["Company approval and API keys"])
company_bearer = HTTPBearer(
    scheme_name="CompanyKey",
    description="A DataGhor company key issued in Secure access.",
    auto_error=False,
)
CompanyCredential = Annotated[HTTPAuthorizationCredentials | None, Depends(company_bearer)]


class PermissionCheck(BaseModel):
    subject_id: UUID
    purpose: Purpose


def admin(actor: Actor) -> None:
    if actor.role != Role.SYSTEM_ADMIN:
        raise HTTPException(403, "A system administrator is required.")


@router.get("/applications")
def applications(actor: CurrentActor, db: Db) -> list[dict]:
    admin(actor)
    rows = db.execute(select(CompanyApplication, Company.name).join(
        Company, Company.id == CompanyApplication.company_id,
    ).order_by(CompanyApplication.state.desc(), Company.name).limit(100))
    return [{
        "company_id": app.company_id, "company_name": name, "state": app.state,
        "trade_license": app.trade_license, "registration_number": app.registration_number,
        "officer_email": app.officer_email,
    } for app, name in rows]


@router.put("/applications/{company_id}/approve")
def approve(company_id: UUID, actor: CurrentActor, db: Db) -> dict:
    admin(actor)
    with db.begin():
        row = db.get(CompanyApplication, company_id, with_for_update=True)
        if row is None:
            raise HTTPException(404, "Company application not found.")
        if row.state == "pending":
            row.state, row.approved_at, row.approved_by = "approved", datetime.now(UTC), actor.actor_id
    return {"approved": True}


def digest_key(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def require_subscription(company_id: UUID, db: Db, services: Registry) -> None:
    application = db.get(CompanyApplication, company_id)
    if application is None or application.state != "approved":
        raise HTTPException(403, "The company application is awaiting trade-license approval.")
    subscription = services.partner_corrections.get_subscription_status(company_id)
    if not subscription.sandbox or not subscription.paid:
        raise HTTPException(403, "A verified Stripe Sandbox payment is required.")


@router.get("/keys")
def list_keys(actor: CurrentActor, db: Db, services: Registry) -> dict:
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    app = db.get(CompanyApplication, company)
    status = services.partner_corrections.get_subscription_status(company)
    rows = db.scalars(select(ApiKey).where(ApiKey.company_id == company).order_by(
        ApiKey.created_at.desc(),
    ).limit(50))
    return {
        "approval": app.state if app else "unregistered", "paid": status.paid, "plan": status.plan, "entitlement": status.entitlement,
        "keys": [{"id": row.id, "hint": row.hint, "revoked": bool(row.revoked_at), "paused_case_id": row.paused_case_id if not row.revoked_at else None, "vault_purposes": row.vault_purposes, "export_scope": row.export_scope} for row in rows],
    }


class ExportScope(BaseModel, extra="forbid"):
    mode: Literal["staff", "courier", "sms"] = "staff"
    source: str = Field(pattern=r"^[a-z][a-z0-9-]{0,49}$")
    partner_id: UUID
    limit: int = Field(ge=1, le=500)
    mask_name: bool = True


class KeyOptions(BaseModel, extra="forbid"):
    export_scope: ExportScope | None = None
    vault_purposes: list[Purpose] = Field(default_factory=list, max_length=3)


def create_credential(db: Session, company: UUID, scope: ExportScope | None, purposes: list | None):
    value = "dg_" + secrets.token_urlsafe(32)
    row = ApiKey(
        export_scope=scope.model_dump(mode="json") if scope else None,
        id=uuid4(), company_id=company, digest=digest_key(value), hint=value[-8:],
        created_at=datetime.now(UTC), vault_purposes=sorted(set(purposes)) if purposes is not None else None,
    )
    db.add(row)
    return row, value


@router.post("/keys", status_code=201)
def issue_key(actor: CurrentActor, db: Db, services: Registry, response: Response, body: KeyOptions | None = None) -> dict:
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    if settings().pairing_secret:
        raise HTTPException(409, "Use the connection key on Overview in presentation mode.")
    with db.begin():
        require_subscription(company, db, services)
        scope = body.export_scope if body else None
        if scope:
            if scope.mode != "staff" and scope.limit != 1:
                raise HTTPException(422, "Single-recipient routes require a limit of one.")
            partner = db.get(Partner, scope.partner_id)
            if not partner or partner.company_id != company:
                raise HTTPException(422, "Select a registered company partner.")
            if body.vault_purposes:
                raise HTTPException(422, "Export keys cannot recover vault values.")
        row, value = create_credential(db, company, scope, body.vault_purposes if body else None)
    response.headers["Cache-Control"] = "no-store"
    return {"id": row.id, "key": value}


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(key_id: UUID, actor: CurrentActor, db: Db) -> None:
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    with db.begin():
        row = db.scalar(select(ApiKey).where(ApiKey.id == key_id, ApiKey.company_id == company).with_for_update())
        if row is None:
            raise HTTPException(404, "API key not found.")
        if row.revoked_at is None:
            row.revoked_at = datetime.now(UTC)


def require_store_unpaused(db: Session, installation: StoreConnection) -> None:
    # A paired store has four scoped credentials. The staff incident is their
    # single pause flag, so recovery cannot revive a separately revoked key.
    staff_id = installation.key_ids.get("staff")
    staff = db.get(ApiKey, UUID(staff_id)) if staff_id else None
    if not staff or staff.company_id != installation.company_id:
        raise HTTPException(403, "Check the Padma Market installation.")
    if staff.paused_case_id:
        raise HTTPException(423, "Padma Market access paused. Use Reactivate key in the administrator email.")


def service_actor(authorization: str | None, db: Db, services: Registry, *, operation: str = "company") -> Actor:
    if not authorization or not authorization.startswith("Bearer dg_") or len(authorization) != 53:
        raise HTTPException(401, "A valid company API key is required.")
    key = db.scalar(select(ApiKey).where(
        ApiKey.digest == digest_key(authorization.removeprefix("Bearer ")), ApiKey.revoked_at.is_(None), ApiKey.paused_case_id.is_(None),
    ))
    if key is None:
        raise HTTPException(401, "A valid company API key is required.")
    if settings().pairing_secret:
        installation = db.get(StoreConnection, key.company_id)
        if not installation or str(key.id) not in installation.key_ids.values():
            raise HTTPException(403, "Connect Padma Market using its one-time key.")
        require_store_unpaused(db, installation)
    mode = key.export_scope.get("mode", "staff") if key.export_scope is not None else "company"
    if operation != "gateway" and mode != operation:
        raise HTTPException(403, "This credential cannot perform that operation.")
    require_subscription(key.company_id, db, services)
    return Actor(actor_id=key.id, company_id=key.company_id, role=Role.COMPANY_DEVELOPER)


def authenticate_company(
    services: Registry,
    credentials: CompanyCredential,
) -> Actor:
    authorization = f"Bearer {credentials.credentials}" if credentials else None
    with sessions("main")() as db:
        return service_actor(authorization, db, services)


CompanyActor = Annotated[Actor, Depends(authenticate_company)]


def authenticate_operator(request: Request, services: Registry, credentials: CompanyCredential) -> Actor:
    if "authorization" in request.headers:
        return authenticate_company(services, credentials)
    return current_actor(request)


OperatorActor = Annotated[Actor, Depends(authenticate_operator)]


def permission_state(db: Db, company_id: UUID, body: PermissionCheck) -> dict:
    subject_for_actor(db, company_id, body.subject_id)
    row = db.get(Consent, (company_id, body.subject_id, body.purpose))
    return {"allowed": bool(row and row.granted), "purpose": body.purpose}


@router.post("/permission-check")
def check_permission(body: PermissionCheck, actor: CompanyActor, db: Db) -> dict:
    return permission_state(db, tenant(actor, Role.COMPANY_DEVELOPER), body)


@router.post("/permission-preview")
def preview_permission(body: PermissionCheck, actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPANY_DEVELOPER, Role.COMPLIANCE_OFFICER)
    return permission_state(db, company, body)


class ResolveRequest(BaseModel):
    purpose: Purpose
    token: str


@router.post("/vault/{record_id}/resolve")
def resolve(record_id: UUID, body: ResolveRequest, actor: CompanyActor, db: Db,
            services: Registry, response: Response) -> dict:
    key = db.get(ApiKey, actor.actor_id)
    if key is None or (key.vault_purposes is not None and body.purpose not in key.vault_purposes):
        raise HTTPException(403, "This service key cannot recover values for the requested purpose.")
    record = db.scalar(select(LinkedRecord).where(
        LinkedRecord.company_id == actor.company_id, LinkedRecord.id == record_id,
    ))
    if record is None:
        raise HTTPException(404, "Linked record not found.")
    subject_for_actor(db, actor.company_id, record.subject_id, lock=True)
    db.refresh(record, with_for_update=True)
    status = permission_state(db, actor.company_id, PermissionCheck(subject_id=record.subject_id, purpose=body.purpose))
    if not status["allowed"]:
        raise HTTPException(403, "Current customer permission is required.")
    if not any(field["kind"] == "token" and field["value"] == body.token for field in record.values.values()):
        raise HTTPException(404, "Vault token not found for this record.")
    ref = RecordRef(company_id=record.company_id, subject_id=record.subject_id, record_id=record.id, version=record.version)
    value = services.secure_access.resolve_token(actor, ref, body.purpose, body.token)
    response.headers["Cache-Control"] = "no-store"
    return {"value": value}
