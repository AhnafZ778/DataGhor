from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.contracts import (
    Recipient,
    Services,
    SubscriptionStatus,
)
from app.core.db import sessions
from app.core.demo import COMPANY_ID, DEMO_PARTNER_ID
from app.features.partner_corrections.models import (
    Checkout,
    Disclosure,
    Partner,
)


def recipients(db: Session, company_id: UUID, subject_id: UUID) -> list[Recipient]:
    rows = db.execute(select(Partner.id, Partner.name).join(
        Disclosure, Partner.id == Disclosure.partner_id,
    ).where(
        Disclosure.company_id == company_id, Disclosure.subject_id == subject_id,
        Partner.company_id == company_id,
    ).distinct().order_by(Partner.name))
    return [Recipient(partner_id=id, name=name) for id, name in rows]


class PartnerService:
    def get_recipients(self, company_id: UUID, subject_id: UUID) -> list[Recipient]:
        with sessions("main")() as db:
            return recipients(db, company_id, subject_id)

    def get_subscription_status(self, company_id: UUID) -> SubscriptionStatus:
        with sessions("main")() as db:
            payment = db.scalar(select(Checkout).where(
                Checkout.company_id == company_id, Checkout.current_payment.is_(True),
                Checkout.access_until > datetime.now(UTC),
            ).order_by(Checkout.started_at.desc()).limit(1))
            return SubscriptionStatus(paid=payment is not None, sandbox=True, plan=payment.plan if payment else None)


def register(services: Services) -> None:
    services.partner_corrections = PartnerService()


def seed() -> None:
    with sessions("main").begin() as db:
        db.execute(insert(Partner).values(
            id=DEMO_PARTNER_ID, company_id=COMPANY_ID, name="Padma Courier (demo)", state="active",
        ).on_conflict_do_nothing())
