# Owner: Anik Rahman
import hashlib
import hmac
import json
import secrets
import smtplib
from email.message import EmailMessage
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
from app.core.config import settings
from app.core.contracts import Actor, Role
from app.core.demo import COMPANY_ID
from app.core.models import Company, Subject
from app.features.catalog_consent.models import Account, CompanyApplication
from app.features.storage_retention.services import seal_payload

router = APIRouter(prefix="/session", tags=["Registration and sign-in"])
Email = Annotated[str, StringConstraints(
    strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$",
)]
Secret = Annotated[str, StringConstraints(min_length=10, max_length=128)]
OTP_LIFETIME = 300


class Registration(BaseModel):
    kind: Literal["customer", "company"]
    name: str = Field(min_length=2, max_length=120)
    email: Email
    phone: str = Field(pattern=r"^\+8801[3-9]\d{8}$")
    password: Secret
    nid: str | None = Field(None, pattern=r"^(\d{10}|\d{13}|\d{17})$")
    trade_license: str | None = Field(None, min_length=3, max_length=100)
    registration_number: str | None = Field(None, min_length=3, max_length=35)
    officer_email: Email | None = None


class SignIn(BaseModel):
    email: Email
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


@router.post("/register", status_code=201)
def register(body: Registration, db: Db) -> dict:
    account_id = uuid4()
    if body.kind == "customer":
        if not body.nid:
            raise HTTPException(422, "Enter the customer's NID.")
        if not settings().demo_mode:
            raise HTTPException(503, "Customer enrollment is available in the coursework demo.")
        company_id, subject_id, role = COMPANY_ID, uuid4(), Role.CUSTOMER
        nonce, ciphertext = seal_payload(f"account-identity:{account_id}", {"nid": body.nid})
    else:
        if not (body.trade_license and body.registration_number and body.officer_email):
            raise HTTPException(422, "Provide a trade license, TIN or BIN, and officer email.")
        company_id, subject_id, role = uuid4(), None, Role.COMPANY_DEVELOPER
        nonce = ciphertext = None
    account = Account(
        id=account_id, company_id=company_id, subject_id=subject_id, email=body.email,
        phone=body.phone, password_hash=hash_password(body.password), role=role,
        identity_nonce=nonce, identity_ciphertext=ciphertext,
    )
    try:
        with db.begin():
            if subject_id:
                db.add(Subject(id=subject_id, company_id=company_id, display_name=body.name))
                db.flush()
            else:
                db.add(Company(id=company_id, name=body.name))
                db.flush()
                db.add(CompanyApplication(
                    company_id=company_id, trade_license=body.trade_license,
                    registration_number=body.registration_number, officer_email=body.officer_email,
                    state="pending",
                ))
            db.add(account)
    except IntegrityError as exc:
        raise HTTPException(409, "Could not create this account. Try signing in.") from exc
    return {"registered": True, "role": role}


def send_otp(email: str, code: str) -> None:
    config = settings()
    if not config.smtp_host or not config.smtp_from:
        raise HTTPException(503, "OTP delivery has not been configured.")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = config.smtp_from, email, "DataGhor verification"
    message.set_content(f"Your DataGhor verification code is {code}. It expires in five minutes.")
    try:
        with smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=8) as mail:
            if config.smtp_username and config.smtp_password:
                mail.login(config.smtp_username, config.smtp_password.get_secret_value())
            mail.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise HTTPException(503, "OTP delivery failed. Please try again.") from exc


@router.post("/login")
def begin_login(body: SignIn, request: Request, db: Db) -> Challenge:
    redis = redis_client()
    ip = request.client.host if request.client else "unknown"
    try:
        for label, limit in ((body.email, 6), (ip, 60)):
            key = "login-rate:" + hashlib.sha256(label.encode()).hexdigest()
            with redis.pipeline() as pipe:
                attempts, _ = pipe.incr(key).expire(key, OTP_LIFETIME, nx=True).execute()
            if attempts > limit:
                raise HTTPException(429, "Too many sign-in attempts. Try again in five minutes.")
        account = db.scalar(select(Account).where(Account.email == body.email))
        if account is None:
            hash_password(body.password, b"\x00" * 16)
            raise HTTPException(401, "Email or password is incorrect.")
        if not check_password(body.password, account.password_hash):
            raise HTTPException(401, "Email or password is incorrect.")
        challenge, code = uuid4(), f"{secrets.randbelow(1_000_000):06d}"
        demo = settings().demo_mode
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
                        fresh_subject = Subject(id=uuid4(), company_id=subject.company_id, display_name="Customer")
                        db.add(fresh_subject)
                        db.flush()
                        account.subject_id = fresh_subject.id
                actor = Actor(
                    actor_id=account.id, role=Role(account.role), company_id=account.company_id,
                    subject_id=account.subject_id,
                )
            issue_session(response, actor)
            return SessionInfo(**actor.model_dump(), demo=False)
    raise HTTPException(401, "The code was incorrect, used, or expired. Sign in again for a new code.")
