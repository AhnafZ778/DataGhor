from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadData, URLSafeTimedSerializer
from pydantic import ValidationError

from app.core.config import settings
from app.core.contracts import Actor, Role
from app.core.demo import demo_actor

router = APIRouter(prefix="/session", tags=["Session"])
COOKIE_NAME = "dataghor_session"
SESSION_SECONDS = 3600


def signer() -> URLSafeTimedSerializer:
    secret = settings().session_secret
    if secret is None:
        raise HTTPException(503, "Session signing is unavailable.")
    return URLSafeTimedSerializer(secret.get_secret_value(), salt="dataghor-session-v1")


def issue_session(response: Response, actor: Actor) -> None:
    response.set_cookie(
        COOKIE_NAME,
        signer().dumps(actor.model_dump(mode="json")),
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=settings().secure_cookies,
        samesite="strict",
        path="/",
    )


def current_actor(request: Request) -> Actor:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
            raise HTTPException(403, "Send the request from the DataGhor workspace.")
    try:
        return Actor.model_validate(signer().loads(token, max_age=SESSION_SECONDS))
    except (BadData, ValidationError) as exc:
        raise HTTPException(401, "Your session has expired. Sign in again.") from exc


CurrentActor = Annotated[Actor, Depends(current_actor)]


class SessionInfo(Actor):
    demo: bool


@router.get("/mode")
def session_mode() -> dict:
    return {"demo": settings().demo_mode}


@router.get("")
def read_session(actor: CurrentActor) -> SessionInfo:
    return SessionInfo(**actor.model_dump(), demo=settings().demo_mode)


@router.delete("", status_code=204)
def sign_out(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


@router.post("/demo/{role}")
def start_demo_session(role: Role, response: Response) -> SessionInfo:
    if not settings().demo_mode:
        raise HTTPException(404, "Demo sessions are disabled.")
    actor = demo_actor(role)
    issue_session(response, actor)
    return SessionInfo(**actor.model_dump(), demo=True)
