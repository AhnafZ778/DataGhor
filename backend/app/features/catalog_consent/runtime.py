# Owner: Anik Rahman
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.access import tenant
from app.core.config import settings
from app.core.contracts import Actor, Category, ConsentState, Purpose, Role, ScanFinding, Services
from app.core.db import sessions
from app.core.demo import COMPANY_ID
from app.features.catalog_consent.models import (
    Account,
    CompanyApplication,
    Consent,
    Dispute,
    Finding,
    ScannerFixture,
)
from app.features.catalog_consent.scanner import finding_view


class CatalogService:
    def read_scan_finding(self, company_id: UUID, finding_id: UUID) -> ScanFinding | None:
        with sessions("main")() as db:
            row = db.scalar(select(Finding).where(
                Finding.company_id == company_id, Finding.id == finding_id,
            ))
            return finding_view(row) if row else None

    def review_scan_finding(self, actor: Actor, finding_id: UUID, category: Category) -> ScanFinding:
        company = tenant(actor, Role.COMPLIANCE_OFFICER)
        with sessions("main").begin() as db:
            row = db.scalar(select(Finding).where(
                Finding.company_id == company, Finding.id == finding_id,
            ).with_for_update())
            if row is None:
                raise HTTPException(404, "Scan finding not found.")
            row.reviewed_category, row.reviewed_by = category, actor.actor_id
            row.reviewed_at = datetime.now(UTC)
            return finding_view(row)

    def get_consent(self, company_id: UUID, subject_id: UUID, purpose: Purpose) -> ConsentState | None:
        with sessions("main")() as db:
            row = db.get(Consent, (company_id, subject_id, purpose))
            if row is None:
                return None
            return ConsentState(granted=row.granted, notice_version=row.notice_version, updated_at=row.updated_at)


def erase(db: Session, company_id: UUID, subject_id: UUID, action_id: UUID) -> None:
    account_scope = (Account.company_id == company_id, Account.subject_id == subject_id)
    if settings().demo_mode:
        # Keep only what is needed to sign back in for a fresh demo customer.
        db.execute(update(Account).where(*account_scope).values(
            phone="", identity_nonce=None, identity_ciphertext=None,
        ))
    else:
        db.execute(delete(Account).where(*account_scope))
    for model in (Consent, Dispute):
        db.execute(delete(model).where(model.company_id == company_id, model.subject_id == subject_id))


def register(services: Services) -> None:
    services.catalog_consent = CatalogService()
    services.erasure_cleanups["catalog_consent"] = erase


def seed() -> None:
    with sessions("main").begin() as db:
        db.execute(insert(ScannerFixture).values(
            id=1, national_id="1000000042", mobile="+8801700000042",
            diagnosis="Synthetic asthma example", bank_account="DEMO-42", public_title="Catalog demo",
        ).on_conflict_do_nothing())
        db.execute(insert(CompanyApplication).values(
            company_id=COMPANY_ID, trade_license="DEMO-LICENSE-001",
            registration_number="DEMO-TIN-001", officer_email="officer@example.test",
            state="approved",
        ).on_conflict_do_nothing())
