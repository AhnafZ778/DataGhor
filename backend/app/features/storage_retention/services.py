# Owner: Ahnaf Zakaria
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from secrets import token_bytes
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.contracts import ConsentChange, RecordRef
from app.core.db import sessions
from app.core.models import Company, Subject
from app.features.storage_retention.models import (
    BackupRecord,
    LinkedRecord,
    Receipt,
    ReceiptAnchor,
    ReceiptHead,
    SyncJob,
)

EMPTY_DIGEST = "0" * 64


class StorageUnavailable(Exception):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


def canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def read_key(name: str) -> bytes:
    configured = getattr(settings(), name)
    try:
        key = bytes.fromhex(configured.get_secret_value()) if configured else b""
    except ValueError as exc:
        raise StorageUnavailable("The storage key is misconfigured.") from exc
    if len(key) != 32:
        raise StorageUnavailable("A 32-byte storage key is required.")
    return key


def seal_payload(namespace: str, value: dict) -> tuple[bytes, bytes]:
    nonce = token_bytes(12)
    return nonce, AESGCM(read_key("backup_key")).encrypt(
        nonce, canonical(value), namespace.encode()
    )


def stamp(key: bytes, purpose: str, payload: dict) -> str:
    return hmac.new(
        key, purpose.encode() + b"\x00" + canonical(payload), hashlib.sha256
    ).hexdigest()


def subject_for_update(main: Session, company_id: UUID, subject_id: UUID) -> Subject | None:
    return main.scalar(
        select(Subject)
        .where(Subject.company_id == company_id, Subject.id == subject_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def append_consent_receipt(main_session: Session, change: ConsentChange) -> None:
    if change.occurred_at.utcoffset() is None:
        raise ValueError("The consent receipt requires a timezone-aware timestamp.")
    subject = subject_for_update(main_session, change.company_id, change.subject_id)
    if subject is None or subject.erasure_requested_at is not None or subject.erased_at is not None:
        raise ValueError("The consent subject is unavailable.")
    main_session.scalar(select(Company.id).where(Company.id == change.company_id).with_for_update())
    payload = change.model_copy(
        update={"occurred_at": change.occurred_at.astimezone(UTC)}
    ).model_dump(mode="json", exclude_none=True)
    existing = main_session.scalar(
        select(Receipt).where(
            Receipt.company_id == change.company_id,
            Receipt.event_id == change.event_id,
        )
    )
    if existing:
        if existing.payload != payload:
            raise ValueError("Consent event already exists with a different payload.")
        return
    key = read_key("receipt_key")
    head = main_session.get(ReceiptHead, change.company_id)
    if head is None:
        head = ReceiptHead(company_id=change.company_id, sequence=0, digest=EMPTY_DIGEST, seal="")
        main_session.add(head)
    elif not hmac.compare_digest(head.seal, head_stamp(key, head)):
        raise StorageUnavailable("The receipt chain head failed verification.")

    sequence = head.sequence + 1
    digest = receipt_stamp(key, sequence, head.digest, payload)
    main_session.add(
        Receipt(
            company_id=change.company_id,
            sequence=sequence,
            event_id=change.event_id,
            payload=payload,
            previous_digest=head.digest,
            digest=digest,
        )
    )
    head.sequence = sequence
    head.digest = digest
    head.seal = head_stamp(key, head)
    main_session.flush()


def receipt_stamp(key: bytes, sequence: int, previous: str, payload: dict) -> str:
    return stamp(
        key, "consent-receipt", {"sequence": sequence, "previous": previous, "event": payload}
    )


def head_stamp(key: bytes, head: ReceiptHead | ReceiptAnchor) -> str:
    return stamp(
        key,
        "consent-head",
        {
            "company_id": str(head.company_id),
            "sequence": head.sequence,
            "digest": head.digest,
        },
    )


def verify_receipts(main: Session, company_id: UUID) -> dict:
    key = read_key("receipt_key")
    main.scalar(select(Company.id).where(Company.id == company_id).with_for_update())
    head = main.get(ReceiptHead, company_id)
    previous = EMPTY_DIGEST
    count = 0
    for row in main.scalars(
        select(Receipt).where(Receipt.company_id == company_id).order_by(Receipt.sequence)
    ):
        count += 1
        digest = receipt_stamp(key, count, previous, row.payload)
        if (
            not isinstance(row.payload, dict)
            or row.payload.get("company_id") != str(company_id)
            or row.payload.get("event_id") != str(row.event_id)
            or row.sequence != count
            or row.previous_digest != previous
            or not hmac.compare_digest(row.digest, digest)
        ):
            return {"valid": False, "checked": count, "broken_at": count}
        previous = digest
    valid = (
        count == 0
        if head is None
        else (
            head.sequence == count
            and head.digest == previous
            and hmac.compare_digest(head.seal, head_stamp(key, head))
        )
    )
    return {"valid": valid, "checked": count, "broken_at": None if valid else count + 1}


def verify_external_anchor(main: Session, company_id: UUID) -> dict:
    with sessions("dhaka")() as dhaka:
        anchor = dhaka.get(ReceiptAnchor, company_id)
    if anchor is None:
        return {"anchor_valid": None, "anchored_through": 0}
    receipt = main.get(Receipt, (company_id, anchor.sequence))
    return {
        "anchor_valid": bool(
            receipt and receipt.digest == anchor.digest and
            hmac.compare_digest(anchor.seal, head_stamp(read_key("receipt_key"), anchor))
        ),
        "anchored_through": anchor.sequence,
    }


def anchor_receipts() -> None:
    # The worker only sees committed Main heads. A separate database keeps the latest accepted sequence.
    with sessions("main")() as main:
        companies = main.scalars(select(ReceiptHead.company_id)).all()
    for company in companies:
        with sessions("main")() as main, sessions("dhaka").begin() as dhaka:
            main.scalar(select(Company.id).where(Company.id == company).with_for_update())
            head = main.get(ReceiptHead, company)
            anchor = dhaka.get(ReceiptAnchor, company)
            if anchor and head.sequence <= anchor.sequence:
                continue
            if not verify_receipts(main, company)["valid"] or verify_external_anchor(main, company)["anchor_valid"] is False:
                continue
            write = insert(ReceiptAnchor).values(
                company_id=company, sequence=head.sequence, digest=head.digest, seal=head.seal,
            )
            dhaka.execute(write.on_conflict_do_update(
                index_elements=["company_id"],
                set_={"sequence": head.sequence, "digest": head.digest, "seal": head.seal},
                where=ReceiptAnchor.sequence < head.sequence,
            ))


def enqueue_restricted_sync(main_session: Session, record_ref: RecordRef) -> None:
    record = main_session.get(LinkedRecord, record_ref.record_id)
    if (
        record is None
        or record.company_id != record_ref.company_id
        or record.subject_id != record_ref.subject_id
        or record.version != record_ref.version
    ):
        raise ValueError("The linked record does not match its sync reference.")
    main_session.execute(
        insert(SyncJob)
        .values(
            id=uuid4(),
            record_id=record.id,
            version=record.version,
            status="pending",
            attempts=0,
            available_at=utcnow(),
        )
        .on_conflict_do_nothing(index_elements=["record_id", "version"])
    )


def sync_due(limit: int = 15) -> int:
    with sessions("main")() as main:
        due = list(
            main.scalars(
                select(SyncJob.id)
                .where(
                    SyncJob.status.in_(["pending", "failed"]),
                    SyncJob.available_at <= utcnow(),
                )
                .order_by(SyncJob.available_at)
                .limit(limit)
            )
        )
    return sum(process_sync(job_id) for job_id in due)


def process_sync(job_id: UUID) -> bool:
    with sessions("main").begin() as main:
        origin = main.execute(
            select(LinkedRecord.company_id, LinkedRecord.subject_id)
            .join(SyncJob, SyncJob.record_id == LinkedRecord.id)
            .where(SyncJob.id == job_id)
        ).one_or_none()
        if origin is None:
            return False
        subject = subject_for_update(main, origin.company_id, origin.subject_id)
        job = main.scalar(select(SyncJob).where(SyncJob.id == job_id).with_for_update())
        if job is None or job.status not in {"pending", "failed"} or job.available_at > utcnow():
            return False
        record = main.get(LinkedRecord, job.record_id)
        if (
            record is None
            or subject is None
            or subject.erasure_requested_at is not None
            or subject.erased_at is not None
            or job.version != record.version
        ):
            job.status = "superseded"
            return True

        job.attempts += 1
        try:
            write_dhaka(record)
        except (OperationalError, StorageUnavailable):
            job.status = "failed"
            job.available_at = utcnow() + timedelta(seconds=min(2 ** min(job.attempts, 6), 60))
        else:
            job.status = "synced"
            job.synced_at = utcnow()
        return True


def write_dhaka(record: LinkedRecord) -> None:
    nonce, ciphertext = seal_payload(
        f"backup:{record.company_id}:{record.subject_id}:{record.id}:{record.version}",
        record.values,
    )
    statement = insert(BackupRecord).values(
        record_id=record.id,
        company_id=record.company_id,
        subject_id=record.subject_id,
        version=record.version,
        nonce=nonce,
        ciphertext=ciphertext,
    )
    with sessions("dhaka").begin() as dhaka:
        dhaka.execute(
            statement.on_conflict_do_update(
                index_elements=["record_id"],
                set_={
                    name: getattr(statement.excluded, name)
                    for name in ("version", "nonce", "ciphertext")
                },
                where=(BackupRecord.company_id == record.company_id)
                & (BackupRecord.subject_id == record.subject_id)
                & (BackupRecord.version < record.version),
            )
        )
        stored = dhaka.get(BackupRecord, record.id)
        if (
            stored is None
            or stored.company_id != record.company_id
            or stored.subject_id != record.subject_id
            or stored.version != record.version
        ):
            raise StorageUnavailable("Dhaka did not acknowledge this record version.")


class StorageService:
    append_consent_receipt = staticmethod(append_consent_receipt)
    enqueue_restricted_sync = staticmethod(enqueue_restricted_sync)
