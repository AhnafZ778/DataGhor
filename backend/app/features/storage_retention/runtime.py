

from app.core.contracts import Services
from app.features.storage_retention.services import StorageService, sync_due


def register(services: Services) -> None:
    services.storage_retention = StorageService()


def seed() -> None:
    pass


def work_once(services: Services) -> int:
    return sync_due()
