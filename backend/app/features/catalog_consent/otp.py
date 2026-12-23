"""OTP transport. The helper's synthetic identities always use the local challenge."""
import re
import smtplib
from email.message import EmailMessage
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings


def send_code(config: Settings, email: str, code: str) -> None:
    subject = "DataGhor verification"
    text = f"Your DataGhor verification code is {code}. It expires in five minutes."
    if config.resend_api_key:
        if not config.resend_from or not re.fullmatch(r"[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+", email):
            raise HTTPException(503, "OTP delivery is unavailable.")
        try:
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={"Authorization": "Bearer " + config.resend_api_key.get_secret_value()},
                json={"from": config.resend_from, "to": [email], "subject": subject, "text": text},
                timeout=8, follow_redirects=False,
            )
            if response.status_code == 403:
                raise HTTPException(503, "Resend refused this address. Its test sender only emails the "
                                    "Resend account owner. Verify a domain to send to others.")
            response.raise_for_status()
            UUID(str(response.json()["id"]))
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise HTTPException(503, "OTP delivery failed. Please try again.") from None
        return

    if not config.smtp_host or not config.smtp_from:
        raise HTTPException(503, "OTP delivery has not been configured.")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = config.smtp_from, email, subject
    message.set_content(text)
    try:
        with smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=8) as mail:
            if config.smtp_username and config.smtp_password:
                mail.login(config.smtp_username, config.smtp_password.get_secret_value())
            mail.send_message(message)
    except (OSError, smtplib.SMTPException):
        raise HTTPException(503, "OTP delivery failed. Please try again.") from None
