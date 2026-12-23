from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.auth import router as session
from app.core.contracts import Services
from app.core.health import router as health
from app.core.overview import router as overview
from app.features.catalog_consent import runtime as catalog_runtime
from app.features.catalog_consent.router import router as catalog
from app.features.incidents import router as incidents
from app.features.integration.pairing import router as pairing
from app.features.integration.protection import router as protection
from app.features.integration.router import router as integration
from app.features.integration.selection import router as selection
from app.features.partner_corrections import runtime as partners_runtime
from app.features.partner_corrections.router import router as partners
from app.features.secure_access import runtime as secure_runtime
from app.features.secure_access.router import router as secure
from app.features.storage_retention import runtime as storage_runtime
from app.features.storage_retention.compliance import router as storage_compliance
from app.features.storage_retention.router import router as storage
from app.features.storage_retention.services import StorageUnavailable


def build_services() -> Services:
    services = Services()
    for feature in (catalog_runtime, storage_runtime, secure_runtime, partners_runtime):
        feature.register(services)
    return services


app = FastAPI(title="DataGhor")
app.state.services = build_services()
api = APIRouter(prefix="/api/v1")
for router in (health, session, overview, catalog, storage, storage_compliance, secure, partners, integration):
    api.include_router(router)
api.include_router(pairing)
api.include_router(selection)
api.include_router(incidents)
api.include_router(protection, prefix="/integration")
app.include_router(api)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    fields = {
        str(error["loc"][-1]).replace("_", " ") for error in exc.errors()
        if error.get("loc")
    }
    detail = "Check " + ", ".join(sorted(fields)) + "." if fields else "Check the request fields."
    return JSONResponse({"detail": detail}, status_code=422)


@app.exception_handler(StorageUnavailable)
async def storage_unavailable(request: Request, exc: StorageUnavailable) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=503)
