import hashlib
import hmac
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from PIL import Image
from sqlalchemy import select

from app.core.config import settings
from app.core.db import sessions
from app.core.demo import COMPANY_ID, DEMO_PARTNER_ID, SUBJECT_ID
from app.features.partner_corrections import billing
from app.features.partner_corrections.models import Checkout
from app.features.secure_access.models import VaultToken
from app.features.storage_retention.models import LinkedRecord
from app.features.storage_retention.retention import execute_erasure, work_retention
from app.features.storage_retention.services import sync_due

API = "/api/v1"
CATALOG = API + "/catalog-consent"
STORAGE = API + "/storage-retention"
PARTNERS = API + "/partner-corrections"
SECURE = API + "/secure-access"
SUBJECT = str(SUBJECT_ID)


def assume(client, role):
    assert client.post(API + "/session/demo/" + role).status_code == 200


def action(result, expected=200):
    assert result.status_code == expected, result.text[:600]
    return result.json() if result.content and result.headers.get("content-type", "").startswith("application/json") else result


def evidence():
    output = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(output, "PNG")
    return {"evidence": ("synthetic.png", output.getvalue(), "image/png")}


def test_registration_requires_single_use_otp(project_demo):
    client, _ = project_demo
    body = {
        "kind": "customer", "name": "Demo New Customer", "phone": "+8801700000042",
        "email": f"{uuid4()}@example.test", "password": "local-demo-password", "nid": "1000000042",
    }
    action(client.post(API + "/session/register", json=body), 201)
    auth = {"email": body["email"], "password": body["password"]}
    challenge = action(client.post(API + "/session/login", json=auth))
    verification = {"challenge": challenge["challenge"], "code": challenge["demo_code"]}
    session = action(client.post(API + "/session/verify", json=verification))
    assert session["role"] == "customer" and session["subject_id"] != SUBJECT
    assert client.post(API + "/session/verify", json=verification).status_code == 401


def test_modules_share_consent_records_vault_and_partner_receipts(project_demo):
    client, services = project_demo
    assume(client, "customer")
    for purpose in ("promo_sms", "home_delivery"):
        action(client.put(CATALOG + "/permissions/" + purpose, json={"granted": True}))
    assume(client, "compliance_officer")
    action(client.post(PARTNERS + f"/partners/{DEMO_PARTNER_ID}/share",
                       json={"subject_id": SUBJECT, "purpose": "home_delivery"}), 201)
    assume(client, "partner_vendor")
    assert action(client.get(PARTNERS + "/disclosures"))[0]["shared_fields"]["name"] == "Demo Customer"
    assume(client, "compliance_officer")
    action(client.put(PARTNERS + f"/partners/{DEMO_PARTNER_ID}", json={"state": "blocked"}))
    assert client.post(PARTNERS + f"/partners/{DEMO_PARTNER_ID}/share",
                       json={"subject_id": SUBJECT, "purpose": "home_delivery"}).status_code == 409
    record = action(client.post(STORAGE + "/records", json={
        "label": "Synthetic linked profile", "subject_id": SUBJECT,
        "fields": {"address": {"kind": "restricted", "value": "Demo original address"}},
    }), 201)
    id_path = record["id"]
    result = action(client.post(SECURE + f"/vault/{id_path}", json={
        "field": "national_id", "purpose": "identity_check", "value": "1000000042",
    }), 201)
    assert result["token"].startswith("tkn_") and len(result["token"]) == 26
    action(client.post(SECURE + f"/vault/{id_path}", json={
        "field": "address", "purpose": "home_delivery", "value": "Demo original address",
    }), 201)
    assert sync_due() >= 1
    stored = action(client.get(STORAGE + "/records"))[0]
    assert stored["status"] == "synced"
    invalid_update = {
        "label": "Synthetic linked profile", "version": 3,
        "fields": {"national_id": {"kind": "restricted", "value": "1000000042"}},
    }
    assert client.put(STORAGE + f"/records/{id_path}", json=invalid_update).status_code == 422
    with sessions("dhaka")() as dhaka:
        token = dhaka.get(VaultToken, result["token"])
        assert token.purpose == "identity_check" and len(token.nonce) == 12 and b"1000000042" not in token.ciphertext

    assume(client, "customer")
    action(client.put(CATALOG + "/permissions/promo_sms", json={"granted": False}))
    corrected = action(client.post(PARTNERS + "/corrections", data={
        "field": "address", "value": "Demo corrected address", "document_kind": "nid",
    }, files=evidence()), 201)
    refused = action(client.post(PARTNERS + "/corrections", data={
        "field": "name", "value": "Demo requested name", "document_kind": "passport",
    }, files=evidence()), 201)
    export = action(client.post(SECURE + "/exports"), 201)
    assert export["state"] == "pending_review"
    export_url = SECURE + "/exports/" + export["id"]
    assert client.get(export_url + "/pdf").status_code == 409

    assume(client, "compliance_officer")
    verification = action(client.get(STORAGE + "/receipts/verification"))
    assert verification["valid"] and verification["checked"] == 3
    for purpose, expected in (("promo_sms", False), ("home_delivery", True)):
        checked = action(client.post(SECURE + "/permission-preview", json={"purpose": purpose, "subject_id": SUBJECT}))
        assert checked["allowed"] == expected
    endpoint = PARTNERS + "/corrections/" + corrected["id"] + "/decision"
    with ThreadPoolExecutor(max_workers=2) as pool:
        decisions = list(pool.map(lambda _: client.put(endpoint, json={"approve": True}), range(2)))
    assert sorted(response.status_code for response in decisions) == [200, 409]
    resolved = next(response.json() for response in decisions if response.status_code == 200)
    assert resolved["status"] == "approved" and len(resolved["notices"]) == 1
    with sessions("main")() as db:
        corrected_token = db.get(LinkedRecord, UUID(id_path)).values["address"]["value"]
    with sessions("dhaka")() as db:
        assert db.get(VaultToken, corrected_token).purpose == "home_delivery"
    assert datetime.fromisoformat(resolved["notification_due_at"]) - datetime.fromisoformat(resolved["corrected_at"]) == timedelta(days=30)
    action(client.put(PARTNERS + "/corrections/" + refused["id"] + "/decision",
                      json={"approve": False, "refusal_reason": "Synthetic manual review refusal."}))
    action(client.put(export_url + "/review", json={"approve": True}))

    assume(client, "customer")
    dispute = action(client.put(CATALOG + "/disputes/" + refused["id"], json={"notify_authority": True}))
    assert dispute["status"] == "Disputed by Customer"
    data = action(client.get(export_url + "/json"))
    assert data["profile"]["address"] == "Demo corrected address"
    assert data["records"][0]["fields"]["national_id"] == "1000000042"
    assert data["recipients"][0]["name"] == "Padma Courier (demo)"
    assert client.get(export_url + "/pdf").content.startswith(b"%PDF-")
    erasure = action(client.post(STORAGE + "/erasures"), 201)

    assume(client, "compliance_officer")
    action(client.post(STORAGE + "/erasures/" + erasure["id"] + "/approve", json={}))
    assert execute_erasure(UUID(erasure["id"]), services)
    assert action(client.get(STORAGE + "/erasures"))[0]["status"] == "awaiting_partners"
    assert action(client.get(STORAGE + "/archive"))[0]["invoice_ref"] == "DEMO-VAT-001"
    with sessions("dhaka")() as dhaka:
        assert dhaka.scalar(select(VaultToken).where(VaultToken.token == result["token"])) is None

    assume(client, "partner_vendor")
    notices = action(client.get(PARTNERS + "/notices"))
    assert len(notices) == 1 and notices[0]["action_type"] == "deletion"
    action(client.put(PARTNERS + "/notices/" + erasure["id"] + "/acknowledge"))
    work_retention(services)
    assume(client, "compliance_officer")
    assert action(client.get(STORAGE + "/erasures"))[0]["status"] == "verified"


def test_signed_sandbox_payment_unlocks_api_key(project_demo, monkeypatch):
    client, _ = project_demo
    assume(client, "company_developer")
    assert client.post(SECURE + "/keys").status_code == 403
    secret = "test-webhook-secret-used-only-in-disposable-schema"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)
    settings.cache_clear()
    attempt_id = uuid4()
    with sessions("main").begin() as db:
        db.add(Checkout(
            id=attempt_id, company_id=COMPANY_ID, plan="startup", price_id="price_sample",
            session_id="cs_test_sample", started_at=datetime.now(UTC), current_payment=False,
        ))
    subscription = {
        "id": "sub_test_sample", "status": "active", "livemode": False,
        "current_period_end": int((datetime.now(UTC) + timedelta(days=25)).timestamp()),
        "metadata": {"dataghor_attempt": str(attempt_id), "dataghor_company": str(COMPANY_ID)},
        "items": {"data": [{"price": {"id": "price_sample", "currency": "bdt",
                                     "unit_amount": 1_500_000, "recurring": {"interval": "month"}}}]},
    }
    monkeypatch.setattr(billing, "gateway", lambda method, path: subscription)
    event = {
        "id": "evt_isolated", "object": "event", "type": "invoice.paid", "livemode": False,
        "data": {"object": {"status": "paid", "currency": "bdt", "amount_paid": 0, "subscription": "sub_test_sample"}},
    }

    def send(key):
        payload = json.dumps(event, separators=(",", ":"))
        seconds = int(datetime.now(UTC).timestamp())
        sig = hmac.new(key.encode(), f"{seconds}.{payload}".encode(), hashlib.sha256).hexdigest()
        return client.post(PARTNERS + "/billing/webhook", content=payload,
                           headers={"Stripe-Signature": f"t={seconds},v1={sig}"})

    assert send("wrong-secret").status_code == 400
    assert not action(send(secret))["handled"]
    assert client.post(SECURE + "/keys").status_code == 403
    event["data"]["object"]["amount_paid"] = 1_500_000
    assert action(send(secret))["handled"]
    assert action(send(secret))["duplicate"]
    key = action(client.post(SECURE + "/keys"), 201)["key"]
    checked = action(client.post(SECURE + "/permission-check",
        json={"subject_id": SUBJECT, "purpose": "promo_sms"}, headers={"Authorization": "Bearer " + key}))
    assert not checked["allowed"]
