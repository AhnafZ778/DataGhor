# Owner: Noshin Anjum Nijhum
from datetime import datetime
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import DhakaBase, MainBase


class VaultToken(DhakaBase):
    __tablename__ = "secure_vault_tokens"
    __table_args__ = (UniqueConstraint("nonce", name="uq_secure_vault_nonce"),)

    token: Mapped[str] = mapped_column(String(26), primary_key=True)
    company_id: Mapped[UUID] = mapped_column(index=True)
    subject_id: Mapped[UUID] = mapped_column(index=True)
    record_id: Mapped[UUID]
    purpose: Mapped[str] = mapped_column(String(32))
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)


class VaultAudit(DhakaBase):
    __tablename__ = "secure_vault_audit"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(index=True)
    actor_id: Mapped[UUID]
    record_id: Mapped[UUID] = mapped_column(index=True)
    purpose: Mapped[str] = mapped_column(String(32))
    accessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ApiKey(MainBase):
    __tablename__ = "secure_api_keys"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    hint: Mapped[str] = mapped_column(String(16))
    paused_case_id: Mapped[UUID | None]
    bulk_blocks: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    export_scope: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    vault_purposes: Mapped[list | None] = mapped_column(JSON)


class ExportRequest(MainBase):
    __tablename__ = "secure_export_requests"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    company_id: Mapped[UUID] = mapped_column(ForeignKey("companies.id"), index=True)
    subject_id: Mapped[UUID] = mapped_column(ForeignKey("subjects.id"), index=True)
    state: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    source_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    snapshot_digest: Mapped[str | None] = mapped_column(String(64))


class VaultNonce(DhakaBase):
    __tablename__ = "secure_vault_nonces"

    nonce: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
