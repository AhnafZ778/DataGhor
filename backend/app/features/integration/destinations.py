"""Optional, read-only Supabase approval for a company/partner pair."""
from hashlib import sha256
from typing import Literal
from uuid import UUID

import httpx

from app.core.config import settings

DestinationError = Literal["destination_not_approved", "destination_check_unavailable"]


def destination_denial(company: UUID, partner: UUID) -> DestinationError | None:
    config = settings()
    if not config.supabase_destinations:
        return None
    if not config.supabase_url or not config.supabase_publishable_key:
        return "destination_check_unavailable"

    tag = sha256(f"{company}:{partner}".encode()).hexdigest()
    try:
        response = httpx.get(
            config.supabase_url.rstrip("/") + "/rest/v1/dataghor_destinations",
            headers={"apikey": config.supabase_publishable_key.get_secret_value(),
                     "Cache-Control": "no-cache"},
            params={"select": "destination_tag", "destination_tag": "eq." + tag, "enabled": "is.true"},
            timeout=2, follow_redirects=False,
        )
        if response.status_code != 200:
            return "destination_check_unavailable"
        rows = response.json()
    except (httpx.HTTPError, ValueError):
        return "destination_check_unavailable"
    if rows == []:
        return "destination_not_approved"
    if rows != [{"destination_tag": tag}]:
        return "destination_check_unavailable"
    return None
