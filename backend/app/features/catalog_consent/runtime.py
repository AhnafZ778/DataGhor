
from sqlalchemy.dialects.postgresql import insert

from app.core.contracts import Services
from app.core.db import sessions
from app.core.demo import COMPANY_ID
from app.features.catalog_consent.models import (
    CompanyApplication,
)


def register(services: Services) -> None:
    pass


def seed() -> None:
    with sessions("main").begin() as db:
        db.execute(insert(CompanyApplication).values(
            company_id=COMPANY_ID, trade_license="DEMO-LICENSE-001",
            registration_number="DEMO-TIN-001", officer_email="officer@example.test",
            state="approved",
        ).on_conflict_do_nothing())
