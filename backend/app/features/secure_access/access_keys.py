import hashlib
import secrets
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select

from app.core.access import Db, Registry, tenant
from app.core.auth import CurrentActor
from app.core.contracts import Actor, Role
from app.core.models import Company
from app.features.catalog_consent.models import CompanyApplication
from app.features.secure_access.models import ApiKey

router = APIRouter(tags=["Company approval and API keys"])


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
        "approval": app.state if app else "unregistered", "paid": status.paid, "plan": status.plan,
        "keys": [{"id": row.id, "hint": row.hint, "revoked": bool(row.revoked_at)} for row in rows],
    }


@router.post("/keys", status_code=201)
def issue_key(actor: CurrentActor, db: Db, services: Registry, response: Response) -> dict:
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    value = "dg_" + secrets.token_urlsafe(32)
    with db.begin():
        require_subscription(company, db, services)
        row = ApiKey(
            id=uuid4(), company_id=company, digest=digest_key(value), hint=value[-8:],
            created_at=datetime.now(UTC),
        )
        db.add(row)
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


def service_actor(authorization: str | None, db: Db, services: Registry) -> Actor:
    if not authorization or not authorization.startswith("Bearer dg_") or len(authorization) != 53:
        raise HTTPException(401, "A valid company API key is required.")
    key = db.scalar(select(ApiKey).where(
        ApiKey.digest == digest_key(authorization.removeprefix("Bearer ")), ApiKey.revoked_at.is_(None),
    ))
    if key is None:
        raise HTTPException(401, "A valid company API key is required.")
    require_subscription(key.company_id, db, services)
    return Actor(actor_id=key.id, company_id=key.company_id, role=Role.COMPANY_DEVELOPER)
