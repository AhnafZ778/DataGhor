from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.features.integration.models import SourceJob, SourceLink


def enqueue(db: Session, company: UUID, subject: UUID, kind: str, action: UUID) -> bool:
    if db.get(SourceLink, (company, subject)) is None:
        return False
    now = datetime.now(UTC)
    if kind == "erase":
        db.execute(update(SourceJob).where(
            SourceJob.company_id == company, SourceJob.subject_id == subject,
            SourceJob.acknowledged_at.is_(None), SourceJob.superseded_at.is_(None),
        ).values(superseded_at=now))
    db.execute(insert(SourceJob).values(
        id=uuid4(), company_id=company, subject_id=subject, kind=kind, action_id=action, enqueued_at=now,
    ).on_conflict_do_nothing(index_elements=["company_id", "kind", "action_id"]))
    return True


def erasure_waiting(db: Session, company: UUID, action: UUID) -> bool:
    return db.scalar(select(SourceJob.id).where(
        SourceJob.company_id == company, SourceJob.kind == "erase", SourceJob.action_id == action,
        SourceJob.acknowledged_at.is_(None),
    )) is not None
