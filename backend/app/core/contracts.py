from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session


class Role(StrEnum):
    CUSTOMER = "customer"
    COMPANY_DEVELOPER = "company_developer"
    COMPLIANCE_OFFICER = "compliance_officer"
    PARTNER_VENDOR = "partner_vendor"
    SYSTEM_ADMIN = "system_admin"


class Actor(BaseModel):
    actor_id: UUID
    role: Role
    company_id: UUID | None = None
    subject_id: UUID | None = None
    partner_id: UUID | None = None


class Purpose(StrEnum):
    IDENTITY_CHECK = "identity_check"
    HOME_DELIVERY = "home_delivery"
    PROMO_SMS = "promo_sms"


class Category(StrEnum):
    PUBLIC = "Public"
    INTERNAL = "Internal"
    CONFIDENTIAL = "Confidential"
    RESTRICTED = "Restricted"


class ConsentState(BaseModel):
    granted: bool
    notice_version: str
    updated_at: datetime


class ConsentChange(BaseModel):
    event_id: UUID
    company_id: UUID
    subject_id: UUID
    purpose: Purpose
    granted: bool
    notice_version: str
    occurred_at: datetime
    notice_language: str | None = None
    notice_text: str | None = None


class ScanFinding(BaseModel):
    id: UUID
    company_id: UUID
    column_label: str
    column_type: str
    indicators: tuple[str, ...]
    suggested_category: Category
    reviewed_category: Category | None = None


class RecordRef(BaseModel):
    company_id: UUID
    subject_id: UUID
    record_id: UUID
    version: int


class CorrectionDecision(BaseModel):
    subject_id: UUID
    status: Literal["pending", "approved", "refused", "appealed"]
    refusal_reason: str | None = None
    corrected_at: datetime | None = None


class Recipient(BaseModel):
    partner_id: UUID
    name: str


class PartnerNotice(BaseModel):
    action_id: UUID
    company_id: UUID
    subject_id: UUID
    partner_id: UUID
    action_type: Literal["correction", "deletion"]


class SubscriptionStatus(BaseModel):
    paid: bool
    sandbox: bool
    plan: str | None = None
    entitlement: Literal["stripe_sandbox", "local_fixture"] | None = None


class CatalogConsent(Protocol):
    def read_scan_finding(self, company_id: UUID, finding_id: UUID) -> ScanFinding | None: ...
    def review_scan_finding(
        self, actor: Actor, finding_id: UUID, category: Category
    ) -> ScanFinding: ...
    def get_consent(
        self, company_id: UUID, subject_id: UUID, purpose: Purpose
    ) -> ConsentState | None: ...


class StorageRetention(Protocol):
    def append_consent_receipt(self, main_session: Session, change: ConsentChange) -> None: ...
    def enqueue_restricted_sync(self, main_session: Session, record_ref: RecordRef) -> None: ...


class SecureAccess(Protocol):
    def read_for_retention(self, record: RecordRef, token: str) -> str: ...
    def store_source_token(self, actor: Actor, record: RecordRef, purpose: Purpose, value: str, existing: dict) -> str: ...
    def store_token(self, actor: Actor, record: RecordRef, purpose: str, value: str) -> str: ...
    def resolve_token(self, actor: Actor, record: RecordRef, purpose: str, token: str) -> str: ...
    def replace_token(self, actor: Actor, record: RecordRef, token: str, value: str) -> str: ...
    def delete_subject_tokens(self, company_id: UUID, subject_id: UUID, action_id: UUID) -> None: ...


class PartnersCorrections(Protocol):
    def get_correction_decision(
        self, company_id: UUID, request_id: UUID
    ) -> CorrectionDecision | None: ...
    def get_recipients(self, company_id: UUID, subject_id: UUID) -> list[Recipient]: ...
    def enqueue_partner_notice(self, main_session: Session, notice: PartnerNotice) -> None: ...
    def partner_acknowledged(self, notice: PartnerNotice) -> bool: ...
    def get_subscription_status(self, company_id: UUID) -> SubscriptionStatus: ...


class SubjectErasure(Protocol):
    def __call__(
        self, main_session: Session, company_id: UUID, subject_id: UUID, action_id: UUID
    ) -> None: ...


@dataclass
class Services:
    catalog_consent: CatalogConsent | None = None
    storage_retention: StorageRetention | None = None
    secure_access: SecureAccess | None = None
    partner_corrections: PartnersCorrections | None = None
    erasure_cleanups: dict[str, SubjectErasure] = field(default_factory=dict)
