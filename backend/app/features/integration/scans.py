from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.db import sessions
from app.core.models import Company
from app.features.catalog_consent.scanner import scan
from app.features.integration.models import SourceScan, StoreConnection


def scan_configured_sources() -> None:
    for key in settings().scan_connections:
        try:
            company_id = UUID(key)
        except ValueError:
            continue
        with sessions("main").begin() as db:
            if db.get(Company, company_id) is None:
                continue
            if settings().pairing_secret:
                connection = db.get(StoreConnection, company_id)
                if not connection or not connection.key_ids:
                    continue
            state = db.get(SourceScan, company_id)
            now = datetime.now(UTC)
            interval = timedelta(hours=12) if state and state.status == "complete" else timedelta(seconds=30)
            if state and now - state.scanned_at < interval:
                continue
            try:
                with db.begin_nested():
                    findings = scan(company_id, db)
            except (SQLAlchemyError, LookupError):
                findings, status = 0, "failed"
            else:
                status = "complete"
            if state is None:
                db.add(SourceScan(company_id=company_id, scanned_at=now, findings=findings, status=status))
            else:
                state.scanned_at, state.findings, state.status = now, findings, status
