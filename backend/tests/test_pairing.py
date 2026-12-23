from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import settings
from app.core.db import sessions
from app.core.demo import COMPANY_ID
from app.features.catalog_consent.models import Finding
from app.features.integration import pairing
from app.features.integration.models import StoreConnection
from app.features.partner_corrections.models import Checkout
from app.features.secure_access.models import ApiKey

BASE = "/api/v1/integration/padma"
HEADERS = {"X-Padma-Installation": "test-installation"}
SCAN = "/api/v1/catalog-consent/scans"


def signed_in(client, role="company_developer"):
    assert client.post("/api/v1/session/demo/" + role).status_code == 200


def test_pairing_is_opt_in(project_demo, monkeypatch):
    client, _ = project_demo
    signed_in(client)
    assert client.post(BASE + "/invite").status_code == 404
    monkeypatch.setattr(settings(), "pairing_secret", SecretStr("test-installation"))
    assert client.post(BASE + "/invite").status_code == 403
    assert client.post(SCAN).status_code == 409
    signed_in(client, "compliance_officer")
    assert client.get(BASE).status_code == 403
    assert client.post(BASE + "/invite").status_code == 403


def test_connection_is_single_use_and_revocable(project_demo, monkeypatch):
    monkeypatch.setattr("app.features.integration.inventory.inventory", lambda: (2, [1, 1204], ["address","national_id"]))
    client, _ = project_demo
    monkeypatch.setattr(settings(), "pairing_secret", SecretStr("test-installation"))
    with sessions("main").begin() as db:
        now = datetime.now(UTC)
        db.add(Checkout(id=uuid4(), company_id=COMPANY_ID, plan="startup",
                        price_id="price_helper_local_fixture", session_id="cs_test_pair",
                        started_at=now, access_until=now + timedelta(days=1), current_payment=True))
    signed_in(client)
    assert client.get(BASE).json()["linked"] == 0
    signup = "/api/v1/session/register"
    customer = {"kind": "customer", "username": "padma", "email": "padma@example.test", "phone": "+8801700000011",
                "name": "Test Customer", "nid": "1234567890", "password": "local-test-only"}
    assert client.post(signup, json=customer).status_code == 403
    first = client.post(BASE + "/invite").json()
    with sessions("main").begin() as db:
        row = db.get(StoreConnection, COMPANY_ID)
        assert row.digest != first["key"]
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    body = {"key": first["key"], "reference": "PM-1204"}

    def redeem():
        return client.post(BASE + "/exchange", json=body, headers=HEADERS)

    assert redeem().status_code == 401
    second = client.post(BASE + "/invite").json()
    assert redeem().status_code == 401
    body["key"] = second["key"]
    assert client.post(BASE + "/exchange", json=body).status_code == 403

    def fail(*_):
        raise LookupError()

    monkeypatch.setattr(pairing, "scan", fail)
    assert redeem().status_code == 503
    assert client.get(BASE).json()["state"] == "waiting"

    def fake_view(company, db):
        for field in ["address", "national_id"]:
            db.add(Finding(id=uuid4(), company_id=company, source="public.scan_customer_profiles",
                           column_label=field, column_type="String", indicators=[], suggested_category="Restricted"))
        return 2

    monkeypatch.setattr(pairing, "scan", fake_view)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: redeem(), range(2)))
    assert sorted(r.status_code for r in results) == [200, 401]
    response = next(r for r in results if r.status_code == 200)
    assert response.headers["cache-control"] == "no-store"
    keys = response.json()["credentials"]
    assert len(set(keys.values())) == 4
    public = client.get(BASE)
    assert not any(value in public.text for value in keys.values())
    snapshot = public.json()
    assert snapshot["state"] == "connected"
    assert client.post(signup, json=customer).status_code == 201
    totals = {item["label"]: item["count"] for item in snapshot["overview"]["metrics"]}
    assert totals["Linked source customers"] == snapshot["linked"]
    assert totals["Unrevoked API keys"] == 4
    assert client.post(BASE + "/invite").status_code == 409
    assert client.delete(BASE + "/" + first["generation"]).status_code == 409
    with sessions("main")() as db:
        ids = db.get(StoreConnection, COMPANY_ID).key_ids
        assert set(ids) == {"company", "staff", "sms", "courier"}
        for scope, ref in ids.items():
            credential = db.get(ApiKey, UUID(ref))
            assert credential.revoked_at is None
            assert (credential.export_scope or {"mode": "company"})["mode"] == scope
    from app.features.storage_retention.services import sync_due

    sync = BASE + "/sync/"
    admin = sync + second["generation"] + "/"
    service = {"Authorization": "Bearer " + keys["company"]}
    # A staff incident freezes all credentials of this installation until recovery.
    with sessions("main").begin() as db:
        db.get(ApiKey, UUID(ids["staff"])).paused_case_id = uuid4()
    assert client.get(BASE).json()["paused_case_id"]
    assert client.get(sync + "focus", headers=service).status_code == 423
    assert client.post(sync + "work", headers=service).status_code == 423
    for mode in ("company", "courier", "sms"):
        headers = {"Authorization": "Bearer " + keys[mode]}
        assert client.get("/api/v1/integration/walkthrough-readiness", headers=headers).status_code == 423
    with sessions("main").begin() as db:
        db.get(ApiKey, UUID(ids["staff"])).paused_case_id = None
    assert client.get(sync + "focus", headers=service).status_code == 200
    assert snapshot["inventory"]["total"] == 2
    assert snapshot["inventory"]["target"] == snapshot["linked"] == 0
    assert client.post(sync + "work").status_code in (401, 403)
    assert client.post(sync + "work", headers=service).json() == {"run": None}
    plan = {"scope": "selected", "ids": [1204], "fields": ["address"]}
    assert client.post(admin + "start", json={**plan, "ids": [30]}).status_code == 422
    assert client.post(admin + "start", json={**plan, "fields": ["secret"]}).status_code == 422
    run = client.post(admin + "start", json=plan).json()["run"]
    assert client.post(admin + "start", json=plan).status_code == 409
    assert client.post(sync + "work", headers=service).json()["ids"] == [1204]
    row = {"customer": 1204, "revision": 1, "values": {"address": "Demo address"}}

    def submit(*rows):
        return client.post(sync + "batch", headers=service, json={"rows": rows, "run": run})

    assert submit(row, row).status_code == 403
    assert submit({**row, "customer": 1}).status_code == 403
    assert submit({**row, "values": {"address": "Road", "national_id": "123"}}).status_code == 403
    assert client.post(admin + run + "/pause").json()["paused"]
    assert submit(row).status_code == 409
    assert client.post(sync + "work", headers=service).json() == {"run": None}
    assert not client.post(admin + run + "/resume").json()["paused"]
    saved = submit(row).json()[0]
    assert submit(row).json()[0] == saved
    assert submit({**row, "revision": 0}).status_code == 409
    assert client.get(BASE).json()["inventory"]["pending"] == 1
    sync_due()
    proof = client.get(BASE).json()
    assert proof["inventory"]["synced"] == proof["linked"] == 1
    assert proof["record"]["fields"] == ["address"]
    future = {"scope": "future", "previous": run, "fields": ["address"]}
    assert client.post(admin + "start", json=future).json()["target"] == 0
    assert submit(row).status_code == 409
    monkeypatch.setattr("app.features.integration.inventory.inventory", lambda: (3, [1, 1204, 1205], ["address","national_id"]))
    assert client.post(admin + "refresh").json()["total"] == 3
    assert client.post(sync + "work", headers=service).json()["ids"] == [1205]
    assert client.delete(BASE + "/" + second["generation"]).status_code == 204
    assert client.get(BASE).json()["state"] == "disconnected"
    assert client.post(signup, json={**customer, "email": "other@example.test"}).status_code == 403
    assert client.post(admin + "start", json=plan).status_code == 409
    assert client.post(sync + "work", headers=service).status_code in (401, 403)
    assert client.post(SCAN).status_code == 409
    with sessions("main")() as db:
        assert not db.scalar(select(ApiKey).where(ApiKey.revoked_at.is_(None)))


def test_paired_pull_checks_policy_before_read(project_demo, monkeypatch):
    """A shop may signal changed IDs, never supply values or expand the approved projection."""
    from app.core.config import ScanConnection
    from app.features.integration import selection
    from app.features.integration.padma_source import DIRECT_VIEW
    from app.features.storage_retention.models import LinkedRecord

    client, _ = project_demo
    monkeypatch.setattr(settings(), "pairing_secret", SecretStr("test-installation"))
    monkeypatch.setattr(settings(), "scan_connections", {str(COMPANY_ID): ScanConnection(
        dsn="postgresql+psycopg://test@db/helper", schema_name="padma_source",
        table_name="scan_customer_profiles")})
    monkeypatch.setattr("app.features.integration.inventory.inventory",
                        lambda: (2, [2, 3], ["address", "national_id", "city"]))
    with sessions("main").begin() as db:
        now = datetime.now(UTC)
        db.add(Checkout(id=uuid4(), company_id=COMPANY_ID, plan="startup",
                        price_id="price_helper_local_fixture", session_id="cs_test_pull",
                        started_at=now, access_until=now + timedelta(days=1), current_payment=True))

    def scan(company, db):
        for field in ["address", "national_id", "city"]:
            db.add(Finding(id=uuid4(), company_id=company, source=DIRECT_VIEW,
                           column_label=field, column_type="String", indicators=[], suggested_category="Restricted"))
        return 3

    reads = []

    def fetch(fields, ids):
        reads.append((fields, ids))
        return [{"customer": 2, "revision": 0, "values": {"city": "Dhaka"}}]

    monkeypatch.setattr(pairing, "scan", scan)
    monkeypatch.setattr(selection, "pull_rows", fetch)
    signed_in(client)
    invitation = client.post(BASE + "/invite").json()
    result = client.post(BASE + "/exchange", json={"reference": "PM-0002", "key": invitation["key"]}, headers=HEADERS)
    key = {"Authorization": "Bearer " + result.json()["credentials"]["company"]}
    snap = client.get(BASE).json()
    assert snap["linked"] == 0 and snap["inventory"]["headings"] == ["address", "national_id", "city"]
    assert snap["inventory"]["direct"]
    route = BASE + "/sync/"
    admin = route + invitation["generation"] + "/"
    selection_body = {"scope": "selected", "fields": ["city"], "ids": [2]}
    assert client.post(admin+"start", json={**selection_body, "fields": ["email"]}).status_code == 422
    run = client.post(admin+"start", json=selection_body).json()["run"]
    assert client.post(route+"work", headers=key).json()["pull"]

    def batch(**kwargs):
        return client.post(route+"batch", json={"run": run, **kwargs}, headers=key)

    assert batch(ids=[2, 3]).status_code == 403
    assert batch(ids=[2, 2]).status_code == 403
    assert batch(ids=[2], run=str(uuid4())).status_code == 409
    assert batch(rows=[{"customer": 2, "revision": 1, "values": {"city": "Fake"}}]).status_code == 403
    assert batch(ids=[2], fields=["email"]).status_code == 422
    assert client.post(admin + run + "/pause").status_code == 200
    assert batch(ids=[2]).status_code == 409
    assert not reads
    assert client.post(admin + run + "/resume").status_code == 200
    saved = batch(ids=[2])
    assert saved.status_code == 200 and reads == [(["city"], [2])]
    assert batch(ids=[2]).json() == saved.json()
    with sessions("main")() as db:
        assert db.scalars(select(LinkedRecord)).one().values == {"city": {"kind": "restricted", "value": "Dhaka"}}
    assert client.delete(BASE + "/" + invitation["generation"]).status_code == 204
    assert batch(ids=[2]).status_code in (401,403)
    assert len(reads) == 2
