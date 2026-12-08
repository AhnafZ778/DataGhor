from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.contracts import PartnerNotice, Services
from app.core.db import sessions
from app.core.demo import COMPANY_ID, SUBJECT_ID
from app.features.storage_retention.models import (
    ArchivedVat,
    BackupRecord,
    ErasureRequest,
    LinkedRecord,
    VatInvoice,
)
from app.features.storage_retention.services import (
    StorageUnavailable,
    seal_payload,
    subject_for_update,
    utcnow,
)

DEMO_PARTNER = UUID("03ed9e34-b47c-4844-a91e-ee8f41e2c122")
VAT_BASIS = "VAT and Supplementary Duty Act 2012, section 107"


def vat_expiry(issued_on: date) -> date:
    try:
        return issued_on.replace(year=issued_on.year + 5)
    except ValueError:
        return issued_on.replace(year=issued_on.year + 5, day=28)


def authority_notice(row: ErasureRequest, partner_id: UUID) -> PartnerNotice:
    return PartnerNotice(
        action_id=row.id,
        company_id=row.company_id,
        subject_id=row.subject_id,
        partner_id=partner_id,
        action_type="deletion",
    )


def capture_notices(services: Services, row: ErasureRequest) -> list[dict]:
    if services.partner_corrections:
        notices = []
        for recipient in {
            item.partner_id: item
            for item in services.partner_corrections.get_recipients(row.company_id, row.subject_id)
        }.values():
            notices.append(
                {
                    "partner_id": str(recipient.partner_id),
                    "name": recipient.name,
                    "demo": False,
                    "acknowledged": False,
                }
            )
        return notices
    if settings().demo_mode and row.company_id == COMPANY_ID and row.subject_id == SUBJECT_ID:
        return [
            {
                "partner_id": str(DEMO_PARTNER),
                "name": "Demo courier",
                "demo": True,
                "acknowledged": False,
            }
        ]
    raise StorageUnavailable("The partner notification adapter is unavailable.")


def archive_invoices(main: Session, row: ErasureRequest) -> None:
    for invoice in main.scalars(
        select(VatInvoice).where(
            VatInvoice.company_id == row.company_id,
            VatInvoice.subject_id == row.subject_id,
        )
    ):
        expires = vat_expiry(invoice.issued_on)
        if row.hold_reference or expires > utcnow().date():
            nonce, ciphertext = seal_payload(
                f"retained-vat:{row.company_id}:{invoice.id}",
                {
                    "invoice_ref": invoice.invoice_ref,
                    "issued_on": invoice.issued_on.isoformat(),
                    "amount_bdt": invoice.amount_bdt,
                },
            )
            main.add(
                ArchivedVat(
                    id=invoice.id,
                    company_id=row.company_id,
                    erasure_id=row.id,
                    invoice_ref=invoice.invoice_ref,
                    legal_basis=VAT_BASIS,
                    expires_on=expires,
                    hold_reference=row.hold_reference,
                    hold_review_on=row.hold_review_on,
                    nonce=nonce,
                    ciphertext=ciphertext,
                )
            )
        main.delete(invoice)


def execute_erasure(request_id: UUID, services: Services) -> bool:
    try:
        with sessions("main").begin() as main:
            identity = main.execute(
                select(ErasureRequest.company_id, ErasureRequest.subject_id).where(
                    ErasureRequest.id == request_id
                )
            ).one_or_none()
            if identity is None:
                return False
            subject = subject_for_update(main, identity.company_id, identity.subject_id)
            row = main.scalar(
                select(ErasureRequest).where(ErasureRequest.id == request_id).with_for_update()
            )
            if (
                row is None
                or row.status not in {"processing", "retry_needed"}
                or row.available_at > utcnow()
                or subject is None
                or subject.erasure_requested_at is None
            ):
                return False

            cleanup_owners = {"catalog_consent", "secure_access", "partner_corrections"}
            if not settings().demo_mode and not cleanup_owners.issubset(services.erasure_cleanups):
                raise StorageUnavailable("The cross-feature erasure adapters are unavailable.")
            notices = capture_notices(services, row)
            for cleanup in services.erasure_cleanups.values():
                cleanup(main, row.company_id, row.subject_id, row.id)

            if services.secure_access:
                services.secure_access.delete_subject_tokens(row.company_id, row.subject_id, row.id)
            elif not (
                settings().demo_mode
                and row.company_id == COMPANY_ID
                and row.subject_id == SUBJECT_ID
                and no_demo_tokens(main, row)
            ):
                raise StorageUnavailable("The vault deletion adapter is unavailable.")

            if services.partner_corrections:
                for notice in notices:
                    services.partner_corrections.enqueue_partner_notice(
                        main, authority_notice(row, UUID(notice["partner_id"]))
                    )
            row.notices = notices
            archive_invoices(main, row)
            with sessions("dhaka").begin() as dhaka:
                dhaka.execute(
                    delete(BackupRecord).where(
                        BackupRecord.company_id == row.company_id,
                        BackupRecord.subject_id == row.subject_id,
                    )
                )
            main.execute(
                delete(LinkedRecord).where(
                    LinkedRecord.company_id == row.company_id,
                    LinkedRecord.subject_id == row.subject_id,
                )
            )
            subject.display_name = None
            subject.address = None
            subject.erased_at = utcnow()
            row.status = "awaiting_partners" if row.notices else "verified"
            row.completed_at = utcnow() if row.status == "verified" else None
            row.failure = None
    except (StorageUnavailable, OperationalError, TimeoutError) as exc:
        with sessions("main").begin() as main:
            row = main.scalar(
                select(ErasureRequest).where(ErasureRequest.id == request_id).with_for_update()
            )
            if row and row.status in {"processing", "retry_needed"}:
                row.status = "retry_needed"
                row.failure = (
                    str(exc)
                    if isinstance(exc, StorageUnavailable)
                    else "A storage or partner dependency is temporarily unavailable."
                )
                row.available_at = utcnow() + timedelta(seconds=15)
        return False
    return True


def no_demo_tokens(main: Session, row: ErasureRequest) -> bool:
    records = main.scalars(
        select(LinkedRecord).where(
            LinkedRecord.company_id == row.company_id,
            LinkedRecord.subject_id == row.subject_id,
        )
    )
    return all(
        all(item.get("kind") != "token" for item in record.values.values()) for record in records
    )


def refresh_partner_acknowledgments(row: ErasureRequest, services: Services) -> None:
    updated = []
    for notice in row.notices:
        acknowledged = notice["acknowledged"]
        if not acknowledged and not notice["demo"] and services.partner_corrections:
            acknowledged = services.partner_corrections.partner_acknowledged(
                authority_notice(row, UUID(notice["partner_id"]))
            )
        updated.append({**notice, "acknowledged": acknowledged})
    if updated != row.notices:
        row.notices = updated
    if row.status == "awaiting_partners" and all(item["acknowledged"] for item in updated):
        row.status = "verified"
        row.completed_at = utcnow()


def work_retention(services: Services, limit: int = 10) -> int:
    with sessions("main")() as main:
        requests = list(
            main.scalars(
                select(ErasureRequest.id)
                .where(
                    ErasureRequest.status.in_(["processing", "retry_needed"]),
                    ErasureRequest.available_at <= utcnow(),
                )
                .order_by(ErasureRequest.available_at)
                .limit(limit)
            )
        )
    count = sum(execute_erasure(request, services) for request in requests)
    with sessions("main")() as main:
        awaiting = list(
            main.scalars(
                select(ErasureRequest.id)
                .where(
                    ErasureRequest.status == "awaiting_partners",
                    ErasureRequest.available_at <= utcnow(),
                )
                .order_by(ErasureRequest.available_at, ErasureRequest.id)
                .limit(limit)
            )
        )
    for request_id in awaiting:
        check_acknowledgments(request_id, services)
    with sessions("main").begin() as main:
        main.execute(
            delete(ArchivedVat).where(
                ArchivedVat.expires_on <= utcnow().date(),
                ArchivedVat.hold_reference.is_(None),
            )
        )
    return count


def check_acknowledgments(request_id: UUID, services: Services) -> None:
    try:
        with sessions("main").begin() as main:
            row = main.scalar(
                select(ErasureRequest)
                .where(
                    ErasureRequest.id == request_id,
                    ErasureRequest.status == "awaiting_partners",
                    ErasureRequest.available_at <= utcnow(),
                )
                .with_for_update(skip_locked=True)
            )
            if row is not None:
                refresh_partner_acknowledgments(row, services)
                row.available_at = utcnow() + timedelta(seconds=10)
                row.failure = None
    except (StorageUnavailable, OperationalError, TimeoutError):
        with sessions("main").begin() as main:
            row = main.scalar(
                select(ErasureRequest)
                .where(
                    ErasureRequest.id == request_id,
                    ErasureRequest.status == "awaiting_partners",
                )
                .with_for_update(skip_locked=True)
            )
            if row is not None:
                row.available_at = utcnow() + timedelta(seconds=15)
                row.failure = "Partner acknowledgment status is temporarily unavailable."
