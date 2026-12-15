# Owner: Noshin Anjum Nijhum
from base64 import urlsafe_b64encode
from datetime import UTC, datetime
from secrets import token_bytes
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.contracts import Actor, Purpose, RecordRef, Role
from app.core.db import sessions
from app.features.secure_access.models import VaultAudit, VaultNonce, VaultToken
from app.features.storage_retention.services import StorageUnavailable


def cipher() -> AESGCM:
    secret = settings().vault_key
    try:
        key = bytes.fromhex(secret.get_secret_value()) if secret else b""
    except ValueError as exc:
        raise StorageUnavailable("The Dhaka vault key is unavailable.") from exc
    if len(key) != 32:
        raise StorageUnavailable("The Dhaka vault key is unavailable.")
    return AESGCM(key)


def token_context(record: RecordRef, token: str) -> bytes:
    return f"dataghor-vault-v1:{record.company_id}:{record.subject_id}:{record.record_id}:{token}".encode()


def authorize(actor: Actor, record: RecordRef, purpose: str, *, writing: bool = False) -> None:
    roles = {Role.COMPANY_DEVELOPER, Role.COMPLIANCE_OFFICER}
    if actor.company_id != record.company_id:
        raise HTTPException(403, "Vault access denied.")
    if not writing and actor.role == Role.CUSTOMER and actor.subject_id == record.subject_id and purpose == "data_export":
        return
    if actor.role in roles and purpose in set(Purpose):
        return
    raise HTTPException(403, "Approval for this vault operation is required.")


class VaultService:
    def store_token(self, actor: Actor, record: RecordRef, purpose: str, value: str) -> str:
        authorize(actor, record, purpose, writing=True)
        aes = cipher()
        for _ in range(4):
            token = "tkn_" + urlsafe_b64encode(token_bytes(16)).rstrip(b"=").decode("ascii")
            nonce = token_bytes(12)
            ciphertext = aes.encrypt(nonce, value.encode(), token_context(record, token))
            try:
                with sessions("dhaka").begin() as db:
                    db.add(VaultNonce(nonce=nonce))
                    db.flush()
                    db.add(VaultToken(
                        token=token, company_id=record.company_id, subject_id=record.subject_id,
                        record_id=record.record_id, purpose=purpose, nonce=nonce, ciphertext=ciphertext,
                    ))
                return token
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) != "23505":
                    raise
        raise StorageUnavailable("The vault could not allocate a unique token.")

    def resolve_token(self, actor: Actor, record: RecordRef, purpose: str, token: str) -> str:
        authorize(actor, record, purpose)
        with sessions("dhaka").begin() as db:
            row = db.scalar(select(VaultToken).where(
                VaultToken.token == token, VaultToken.company_id == record.company_id,
                VaultToken.subject_id == record.subject_id, VaultToken.record_id == record.record_id,
            ))
            if row is None:
                raise HTTPException(404, "Vault token not found for this record.")
            if purpose != "data_export" and purpose != row.purpose:
                raise HTTPException(403, "The token is not approved for this purpose.")
            try:
                clear = cipher().decrypt(row.nonce, row.ciphertext, token_context(record, token)).decode()
            except InvalidTag as exc:
                raise StorageUnavailable("The vault could not verify this value.") from exc
            db.add(VaultAudit(
                id=uuid4(), company_id=record.company_id, actor_id=actor.actor_id,
                record_id=record.record_id, purpose=purpose, accessed_at=datetime.now(UTC),
            ))
            return clear

    def read_for_retention(self, record: RecordRef, token: str) -> str:
        with sessions("dhaka")() as db:
            row = db.scalar(select(VaultToken).where(
                VaultToken.token == token, VaultToken.company_id == record.company_id,
                VaultToken.subject_id == record.subject_id, VaultToken.record_id == record.record_id,
            ))
            if row is None:
                raise StorageUnavailable("A retained vault value is unavailable.")
            try:
                return cipher().decrypt(row.nonce, row.ciphertext, token_context(record, token)).decode()
            except InvalidTag as exc:
                raise StorageUnavailable("The retained vault value could not be verified.") from exc

    def store_source_token(
        self, actor: Actor, record: RecordRef, purpose: Purpose, value: str, existing: dict,
    ) -> str:
        authorize(actor, record, purpose, writing=True)
        token = existing.get("value") if existing.get("kind") == "token" else None
        if token:
            with sessions("dhaka")() as db:
                row = db.get(VaultToken, token)
                if row and (row.company_id, row.subject_id, row.record_id, row.purpose) == (
                    record.company_id, record.subject_id, record.record_id, purpose,
                ):
                    try:
                        plaintext = cipher().decrypt(row.nonce, row.ciphertext, token_context(record, token))
                    except InvalidTag as exc:
                        raise StorageUnavailable("The Dhaka vault could not verify this value.") from exc
                    if plaintext == value.encode():
                        return token
        return self.store_token(actor, record, purpose, value)

    def replace_token(self, actor: Actor, record: RecordRef, token: str, value: str) -> str:
        with sessions("dhaka")() as db:
            purpose = db.scalar(select(VaultToken.purpose).where(
                VaultToken.token == token, VaultToken.company_id == record.company_id,
                VaultToken.subject_id == record.subject_id, VaultToken.record_id == record.record_id,
            ))
        if purpose not in set(Purpose):
            raise HTTPException(409, "Reauthorize this vault field before updating it.")
        return self.store_token(actor, record, purpose, value)

    def delete_subject_tokens(self, company_id: UUID, subject_id: UUID, action_id: UUID) -> None:
        with sessions("dhaka").begin() as db:
            record_ids = select(VaultToken.record_id).where(
                VaultToken.company_id == company_id, VaultToken.subject_id == subject_id,
            )
            db.execute(delete(VaultAudit).where(
                VaultAudit.company_id == company_id, VaultAudit.record_id.in_(record_ids),
            ))
            db.execute(delete(VaultToken).where(VaultToken.company_id == company_id, VaultToken.subject_id == subject_id))
