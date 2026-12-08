from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.access import Db, Registry, tenant
from app.core.auth import CurrentActor
from app.core.contracts import Category, Role
from app.features.catalog_consent.identity import router as identity
from app.features.catalog_consent.models import Finding
from app.features.catalog_consent.scanner import finding_view, scan

router = APIRouter()
router.include_router(identity)
catalog = APIRouter(prefix="/catalog-consent", tags=["Catalog and consent"])
class Review(BaseModel):
    category: Category


@catalog.get("/findings")
def findings(actor: CurrentActor, db: Db) -> list[dict]:
    company = tenant(actor, Role.COMPLIANCE_OFFICER, Role.COMPANY_DEVELOPER)
    rows = db.scalars(select(Finding).where(Finding.company_id == company).order_by(
        Finding.source, Finding.column_label,
    ).limit(300))
    return [{**finding_view(row).model_dump(), "source": row.source} for row in rows]


@catalog.post("/scans", status_code=201)
def start_scan(actor: CurrentActor, db: Db) -> dict:
    company = tenant(actor, Role.COMPANY_DEVELOPER, Role.COMPLIANCE_OFFICER)
    try:
        with db.begin():
            count = scan(company, db)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(502, "The scan source could not be read. Check its connection and permissions.") from exc
    return {"findings": count}


@catalog.put("/findings/{finding_id}")
def review(finding_id: UUID, body: Review, actor: CurrentActor, services: Registry):
    return services.catalog_consent.review_scan_finding(actor, finding_id, body.category)


router.include_router(catalog)
