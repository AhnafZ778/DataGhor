# Owner: Tabassum Islam Masratul
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

import httpx
import stripe
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from starlette.concurrency import run_in_threadpool

from app.core.access import Db, Registry, tenant
from app.core.auth import CurrentActor
from app.core.config import settings
from app.core.contracts import Role
from app.core.db import sessions
from app.features.catalog_consent.models import CompanyApplication
from app.features.partner_corrections.models import Checkout, PaymentEvent

router = APIRouter(tags=["Stripe Sandbox billing"])
PlanName = Literal["startup", "growth", "enterprise"]
AMOUNTS = {"startup": 1_500_000, "growth": 4_500_000, "enterprise": 12_000_000}
EVENTS = {"invoice.paid", "customer.subscription.updated", "customer.subscription.deleted"}


class PlanChoice(BaseModel):
    plan: PlanName


def gateway(method: str, path: str, data: dict | None = None, *, idempotency_key: str | None = None) -> dict:
    config = settings()
    key = config.stripe_secret_key.get_secret_value() if config.stripe_secret_key else ""
    if not key.startswith(("sk_test_", "rk_test_", "rkcs_test_")):
        raise HTTPException(503, "Stripe Sandbox is not configured.")
    headers = {"Authorization": f"Bearer {key}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    try:
        result = httpx.request(method, "https://api.stripe.com/v1/" + path, data=data, headers=headers, timeout=12)
        result.raise_for_status()
        return result.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Stripe Sandbox is temporarily unavailable.") from exc


@router.get("/billing")
def billing_status(actor: CurrentActor, services: Registry, db: Db) -> dict:
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    application = db.get(CompanyApplication, company)
    status = services.partner_corrections.get_subscription_status(company)
    return {
        **status.model_dump(), "approval": application.state if application else "unregistered",
        "configured": bool(settings().stripe_secret_key and settings().stripe_webhook_secret),
        "plans": [{"id": plan, "amount_bdt": amount // 100} for plan, amount in AMOUNTS.items()],
    }


@router.post("/billing/checkout", status_code=201)
def checkout(body: PlanChoice, actor: CurrentActor, services: Registry, db: Db) -> dict:
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    config = settings()
    price_id = getattr(config, f"stripe_price_{body.plan}")
    if not config.stripe_webhook_secret or not price_id.startswith("price_"):
        raise HTTPException(503, "The sandbox price or webhook is not configured.")
    with db.begin():
        application = db.get(CompanyApplication, company, with_for_update=True)
        if application is None or application.state != "approved":
            raise HTTPException(403, "The trade license must be approved before checkout.")
        if services.partner_corrections.get_subscription_status(company).paid:
            raise HTTPException(409, "This company already has an active sandbox subscription.")
        recent = db.scalar(select(Checkout).where(
            Checkout.company_id == company,
            Checkout.started_at > datetime.now(UTC) - timedelta(hours=24, minutes=2),
        ).order_by(Checkout.started_at.desc()).limit(1))
        if recent:
            if recent.price_id != price_id:
                raise HTTPException(409, "This company already has an open checkout for another plan. "
                                    "Complete it or wait for it to expire.")
            attempt = recent
        else:
            attempt = Checkout(
                id=uuid4(), company_id=company, plan=body.plan,
                price_id=price_id, started_at=datetime.now(UTC), current_payment=False,
            )
            db.add(attempt)
    origin = config.public_origin.rstrip("/")
    if attempt.session_id:
        payment = gateway("GET", "checkout/sessions/" + attempt.session_id)
    else:
        payment = gateway("POST", "checkout/sessions", {
            "mode": "subscription", "line_items[0][price]": price_id,
            "managed_payments[enabled]": "false",
            "line_items[0][quantity]": 1, "client_reference_id": str(attempt.id),
            "metadata[dataghor_attempt]": str(attempt.id),
            "subscription_data[metadata][dataghor_attempt]": str(attempt.id),
            "subscription_data[metadata][dataghor_company]": str(company),
            "success_url": origin + "/partner-corrections?checkout=returned",
            "cancel_url": origin + "/partner-corrections?checkout=cancelled",
        }, idempotency_key=str(attempt.id))
    if payment.get("livemode") is not False or not payment.get("url"):
        raise HTTPException(409, "This sandbox checkout is closed. Check the payment status before trying again.")
    with db.begin():
        attempt.session_id = payment["id"]
    return {"url": payment["url"]}


def invoice_subscription(invoice: dict) -> str | None:
    parent = invoice.get("parent") or {}
    details = parent.get("subscription_details") or {}
    return details.get("subscription") or invoice.get("subscription")


def apply_event(event: dict) -> dict:
    if event.get("livemode") is not False:
        raise HTTPException(400, "Only Stripe Sandbox events are accepted.")
    kind = event.get("type")
    if kind not in EVENTS:
        return {"handled": False}
    payload = event["data"]["object"]
    subscription_id = invoice_subscription(payload) if kind == "invoice.paid" else payload.get("id")
    if not isinstance(subscription_id, str) or not subscription_id.startswith("sub_"):
        return {"handled": False}
    subscription = gateway("GET", "subscriptions/" + subscription_id)
    metadata = subscription.get("metadata") or {}
    try:
        attempt_id = UUID(metadata["dataghor_attempt"])
        company_id = UUID(metadata["dataghor_company"])
    except (KeyError, ValueError):
        return {"handled": False}
    with sessions("main").begin() as db:
        attempt = db.scalar(select(Checkout).where(
            Checkout.id == attempt_id, Checkout.company_id == company_id,
        ).with_for_update())
        application = db.get(CompanyApplication, company_id, with_for_update=True)
        if attempt is None or not attempt.session_id or not application or application.state != "approved":
            return {"handled": False}
        if subscription.get("livemode") is not False or subscription.get("id") != subscription_id or (
            attempt.stripe_subscription and attempt.stripe_subscription != subscription_id
        ):
            return {"handled": False}
        if db.get(PaymentEvent, event["id"]):
            return {"handled": True, "duplicate": True}
        if kind == "invoice.paid":
            items = (subscription.get("items") or {}).get("data") or []
            if len(items) != 1:
                return {"handled": False}
            price = items[0].get("price") or {}
            period_end = items[0].get("current_period_end") or subscription.get("current_period_end")
            if (
                payload.get("status") != "paid" or payload.get("currency") != "bdt"
                or payload.get("amount_paid") != AMOUNTS[attempt.plan]
                or price.get("id") != attempt.price_id or price.get("currency") != "bdt"
                or price.get("unit_amount") != AMOUNTS[attempt.plan]
                or (price.get("recurring") or {}).get("interval") != "month"
                or subscription.get("status") != "active" or not period_end
            ):
                return {"handled": False}
            attempt.stripe_subscription = subscription_id
            attempt.current_payment = True
            attempt.access_until = datetime.fromtimestamp(period_end, UTC)
        elif attempt.stripe_subscription == subscription_id and subscription.get("status") not in {"active", "trialing"}:
            attempt.current_payment = False
        else:
            return {"handled": False}
        db.execute(insert(PaymentEvent).values(
            id=event["id"], occurred_at=datetime.now(UTC),
        ).on_conflict_do_nothing())
    return {"handled": True}


@router.post("/billing/webhook")
async def webhook(request: Request, signature: Annotated[str | None, Header(alias="Stripe-Signature")] = None):
    secret = settings().stripe_webhook_secret
    if not secret:
        raise HTTPException(503, "The sandbox webhook is not configured.")
    if not signature:
        raise HTTPException(400, "Stripe signature is required.")
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > 1_048_576:
            raise HTTPException(413, "Webhook payload exceeds 1 MB.")
    raw_body = bytes(chunks)
    try:
        stripe.Webhook.construct_event(raw_body, signature, secret.get_secret_value(), tolerance=300)
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise HTTPException(400, "Invalid Stripe webhook signature.") from exc
    return await run_in_threadpool(apply_event, json.loads(raw_body))
