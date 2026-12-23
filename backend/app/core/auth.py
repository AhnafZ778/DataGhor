from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadData, URLSafeTimedSerializer
from pydantic import ValidationError

from app.core.config import settings
from app.core.contracts import Actor, Role
from app.core.db import sessions
from app.core.demo import STAFF_EMAILS, demo_actor
from app.core.models import Subject

router = APIRouter(prefix="/session", tags=["Session"])
SESSION_SECONDS = 3600


def session_cookie_name() -> str:
    return settings().session_namespace + "_session"


def account_cookie_name() -> str:
    return settings().session_namespace + "_saved_account"


def signer() -> URLSafeTimedSerializer:
    secret = settings().session_secret
    if secret is None:
        raise HTTPException(503, "Session signing is unavailable.")
    # Retire cookies issued through the role picker when staff sign-in is enabled.
    salt = "dataghor-staff-v1" if settings().admin_password else "dataghor-session-v1"
    return URLSafeTimedSerializer(secret.get_secret_value(), salt=salt)


def set_session_cookie(response: Response, name: str, token: str) -> None:
    response.set_cookie(
        name,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=settings().secure_cookies,
        samesite="strict",
        path="/",
    )


def issue_session(response: Response, actor: Actor) -> None:
    set_session_cookie(response, session_cookie_name(), signer().dumps(actor.model_dump(mode="json")))
    response.delete_cookie(account_cookie_name(), path="/")


def read_actor_cookie(token: str | None) -> Actor | None:
    if not token:
        return None
    try:
        return Actor.model_validate(signer().loads(token, max_age=SESSION_SECONDS))
    except (BadData, ValidationError):
        return None


def require_same_origin(request: Request) -> None:
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        if request.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
            raise HTTPException(403, "Send the request from the DataGhor workspace.")


def has_active_subject(actor: Actor) -> bool:
    if actor.role != Role.CUSTOMER or actor == demo_actor(Role.CUSTOMER):
        return True
    with sessions("main")() as db:
        subject = db.get(Subject, actor.subject_id) if actor.subject_id else None
        return subject is not None and subject.company_id == actor.company_id and subject.erased_at is None


def require_active_customer(actor: Actor) -> None:
    if not has_active_subject(actor):
        detail = "This customer record was erased. Sign in again to start a fresh demo customer."
        if not settings().demo_mode:
            detail = "This customer account is unavailable."
        raise HTTPException(401, detail)


def current_actor(request: Request) -> Actor:
    token = request.cookies.get(session_cookie_name())
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    require_same_origin(request)
    actor = read_actor_cookie(token)
    if actor is None:
        raise HTTPException(401, "Your session has expired. Sign in again.")
    require_active_customer(actor)
    return actor


CurrentActor = Annotated[Actor, Depends(current_actor)]


class SessionInfo(Actor):
    demo: bool
    can_return_to_account: bool = False


def account_from_cookie(token: str | None) -> Actor | None:
    actor = read_actor_cookie(token)
    if actor is not None and actor != demo_actor(actor.role):
        return actor
    return None


def can_use_account(token: str | None) -> bool:
    actor = account_from_cookie(token)
    return actor is not None and has_active_subject(actor)


@router.get("/mode")
def session_mode() -> dict:
    config = settings()
    if config.demo_mode and config.pairing_secret:
        return {"demo": True, "pairing": True}
    return {"demo": config.demo_mode}


@router.get("")
def read_session(actor: CurrentActor, request: Request) -> SessionInfo:
    demo = actor == demo_actor(actor.role)
    return SessionInfo(
        **actor.model_dump(), demo=demo,
        can_return_to_account=demo and can_use_account(request.cookies.get(account_cookie_name())),
    )


@router.delete("", status_code=204)
def sign_out(response: Response) -> None:
    response.delete_cookie(session_cookie_name(), path="/")
    response.delete_cookie(account_cookie_name(), path="/")


@router.post("/demo/{role}")
def start_demo_session(role: Role, request: Request, response: Response) -> SessionInfo:
    if not settings().demo_mode or (settings().admin_password and role in (*STAFF_EMAILS, Role.SYSTEM_ADMIN)):
        raise HTTPException(404, "Demo sessions are disabled.")
    require_same_origin(request)
    token = request.cookies.get(session_cookie_name())
    has_account = can_use_account(request.cookies.get(account_cookie_name()))
    if token and can_use_account(token):
        set_session_cookie(response, account_cookie_name(), token)
        has_account = True
    actor = demo_actor(role)
    set_session_cookie(response, session_cookie_name(), signer().dumps(actor.model_dump(mode="json")))
    return SessionInfo(**actor.model_dump(), demo=True, can_return_to_account=has_account)


@router.post("/account")
def restore_account(request: Request, response: Response) -> SessionInfo:
    require_same_origin(request)
    token = request.cookies.get(account_cookie_name())
    actor = account_from_cookie(token)
    if not token or actor is None:
        raise HTTPException(401, "Your saved account session is unavailable. Sign in again.")
    require_active_customer(actor)
    set_session_cookie(response, session_cookie_name(), token)
    response.delete_cookie(account_cookie_name(), path="/")
    return SessionInfo(**actor.model_dump(), demo=False)
