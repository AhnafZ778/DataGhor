import argparse
import logging
from time import sleep

from alembic import command
from alembic.config import Config
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.demo import seed_foundation
from app.features.catalog_consent import runtime as catalog_runtime
from app.features.partner_corrections import runtime as partners_runtime
from app.features.secure_access import runtime as secure_runtime
from app.features.storage_retention import runtime
from app.main import build_services


def migrate() -> None:
    for target in ("main", "dhaka"):
        command.upgrade(Config("alembic.ini", ini_section=target), "heads")


def seed() -> None:
    if not settings().demo_mode:
        raise SystemExit("Fixture loading requires DATAGHOR_DEMO_MODE=true.")
    seed_foundation()
    for feature in (catalog_runtime, runtime, secure_runtime, partners_runtime):
        feature.seed()


def worker() -> None:
    services = build_services()
    logger = logging.getLogger("dataghor.worker")
    while True:
        try:
            runtime.work_once(services)
        except SQLAlchemyError as exc:
            logger.warning("Database work interrupted (%s).", type(exc).__name__)
        sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("migrate", "seed", "worker"))
    action = parser.parse_args().action
    logging.basicConfig(level=logging.INFO)
    {"migrate": migrate, "seed": seed, "worker": worker}[action]()
