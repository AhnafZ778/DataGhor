# Owner: Noshin Anjum Nijhum
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.contracts import Services
from app.features.integration.models import ExportPage, SourceJob
from app.features.secure_access.models import ExportRequest
from app.features.secure_access.vault import VaultService


def erase(db: Session, company_id: UUID, subject_id: UUID, action_id: UUID) -> None:
    db.execute(delete(ExportPage).where(ExportPage.job_id.in_(select(SourceJob.id).where(
        SourceJob.company_id == company_id, SourceJob.subject_id == subject_id,
    ))))
    db.execute(delete(ExportRequest).where(
        ExportRequest.company_id == company_id, ExportRequest.subject_id == subject_id,
    ))


def register(services: Services) -> None:
    services.secure_access = VaultService()
    services.erasure_cleanups["secure_access"] = erase


def seed() -> None:
    pass
