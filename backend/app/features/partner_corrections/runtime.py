from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select

from app.core.contracts import (
    Services,
    SubscriptionStatus,
)
from app.core.db import sessions
from app.features.partner_corrections.models import (
    Checkout,
)


class PartnerService:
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
    pass
