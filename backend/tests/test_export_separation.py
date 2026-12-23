"""Module 3: the consent check (Member 1) and partner check (Member 4) decide separately."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app.core.db import sessions
from app.core.demo import COMPANY_ID, DEMO_PARTNER_ID, SUBJECT_ID
from app.features.partner_corrections.models import Checkout, Disclosure, Partner

API = "/api/v1"
FEATURES = Path(__file__).resolve().parents[1] / "app/features"


def test_each_member_owns_an_independent_module():
    consent = (FEATURES / "catalog_consent/export_consent.py").read_text()
    policy = (FEATURES / "partner_corrections/export_policy.py").read_text()
    assert "partner_corrections.models" not in consent and "Partner" not in consent
    assert "catalog_consent.models" not in policy and "Consent" not in policy


def test_staff_and_courier_record_each_check(project_demo):
    client, _ = project_demo
    with sessions("main").begin() as db:
        db.add(Checkout(id=uuid4(), company_id=COMPANY_ID, plan="startup", price_id="price_demo",
                        session_id="cs_demo_checks", started_at=datetime.now(UTC), current_payment=True,
                        access_until=datetime.now(UTC) + timedelta(days=1)))
    client.post(API + "/session/demo/company_developer")

    def key(mode=None):
        data = {"export_scope": {"mode": mode, "source": "store", "limit": 1,
                                 "partner_id": str(DEMO_PARTNER_ID)}} if mode else {}
        return {"Authorization": "Bearer " + client.post(API + "/secure-access/keys", json=data).json()["key"]}

    link = API + "/integration/sources/store/customers/" + str(SUBJECT_ID)
    assert client.put(link, headers=key(), json={"reference": "cust-ref", "initial_address": "Dhaka"}).status_code == 204
    staff, courier = key("staff"), key("courier")

    def permit(granted):
        client.post(API + "/session/demo/customer")
        assert client.put(API + "/catalog-consent/permissions/home_delivery", json={"granted": granted}).is_success

    def checks(route, destination=DEMO_PARTNER_ID):
        identity = str(uuid4())
        if route == "staff":
            client.post(API + "/protection/exports", headers=staff, json={
                "request_id": identity, "source": "store", "destination": str(destination), "purpose": "home_delivery",
                "fields": ["customer_reference", "name", "address"], "references": ["cust-ref"]})
        else:
            client.post(f"{API}/partner-corrections/partners/{destination}/disclosures", headers=courier, json={
                "request_id": identity, "subject_id": str(SUBJECT_ID), "purpose": "home_delivery"})
        client.post(API + "/session/demo/compliance_officer")
        row, = client.get(API + "/protection/reviews", params={"request_id": identity}).json()["rows"]
        assert row["decision"]["allowed"] is (set(row["decision"]["checks"].values()) == {"passed"})
        if row["decision"]["checks"]["consent"] == "not_checked":
            assert not {"consent", "receipt"} & row["decision"].keys()
        return row["decision"]["checks"]

    for route in ("staff", "courier"):
        permit(True)
        assert checks(route) == {"partner": "passed", "consent": "passed"}
        permit(False)
        assert checks(route) == {"partner": "passed", "consent": "blocked"}
        # A partner refusal never reads consent, whether or not it was given.
        assert checks(route, uuid4()) == {"partner": "blocked", "consent": "not_checked"}
        with sessions("main").begin() as db:
            db.get(Partner, DEMO_PARTNER_ID).state = "paused"
        permit(True)
        assert checks(route) == {"partner": "blocked", "consent": "not_checked"}
        with sessions("main").begin() as db:
            db.get(Partner, DEMO_PARTNER_ID).state = "active"
    with sessions("main")() as db:
        assert db.query(Disclosure).count() == 2
