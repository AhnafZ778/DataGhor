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
from app.core.contracts import RecordRef
from app.core.db import sessions
from app.core.models import Subject
from app.features.storage_retention.models import (
    BackupRecord,
    LinkedRecord,
    SyncJob,
)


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


def subject_for_update(main: Session, company_id: UUID, subject_id: UUID) -> Subject | None:
    return main.scalar(
        select(Subject)
        .where(Subject.company_id == company_id, Subject.id == subject_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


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
    enqueue_restricted_sync = staticmethod(enqueue_restricted_sync)
