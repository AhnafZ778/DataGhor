
from fastapi import APIRouter

from app.features.catalog_consent.identity import router as identity

router = APIRouter()
router.include_router(identity)
catalog = APIRouter(prefix="/catalog-consent", tags=["Catalog and consent"])
router.include_router(catalog)
