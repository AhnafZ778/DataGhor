from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from app.core.access import Db, Registry, subject_for_actor, tenant
from app.core.config import settings
from app.core.contracts import Category, RecordRef, Role
from app.features.catalog_consent.models import Finding
from app.features.integration.models import SourceLink
from app.features.secure_access.access_keys import CompanyActor
from app.features.storage_retention.models import LinkedRecord
from app.features.storage_retention.router import (
    RecordStatus,
    job_for_record,
    queue_record,
    show_record,
)

router = APIRouter(tags=["Source protection"])
Source = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,49}$")]
Name = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,47}$")]


class ProtectedInput(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    table: str = Field(min_length=3, max_length=260)
    legacy_record_id: UUID | None = None
    write_revision: int | None = Field(None, ge=0)
    values: dict[Name, Annotated[str, Field(max_length=512)] | None] = Field(min_length=1, max_length=64)


@router.put("/sources/{source}/customers/{subject_id}/protected-record", response_model=RecordStatus)
def protect_source(source: Source, subject_id: UUID, data: ProtectedInput, actor: CompanyActor, db: Db, services: Registry):
    if settings().pairing_secret:
        raise HTTPException(403, "Select customers and fields on the DataGhor overview.")
    company = tenant(actor, Role.COMPANY_DEVELOPER)
    with db.begin():
        subject = subject_for_actor(db, company, subject_id, lock=True)
        link = db.get(SourceLink, (company, subject_id))
        if link is None or link.source != source:
            raise HTTPException(404, "Customer is not linked to this source.")
        if data.legacy_record_id and link.record_id and data.legacy_record_id != link.record_id:
            raise HTTPException(409, "This source already has a protected record.")
        record_id = link.record_id if link.record_id else data.legacy_record_id
        record = db.get(LinkedRecord, record_id) if record_id else None
        if data.legacy_record_id and (record is None or (record.company_id, record.subject_id) != (company, subject_id)):
            raise HTTPException(404, "The previous linked record does not belong to this customer.")
        if record and data.write_revision is not None and link.protection_revision is not None:
            if data.write_revision <= link.protection_revision:
                return show_record(record, job_for_record(db, record))
        rules = list(db.scalars(select(Finding).where(
            Finding.company_id == company, Finding.source == data.table,
            Finding.reviewed_category == Category.RESTRICTED, Finding.column_label.in_(data.values),
        )))
        managed = set(link.policy_fields or ())
        if record and not link.policy_fields and link.protection_revision is not None:
            managed = set(record.values).intersection(data.values)
        reviewed = {rule.column_label for rule in rules}
        retired = (managed & data.values.keys()) - reviewed
        if not rules and not retired:
            raise HTTPException(409, "No submitted fields have an approved Restricted classification.")
        if "address" in retired and (data.values["address"] is None or len(data.values["address"]) <= 240):
            subject.address = data.values["address"]
        if "full_name" in retired and (data.values["full_name"] is None or len(data.values["full_name"]) <= 120):
            subject.display_name = data.values["full_name"]
        if data.write_revision is not None:
            link.protection_revision = data.write_revision
        link.policy_fields = sorted((managed - retired) | reviewed)
        record_id = record.id if record else uuid4()
        version = record.version + 1 if record else 1
        values = {key: value for key, value in record.values.items() if key not in retired} if record else {}
        ref = RecordRef(company_id=company, subject_id=subject_id, record_id=record_id, version=version)
        for rule in rules:
            name = rule.column_label
            value = data.values[name]
            existing = values.get(name, {})
            if name in {"address", "full_name"}:
                limit = 240 if name == "address" else 120
                if value and len(value) > limit:
                    raise HTTPException(422, "The protected contact field is too long.")
                profile_value = None if rule.token_purpose else value
                setattr(subject, "address" if name == "address" else "display_name", profile_value)
            if value is None:
                if name in values:
                    values.pop(name)
                continue
            if rule.token_purpose:
                token = services.secure_access.store_source_token(actor, ref, rule.token_purpose, value, existing)
                values[name] = {"kind": "token", "value": token}
            else:
                values[name] = {"kind": "restricted", "value": value}
        link.record_id = record_id
        if record and record.label == data.label and values == record.values:
            return show_record(record, job_for_record(db, record))
        if record:
            record.label, record.values, record.version = data.label, values, version
            record.updated_at = datetime.now(UTC)
        else:
            record = LinkedRecord(
                id=record_id, company_id=company, subject_id=subject_id, label=data.label, values=values, version=version,
            )
            db.add(record)
        return queue_record(db, record)
