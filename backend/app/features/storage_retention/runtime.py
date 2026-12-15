# Owner: Ahnaf Zakaria
from datetime import timedelta
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert

from app.core.contracts import Services
from app.core.db import sessions
from app.core.demo import COMPANY_ID, SUBJECT_ID
from app.core.models import Subject
from app.features.storage_retention.models import VatInvoice
from app.features.storage_retention.retention import work_retention
from app.features.storage_retention.services import StorageService, sync_due, utcnow

DEMO_INVOICE_ID = UUID("f8550b08-317e-4c55-8d1b-17005093be4f")


def register(services: Services) -> None:
    services.storage_retention = StorageService()


def seed() -> None:
    with sessions("main").begin() as main:
        subject = main.get(Subject, SUBJECT_ID)
        if subject is not None and subject.erased_at is None:
            main.execute(
                insert(VatInvoice)
                .values(
                    id=DEMO_INVOICE_ID,
                    company_id=COMPANY_ID,
                    subject_id=SUBJECT_ID,
                    invoice_ref="DEMO-VAT-001",
                    issued_on=utcnow().date() - timedelta(days=90),
                    amount_bdt=1250,
                )
                .on_conflict_do_nothing()
            )


def work_once(services: Services) -> int:
    return sync_due() + work_retention(services)
