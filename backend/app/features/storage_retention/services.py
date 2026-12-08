import json
from datetime import UTC, datetime
from secrets import token_bytes

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings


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
