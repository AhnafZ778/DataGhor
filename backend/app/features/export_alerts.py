"""Block repeated bulk exports in the request transaction. Send mail after commit."""
import hmac
import smtplib
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from html import escape
from uuid import UUID, uuid4

import httpx
from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, String, select
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.core.db import MainBase, sessions
from app.core.demo import COMPANY_ID
from app.features.gateway import event
from app.features.secure_access.models import ApiKey

BLOCK_LIMIT = 4


class ExportAlert(MainBase):
    __tablename__ = "export_alerts"
    __table_args__ = (ForeignKeyConstraint(
        ["company_id", "request_id"], ["export_reviews.company_id", "export_reviews.request_id"],
    ),)

    key_id: Mapped[UUID] = mapped_column(ForeignKey("secure_api_keys.id"), primary_key=True)
    company_id: Mapped[UUID]
    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    mail_id: Mapped[UUID] = mapped_column(default=uuid4)
    failure: Mapped[str | None] = mapped_column(String(160))
    channel: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(default=0)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def channel_for(company):
    # The demonstration has one configured administrator. Never route another
    # tenant's incidents to the Padma inbox or fall back to the OTP recipient.
    cfg = settings()
    if cfg.demo_mode and company == COMPANY_ID:
        return cfg.alert_channel
    return "disabled"


def count_bulk_block(db, row, actor):
    # authorize() holds this key's row lock. Only newly reserved requests enter here.
    key = db.get(ApiKey, row.key_id)
    key.bulk_blocks += 1
    paused = key.bulk_blocks >= BLOCK_LIMIT
    row.decision = {**row.decision, "bulk_attempt": key.bulk_blocks,
                    "bulk_limit": BLOCK_LIMIT, "staff_key_paused": paused}
    if not paused:
        return
    key.paused_case_id = row.request_id
    channel = channel_for(row.company_id)
    status = "disabled" if channel == "disabled" else "pending"
    row.decision = {**row.decision, "email_queued": status == "pending"}
    db.add(ExportAlert(key_id=key.id, company_id=row.company_id, request_id=row.request_id,
                       channel=channel, status=status, due_at=datetime.now(UTC)))
    row.events = [*row.events, event("Staff key paused automatically", actor),
                  event("Admin email queued" if status == "pending" else "Admin email not configured", actor)]


def recovery_proof(job):
    secret = settings().session_secret
    if not secret:
        raise ValueError("No signing key")
    data = f"staff-recovery/v1/{job.company_id}/{job.key_id}/{job.request_id}/{job.channel}/{job.mail_id}"
    return hmac.digest(secret.get_secret_value().encode(), data.encode(), "sha256").hex()


def expired(job):
    return bool(job.accepted_at and job.accepted_at + timedelta(minutes=30) <= datetime.now(UTC))


def can_resend(job):
    return (channel_for(job.company_id) in {"resend", "local"}
            and job.status != "pending"
            and (job.accepted_at or job.due_at) <= datetime.now(UTC) - timedelta(minutes=1))


def send_alert(job, cfg):
    subject = "DataGhor | Staff API key paused after four blocked exports"
    link = f"{cfg.public_origin.rstrip('/')}/?case={job.request_id}#protection&restore={recovery_proof(job)}"
    summary = (
        "DataGhor blocked four bulk exports from Padma Market using the same staff key. "
        "No records were released. Access through this paired store is paused."
    )
    action = "If you recognize this activity, click Reactivate key on the DataGhor computer. This restores access immediately when signed in as company admin. The button works once for 30 minutes."
    text = f"{subject}\n\n{summary}\n\n{action}\n{link}\n\nCase ID  {job.request_id}"
    html = (
        '<div style="max-width:540px;padding:22px;font:17px/1.5 sans-serif;color:#162b45">'
        '<b style="color:#174d9b">DataGhor &nbsp; / &nbsp; Padma Market</b>'
        '<h2 style="margin:12px 0;color:#9f2439">Staff API key paused</h2>'
        f'<p>{summary}</p><p>{action}</p>'
        f'<a href="{escape(link)}" target="_blank" rel="noreferrer" style="display:inline-block;'
        'padding:11px 18px;border-radius:8px;background:#174d9b;color:white;text-decoration:none;'
        'font-weight:bold">Reactivate key</a>'
        f'<p style="color:#475d72;font-size:14px">Case ID &nbsp; {job.request_id}</p></div>'
    )
    if job.channel == "local":
        message = EmailMessage()
        message["From"] = "alerts@dataghor.test"
        message["To"] = "admin@padma.test"
        message["Subject"] = subject
        message["Message-ID"] = f"<{job.mail_id}@dataghor.test>"
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        with smtplib.SMTP("mailpit", 1025, timeout=5) as server:
            server.send_message(message)
        return
    if job.channel != "resend" or not (cfg.alert_resend_key and cfg.alert_from and cfg.alert_to):
        raise ValueError("Missing alert settings")
    response = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": "Bearer " + cfg.alert_resend_key.get_secret_value(),
                 "Idempotency-Key": f"staff-paused/{job.mail_id}"},
        json={"from": cfg.alert_from, "to": [cfg.alert_to], "subject": subject, "text": text, "html": html},
        timeout=6,
    )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or not body.get("id"):
        raise ValueError("Missing provider receipt")


def deliver_export_alert():
    with sessions("main").begin() as db:
        job = db.scalar(select(ExportAlert).where(
            ExportAlert.status == "pending", ExportAlert.due_at <= datetime.now(UTC),
        ).order_by(ExportAlert.due_at).limit(1).with_for_update(skip_locked=True))
        if not job:
            return
        # Never upgrade queued demo messages to external mail after a settings change.
        if job.channel != channel_for(job.company_id):
            job.status = "disabled"
            return
        job.attempts += 1
        try:
            send_alert(job, settings())
        except (OSError, httpx.HTTPError, ValueError) as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                code = exc.response.status_code
                job.failure = {
                    401: "Resend rejected the API key. Check the worker settings.",
                    403: "Resend refused delivery. Verify the sender domain and administrator inbox.",
                    422: "Resend rejected the email settings. Check the sender and recipient.",
                }.get(code, f"Email provider returned HTTP {code}. Try again later.")
            elif isinstance(exc, ValueError):
                job.failure = "Check the email settings and provider response."
            else:
                job.failure = "The mail service could not be reached. Check network access and retry."
            # Provider responses may contain private values. Keep only delivery state.
            if job.attempts >= 4:
                job.status = "failed"
            else:
                job.due_at = datetime.now(UTC) + timedelta(seconds=5 * 3 ** (job.attempts - 1))
        else:
            job.status = "local" if job.channel == "local" else "accepted"
            job.failure = None
            job.accepted_at = datetime.now(UTC)
