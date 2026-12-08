
from fastapi import APIRouter

router = APIRouter()
catalog = APIRouter(prefix="/catalog-consent", tags=["Catalog and consent"])
router.include_router(catalog)
