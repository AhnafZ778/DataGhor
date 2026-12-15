from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core import db
from app.core.auth import session_cookie_name, signer
from app.core.contracts import Actor, ConsentChange, Purpose, Recipient, Role
from app.core.demo import COMPANY_ID, OTHER_COMPANY_ID, SUBJECT_ID
from app.features.storage_retention import services
from app.features.storage_retention.models import ArchivedVat, BackupRecord, Receipt
from app.features.storage_retention.retention import (
    execute_erasure,
    work_retention,
)
from app.features.storage_retention.services import (
    StorageUnavailable,
    append_consent_receipt,
    process_sync,
    sync_due,
    utcnow,
)

BASE = "/api/v1/storage-retention"
RECORD = {
    "label": "Synthetic record",
    "fields": {"sample": {"kind": "restricted", "value": "demo confidential"}},
}


def sign_in(client, role):
    assert client.post("/api/v1/session/demo/" + role).status_code == 200


def new_record(client):
    response = client.post(BASE + "/records", json={**RECORD, "subject_id": str(SUBJECT_ID)})
    assert response.status_code == 201, response.text
    return response.json()


def request_and_approve(client, **approval):
    sign_in(client, "customer")
    response = client.post(BASE + "/erasures")
    assert response.status_code == 201
    row = response.json()
    assert client.post(BASE + "/erasures").json()["id"] == row["id"]
    assert client.get(BASE + "/archive").status_code == 403
    sign_in(client, "compliance_officer")
    assert (
        client.post(BASE + "/erasures/" + row["id"] + "/approve", json=approval).status_code == 200
    )
    return UUID(row["id"])


def test_backup_retry_and_version_acknowledgment(storage_demo, monkeypatch):
    client, _ = storage_demo
    sign_in(client, "company_developer")
    record = new_record(client)
    assert record["status"] == "pending"
    assert "demo confidential" not in str(record)
    original = services.write_dhaka

    def unavailable(_):
        raise OperationalError("Offline", {}, OSError())

    monkeypatch.setattr(services, "write_dhaka", unavailable)
    assert sync_due() == 1
    assert client.get(BASE + "/records").json()[0]["status"] == "failed"
    monkeypatch.setattr(services, "write_dhaka", original)
    assert client.post(BASE + "/records/" + record["id"] + "/retry").json()["status"] == "pending"
    assert sync_due() == 1
    assert client.get(BASE + "/records").json()[0]["status"] == "synced"
    assert sync_due() == 0
    updated = client.put(
        BASE + "/records/" + record["id"],
        json={
            **RECORD,
            "version": 1,
            "fields": {"sample": {"kind": "restricted", "value": "changed"}},
        },
    )
    assert updated.json()["version"] == 2
    assert (
        client.put(BASE + "/records/" + record["id"], json={**RECORD, "version": 1}).status_code
        == 409
    )
    assert sync_due() == 1
    with db.sessions("dhaka")() as dhaka:
        backup = dhaka.get(BackupRecord, UUID(record["id"]))
        assert backup.version == 2 and b"changed" not in backup.ciphertext
        aad = f"backup:{COMPANY_ID}:{SUBJECT_ID}:{record['id']}:2".encode()
        decoded = AESGCM(bytes.fromhex("11" * 32)).decrypt(backup.nonce, backup.ciphertext, aad)
        assert b"changed" in decoded


def test_other_company_cannot_read_or_change_records(storage_demo):
    client, _ = storage_demo
    sign_in(client, "company_developer")
    record = new_record(client)
    other_actor = Actor(actor_id=uuid4(), company_id=OTHER_COMPANY_ID, role=Role.COMPLIANCE_OFFICER)
    client.cookies.set(session_cookie_name(), signer().dumps(other_actor.model_dump(mode="json")))
    assert client.get(BASE + "/records").json() == []
    assert client.post(BASE + "/records/" + record["id"] + "/retry").status_code == 404


def test_receipts_replay_parallel_append_and_integrity(storage_demo):
    client, _ = storage_demo
    events = [
        ConsentChange(
            event_id=uuid4(),
            company_id=COMPANY_ID,
            subject_id=SUBJECT_ID,
            purpose=Purpose.PROMO_SMS,
            granted=decision,
            notice_version="1",
            occurred_at=utcnow(),
        )
        for decision in (True, False, True)
    ]

    def append(event):
        with db.sessions("main").begin() as main:
            append_consent_receipt(main, event)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(append, events))
    append(events[0])
    with pytest.raises(ValueError, match="different payload"):
        append(events[0].model_copy(update={"granted": False}))
    sign_in(client, "compliance_officer")
    assert len(client.get(BASE + "/receipts").json()) == 3
    assert client.get(BASE + "/receipts/verification").json() == {
        "valid": True,
        "checked": 3,
        "broken_at": None,
    }
    with pytest.raises(IntegrityError), db.sessions("main").begin() as main:
        main.get(Receipt, (COMPANY_ID, 2)).event_id = uuid4()
    with db.sessions("main").begin() as main:
        row = main.get(Receipt, (COMPANY_ID, 2))
        row.payload = {**row.payload, "granted": not row.payload["granted"]}
    assert client.get(BASE + "/receipts/verification").json()["broken_at"] == 2


def test_erasure_retains_vat_and_waits_for_partner_without_restoring_stale_sync(storage_demo):
    client, adapters = storage_demo
    sign_in(client, "company_developer")
    record = new_record(client)
    assert sync_due() == 1
    assert (
        client.put(BASE + "/records/" + record["id"], json={**RECORD, "version": 1}).status_code
        == 200
    )
    with db.sessions("main")() as main:
        from app.features.storage_retention.models import SyncJob

        queued_id = main.scalar(select(SyncJob.id).where(SyncJob.version == 2))
    erasure_id = request_and_approve(
        client,
        hold_reference="DEMO-HOLD",
        hold_review_on=utcnow().date().isoformat(),
    )
    assert process_sync(queued_id)
    assert execute_erasure(erasure_id, adapters)
    assert not execute_erasure(erasure_id, adapters)
    assert not process_sync(queued_id)
    assert client.get(BASE + "/records").json() == []
    with db.sessions("dhaka")() as dhaka:
        assert not dhaka.scalar(select(BackupRecord.record_id))
    assert client.get(BASE + "/erasures").json()[0]["status"] == "awaiting_partners"
    retained = client.get(BASE + "/archive").json()[0]
    assert retained["invoice_ref"] == "DEMO-VAT-001"
    assert retained["hold_reference"] == "DEMO-HOLD"
    assert client.post(BASE + "/archive/" + retained["id"] + "/release-hold").status_code == 204
    sign_in(client, "partner_vendor")
    assert client.post(BASE + f"/erasures/{erasure_id}/demo-ack").json()["status"] == "verified"
    with db.sessions("main").begin() as main:
        row = main.get(ArchivedVat, UUID(retained["id"]))
        row.expires_on = utcnow().date()
    work_retention(adapters)
    sign_in(client, "compliance_officer")
    assert client.get(BASE + "/archive").json() == []


def test_erasure_waits_when_vault_is_unavailable_and_retries_with_adapters(storage_demo):
    client, adapters = storage_demo
    sign_in(client, "company_developer")
    from app.features.storage_retention.models import LinkedRecord

    record = new_record(client)
    with db.sessions("main").begin() as main:
        linked = main.get(LinkedRecord, UUID(record["id"]))
        linked.values = {"sample": {"kind": "token", "value": "tkn_" + "a" * 22}}
    erasure_id = request_and_approve(client)
    assert not execute_erasure(erasure_id, adapters)
    assert client.get(BASE + "/erasures").json()[0]["status"] == "retry_needed"
    calls = []
    partner = uuid4()

    class Vault:
        def delete_subject_tokens(self, company, subject, action):
            calls.append((company, subject, action))

    class Partners:
        acknowledged = False

        def get_recipients(self, company, subject):
            return [Recipient(partner_id=partner, name="Partner test adapter")]

        def enqueue_partner_notice(self, main, notice):
            if not self.acknowledged:
                raise StorageUnavailable("The partner is unavailable.")
            calls.append(notice.partner_id)

        def partner_acknowledged(self, notice):
            return self.acknowledged

    from app.features.storage_retention.models import ErasureRequest

    def retry_now():
        with db.sessions("main").begin() as main:
            row = main.get(ErasureRequest, erasure_id)
            row.available_at = utcnow()

    adapters.secure_access = Vault()
    adapters.partner_corrections = Partners()
    retry_now()
    assert not execute_erasure(erasure_id, adapters)
    assert client.get(BASE + "/records").json()
    adapters.partner_corrections.acknowledged = True
    retry_now()
    assert execute_erasure(erasure_id, adapters)
    assert calls == [(COMPANY_ID, SUBJECT_ID, erasure_id)] * 2 + [partner]
    assert client.get(BASE + "/archive").json()[0]["invoice_ref"] == "DEMO-VAT-001"
    assert client.get(BASE + "/erasures").json()[0]["status"] == "awaiting_partners"
    work_retention(adapters)
    assert client.get(BASE + "/erasures").json()[0]["status"] == "verified"


def test_vat_period_uses_fiscal_boundary():
    from app.features.storage_retention.compliance import vat_fiscal_expiry

    assert vat_fiscal_expiry(date(2024, 2, 29)) == date(2029, 7, 1)
    assert vat_fiscal_expiry(date(2024, 7, 1)) == date(2030, 7, 1)


def test_record_partial_update_keeps_other_protected_fields(storage_demo):
    client, _ = storage_demo
    sign_in(client, "company_developer")
    body = {
        **RECORD,
        "subject_id": str(SUBJECT_ID),
        "fields": {
            **RECORD["fields"],
            "second": {"kind": "restricted", "value": "keep"},
        },
    }
    record = client.post(BASE + "/records", json=body).json()
    assert record["field_count"] == 2
    updated = client.put(
        BASE + "/records/" + record["id"],
        json={
            "label": record["label"],
            "fields": RECORD["fields"],
            "version": record["version"],
        },
    )
    assert updated.status_code == 200
    assert updated.json()["field_names"] == ["sample", "second"]


def test_old_approval_payload_cannot_opt_out_of_required_vat_retention(storage_demo):
    client, adapters = storage_demo
    sign_in(client, "customer")
    request_id = client.post(BASE + "/erasures").json()["id"]
    sign_in(client, "compliance_officer")
    route = BASE + "/erasures/" + request_id + "/approve"
    assert client.post(route, json={"retain_vat": False}).status_code == 422
    assert client.post(route, json={}).status_code == 200
    assert execute_erasure(UUID(request_id), adapters)
    assert client.get(BASE + "/archive").json()[0]["invoice_ref"] == "DEMO-VAT-001"


def test_partner_check_advances_when_an_earlier_request_is_unacknowledged(storage_demo):
    from datetime import timedelta

    from app.core.models import Subject
    from app.features.storage_retention.models import ErasureRequest

    _, adapters = storage_demo
    now = utcnow()
    older = uuid4()
    newer = uuid4()

    class Partners:
        def partner_acknowledged(self, notice):
            return notice.action_id == newer

    adapters.partner_corrections = Partners()
    with db.sessions("main").begin() as main:
        for request, overdue in ((older, 2), (newer, 1)):
            subject = Subject(id=uuid4(), company_id=COMPANY_ID, display_name=None)
            main.add(subject)
            main.flush()
            main.add(
                ErasureRequest(
                    id=request,
                    company_id=COMPANY_ID,
                    subject_id=subject.id,
                    status="awaiting_partners",
                    requested_at=now,
                    available_at=now - timedelta(seconds=overdue),
                    notices=[
                        {
                            "partner_id": str(uuid4()),
                            "name": "Test partner",
                            "demo": False,
                            "acknowledged": False,
                        }
                    ],
                )
            )
    work_retention(adapters, limit=1)
    work_retention(adapters, limit=1)
    with db.sessions("main")() as main:
        assert main.get(ErasureRequest, older).status == "awaiting_partners"
        assert main.get(ErasureRequest, newer).status == "verified"


def test_erasure_captures_recipients_before_partner_cleanup(storage_demo):
    client, adapters = storage_demo
    partner = uuid4()
    found = [Recipient(partner_id=partner, name="Prior recipient")]
    enqueued = []

    class Partners:
        def get_recipients(self, company, subject):
            return list(found)

        def enqueue_partner_notice(self, main, notice):
            enqueued.append(notice.partner_id)

    def cleanup(main, company, subject, action):
        found.clear()

    adapters.partner_corrections = Partners()
    adapters.erasure_cleanups["partner_corrections"] = cleanup
    erasure_id = request_and_approve(client)
    assert execute_erasure(erasure_id, adapters)
    assert not found
    assert enqueued == [partner]
    assert client.get(BASE + "/erasures").json()[0]["status"] == "awaiting_partners"
