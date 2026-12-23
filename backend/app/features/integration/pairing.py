"""Opt-in pairing of two isolated, synthetic presentation servers."""
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError

from app.core.access import Db, Registry, tenant
from app.core.auth import CurrentActor
from app.core.config import settings
from app.core.contracts import Category, Role
from app.core.demo import COMPANY_ID, DEMO_PARTNER_ID
from app.core.models import Company, Subject
from app.core.overview import read_overview
from app.features.catalog_consent.models import Finding
from app.features.catalog_consent.scanner import scan
from app.features.integration.inventory import discover, progress
from app.features.integration.models import SourceLink, SourceScan, StoreConnection, StoreSync
from app.features.integration.padma_source import view_name
from app.features.partner_corrections.models import Partner
from app.features.secure_access.access_keys import (
    ExportScope,
    create_credential,
    digest_key,
    require_subscription,
)
from app.features.secure_access.models import ApiKey
from app.features.storage_retention.models import LinkedRecord, SyncJob

router = APIRouter(prefix="/integration/padma", tags=["Presentation connection"])


def presentation(response: Response):
    response.headers["Cache-Control"] = "no-store"
    if not settings().demo_mode or not settings().pairing_secret:
        raise HTTPException(404, "Presentation mode is off.")


def admin(actor, response):
    presentation(response)
    if tenant(actor, Role.COMPANY_DEVELOPER) != COMPANY_ID:
        raise HTTPException(403, "Only the Padma Market administrator can manage this connection.")


@router.post("/invite", status_code=201)
def invite(actor: CurrentActor, db: Db, services: Registry, response: Response):
    admin(actor, response)
    with db.begin():
        db.get(Company, COMPANY_ID, with_for_update=True)
        require_subscription(COMPANY_ID, db, services)
        row = db.get(StoreConnection, COMPANY_ID, with_for_update=True)
        if row and row.key_ids:
            raise HTTPException(409, "Revoke the current connection before creating another.")
        if not row:
            row = StoreConnection(company_id=COMPANY_ID, key_ids={})
            db.add(row)
        key = "dg_connect_" + secrets.token_urlsafe(32)
        row.generation = uuid4()
        row.expires_at = datetime.now(UTC) + timedelta(minutes=10)
        row.digest = digest_key(key)
        return {"key": key, "generation": row.generation, "expires_at": row.expires_at}


class Exchange(BaseModel, extra="forbid"):
    key: SecretStr = Field(max_length=128)
    reference: str = Field(pattern=r"^PM-[0-9]{4}$")


@router.post("/exchange")
def exchange(body: Exchange, response: Response, db: Db, services: Registry,
             x_padma_installation: str = Header(default="")):
    presentation(response)
    if not secrets.compare_digest(x_padma_installation.encode(), settings().pairing_secret.get_secret_value().encode()):
        raise HTTPException(403, "Only the configured Padma server may redeem this key.")
    with db.begin():
        row = db.get(StoreConnection, COMPANY_ID, with_for_update=True)
        now = datetime.now(UTC)
        if (not row or not row.digest or row.expires_at <= now
                or not secrets.compare_digest(row.digest, digest_key(body.key.get_secret_value()))):
            raise HTTPException(401, "Key invalid, expired or already used. Check the latest key in DataGhor.")
        require_subscription(COMPANY_ID, db, services)
        partner = db.get(Partner, DEMO_PARTNER_ID)
        if not partner or partner.company_id != COMPANY_ID:
            raise HTTPException(409, "Padma Market has no configured partner.")
        keys, ids = {}, {}
        for mode in ("company", "staff", "courier", "sms"):
            scope = None if mode == "company" else ExportScope(
                mode=mode, source="padma-market", partner_id=DEMO_PARTNER_ID,
                limit=25 if mode == "staff" else 1,
            )
            credential, keys[mode] = create_credential(db, COMPANY_ID, scope, [])
            ids[mode] = str(credential.id)
        row.key_ids, row.digest, row.reference = ids, None, body.reference
        db.flush()
        # The configured view and the credential group become active together.
        try:
            count = scan(COMPANY_ID, db)
        except (LookupError, SQLAlchemyError) as exc:
            raise HTTPException(503, "Scan failed. Check the storefront and retry the same key.") from exc
        rules = list(db.scalars(select(Finding).filter_by(
            company_id=COMPANY_ID, source=view_name(),
        ).where(Finding.column_label.in_(["address", "national_id"]))))
        if len(rules) != 2:
            raise HTTPException(409, "Missing fields in the configured Padma source.")
        for rule in rules:
            if rule.reviewed_category is None:
                rule.reviewed_category = Category.RESTRICTED
                rule.reviewed_at = now
                rule.token_purpose = "identity_check" if rule.column_label == "national_id" else None
        db.merge(SourceScan(company_id=COMPANY_ID, scanned_at=now, findings=count, status="complete"))
        db.merge(discover(row.generation))
        return {"credentials": keys, "findings": count}


@router.delete("/{generation}", status_code=204)
def disconnect(generation: UUID, actor: CurrentActor, db: Db, response: Response):
    admin(actor, response)
    with db.begin():
        row = db.get(StoreConnection, COMPANY_ID, with_for_update=True)
        if not row or row.generation != generation:
            raise HTTPException(409, "The connection changed. Refresh and try again.")
        if row.key_ids:
            db.execute(update(ApiKey).where(
                ApiKey.company_id == COMPANY_ID, ApiKey.revoked_at.is_(None),
                ApiKey.id.in_([UUID(value) for value in row.key_ids.values()]),
            ).values(revoked_at=datetime.now(UTC)))
        row.key_ids, row.digest = {}, None


@router.get("")
def status(actor: CurrentActor, db: Db, response: Response):
    admin(actor, response)
    # Keep the flow, activity and totals on the same side of a worker commit.
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
    overview = read_overview(actor, db, response)
    row = db.get(StoreConnection, COMPANY_ID)
    state = "disconnected"
    if row and row.digest:
        state = "waiting" if row.expires_at > datetime.now(UTC) else "expired"
    elif row and row.key_ids:
        company_key = db.get(ApiKey, UUID(row.key_ids["company"]))
        state = "connected" if company_key and not company_key.revoked_at else "disabled"
    staff = db.get(ApiKey, UUID(row.key_ids["staff"])) if state == "connected" and row.key_ids.get("staff") else None
    snapshot = db.get(SourceScan, COMPANY_ID)
    links = select(SourceLink).join(Subject, Subject.id == SourceLink.subject_id).where(
        SourceLink.company_id == COMPANY_ID, SourceLink.source == "padma-market",
        Subject.company_id == COMPANY_ID, Subject.erased_at.is_(None),
    )
    total = db.scalar(select(func.count()).select_from(links.subquery()))
    record = None
    plan = db.get(StoreSync, COMPANY_ID) if state == "connected" else None
    if row and row.reference and (not plan or plan.run):
        pair = db.execute(select(LinkedRecord, SyncJob).join(
            SyncJob, (SyncJob.record_id == LinkedRecord.id) & (SyncJob.version == LinkedRecord.version),
        ).join(SourceLink, SourceLink.record_id == LinkedRecord.id).where(
            SourceLink.company_id == COMPANY_ID, LinkedRecord.company_id == COMPANY_ID,
            SourceLink.source == "padma-market", SourceLink.reference == row.reference,
            SourceLink.sync_run == plan.run if plan else True,
        )).first()
        if pair:
            item, job = pair
            record = {"version": item.version, "status": job.status, "fields": sorted(item.values)}
    return {"inventory": progress(db, plan) if plan and plan.generation == row.generation else None,
            "paused_case_id": staff.paused_case_id if staff else None,
            "state": state, "overview": overview, "generation": row.generation if row else None,
            "reference": row.reference if row else None, "record": record, "linked": total,
            "findings": snapshot.findings if snapshot and snapshot.status == "complete" else None}
