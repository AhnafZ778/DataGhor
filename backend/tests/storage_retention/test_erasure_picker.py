from datetime import UTC, datetime
from uuid import uuid4

from app.core.db import sessions
from app.core.demo import COMPANY_ID, OTHER_SUBJECT_ID, SUBJECT_ID
from app.core.models import Subject
from app.features.catalog_consent.models import Account
from app.features.integration.models import SourceLink
from app.features.storage_retention.models import ErasureRequest

BASE = "/api/v1/storage-retention"
PICKER = BASE + "/demo-erasure-accounts"


def test_choosing_a_demo_account_is_scoped_and_still_needs_review(project_demo, monkeypatch):
    from app.core.config import settings

    client, _ = project_demo
    a, b, normal = uuid4(), uuid4(), uuid4()
    with sessions("main").begin() as db:
        for i, member in enumerate([a, b, normal], start=1202):
            db.add(Subject(id=member, company_id=COMPANY_ID, display_name="Same Name"))
            db.flush()
            db.add(SourceLink(company_id=COMPANY_ID, subject_id=member, source="padma-market",
                              reference=f"PM-{i}", linked_at=datetime.now(UTC)))
        db.add(Account(id=uuid4(), company_id=COMPANY_ID, subject_id=normal, username="private", email="private@example.com",
                       role="customer", phone="0000000", password_hash="test"))

    def login(role):
        assert client.post("/api/v1/session/demo/" + role).status_code == 200

    def choose(member, reference="PM-1203"):
        return client.post(f"{PICKER}/{member}", json={"reference": reference})

    for role in ("customer", "partner_vendor", "system_admin"):
        login(role)
        assert client.get(PICKER).status_code == choose(b).status_code == 403
    login("company_developer")
    with monkeypatch.context() as off:
        off.setattr(settings(), "demo_mode", False)
        assert client.get(PICKER).status_code == choose(b).status_code == 403
    results = client.get(PICKER, params={"q": "sAmE nAme"}).json()
    assert [entry["reference"] for entry in results] == ["PM-1202", "PM-1203"]
    assert client.get(PICKER, params={"q": "pm-1203"}).json()[0]["id"] == str(b)
    assert client.get(PICKER, params={"q": "%"}).json() == []
    assert choose(OTHER_SUBJECT_ID).status_code == choose(normal, "PM-1204").status_code == 409
    assert choose(a).status_code == 409
    created = choose(b)
    assert created.status_code == 201 and created.json()["status"] == "pending_review"
    assert choose(b).json()["id"] == created.json()["id"]
    approve = BASE + "/erasures/" + created.json()["id"] + "/approve"
    assert client.post(approve, json={}).status_code == 403
    with sessions("main")() as db:
        assert db.query(ErasureRequest).one().subject_id == b
        assert not db.get(Subject, b).erasure_requested_at
    login("compliance_officer")
    assert client.get(BASE + "/erasures").json()[0]["account_reference"] == "PM-1203"
    assert client.post(approve, json={}).status_code == 200
    with sessions("main")() as db:
        assert db.get(Subject, b).erasure_requested_at
        assert not db.get(Subject, a).erasure_requested_at
        assert not db.get(Subject, SUBJECT_ID).erasure_requested_at


def test_sample_account_keeps_its_label_in_review(project_demo):
    client, _ = project_demo
    client.post("/api/v1/session/demo/compliance_officer")
    label = "Demo customer"
    rows = client.get(PICKER, params={"q": label}).json()
    assert any(a["id"] == str(SUBJECT_ID) and a["reference"] == label for a in rows)
    result = client.post(f"{PICKER}/{SUBJECT_ID}", json={"reference": label})
    assert result.status_code == 201
    assert client.get(BASE + "/erasures").json()[0]["account_reference"] == label
