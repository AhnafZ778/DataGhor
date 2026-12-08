
from fastapi import APIRouter

from app.features.partner_corrections.billing import router as billing

router = APIRouter(prefix="/partner-corrections", tags=["Partners and corrections"])
router.include_router(billing)
