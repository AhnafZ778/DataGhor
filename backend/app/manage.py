import argparse
import logging
from time import monotonic, sleep

from alembic import command
from alembic.config import Config
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.demo import seed_foundation
from app.core.health import WORKER_HEARTBEAT
from app.features.catalog_consent import runtime as catalog_runtime
from app.features.catalog_consent.identity import seed_staff
from app.features.export_alerts import deliver_export_alert
from app.features.integration.scans import scan_configured_sources
from app.features.partner_corrections import runtime as partners_runtime
from app.features.partner_corrections.notification_delivery import deliver_pending_notices
from app.features.secure_access import runtime as secure_runtime
from app.features.storage_retention import runtime
from app.features.storage_retention.services import StorageUnavailable, anchor_receipts
from app.main import build_services


def migrate() -> None:
    for target in ("main", "dhaka"):
        command.upgrade(Config("alembic.ini", ini_section=target), "heads")


def seed() -> None:
    if not settings().demo_mode:
        raise SystemExit("Fixture loading requires DATAGHOR_DEMO_MODE=true.")
    seed_foundation()
    seed_staff()
    for feature in (catalog_runtime, runtime, secure_runtime, partners_runtime):
        feature.seed()


def worker() -> None:
    services = build_services()
    logger = logging.getLogger("dataghor.worker")
    next_scan = monotonic()
    report_at = next_scan
    heartbeat = Redis.from_url(settings().redis_url, socket_connect_timeout=1, socket_timeout=1)
    while True:
        try:
            deliver_export_alert()
            runtime.work_once(services)
            if monotonic() >= next_scan:
                next_scan = monotonic() + 15
                scan_configured_sources()
                deliver_pending_notices()
                if settings().receipt_key:
                    anchor_receipts()
            if settings().demo_mode and monotonic() >= report_at:
                report_at = monotonic() + 5
                heartbeat.set(WORKER_HEARTBEAT, "active", ex=30)
        except (SQLAlchemyError, RedisError, StorageUnavailable) as exc:
            logger.warning("Database work interrupted (%s).", type(exc).__name__)
        sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("migrate", "seed", "worker"))
    action = parser.parse_args().action
    logging.basicConfig(level=logging.INFO)
    {"migrate": migrate, "seed": seed, "worker": worker}[action]()
