"""Real gateway and isolated PostgreSQL, with only external mail replaced."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.db import sessions
from app.core.demo import COMPANY_ID, DEMO_PARTNER_ID, OTHER_COMPANY_ID
from app.features.export_alerts import ExportAlert, channel_for, deliver_export_alert
from app.features.partner_corrections.models import Checkout
from app.features.secure_access.models import ApiKey

API = "/api/v1"
PATH = API + "/protection"


@pytest.fixture
def staff(project_demo, monkeypatch):
    client, _ = project_demo
    monkeypatch.setenv("DATAGHOR_ALERT_CHANNEL", "resend")
    monkeypatch.setenv("DATAGHOR_ALERT_FROM", "alert@example.org")
    monkeypatch.setenv("DATAGHOR_ALERT_TO", "admin@example.org")
    monkeypatch.setenv("DATAGHOR_ALERT_RESEND_KEY", "test-only")
    settings.cache_clear()
    with sessions("main").begin() as db:
        db.add(Checkout(
            id=uuid4(), company_id=COMPANY_ID, plan="startup", price_id="price_test",
            session_id="cs_alert", started_at=datetime.now(UTC), current_payment=True,
            access_until=datetime.now(UTC) + timedelta(days=1),
        ))
    assert client.post(API + "/session/demo/company_developer").status_code == 200

    def issue(mode="staff"):
        scope = {"mode": mode, "source": "store", "partner_id": str(DEMO_PARTNER_ID), "limit": 1}
        return client.post(API + "/secure-access/keys", json={"export_scope": scope}).json()["key"]

    def send(key, **extra):
        data = {"request_id": str(uuid4()), "source": "store", "destination": "external",
                "purpose": "home_delivery", "fields": ["national_id", "phone"],
                "references": ["PRIVATE-A", "PRIVATE-B"], **extra}
        return client.post(PATH + "/exports", headers={"Authorization": "Bearer " + key}, json=data)

    return client, issue, send


def test_four_distinct_blocks_pause_only_staff_and_queue_one_email(staff, monkeypatch):
    client, issue, send = staff
    key, sibling, courier = issue(), issue(), issue("courier")
    assert channel_for(OTHER_COMPANY_ID) == "disabled"
    for _ in range(4):
        assert "bulk_attempt" not in send(key, references=["ONE"]).json()
        assert send(courier).status_code == 403
    first = send(key).json()
    assert first["bulk_attempt"] == 1
    assert send(key, request_id=first["request_id"]).json() == first
    assert send(key, request_id=first["request_id"], fields=["phone"]).status_code == 409
    assert send(sibling).json()["bulk_attempt"] == 1
    assert send(key).json()["bulk_attempt"] == 2
    with sessions("main")() as db:
        assert not db.scalar(select(ExportAlert))
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(send, [key] * 3))
    assert sorted(r.status_code for r in responses) == [200, 200, 401]
    third, fourth = sorted([r.json() for r in responses if r.is_success], key=lambda b: b["bulk_attempt"])
    assert third["bulk_attempt"] == 3 and not third["staff_key_paused"]
    assert fourth["bulk_attempt"] == 4 and fourth["staff_key_paused"]
    assert fourth["released"] == "no" and not fourth["allowed"]
    assert send(key).status_code == 401 and send(sibling).json()["bulk_attempt"] == 2
    assert send(courier).status_code == 403

    def review():
        return client.get(PATH + "/reviews", params={"request_id": fourth["request_id"]}).json()["rows"][0]

    assert review()["alert"]["status"] == "pending"
    with sessions("main")() as db:
        job, = db.scalars(select(ExportAlert)).all()
        assert job.request_id == UUID(fourth["request_id"]) and db.get(ApiKey, job.key_id).paused_case_id == job.request_id
    calls = []

    def post(url, *, headers, json, timeout):
        assert url == "https://api.resend.com/emails"
        assert headers["Authorization"] == "Bearer test-only"
        assert json["to"] == ["admin@example.org"] and json["from"] == "alert@example.org"
        assert fourth["request_id"] in json["text"] and "PRIVATE-A" not in str(json) and key not in str(json)
        assert ">Reactivate key</a>" in json["html"] and "#protection&amp;restore=" in json["html"]
        calls.append((headers["Idempotency-Key"], json))
        if len(calls) == 1:
            raise httpx.ReadTimeout("connection lost")
        return httpx.Response(200, json={"id": "test-receipt"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    deliver_export_alert()
    assert review()["alert"] == {"status": "pending", "attempts": 1, "accepted_at": None}
    assert send(key).status_code == 401
    with sessions("main").begin() as db:
        db.get(ExportAlert, (job.key_id, job.request_id)).due_at = datetime.now(UTC)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: deliver_export_alert(), range(2)))
    assert len(calls) == 2 and calls[0] == calls[1]
    assert review()["alert"]["status"] == "accepted" and review()["alert"]["accepted_at"]


@pytest.mark.parametrize("change_channel", [True, False])
def test_email_failure_never_restores_key_or_forwards_old_demo_mail(staff, monkeypatch, change_channel):
    _, issue, send = staff
    key = issue()
    if change_channel:
        monkeypatch.setenv("DATAGHOR_ALERT_CHANNEL", "local")
        settings.cache_clear()
    for _ in range(4):
        send(key)
    monkeypatch.setenv("DATAGHOR_ALERT_CHANNEL", "resend")
    settings.cache_clear()
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(httpx, "post", fail)
    for _ in range(5):
        with sessions("main").begin() as db:
            db.scalar(select(ExportAlert)).due_at = datetime.now(UTC)
        deliver_export_alert()
    with sessions("main")() as db:
        assert db.scalar(select(ExportAlert)).status == ("disabled" if change_channel else "failed")
    assert len(calls) == (0 if change_channel else 4)
    if change_channel:
        with sessions("main").begin() as db:
            job = db.scalar(select(ExportAlert))
            job.due_at = datetime.now(UTC) - timedelta(minutes=2)
            request_id, old_mail = job.request_id, job.mail_id
        assert staff[0].post(f"{PATH}/reviews/{request_id}/resend").status_code == 200
        with sessions("main")() as db:
            queued = db.scalar(select(ExportAlert))
            assert queued.channel == "resend" and queued.status == "pending" and queued.mail_id != old_mail
    assert send(key).status_code == 401


def test_admin_restores_one_pause_and_later_pauses_require_fresh_cases(staff, monkeypatch):
    client, issue, send = staff
    key = issue()
    first_round = [send(key).json() for _ in range(4)]
    paused = first_round[-1]
    route = PATH + "/reviews/" + paused["request_id"] + "/reactivate"
    assert client.get(route).status_code == 405
    assert send(key).status_code == 401
    assert client.post(route, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    for role in ["compliance_officer", "customer", "partner_vendor"]:
        assert client.post(API + "/session/demo/" + role).status_code == 200
        assert client.post(route).status_code == 403
    assert send(key).status_code == 401
    client.post(API + "/session/demo/company_developer")
    assert client.post(route.replace(paused["request_id"], first_round[0]["request_id"])).status_code == 404
    mails = {}

    def post(url, *, headers, json, timeout):
        mails[headers["Idempotency-Key"]] = json["text"]
        return httpx.Response(200, json={"id": "sent"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    assert client.post(route).status_code == 403
    deliver_export_alert()
    old = next(iter(mails.values())).split("&restore=")[1].split()[0]
    assert client.post(route, json={}).status_code == 422
    assert client.post(route, json={"proof": "0" * 64}).status_code == 403
    assert client.post(route).status_code == 403
    assert old not in client.get(PATH + "/reviews").text
    resend = route.replace("reactivate", "resend")
    assert client.post(resend).status_code == 409
    with sessions("main").begin() as db:
        db.scalar(select(ExportAlert)).accepted_at = datetime.now(UTC) - timedelta(minutes=31)
    assert client.post(route, json={"proof": old}).status_code == 403
    assert client.post(resend).status_code == 200
    assert client.post(resend).status_code == 409
    mails.clear()
    deliver_export_alert()
    proof = next(iter(mails.values())).split("&restore=")[1].split()[0]
    assert proof != old
    assert client.post(route, json={"proof": old}).status_code == 403
    client.post(API + "/session/demo/compliance_officer")
    assert client.post(route, json={"proof": proof}).status_code == 403
    client.post(API + "/session/demo/company_developer")
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: client.post(route, json={"proof": proof}).status_code, range(2))) == [200, 409]
    def original_case():
        return client.get(PATH + "/reviews", params={"request_id": paused["request_id"]}).json()["rows"][0]

    assert send(key, request_id=paused["request_id"]).json() == paused
    restored = original_case()
    assert restored["current_staff_key"] == {"state": "active", "blocks": 0, "limit": 4}
    assert restored["decision"]["bulk_attempt"] == 4 and not restored["can_reactivate"]
    for n in range(1, 5):
        outcome = send(key).json()
        assert outcome["bulk_attempt"] == n
        previous = original_case()
        assert previous["current_staff_key"]["blocks"] == n
        assert previous["current_staff_key"]["state"] == ("paused" if n == 4 else "active")
        assert not previous["can_reactivate"]
    assert client.post(route).status_code == 409
    assert send(key).status_code == 401
    for _ in range(3):
        deliver_export_alert()
    assert len(mails) == 2
    for case in [paused, outcome]:
        assert sum("?case=" + case["request_id"] in text for text in mails.values()) == 1
    second = route.replace(paused["request_id"], outcome["request_id"])
    assert client.post(second, json={"proof": proof}).status_code == 403
    assert client.delete(API + "/secure-access/keys/" + outcome["service"]).status_code == 204
    assert original_case()["current_staff_key"]["state"] == "revoked"
    assert client.post(second).status_code == 409
    assert send(key).status_code == 401
