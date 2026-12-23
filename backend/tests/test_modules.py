import hashlib
import hmac
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from PIL import Image
from sqlalchemy import select

from app.core.auth import session_cookie_name
from app.core.config import settings
from app.core.db import sessions
from app.core.demo import COMPANY_ID, DEMO_PARTNER_ID, OTHER_SUBJECT_ID, SUBJECT_ID
from app.features.catalog_consent.models import Account, CompanyApplication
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
        "kind": "customer", "name": "Demo New Customer", "username": str(uuid4()), "phone": "+8801700000042",
        "email": f"{uuid4()}@example.test", "password": "local-demo-password", "nid": "1000000042",
    }
    action(client.post(API + "/session/register", json=body), 201)
    auth = {"username": body["username"], "password": body["password"]}
    challenge = action(client.post(API + "/session/login", json=auth))
    verification = {"challenge": challenge["challenge"], "code": challenge["demo_code"]}
    session = action(client.post(API + "/session/verify", json=verification))
    assert session["role"] == "customer" and session["subject_id"] != SUBJECT
    assert client.post(API + "/session/verify", json=verification).status_code == 401


def test_registered_customer_session_stays_separate_from_erased_demo_customer(project_demo):
    client, services = project_demo
    assume(client, "customer")
    request = action(client.post(STORAGE + "/erasures"), 201)
    assume(client, "compliance_officer")
    action(client.post(STORAGE + f"/erasures/{request['id']}/approve", json={}))
    assert execute_erasure(UUID(request["id"]), services)
    assume(client, "customer")
    assert action(client.get(STORAGE + "/erasures"))[0]["status"] == "verified"

    credentials = {"username": str(uuid4()), "password": "local-demo-password"}
    action(client.post(API + "/session/register", json={
        **credentials, "email": "demo@example.test", "kind": "customer", "name": "Separate Customer",
        "phone": "+8801700000043", "nid": "1000000043",
    }), 201)
    challenge = action(client.post(API + "/session/login", json=credentials))
    account = action(client.post(API + "/session/verify", json={
        "challenge": challenge["challenge"], "code": challenge["demo_code"],
    }))
    assert not account["demo"] and account["subject_id"] != SUBJECT
    assert action(client.get(API + "/session")) == account
    assert action(client.get(STORAGE + "/erasures")) == []
    own_request = action(client.post(STORAGE + "/erasures"), 201)
    assert own_request["status"] == "pending_review"

    assume(client, "compliance_officer")
    officer = action(client.get(API + "/session"))
    assert officer["demo"] and officer["can_return_to_account"]
    assert officer["role"] == "compliance_officer"
    assume(client, "customer")
    assert action(client.get(STORAGE + "/erasures"))[0]["id"] == request["id"]
    assert action(client.post(API + "/session/account")) == account
    assert action(client.get(STORAGE + "/erasures"))[0]["id"] == own_request["id"]

    old_token = client.cookies.get(session_cookie_name())
    assume(client, "compliance_officer")
    action(client.post(STORAGE + f"/erasures/{own_request['id']}/approve", json={}))
    assert execute_erasure(UUID(own_request["id"]), services)
    assert client.post(API + "/session/account").status_code == 401
    with sessions("main")() as db:
        saved_login = db.get(Account, UUID(account["actor_id"]))
        assert saved_login is not None and saved_login.phone == ""
        assert saved_login.identity_nonce is None and saved_login.identity_ciphertext is None
    challenge = action(client.post(API + "/session/login", json=credentials))
    restored = action(client.post(API + "/session/verify", json={
        "challenge": challenge["challenge"], "code": challenge["demo_code"],
    }))
    assert restored["actor_id"] == account["actor_id"]
    assert restored["subject_id"] != account["subject_id"]
    assert action(client.get(STORAGE + "/erasures")) == []
    assert client.get(API + "/session", headers={"Cookie": f"{session_cookie_name()}={old_token}"}).status_code == 401

    assume(client, "compliance_officer")
    assert any(row["id"] == own_request["id"] and row["status"] == "verified"
               for row in action(client.get(STORAGE + "/erasures")))
    assert client.delete(API + "/session").status_code == 204
    assert client.post(API + "/session/account").status_code == 401
    assume(client, "customer")
    assert action(client.get(API + "/session"))["demo"]
    assert action(client.get(STORAGE + "/erasures"))[0]["id"] == request["id"]


def test_customer_can_appeal_and_officer_can_review_the_same_correction(project_demo):
    client, _ = project_demo
    assume(client, "customer")
    correction = action(client.post(PARTNERS + "/corrections", data={
        "field": "name", "value": "Synthetic corrected name", "document_kind": "nid",
    }, files=evidence()), 201)
    path = PARTNERS + "/corrections/" + correction["id"]
    assert client.put(path + "/appeal", json={"refused_at": None}).status_code == 409

    assume(client, "compliance_officer")
    refusal = action(client.put(path + "/decision", json={
        "approve": False, "refusal_reason": "Please verify the original evidence again.",
    }))
    appeal_body = {"refused_at": refusal["customer_notified_at"]}
    assert client.put(path + "/appeal", json=appeal_body).status_code == 403

    assume(client, "customer")
    appealed = action(client.put(path + "/appeal", json=appeal_body))
    assert appealed["status"] == "appealed"
    assert appealed["refusal_reason"] == refusal["refusal_reason"]
    assert action(client.put(path + "/appeal", json=appeal_body)) == appealed
    assert action(client.get(PARTNERS + "/corrections")) == [appealed]
    dispute = action(client.put(CATALOG + "/disputes/" + correction["id"], json={"notify_authority": False}))
    assert dispute["reason"] == refusal["refusal_reason"]

    assume(client, "compliance_officer")
    assert client.get(path + "/evidence").headers["content-type"] == "image/jpeg"
    assert client.put(path + "/decision", json={"approve": True}).status_code == 409
    approved = action(client.put(path + "/decision", json={
        "approve": True, "appeal_refused_at": refusal["customer_notified_at"],
    }))
    assert approved["id"] == correction["id"] and approved["status"] == "approved"

    assume(client, "customer")
    assert action(client.get(PARTNERS + "/corrections")) == [approved]
    assert client.put(path + "/appeal", json=appeal_body).status_code == 409


def test_modules_share_consent_records_vault_and_partner_receipts(project_demo):
    client, services = project_demo
    assume(client, "customer")
    for purpose in ("promo_sms", "home_delivery"):
        action(client.put(CATALOG + "/permissions/" + purpose, json={"granted": True}))
    assume(client, "compliance_officer")
    # Historical partner copy predates source enrollment. Session-only sharing is retired.
    from app.core.models import Subject
    from app.features.partner_corrections.router import Partner, store_disclosure
    with sessions("main").begin() as db:
        store_disclosure(db, db.get(Subject, SUBJECT_ID), db.get(Partner, DEMO_PARTNER_ID),
                         "home_delivery", None, services)
    assume(client, "partner_vendor")
    assert action(client.get(PARTNERS + "/disclosures"))[0]["shared_fields"]["name"] == "Demo Customer"
    assume(client, "compliance_officer")
    action(client.put(PARTNERS + f"/partners/{DEMO_PARTNER_ID}", json={"state": "blocked"}))
    assert client.post(PARTNERS + f"/partners/{DEMO_PARTNER_ID}/share",
                       json={"subject_id": SUBJECT, "purpose": "home_delivery"}).status_code == 404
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
    assume(client, "partner_vendor")
    assert action(client.get(PARTNERS + "/disclosures")) == []
    assume(client, "compliance_officer")
    action(client.put(PARTNERS + "/corrections/" + refused["id"] + "/decision",
                      json={"approve": False, "refusal_reason": "Synthetic manual review refusal."}))
    action(client.put(PARTNERS + f"/partners/{DEMO_PARTNER_ID}", json={"state": "active"}))
    assume(client, "partner_vendor")
    late_delivery, = action(client.get(PARTNERS + "/disclosures"))
    assert late_delivery["shared_fields"]["address"] == "Demo corrected address"
    assume(client, "compliance_officer")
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

    path = PARTNERS + f"/partners/{DEMO_PARTNER_ID}/disclosures"
    body = {"request_id": str(uuid4()), "subject_id": SUBJECT, "purpose": "home_delivery"}
    headers = {"Authorization": "Bearer " + key}
    assert client.post(path, json=body).status_code == 401
    record_data = {
        "subject_id": SUBJECT, "label": "API protected record",
        "fields": {"address": {"kind": "restricted", "value": "Synthetic address"}},
    }
    assert client.post(STORAGE + "/records", json=record_data, headers={"Authorization": "Bearer invalid"}).status_code == 401
    record = action(client.post(STORAGE + "/records", json=record_data, headers=headers), 201)
    token = action(client.post(SECURE + "/vault/" + record["id"], headers=headers, json={
        "field": "national_id", "purpose": "identity_check", "value": "1000000042",
    }), 201)
    sync_due()
    latest = action(client.get(STORAGE + "/records/" + record["id"], headers=headers))
    assert latest["version"] == 2 and latest["status"] == "synced"
    with sessions("main")() as db:
        assert db.get(LinkedRecord, UUID(record["id"])).values["national_id"] == {
            "kind": "token", "value": token["token"],
        }
    general = headers
    source = API + "/integration/sources/store/customers/" + SUBJECT
    action(client.put(source, headers=general, json={"reference": "PM-0002"}), 204)
    denied = {**body, "request_id": str(uuid4())}
    assert client.post(path, headers=general, json=denied).status_code == 403
    review = action(client.get(API + "/protection/reviews", params={"request_id": denied["request_id"]}))["rows"][0]
    assert review["status"] == "open" and review["decision"]["released"] == "no"
    def issue(partner_id, mode="courier"):
        return action(client.post(SECURE + "/keys", json={"export_scope": {
            "source": "store", "partner_id": str(partner_id), "mode": mode, "limit": 1,
        }}), 201)
    courier = issue(DEMO_PARTNER_ID)
    headers = {"Authorization": "Bearer " + courier["key"]}
    sms = {"Authorization": "Bearer " + issue(DEMO_PARTNER_ID, "sms")["key"]}
    assert client.post(path, headers=sms, json={**body, "request_id": str(uuid4())}).status_code == 403
    promo = {**body, "purpose": "promo_sms", "request_id": str(uuid4())}
    assert action(client.post(path, headers=sms, json=promo))["reason"] == "consent_missing"
    missing_consent = action(client.post(path, headers=headers, json=body))
    assert not missing_consent["allowed"] and missing_consent["reason"] == "consent_missing"
    assert missing_consent["evidence"]["consent"] == "missing"
    assert missing_consent["evidence"]["fields"] == []
    assert missing_consent["evidence"]["method"] == "POST" and missing_consent["evidence"]["path"] == path
    assert client.post(path, headers=headers, json={**body, "request_id": str(uuid4()), "subject_id": str(OTHER_SUBJECT_ID)}).status_code == 404

    assume(client, "customer")
    action(client.put(CATALOG + "/permissions/home_delivery", json={"granted": True}))
    customer_dashboard = action(client.get(API + "/overview"))
    assert customer_dashboard["activity"] == []
    assert {"label": "Active permissions", "count": 1, "href": "/catalog-consent"} in customer_dashboard["metrics"]
    assert action(client.post(path, headers=headers, json=body)) == missing_consent

    allowed_body = {**body, "request_id": str(uuid4())}
    with ThreadPoolExecutor(max_workers=2) as pool:
        allowed, replay = list(pool.map(lambda _: action(client.post(
            path, headers=headers, json=allowed_body,
        )), range(2)))
    assert allowed == replay
    assert allowed["allowed"] and allowed["disclosure_id"]
    assert allowed["evidence"]["receipt_sequence"] is not None
    assert allowed["evidence"]["consent"] == "granted"
    assert "name" in allowed["evidence"]["fields"] and "national_id" not in allowed["evidence"]["fields"]
    assert client.post(path, headers=headers, json={**allowed_body, "purpose": "promo_sms"}).status_code == 409

    assume(client, "partner_vendor")
    assert [item["id"] for item in action(client.get(PARTNERS + "/disclosures"))] == [allowed["disclosure_id"]]

    assume(client, "compliance_officer")
    action(client.put(PARTNERS + f"/partners/{DEMO_PARTNER_ID}", json={"state": "blocked"}))
    blocked = action(client.post(path, headers=headers, json={**body, "request_id": str(uuid4())}))
    assert not blocked["allowed"] and blocked["reason"] == "partner_blocked"
    assert blocked["evidence"]["partner_state"] == "blocked"
    assert blocked["evidence"]["consent"] == "granted"
    assert blocked["evidence"]["fields"] == []
    overview = action(client.get(API + "/overview"))
    assert [item["outcome"] for item in overview["activity"] if item["label"] == "Home delivery"
            and item["outcome"] != "Consent granted"] == [
        "Partner blocked", "Disclosed to partner inbox", "Customer or partner unavailable",
        "Blocked by consent", "Credential does not cover this purpose", "Credential does not cover this purpose",
    ]
    other = action(client.post(PARTNERS + "/partners", json={"name": "Second courier"}), 201)
    other_path = PARTNERS + f"/partners/{other['id']}/disclosures"
    wrong = {**body, "request_id": str(uuid4())}
    assert client.post(other_path, headers=headers, json=wrong).status_code == 403
    assert client.post(other_path, headers=headers, json=wrong).status_code == 403
    case = action(client.get(API + "/protection/reviews", params={"request_id": wrong["request_id"]}))["rows"]
    assert len(case) == 1 and case[0]["decision"]["reason"] == "Unapproved destination"
    assume(client, "company_developer")
    other_headers = {"Authorization": "Bearer " + issue(other["id"])["key"]}
    assert action(client.post(other_path, headers=other_headers, json={**body, "request_id": str(uuid4())}))["allowed"]
    assume(client, "compliance_officer")
    action(client.put(PARTNERS + f"/partners/{DEMO_PARTNER_ID}", json={"state": "active"}))
    assume(client, "customer")
    action(client.put(CATALOG + "/permissions/home_delivery", json={"granted": False}))
    action(client.post(STORAGE + "/receipts/demo", json={"granted": True, "purpose": "home_delivery"}), 201)
    for _ in range(13):
        withdrawn = action(client.post(path, headers=headers, json={**body, "request_id": str(uuid4())}))
    assume(client, "compliance_officer")
    pending = action(client.get(API + "/protection/reviews?pending=true"))["rows"]
    latest = next(item for item in pending if item["id"] == withdrawn["request_id"])
    assert "3 denials" in latest["events"][-1]["action"]
    assert latest["decision"]["policy"] == "partner-v2"
    assume(client, "customer")
    assert withdrawn["evidence"]["consent"] == "withdrawn"
    assert withdrawn["evidence"]["receipt_sequence"] is not None
    assert withdrawn["evidence"]["receipt_sequence"] != allowed["evidence"]["receipt_sequence"]
    scoped_trace = action(client.get(source + "/observation", headers=general, params={"partner_id": str(DEMO_PARTNER_ID)}))
    assert scoped_trace["delivery_consent"] is False
    assert scoped_trace["delivery_decisions"] == [allowed, withdrawn]
    assert action(client.post(path, headers=headers, json=allowed_body)) == allowed

    assert client.post(API + "/session/demo/company_developer").status_code == 200
    action(client.delete(SECURE + "/keys/" + courier["id"]), 204)
    assert client.post(path, headers=headers, json=allowed_body).status_code == 401


def test_source_export_and_erasure_wait_for_the_storefront(project_demo):
    client, services = project_demo
    with sessions("main").begin() as db:
        db.add(Checkout(
            id=uuid4(), company_id=COMPANY_ID, plan="startup", price_id="price_test",
            session_id="cs_test_source", started_at=datetime.now(UTC), current_payment=True,
            access_until=datetime.now(UTC) + timedelta(days=1),
        ))
    assume(client, "company_developer")
    key = action(client.post(SECURE + "/keys"), 201)["key"]
    headers = {"Authorization": "Bearer " + key}
    source = API + "/integration/sources/store"
    link = source + "/customers/" + SUBJECT
    action(client.put(link, headers=headers, json={"reference": "PM-0001", "initial_address": "Initial storefront address"}), 204)
    action(client.put(link, headers=headers, json={"reference": "PM-0001", "initial_address": "Later duplicate"}), 204)
    assert client.put(link, headers=headers, json={"reference": "different"}).status_code == 409
    assert client.put(source + "/customers/" + str(OTHER_SUBJECT_ID), headers=headers,
                      json={"reference": "PM-0002"}).status_code == 404

    trace_path = link + "/observation"
    assert client.get(trace_path).status_code == 401
    assert client.get(trace_path.replace("/store/", "/another-store/"), headers=headers).status_code == 404
    assert client.get(trace_path.replace(SUBJECT, str(OTHER_SUBJECT_ID)), headers=headers).status_code == 404
    assert action(client.get(trace_path, headers=headers))["events"][0]["action"] == "Storefront connection"
    review_trace = API + "/integration/review/" + SUBJECT + "/observation"
    assert client.get(review_trace).status_code == 403

    assume(client, "customer")
    requested = action(client.post(SECURE + "/exports"), 201)
    assert requested["state"] == "pending_review"
    assume(client, "compliance_officer")
    approval = SECURE + "/exports/" + requested["id"] + "/review"
    assert client.put(approval, json={"approve": True}).status_code == 409
    job, = action(client.get(source + "/jobs", headers=headers))
    assert job["kind"] == "export" and job["reference"] == "PM-0001"
    assert client.put(source + "/jobs/" + job["id"] + "/acknowledgment", headers=headers).status_code == 409
    package = {
        "profile": {"name": "Demo customer", "email": "customer@example.test", "city": "Dhaka", "address": None},
        "orders": [{"id": 12, "amount": 340, "ordered_on": "2026-01-12"}],
    }
    action(client.put(source + "/jobs/" + job["id"] + "/export", headers=headers, json=package), 204)
    action(client.put(approval, json={"approve": True}))
    assume(client, "customer")
    filename = SECURE + "/exports/" + requested["id"] + "/json"
    exported = action(client.get(filename))
    assert exported["storefront"] == package
    assert exported["profile"]["address"] == "Initial storefront address"
    action(client.put(CATALOG + "/permissions/home_delivery", json={"granted": True}))
    assert client.get(filename).status_code == 409
    trace = action(client.get(trace_path, headers=headers))
    assert trace["delivery_consent"] is True
    assert any(row["status"] == "Granted" and row["reference"].startswith("Receipt ") for row in trace["events"])
    assert "customer@example.test" not in str(trace)

    erasure = action(client.post(STORAGE + "/erasures"), 201)
    path = STORAGE + "/erasures/" + erasure["id"]
    assume(client, "compliance_officer")
    held = action(client.post(path + "/approve", json={
        "hold_reference": "Proceeding example",
        "hold_review_on": (datetime.now(UTC).date() + timedelta(days=7)).isoformat(),
        "defer_for_proceeding": True,
    }))
    assert held["status"] == "proceeding_hold"
    assert action(client.get(review_trace))["account"] == "frozen"
    assert not action(client.get(STORAGE + "/erasures", params={"subject_id": str(OTHER_SUBJECT_ID)}))
    assert not execute_erasure(UUID(erasure["id"]), services)
    action(client.post(path + "/release-proceeding"), 204)
    assert execute_erasure(UUID(erasure["id"]), services)
    work_retention(services)
    report = action(client.get(STORAGE + "/erasures"))[0]
    assert report["status"] == "awaiting_partners" and report["source_pending"]
    job, = action(client.get(source + "/jobs", headers=headers))
    assert job["kind"] == "erase"
    ack = source + "/jobs/" + job["id"] + "/acknowledgment"
    action(client.put(ack, headers=headers), 204)
    action(client.put(ack, headers=headers), 204)
    assert action(client.get(source + "/jobs", headers=headers)) == []
    assert not action(client.get(STORAGE + "/erasures"))[0]["source_pending"]
    trace = action(client.get(trace_path, headers=headers))
    assert trace["account"] == "erased"
    assert trace["source_reference"] is None
    assert trace["delivery_consent"] is None and trace["backup"] is None
    assert {row["action"] for row in trace["events"]} <= {"Erasure", "Source erasure", "Receiving copy erasure"}


def test_reviewed_policy_scoped_key_and_chunked_export(project_demo):
    from app.core.models import Subject
    from app.features.catalog_consent.models import Finding
    from app.features.storage_retention.services import anchor_receipts

    client, _ = project_demo
    with sessions("main").begin() as db:
        db.add(Checkout(id=uuid4(), company_id=COMPANY_ID, plan="startup",
                        price_id="price_helper_local_fixture", session_id="cs_test_policy_regression",
                        started_at=datetime.now(UTC), access_until=datetime.now(UTC) + timedelta(days=1),
                        current_payment=True))
        finding = Finding(id=uuid4(), company_id=COMPANY_ID, source="public.profile", column_label="national_id",
                          column_type="String", indicators=["nid_candidate"], suggested_category="Restricted")
        db.add(finding)
        db.add(Finding(id=uuid4(), company_id=COMPANY_ID, source="public.profile", column_label="address",
                       column_type="String", indicators=["contact_column"], suggested_category="Confidential",
                       reviewed_category="Restricted"))
        finding_id = str(finding.id)
    assume(client, "compliance_officer")
    action(client.put(CATALOG + "/findings/" + finding_id, json={
        "category": "Restricted", "token_purpose": "identity_check",
    }))
    assume(client, "company_developer")
    key = action(client.post(SECURE + "/keys", json={"vault_purposes": []}), 201)["key"]
    headers = {"Authorization": "Bearer " + key}
    source = API + "/integration/sources/shop"
    linked = source + "/customers/" + SUBJECT
    action(client.put(linked, headers=headers, json={"reference": "PM-0001"}), 204)
    payload = {"label": "Protected company profile", "table": "public.profile",
               "write_revision": 0, "values": {"national_id": "1000000042", "address": "Current synthetic address", "ignored": "demo"}}
    path = linked + "/protected-record"
    created = action(client.put(path, headers=headers, json=payload))
    assert created["version"] == 1 and created["field_names"] == ["address", "national_id"]
    assert action(client.put(path, headers=headers, json=payload))["version"] == 1
    current = {**payload, "write_revision": 2}
    assert action(client.put(path, headers=headers, json=current))["version"] == 1
    stale = {**payload, "write_revision": 1, "values": {"national_id": "9999999999"}}
    assert action(client.put(path, headers=headers, json=stale))["version"] == 1
    assert sync_due() >= 1
    assert action(client.get(STORAGE + "/records/" + created["id"], headers=headers))["status"] == "synced"
    with sessions("main")() as db:
        token = db.get(LinkedRecord, UUID(created["id"])).values["national_id"]["value"]
        assert db.get(Subject, SUBJECT_ID).address == "Current synthetic address"
    assert token.startswith("tkn_") and token != "1000000042"
    assume(client, "customer")
    notice = action(client.get(CATALOG + "/notices/identity_check"))
    assert client.put(CATALOG + "/permissions/identity_check", json={
        "granted": True, "language": "bn", "notice_version": "stale",
    }).status_code == 409
    action(client.put(CATALOG + "/permissions/identity_check", json={
        "granted": True, "language": "bn", "notice_version": notice["version"],
    }))
    assert client.post(SECURE + "/vault/" + created["id"] + "/resolve", headers=headers, json={
        "purpose": "identity_check", "token": token,
    }).status_code == 403
    anchor_receipts()
    requested = action(client.post(SECURE + "/exports"), 201)
    job, = action(client.get(source + "/jobs", headers=headers))
    page = source + "/jobs/" + job["id"] + "/export/pages/"
    orders = [{"id": i, "amount": 100, "ordered_on": "2026-04-01"} for i in range(1, 502)]
    batch = {"snapshot": "a" * 64, "page_count": 2}
    last = {**batch, "orders": orders[500:]}
    assert client.put(page + "1", headers=headers, json=last).status_code == 409
    page_zero = {**batch, "profile": {"name": "Demo Customer", "city": "Dhaka", "email": "a@example.test"}, "orders": orders[:500]}
    action(client.put(page + "0", headers=headers, json=page_zero), 204)
    action(client.put(page + "0", headers=headers, json=page_zero), 204)
    action(client.put(page + "1", headers=headers, json=last), 204)
    assume(client, "compliance_officer")
    assert action(client.get(STORAGE + "/receipts/verification"))["anchored_through"] == 1
    receipt, = action(client.get(STORAGE + "/receipts"))
    assert receipt["notice_language"] == "bn"
    action(client.put(SECURE + "/exports/" + requested["id"] + "/review", json={"approve": True}))
    assume(client, "customer")
    result = action(client.get(SECURE + "/exports/" + requested["id"] + "/json"))
    assert result["storefront"]["orders"] == orders

    abandoned = action(client.post(SECURE + "/exports"), 201)
    pending, = action(client.get(source + "/jobs", headers=headers))
    cancelled_page = source + "/jobs/" + pending["id"] + "/export/pages/"
    action(client.put(cancelled_page + "0", headers=headers, json=page_zero), 204)
    assume(client, "compliance_officer")
    action(client.put(SECURE + "/exports/" + abandoned["id"] + "/review", json={"approve": False}))
    action(client.put(cancelled_page + "1", headers=headers, json=last), 204)
    assume(client, "customer")
    replacement = action(client.post(SECURE + "/exports"), 201)
    next_job, = action(client.get(source + "/jobs", headers=headers))
    assert next_job["action_id"] == replacement["id"]


def test_notice_and_record_scoped_retention(project_demo):
    client, services = project_demo
    assume(client, "customer")
    correction = action(client.post(PARTNERS + "/corrections", data={
        "field": "address", "value": "Proposed Dhaka address", "document_kind": "passport",
    }, files=evidence()), 201)
    assume(client, "compliance_officer")
    action(client.put(PARTNERS + "/corrections/" + correction["id"] + "/decision",
                      json={"approve": False, "refusal_reason": "Synthetic address was unverified."}))
    record = action(client.post(STORAGE + "/records", json={
        "label": "Record for proceeding", "subject_id": SUBJECT,
        "fields": {"address": {"kind": "restricted", "value": "Synthetic address"}},
    }), 201)
    assume(client, "customer")
    notice, = action(client.get(PARTNERS + "/customer-notices"))
    assert notice["correction_id"] == correction["id"] and notice["read_at"] is None
    action(client.put(PARTNERS + "/customer-notices/" + notice["id"] + "/read"), 204)
    assert action(client.get(PARTNERS + "/customer-notices"))[0]["read_at"]
    action(client.put(CATALOG + "/disputes/" + correction["id"], json={"notify_authority": True}))
    erasure = action(client.post(STORAGE + "/erasures"), 201)
    assume(client, "compliance_officer")
    assert action(client.get(CATALOG + "/disputes/" + correction["id"] + "/authority-packet"))["reporting_status"] == "Awaiting external submission"
    path = STORAGE + "/erasures/" + erasure["id"]
    rule = action(client.put(path + "/retention-exceptions", json={
        "record_id": record["id"], "basis": "Proceeding in the synthetic example",
        "proceeding": "D-012", "review_on": (datetime.now(UTC).date() + timedelta(days=4)).isoformat(),
    }))
    action(client.post(path + "/approve", json={}))
    assert execute_erasure(UUID(erasure["id"]), services)
    assert action(client.get(path + "/retention-exceptions"))[0]["archived"]
    action(client.delete(path + "/retention-exceptions/" + rule["id"]), 204)
    work_retention(services)
    after = action(client.get(path + "/retention-exceptions"))[0]
    assert not after["archived"] and after["purged_at"] and after["released_at"]


def test_staff_export_and_incident_lifecycle(project_demo):
    client, _ = project_demo
    with sessions("main").begin() as db:
        db.add(Checkout(
            id=uuid4(), company_id=COMPANY_ID, plan="startup", price_id="price_test",
            session_id="cs_test_staff", started_at=datetime.now(UTC), current_payment=True,
            access_until=datetime.now(UTC) + timedelta(days=1),
        ))
    assume(client, "company_developer")
    general = action(client.post(SECURE + "/keys"), 201)["key"]
    scope = {"source": "store", "partner_id": str(DEMO_PARTNER_ID), "limit": 1, "mask_name": True}
    key = action(client.post(SECURE + "/keys", json={"export_scope": scope}), 201)["key"]
    headers = {"Authorization": "Bearer " + key}
    link = API + "/integration/sources/store/customers/" + SUBJECT
    assert client.put(link, headers=headers, json={"reference": "A"}).status_code == 403
    action(client.put(link, headers={"Authorization": "Bearer " + general},
                      json={"reference": "A", "initial_address": "Dhaka"}), 204)
    path = API + "/protection"
    body = {"request_id": str(uuid4()), "source": "store", "destination": str(DEMO_PARTNER_ID),
            "purpose": "home_delivery", "fields": ["name", "address", "customer_reference"], "references": ["A"]}
    def submit(data):
        return action(client.post(path + "/exports", headers=headers, json=data))
    assume(client, "customer")
    action(client.put(CATALOG + "/permissions/home_delivery", json={"granted": False}))
    assert submit(body)["reason"] == "Missing delivery permission"
    action(client.put(CATALOG + "/permissions/home_delivery", json={"granted": True}))
    ok = {**body, "request_id": str(uuid4())}
    assert submit(ok)["allowed"] and submit(ok)["allowed"]
    assert client.get(path + "/reviews").status_code == 403
    assume(client, "partner_vendor")
    delivery, = action(client.get(PARTNERS + "/disclosures"))
    assert delivery["shared_fields"]["name"] == "D***"
    assert submit({**body, "request_id": str(uuid4()), "references": ["A", "B"]})["reason"] == "Record limit exceeded"
    assert submit({**body, "request_id": str(uuid4()), "fields": ["national_id"]})["reason"] == "Fields outside delivery policy"
    assert submit({**body, "request_id": str(uuid4()), "source": "other"})["reason"] == "Source or purpose outside key scope"
    bad = {**body, "request_id": str(uuid4()), "destination": "external", "fields": ["national_id"]}
    assert submit(bad) == submit(bad)
    assert client.post(path + "/exports", headers=headers, json={**bad, "references": ["B"]}).status_code == 409
    assert len(action(client.get(PARTNERS + "/disclosures"))) == 1
    case = path + "/reviews/" + bad["request_id"]
    assert client.post(case, json={"action": "revoke"}).status_code == 403
    assume(client, "compliance_officer")
    rows = action(client.get(path + "/reviews", params={"request_id": bad["request_id"]}))["rows"]
    assert len(rows) == 1 and rows[0]["decision"]["released"] == "no"
    for category, designation, caps, needs_review in [
        ("unknown", "unknown", {}, True), ("rights", "unknown", {}, True),
        ("rights", "ordinary", {"32": 2500000}, False),
        ("safeguards", "unknown", {"33": 2500000}, False),
        ("both", "significant", {"32": 5000000, "33": 2500000}, False),
    ]:
        assessment = action(client.post(case, json={
            "action": "assess", "category": category, "designation": designation,
        }))["assessment"]
        assert assessment["caps_bdt"] == caps and assessment["review_needed"] is needs_review
        assert not assessment["repeat_review"]
    action(client.post(case, json={"action": "revoke"}))
    assert client.post(path + "/exports", headers=headers, json=bad).status_code == 401
    action(client.post(case, json={"action": "close"}))
    assume(client, "customer")
    correction = action(client.post(PARTNERS + "/corrections", data={
        "field": "name", "value": "Updated name", "document_kind": "passport",
    }, files=evidence()), 201)
    assume(client, "compliance_officer")
    action(client.put(PARTNERS + "/corrections/" + correction["id"] + "/decision", json={"approve": True}))
    assume(client, "partner_vendor")
    notice, = action(client.get(PARTNERS + "/notices"))
    assert notice["corrected_value"] == "U***"
    assume(client, "customer")
    action(client.put(CATALOG + "/permissions/home_delivery", json={"granted": False}))
    assume(client, "partner_vendor")
    assert action(client.get(PARTNERS + "/notices"))[0]["corrected_value"] is None
    assume(client, "compliance_officer")
    report = action(client.post(path + "/reports", json={
        "request_id": str(uuid4()), "nature": "Unauthorized access", "fields": ["phone"],
        "released": "unknown", "occurred_at": datetime.now(UTC).isoformat(), "partner_id": str(DEMO_PARTNER_ID),
    }))
    case = path + "/reviews/" + report["id"]
    repeat = action(client.post(case, json={"action": "assess", "category": "rights"}))["assessment"]
    assert repeat["repeat_review"] and not repeat["reported_repeat"]
    action(client.post(case, json={"action": "pause"}))
    action(client.post(case, json={"action": "draft", "nature": "Unauthorized access",
                                   "mitigation": "Access suspended", "affected": 8}))
    filed = action(client.post(case, json={"action": "file", "reference": "AUTH-99"}))
    assert filed["status"] == "filed" and filed["notice"]["estimated_people"] == 8
    assert filed["notice"]["filing_reference"] == "AUTH-99"


def test_gateway_policy_evidence_outage_and_denial_threshold(project_demo, monkeypatch, caplog):
    from app.features.partner_corrections import router as partners
    from app.features.storage_retention.services import StorageUnavailable

    client, _ = project_demo
    with sessions("main").begin() as db:
        db.add(Checkout(
            id=uuid4(), company_id=COMPANY_ID, plan="startup", price_id="price_test",
            session_id="cs_test_gateway", started_at=datetime.now(UTC), current_payment=True,
            access_until=datetime.now(UTC) + timedelta(days=1),
        ))
    assume(client, "company_developer")
    general = action(client.post(SECURE + "/keys"), 201)["key"]
    link = API + "/integration/sources/store/customers/" + SUBJECT
    action(client.put(link, headers={"Authorization": "Bearer " + general},
                      json={"reference": "SENSITIVE-REF", "initial_address": "PRIVATE-ADDRESS"}), 204)

    def issue(mode):
        return action(client.post(SECURE + "/keys", json={"export_scope": {
            "source": "store", "mode": mode, "limit": 1, "partner_id": str(DEMO_PARTNER_ID),
        }}), 201)

    courier, sms, staff = [issue(mode) for mode in ("courier", "sms", "staff")]
    path = PARTNERS + f"/partners/{DEMO_PARTNER_ID}/disclosures"
    gateway = API + "/protection"

    def send(key, payload, endpoint=path):
        return client.post(endpoint, headers={"Authorization": "Bearer " + key["key"]}, json=payload)

    assume(client, "compliance_officer")
    for _ in range(2):
        action(client.post(gateway + "/reports", json={
            "request_id": str(uuid4()), "nature": "Unauthorized access", "fields": ["phone"],
            "released": "no", "occurred_at": datetime.now(UTC).isoformat(), "service_id": courier["id"],
        }))
    body = {"subject_id": SUBJECT, "purpose": "home_delivery"}
    for index in range(3):
        attempt = {**body, "request_id": str(uuid4())}
        assert action(send(courier, attempt)) == action(send(courier, attempt))
        case, = action(client.get(gateway + "/reviews", params={"request_id": attempt["request_id"]}))["rows"]
        assert case["status"] == ("blocked" if index < 2 else "open")
    export = {"request_id": attempt["request_id"], "purpose": "home_delivery", "source": "store",
              "fields": ["name", "address", "customer_reference"], "references": ["SENSITIVE-REF"],
              "destination": str(DEMO_PARTNER_ID)}
    assert send(staff, export, gateway + "/exports").status_code == 409
    assume(client, "customer")
    for purpose in ("home_delivery", "promo_sms"):
        action(client.put(CATALOG + "/permissions/" + purpose, json={"granted": True}))
    message = action(send(sms, {**body, "request_id": str(uuid4()), "purpose": "promo_sms"}))
    assert message["allowed"] and message["reason"] == "approved"
    assert set(message["evidence"]["fields"]) <= {"customer_reference", "phone"}

    def offline(*args, **kwargs):
        raise StorageUnavailable("Synthetic outage")

    with monkeypatch.context() as patch:
        patch.setattr(partners, "seal_payload", offline)
        failure = action(send(courier, {**body, "request_id": str(uuid4())}))
        assert not failure["allowed"] and failure["reason"] == "storage_unavailable"
        failed_export = action(send(staff, {**export, "request_id": str(uuid4())}, gateway + "/exports"))
        assert not failed_export["allowed"] and failed_export["released"] == "no"
    assume(client, "partner_vendor")
    copies = action(client.get(PARTNERS + "/disclosures"))
    assert [row["purpose"] for row in copies] == ["promo_sms"]
    assume(client, "compliance_officer")
    feed = action(client.get(gateway + "/reviews"))
    assert feed["routes"][0]["modes"] == ["courier", "sms", "staff"]
    for private in ("SENSITIVE-REF", "PRIVATE-ADDRESS", general, courier["key"]):
        assert private not in json.dumps(feed) and private not in caplog.text


def test_gateway_rechecks_pending_withdrawal_and_suspension(project_demo):
    """A committed withdrawal or partner pause wins over a waiting release."""
    from threading import Event

    from sqlalchemy import event

    from app.core.models import Subject
    from app.features.catalog_consent.models import Consent
    from app.features.partner_corrections.models import Partner

    client, _ = project_demo
    with sessions("main").begin() as db:
        db.add(Checkout(
            id=uuid4(), company_id=COMPANY_ID, plan="startup", price_id="price_test",
            session_id="cs_test_ordering", started_at=datetime.now(UTC), current_payment=True,
            access_until=datetime.now(UTC) + timedelta(days=1),
        ))
    assume(client, "company_developer")
    general = action(client.post(SECURE + "/keys"), 201)["key"]
    action(client.put(API + "/integration/sources/store/customers/" + SUBJECT,
                      headers={"Authorization": "Bearer " + general}, json={"reference": "WAIT"}), 204)
    key = action(client.post(SECURE + "/keys", json={"export_scope": {
        "source": "store", "mode": "courier", "limit": 1, "partner_id": str(DEMO_PARTNER_ID),
    }}), 201)["key"]
    assume(client, "customer")

    def deliver():
        return action(client.post(PARTNERS + f"/partners/{DEMO_PARTNER_ID}/disclosures",
                                  headers={"Authorization": "Bearer " + key},
                                  json={"request_id": str(uuid4()), "subject_id": SUBJECT, "purpose": "home_delivery"}))

    for model, identity, expected in [(Subject, SUBJECT_ID, "consent_missing"),
                                      (Partner, DEMO_PARTNER_ID, "partner_paused")]:
        action(client.put(CATALOG + "/permissions/home_delivery", json={"granted": True}))
        waiting = Event()

        def on_statement(conn, cursor, statement, parameters, context, executemany):
            if "FOR UPDATE" in statement and model.__tablename__ in statement:
                waiting.set()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with sessions("main").begin() as db:
                locked = db.get(model, identity, with_for_update=True)
                if model is Subject:
                    db.get(Consent, (COMPANY_ID, SUBJECT_ID, "home_delivery")).granted = False
                else:
                    locked.state = "paused"
                db.flush()
                engine = db.get_bind()
                event.listen(engine, "before_cursor_execute", on_statement)
                try:
                    result = pool.submit(deliver)
                    assert waiting.wait(5) and not result.done()
                finally:
                    event.remove(engine, "before_cursor_execute", on_statement)
            assert result.result(timeout=5)["reason"] == expected
    assume(client, "compliance_officer")
    assert action(client.get(PARTNERS + "/disclosures")) == []


def test_shared_inbox_has_distinct_logins(project_demo):
    client, _ = project_demo
    inbox = "shared@example.test"
    base = {"email": inbox, "phone": "+8801700000042", "name": "Demo User"}
    customer = {"username": str(uuid4()), "password": "customer-password"}
    company = {"username": str(uuid4()), "password": "company-password"}
    signup = API + "/session/register"
    login = API + "/session/login"
    profile = {**base, **customer, "kind": "customer", "nid": "1234567890"}
    action(client.post(signup, json=profile), 201)
    action(client.post(signup, json={
        **base, **company, "kind": "company", "trade_license": "ABC123", "registration_number": "123",
    }), 201)
    duplicate = {**profile, "email": "other@example.test", "username": customer["username"].upper()}
    assert client.post(signup, json=duplicate).status_code == 409
    assert client.post(login, json={"email": inbox, "password": customer["password"]}).status_code == 422
    assert client.post(login, json={**company, "password": customer["password"]}).status_code == 401
    for auth, role in [(customer, "customer"), (company, "company_developer")]:
        challenge = action(client.post(login, json={**auth, "username": auth["username"].upper()}))
        actor = action(client.post(API + "/session/verify", json={
            "challenge": challenge["challenge"], "code": challenge["demo_code"],
        }))
        assert actor["role"] == role
        if role == "company_developer":
            with sessions("main")() as db:
                assert db.get(CompanyApplication, UUID(actor["company_id"])).officer_email == inbox
