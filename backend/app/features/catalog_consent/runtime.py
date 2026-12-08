from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.access import tenant
from app.core.contracts import Actor, Category, Role, ScanFinding, Services
from app.core.db import sessions
from app.core.demo import COMPANY_ID
from app.features.catalog_consent.models import (
    CompanyApplication,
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

def register(services: Services) -> None:
    services.catalog_consent = CatalogService()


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
