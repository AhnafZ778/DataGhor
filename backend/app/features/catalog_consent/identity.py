# Owner: Anik Rahman
import hashlib
import hmac
import json
import secrets
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.access import Db
from app.core.auth import SessionInfo, issue_session
from app.core.config import Settings, settings
from app.core.contracts import Actor, Role
from app.core.db import sessions
from app.core.demo import COMPANY_ID, STAFF_EMAILS, demo_actor
from app.core.models import Company, Subject
from app.features.catalog_consent.models import Account, CompanyApplication
from app.features.catalog_consent.otp import send_code
from app.features.integration.models import StoreConnection
from app.features.secure_access.models import ApiKey
from app.features.storage_retention.services import seal_payload

router = APIRouter(prefix="/session", tags=["Registration and sign-in"])
Email = Annotated[str, StringConstraints(
    strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$",
)]
Username = Annotated[str, StringConstraints(
    strip_whitespace=True, to_lower=True, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$",
)]
Secret = Annotated[str, StringConstraints(min_length=10, max_length=128)]
# Redis expires the challenge after five minutes.
OTP_LIFETIME = 300


class Registration(BaseModel):
    kind: Literal["customer", "company"]
    username: Username
    name: str = Field(min_length=2, max_length=120)
    email: Email
    phone: str = Field(pattern=r"^\+8801[3-9]\d{8}$")
    password: Secret
    nid: str | None = Field(None, pattern=r"^(\d{10}|\d{13}|\d{17})$")
    trade_license: str | None = Field(None, min_length=3, max_length=100)
    registration_number: str | None = Field(None, min_length=3, max_length=35)


class SignIn(BaseModel):
    username: Username
    password: Secret


class Confirm(BaseModel):
    challenge: UUID
    code: str = Field(pattern=r"^[0-9]{6}$")


class Challenge(BaseModel):
    challenge: UUID
    delivery: Literal["demo", "email"]
    demo_code: str | None = None


@lru_cache
def redis_client() -> Redis:
    return Redis.from_url(settings().redis_url, decode_responses=True, socket_timeout=3)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt if salt is not None else secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 << 20)
    return f"{salt.hex()}:{derived.hex()}"


def check_password(password: str, stored: str) -> bool:
    return hmac.compare_digest(hash_password(password, bytes.fromhex(stored.split(":")[0])), stored)


def otp_digest(challenge: UUID, code: str) -> str:
    secret = settings().session_secret
    if secret is None:
        raise HTTPException(503, "One-time verification is unavailable.")
    return hmac.digest(secret.get_secret_value().encode(), f"{challenge}:{code}".encode(), "sha256").hex()


def seed_staff() -> None:
    config = settings()
    if not config.demo_mode or not config.admin_password or not config.reviewer_password:
        return
    passwords = {
        Role.COMPANY_DEVELOPER: config.admin_password,
        Role.COMPLIANCE_OFFICER: config.reviewer_password,
    }
    with sessions("main").begin() as db:
        for role, secret in passwords.items():
            actor = demo_actor(role)
            email = STAFF_EMAILS[role]
            account = db.get(Account, actor.actor_id)
            password = secret.get_secret_value()
            if account is None:
                db.add(Account(id=actor.actor_id, company_id=COMPANY_ID, email=email,
                               username=email.split("@")[0], phone="", password_hash=hash_password(password), role=role))
            elif (account.email, account.role, account.company_id) != (email, role, COMPANY_ID):
                raise RuntimeError("Demo staff identity conflicts with an existing account.")
            elif not check_password(password, account.password_hash):
                account.password_hash = hash_password(password)


def require_customer_enrollment(db: Db, company_id: UUID) -> None:
    """Serialize new Padma profiles with disconnects, including re-enrollment after erasure."""
    if not settings().pairing_secret or company_id != COMPANY_ID:
        return
    store = db.get(StoreConnection, company_id, with_for_update=True)
    ref = store.key_ids.get("company") if store else None
    key = db.get(ApiKey, UUID(ref), with_for_update=True) if ref else None
    if not key or key.company_id != company_id or key.revoked_at or key.paused_case_id:
        raise HTTPException(403, "Connect Padma Market to DataGhor before adding a customer.")


@router.post("/register", status_code=201)
def register(body: Registration, db: Db) -> dict:
    if body.username in {"admin", "reviewer"}:
        raise HTTPException(409, "That username is taken. Choose another one.")
    account_id = uuid4()
    if body.kind == "customer":
        if not body.nid:
            raise HTTPException(422, "Enter the customer's NID.")
        if not settings().demo_mode:
            raise HTTPException(503, "Customer enrollment is available in the coursework demo.")
        company_id, subject_id, role = COMPANY_ID, uuid4(), Role.CUSTOMER
        nonce, ciphertext = seal_payload(f"account-identity:{account_id}", {"nid": body.nid})
    else:
        if not (body.trade_license and body.registration_number):
            raise HTTPException(422, "Provide a trade license and a TIN or BIN.")
        company_id, subject_id, role = uuid4(), None, Role.COMPANY_DEVELOPER
        nonce = ciphertext = None
    account = Account(
        id=account_id, company_id=company_id, subject_id=subject_id, email=body.email, username=body.username,
        phone=body.phone, password_hash=hash_password(body.password), role=role,
        identity_nonce=nonce, identity_ciphertext=ciphertext,
    )
    try:
        with db.begin():
            if subject_id:
                require_customer_enrollment(db, company_id)
                db.add(Subject(id=subject_id, company_id=company_id, display_name=body.name))
                db.flush()
            else:
                db.add(Company(id=company_id, name=body.name))
                db.flush()
                db.add(CompanyApplication(
                    company_id=company_id, trade_license=body.trade_license,
                    registration_number=body.registration_number, officer_email=body.email,
                    state="pending",
                ))
            db.add(account)
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == "catalog_accounts_username_key":
            raise HTTPException(409, "That username is taken. Choose another one.") from exc
        raise HTTPException(409, "Could not create this account. Try signing in.") from exc
    return {"registered": True, "role": role}


def local_challenge(config: Settings, email: str) -> bool:
    """Decide whether demo mode shows the code on screen instead of emailing it.

    Demo staff and .test accounts never receive mail. With Resend set
    up, every other address gets its code by email. Setting a demo recipient
    narrows that to the one address.
    """
    if not config.demo_mode:
        return False
    if email.lower() in STAFF_EMAILS.values():
        return True
    if not config.resend_api_key or email.lower().endswith(".test"):
        return True
    recipient = config.resend_demo_recipient
    return bool(recipient) and email.lower() != recipient.lower()


def send_otp(email: str, code: str) -> None:
    send_code(settings(), email, code)


@router.post("/login")
def begin_login(body: SignIn, request: Request, db: Db) -> Challenge:
    redis = redis_client()
    ip = request.client.host if request.client else "unknown"
    try:
        for label, limit in ((body.username, 6), (ip, 60)):
            key = "login-rate:" + hashlib.sha256(label.encode()).hexdigest()
            with redis.pipeline() as pipe:
                attempts, _ = pipe.incr(key).expire(key, OTP_LIFETIME, nx=True).execute()
            if attempts > limit:
                raise HTTPException(429, "Too many sign-in attempts. Try again in five minutes.")
        account = db.scalar(select(Account).where(Account.username == body.username))
        if account is None:
            hash_password(body.password, b"\x00" * 16)
            raise HTTPException(401, "Username or password is incorrect.")
        if not check_password(body.password, account.password_hash):
            raise HTTPException(401, "Username or password is incorrect.")
        challenge, code = uuid4(), f"{secrets.randbelow(1_000_000):06d}"
        demo = local_challenge(settings(), account.email)
        if not demo:
            send_otp(account.email, code)
        redis.setex(f"otp:{challenge}", OTP_LIFETIME, json.dumps([str(account.id), otp_digest(challenge, code)]))
    except RedisError as exc:
        raise HTTPException(503, "Sign-in verification is temporarily unavailable.") from exc
    return Challenge(challenge=challenge, delivery="demo" if demo else "email", demo_code=code if demo else None)


@router.post("/verify")
def verify_login(body: Confirm, response: Response, db: Db) -> SessionInfo:
    try:
        stored = redis_client().getdel(f"otp:{body.challenge}")
    except RedisError as exc:
        raise HTTPException(503, "Sign-in verification is temporarily unavailable.") from exc
    if stored:
        account_id, expected = json.loads(stored)
        if hmac.compare_digest(expected, otp_digest(body.challenge, body.code)):
            with db.begin():
                account = db.scalar(select(Account).where(Account.id == UUID(account_id)).with_for_update())
                if account is None:
                    raise HTTPException(401, "This account is unavailable. Sign in again.")
                if account.role == Role.CUSTOMER:
                    subject = db.get(Subject, account.subject_id) if account.subject_id else None
                    if subject is None or subject.company_id != account.company_id:
                        raise HTTPException(401, "This customer account is unavailable.")
                    if subject.erased_at is not None:
                        if not settings().demo_mode:
                            raise HTTPException(401, "This customer account is unavailable.")
                        require_customer_enrollment(db, subject.company_id)
                        fresh_subject = Subject(id=uuid4(), company_id=subject.company_id, display_name="Customer")
                        db.add(fresh_subject)
                        db.flush()
                        account.subject_id = fresh_subject.id
                actor = Actor(
                    actor_id=account.id, role=Role(account.role), company_id=account.company_id,
                    subject_id=account.subject_id,
                )
            issue_session(response, actor)
            return SessionInfo(**actor.model_dump(), demo=actor == demo_actor(actor.role))
    raise HTTPException(401, "The code was incorrect, used, or expired. Sign in again for a new code.")
