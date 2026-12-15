import smtplib
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import or_, select

from app.core.config import settings
from app.core.db import sessions
from app.features.catalog_consent.models import Account
from app.features.partner_corrections.models import CustomerRightsNotice


def deliver_pending_notices() -> None:
    config = settings()
    if config.demo_mode or not config.smtp_host or not config.smtp_from:
        return
    now = datetime.now(UTC)
    with sessions("main").begin() as db:
        candidate = db.execute(select(CustomerRightsNotice, Account.email).join(
            Account, (Account.company_id == CustomerRightsNotice.company_id) &
            (Account.subject_id == CustomerRightsNotice.subject_id),
        ).where(
            CustomerRightsNotice.email_sent_at.is_(None),
            or_(CustomerRightsNotice.email_next_at.is_(None), CustomerRightsNotice.email_next_at <= now),
        ).order_by(CustomerRightsNotice.created_at).limit(1).with_for_update(
            skip_locked=True, of=CustomerRightsNotice,
        )).one_or_none()
        if candidate is None:
            return
        notice, address = candidate
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = config.smtp_from, address, "Your DataGhor correction request"
        message["Message-ID"] = f"<rights-{notice.id}@dataghor>"
        message.set_content("A decision is available in your DataGhor account. Sign in to read it.")
        notice.email_attempts += 1
        try:
            with smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=5) as mail:
                if config.smtp_username and config.smtp_password:
                    mail.login(config.smtp_username, config.smtp_password.get_secret_value())
                refused = mail.send_message(message)
                if refused:
                    raise smtplib.SMTPRecipientsRefused(refused)
                notice.email_sent_at = datetime.now(UTC)
        except (OSError, smtplib.SMTPException):
            notice.email_next_at = now + timedelta(seconds=min(2 ** min(notice.email_attempts, 10), 900))
