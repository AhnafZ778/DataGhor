# Owner: Noshin Anjum Nijhum
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from app.core.access import Db, Registry, subject_for_actor, tenant
from app.core.auth import CurrentActor
from app.core.contracts import Purpose, RecordRef, Role
from app.features.secure_access.access_keys import OperatorActor
from app.features.secure_access.access_keys import router as approval
from app.features.secure_access.exports import router as downloads
from app.features.storage_retention.models import LinkedRecord
from app.features.storage_retention.services import utcnow

router = APIRouter(prefix="/secure-access", tags=["Secure access"])
router.include_router(approval)
router.include_router(downloads)


class MaskValue(BaseModel):
    field: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
    value: str = Field(min_length=1, max_length=300)
    purpose: Purpose


@router.post("/vault/{record_id}", status_code=201)
def mask_value(record_id: UUID, body: MaskValue, actor: OperatorActor, db: Db, services: Registry) -> dict:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.COMPANY_DEVELOPER)
    with db.begin():
        record = db.scalar(select(LinkedRecord).where(
            LinkedRecord.company_id == company, LinkedRecord.id == record_id,
        ))
        if record is None:
            raise HTTPException(404, "Linked record not found.")
        subject_for_actor(db, company, record.subject_id, lock=True)
        db.refresh(record, with_for_update=True)
        if body.field not in record.values and len(record.values) >= 12:
            raise HTTPException(422, "A record can contain up to 12 protected fields.")
        ref = RecordRef(company_id=company, subject_id=record.subject_id, record_id=record.id,
                        version=record.version + 1)
        token = services.secure_access.store_token(actor, ref, body.purpose, body.value)
        record.values = {**record.values, body.field: {"kind": "token", "value": token}}
        record.version, record.updated_at = ref.version, utcnow()
        db.flush()
        services.storage_retention.enqueue_restricted_sync(db, ref)
    return {"token": token, "record_id": record_id, "state": "pending"}


@router.get("/vault")
def masked_records(actor: CurrentActor, db: Db) -> list[dict]:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.COMPANY_DEVELOPER)
    return [{
        "id": row.id, "name": row.label, "subject_id": row.subject_id,
        "masked": [key for key, value in row.values.items() if value["kind"] == "token"],
    } for row in db.scalars(select(LinkedRecord).where(LinkedRecord.company_id == company).limit(100))]
