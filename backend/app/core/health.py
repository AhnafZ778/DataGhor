from fastapi import APIRouter, Response
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.db import engine

router = APIRouter(tags=["Health"])
WORKER_HEARTBEAT = "dataghor:demo-worker:heartbeat"


@router.get("/health")
def health(response: Response) -> dict[str, str]:
    state = {}
    for target in ("main", "dhaka"):
        try:
            with engine(target).connect() as connection:
                connection.execute(text("SELECT 1"))
            state[target] = "available"
        except SQLAlchemyError:
            state[target] = "unavailable"
    try:
        with Redis.from_url(settings().redis_url, socket_connect_timeout=1, socket_timeout=1) as client:
            client.ping()
        state["redis"] = "available"
    except RedisError:
        state["redis"] = "unavailable"
    if state["main"] != "available":
        response.status_code = 503
    return state
