"""Read-only Prisma API approval for a company/partner pair.

Prisma's API never returns stored values, but it does say whether a key exists.
A recipient is approved while its key exists in the project's destination group.
"""
from hashlib import sha256
from typing import Literal
from uuid import UUID

import httpx

from app.core.config import settings

DestinationError = Literal["destination_not_approved", "destination_check_unavailable"]
API = "https://api.prisma.io/v1"
GROUP = "dataghor-destinations"


def destination_key(company: UUID, partner: UUID) -> str:
    """A hash, so no customer data or names are sent."""
    return "APPROVED_" + sha256(f"{company}:{partner}".encode()).hexdigest().upper()


def destination_denial(company: UUID, partner: UUID) -> DestinationError | None:
    config = settings()
    if not config.prisma_destinations:
        return None
    if not config.prisma_service_token or not config.prisma_project_id:
        return "destination_check_unavailable"

    key = destination_key(company, partner)
    try:
        response = httpx.get(
            f"{API}/projects/{config.prisma_project_id}/variable-groups/{GROUP}/variables/{key}",
            headers={"Authorization": "Bearer " + config.prisma_service_token.get_secret_value(),
                     "Cache-Control": "no-cache"},
            timeout=3, follow_redirects=False,
        )
        if response.status_code == 404:
            return "destination_not_approved"
        if response.status_code != 200 or response.json()["data"]["key"] != key:
            return "destination_check_unavailable"
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return "destination_check_unavailable"
    return None
