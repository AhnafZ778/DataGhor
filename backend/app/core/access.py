from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.contracts import Actor, Role, Services
from app.core.db import main_session
from app.core.models import Subject

Db = Annotated[Session, Depends(main_session)]


def service_registry(request: Request) -> Services:
    return request.app.state.services


Registry = Annotated[Services, Depends(service_registry)]


def tenant(actor: Actor, *roles: Role) -> UUID:
    if actor.role not in roles or actor.company_id is None:
        raise HTTPException(403, "Your role cannot perform this action.")
    return actor.company_id


def subject_for_actor(
    db: Session, company_id: UUID, subject_id: UUID | None, *, lock: bool = False
) -> Subject:
    query = select(Subject).where(Subject.company_id == company_id, Subject.id == subject_id)
    subject = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if subject is None:
        raise HTTPException(404, "Customer not found.")
    if subject.erasure_requested_at is not None or subject.erased_at is not None:
        raise HTTPException(409, "The customer record is being erased or has been erased.")
    return subject
