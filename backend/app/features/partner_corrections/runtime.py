# Owner: Tabassum Islam Masratul
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.contracts import (
    CorrectionDecision,
    PartnerNotice,
    Purpose,
    Recipient,
    Services,
    SubscriptionStatus,
)
from app.core.db import sessions
from app.core.demo import COMPANY_ID, DEMO_PARTNER_ID
from app.features.partner_corrections.models import (
    Checkout,
    Correction,
    CustomerRightsNotice,
    Disclosure,
    DisclosureAttempt,
    Notice,
    Partner,
)


def recipients(db: Session, company_id: UUID, subject_id: UUID, field: str | None = None) -> list[Recipient]:
    query = select(Partner.id, Partner.name).join(
        Disclosure, Partner.id == Disclosure.partner_id,
    ).where(
        Disclosure.company_id == company_id, Disclosure.subject_id == subject_id,
        Partner.company_id == company_id,
    )
    if field == "address":
        query = query.where(Disclosure.purpose == Purpose.HOME_DELIVERY)
    elif field == "name":
        query = query.where(Disclosure.purpose.in_([Purpose.HOME_DELIVERY, Purpose.IDENTITY_CHECK]))
    rows = db.execute(query.distinct().order_by(Partner.name))
    return [Recipient(partner_id=id, name=name) for id, name in rows]


class PartnerService:
    def get_correction_decision(self, company_id: UUID, request_id: UUID) -> CorrectionDecision | None:
        with sessions("main")() as db:
            row = db.scalar(select(Correction).where(Correction.company_id == company_id, Correction.id == request_id))
            if row is None:
                return None
            return CorrectionDecision(
                subject_id=row.subject_id, status=row.status,
                refusal_reason=row.refusal_reason, corrected_at=row.corrected_at,
            )

    def get_recipients(self, company_id: UUID, subject_id: UUID) -> list[Recipient]:
        with sessions("main")() as db:
            return recipients(db, company_id, subject_id)

    def enqueue_partner_notice(self, main_session: Session, notice: PartnerNotice) -> None:
        main_session.execute(insert(Notice).values(
            **notice.model_dump(), delivered_at=datetime.now(UTC),
        ).on_conflict_do_nothing(index_elements=["action_id", "partner_id"]))

    def partner_acknowledged(self, notice: PartnerNotice) -> bool:
        with sessions("main")() as db:
            row = db.get(Notice, (notice.action_id, notice.partner_id))
            return bool(row and row.company_id == notice.company_id and row.acknowledged_at)

    def get_subscription_status(self, company_id: UUID) -> SubscriptionStatus:
        with sessions("main")() as db:
            payment = db.scalar(select(Checkout).where(
                Checkout.company_id == company_id, Checkout.current_payment.is_(True),
                Checkout.access_until > datetime.now(UTC),
            ).order_by(Checkout.started_at.desc()).limit(1))
            if payment is None:
                return SubscriptionStatus(paid=False, sandbox=True)
            return SubscriptionStatus(
                paid=True, sandbox=True, plan=payment.plan,
                entitlement="stripe_sandbox" if payment.stripe_subscription else "local_fixture",
            )


def erase(db: Session, company_id: UUID, subject_id: UUID, action_id: UUID) -> None:
    db.execute(delete(CustomerRightsNotice).where(
        CustomerRightsNotice.company_id == company_id, CustomerRightsNotice.subject_id == subject_id,
    ))
    for model in (Notice, Correction, DisclosureAttempt, Disclosure):
        db.execute(delete(model).where(model.company_id == company_id, model.subject_id == subject_id))


def register(services: Services) -> None:
    services.partner_corrections = PartnerService()
    services.erasure_cleanups["partner_corrections"] = erase


def seed() -> None:
    with sessions("main").begin() as db:
        db.execute(insert(Partner).values(
            id=DEMO_PARTNER_ID, company_id=COMPANY_ID, name="Padma Courier (demo)", state="active",
        ).on_conflict_do_nothing())
