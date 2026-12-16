"""Use real FastAPI, database and Redis paths with provider HTTP calls replaced."""
import json
import re
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.contracts import Category, ScanFinding
from app.core.db import sessions
from app.core.demo import COMPANY_ID, DEMO_PARTNER_ID, SUBJECT_ID
from app.features.integration.destinations import destination_denial
from app.features.partner_corrections.models import Checkout, Notice

API = "/api/v1"
project = "https://abcdefghijklmnopqrst.supabase.co"
public_test_key = "sb_publishable_local_test_only"
tag = "1ad75521a8f273b12a5073d347641592ba7645f489d7cfb8dc216119966b85c9"


def configure(monkeypatch, **values):
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    settings.cache_clear()


def enable_list(monkeypatch):
    configure(monkeypatch, DATAGHOR_SUPABASE_DESTINATIONS="true",
              DATAGHOR_SUPABASE_URL=project, DATAGHOR_SUPABASE_PUBLISHABLE_KEY=public_test_key)


def test_reject_incomplete_or_privileged_provider_settings(monkeypatch):
    monkeypatch.setenv("DATAGHOR_SUPABASE_DESTINATIONS", "true")
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv("DATAGHOR_SUPABASE_URL", project)
    monkeypatch.setenv("DATAGHOR_SUPABASE_PUBLISHABLE_KEY", "wrong-key-type")
    with pytest.raises(ValidationError) as exc:
        Settings()
    assert "wrong-key-type" not in str(exc.value)
    monkeypatch.setenv("DATAGHOR_SUPABASE_PUBLISHABLE_KEY", public_test_key)
    monkeypatch.setenv("DATAGHOR_SUPABASE_URL", project + ".invalid")
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv("DATAGHOR_SUPABASE_URL", project)
    monkeypatch.setenv("DATAGHOR_RESEND_DEMO_RECIPIENT", "helper@example.test")
    with pytest.raises(ValidationError):
        Settings()


def test_demo_email_challenge_is_private_single_use_and_opt_in(project_demo, monkeypatch, caplog):
    client, _ = project_demo
    email = str(uuid4()) + "@example.com"
    configure(monkeypatch, RESEND_API_KEY="test-only", DATAGHOR_RESEND_FROM="login@example.com",
              DATAGHOR_RESEND_DEMO_RECIPIENT=email)
    sent = []

    def send(url, *, headers, json, timeout, follow_redirects):
        assert url == "https://api.resend.com/emails"
        assert headers["Authorization"] == "Bearer test-only" and not follow_redirects
        assert json["to"] == [email] and json["from"] == "login@example.com"
        assert set(json) == {"to", "from", "subject", "text"}
        sent.append(json)
        return httpx.Response(200, json={"id": str(uuid4())}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", send)

    def register(address):
        auth = {"email": address, "password": "demo-only-pass"}
        result = client.post(API + "/session/register", json={
            "kind": "customer", "name": "Demo Customer", "nid": "1234567890",
            "phone": "+8801700000042", **auth,
        })
        assert result.status_code == 201
        return auth

    helper = register(str(uuid4()) + "@example.test")
    assert client.post(API + "/session/login", json=helper).json()["demo_code"]
    assert sent == []
    auth = register(email)
    challenge = client.post(API + "/session/login", json=auth).json()
    assert challenge["delivery"] == "email" and challenge["demo_code"] is None
    code = re.search(r"\b\d{6}\b", sent[0]["text"]).group()
    assert code not in caplog.text and email not in caplog.text
    body = {"challenge": challenge["challenge"], "code": code}
    assert client.post(API + "/session/verify", json=body).status_code == 200
    assert client.post(API + "/session/verify", json=body).status_code == 401

    for status in (200, 302, 403):
        def reject(url, **kwargs):
            return httpx.Response(status, json={"message": "private"}, request=httpx.Request("POST", url))
        monkeypatch.setattr(httpx, "post", reject)
        result = client.post(API + "/session/login", json=auth)
        assert result.status_code == 503 and "private" not in result.text and "demo_code" not in result.text


def test_openrouter_uses_only_approved_indicators_and_falls_back(project_demo, monkeypatch):
    client, services = project_demo
    configure(monkeypatch, OPENROUTER_API_KEY="local-only")
    finding = ScanFinding(id=uuid4(), company_id=COMPANY_ID, column_label="private-label",
                          column_type="text", indicators=("nid_candidate", "private-data"),
                          suggested_category=Category.RESTRICTED)
    monkeypatch.setattr(services.catalog_consent, "read_scan_finding", lambda *_: finding)
    client.post(API + "/session/demo/compliance_officer")
    url = API + "/partner-corrections/findings/" + str(finding.id) + "/explain"

    def answer(url, **params):
        assert url == "https://openrouter.ai/api/v1/chat/completions"
        body = json.dumps(params["json"])
        assert "nid_candidate" in body and "Bangla" in body
        assert "private-" not in body and str(COMPANY_ID) not in body and str(finding.id) not in body
        text = json.dumps({"category": "Restricted", "explanation": "Test explanation only"})
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", answer)
    assert client.post(url, json={"language": "bn"}).json()["source"] == "OpenRouter"

    def offline(*args, **kwargs):
        raise httpx.ReadTimeout("offline")

    monkeypatch.setattr(httpx, "post", offline)
    assert client.post(url, json={"language": "bn"}).json()["source"] == "Rules"


def test_supabase_rejects_unexpected_replies(monkeypatch):
    enable_list(monkeypatch)
    for response in [httpx.Response(401), httpx.Response(200, text="not JSON"),
                     httpx.Response(200, json=[{"destination_tag": "different"}])]:
        monkeypatch.setattr(httpx, "get", lambda *a, **k: response)
        assert destination_denial(COMPANY_ID, DEMO_PARTNER_ID) == "destination_check_unavailable"


def test_destination_policy_checks_and_replay(project_demo, monkeypatch):
    client, _ = project_demo
    enable_list(monkeypatch)
    with sessions("main").begin() as db:
        db.add(Checkout(id=uuid4(), company_id=COMPANY_ID, plan="startup", price_id="price_demo",
                        session_id="cs_demo_registry", started_at=datetime.now(UTC), current_payment=True,
                        access_until=datetime.now(UTC) + timedelta(days=1)))
    client.post(API + "/session/demo/company_developer")

    def key(mode=None):
        data = {"export_scope": {"mode": mode, "source": "store", "limit": 1,
                                 "partner_id": str(DEMO_PARTNER_ID)}} if mode else {}
        token = client.post(API + "/secure-access/keys", json=data).json()["key"]
        return {"Authorization": "Bearer " + token}

    link = API + "/integration/sources/store/customers/" + str(SUBJECT_ID)
    assert client.put(link, headers=key(), json={"reference": "cust-ref", "initial_address": "Dhaka"}).status_code == 204
    calls = []
    policy = "approved"

    def read(url, *, headers, params, timeout, follow_redirects):
        assert url == project + "/rest/v1/dataghor_destinations"
        assert headers["apikey"] == public_test_key and "Authorization" not in headers
        assert params == {"select": "destination_tag", "destination_tag": "eq." + tag, "enabled": "is.true"}
        assert timeout <= 2 and not follow_redirects
        calls.append(tag)
        if policy == "outage":
            raise httpx.ReadTimeout("outage")
        return httpx.Response(200, json=[{"destination_tag": tag}] if policy == "approved" else [])

    monkeypatch.setattr(httpx, "get", read)
    keys = {m: key(m) for m in ("staff", "sms", "courier")}
    client.post(API + "/session/demo/customer")
    for mode in keys:
        purpose = "promo_sms" if mode == "sms" else "home_delivery"
        path = API + "/partner-corrections/partners/" + str(DEMO_PARTNER_ID) + "/disclosures"
        common = {"purpose": purpose, "subject_id": str(SUBJECT_ID)}
        if mode == "staff":
            path = API + "/protection/exports"
            common = {"purpose": purpose, "destination": str(DEMO_PARTNER_ID), "source": "store",
                      "fields": ["customer_reference", "name", "address"], "references": ["cust-ref"]}

        def submit(identity):
            res = client.post(path, headers=keys[mode], json={**common, "request_id": identity})
            assert res.status_code == 200
            return res.json()

        permission = API + "/catalog-consent/permissions/" + purpose
        assert client.put(permission, json={"granted": False}).is_success
        initial = len(calls)
        assert not submit(str(uuid4()))["allowed"] and len(calls) == initial
        assert client.put(permission, json={"granted": True}).is_success
        first = str(uuid4())
        policy = "approved"
        assert submit(first)["allowed"]
        policy = "removed"
        assert submit(first)["allowed"] and len(calls) == initial + 1
        blocked = submit(str(uuid4()))
        assert not blocked["allowed"] and "not approved" in blocked["reason"].replace("_", " ").lower()
        policy = "outage"
        failed = submit(str(uuid4()))
        assert not failed["allowed"] and "unavailable" in failed["reason"].lower()
        assert len(calls) == initial + 3
    client.post(API + "/session/demo/partner_vendor")
    inbox = API + "/partner-corrections/disclosures"
    assert client.get(inbox).status_code == 503
    policy = "removed"
    assert client.get(inbox).status_code == 403
    policy = "approved"
    assert len(client.get(inbox).json()) == 3


def test_pending_corrections_wait_but_deletion_notices_still_flow(project_demo, monkeypatch):
    client, _ = project_demo
    enable_list(monkeypatch)
    client.post(API + "/session/demo/partner_vendor")
    with sessions("main").begin() as db:
        for kind in ("correction", "deletion"):
            db.add(Notice(action_id=uuid4(), company_id=COMPANY_ID, subject_id=SUBJECT_ID,
                          partner_id=DEMO_PARTNER_ID, action_type=kind, delivered_at=datetime.now(UTC)))
    url = API + "/partner-corrections/notices?pending=true"
    for response in [httpx.Response(503), httpx.Response(200, json=[])]:
        monkeypatch.setattr(httpx, "get", lambda *a, **k: response)
        assert [row["action_type"] for row in client.get(url).json()] == ["deletion"]
    approved = httpx.Response(200, json=[{"destination_tag": tag}])
    monkeypatch.setattr(httpx, "get", lambda *a, **k: approved)
    assert {row["action_type"] for row in client.get(url).json()} == {"correction", "deletion"}
