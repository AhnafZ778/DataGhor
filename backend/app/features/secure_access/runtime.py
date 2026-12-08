

from app.core.contracts import Services
from app.features.secure_access.vault import VaultService


def register(services: Services) -> None:
    services.secure_access = VaultService()


def seed() -> None:
    pass
