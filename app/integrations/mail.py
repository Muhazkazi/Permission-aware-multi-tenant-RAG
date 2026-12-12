"""Invitation delivery. The email recipient receives the one-time credential."""

import smtplib
from email.message import EmailMessage
from typing import Protocol

from app.core.config import Settings, get_settings


class InvitationMailer(Protocol):
    def send(self, email: str, company: str, token: str) -> None: ...

    def send_reset(self, email: str, link: str) -> None: ...


class SmtpMailer:
    def __init__(self, settings: Settings):
        self.settings = settings

    def send(self, email: str, company: str, token: str) -> None:
        message = EmailMessage()
        message["From"] = self.settings.invitation_sender
        message["To"] = email
        message["Subject"] = "Company invitation"
        message.set_content(
            f"Your company slug is {company}. On the sign-in page, choose "
            "Accept an invitation and enter this invitation code. "
            f"Then create your password.\n\n{token}\n"
        )
        self._deliver(message)

    def send_reset(self, email: str, link: str) -> None:
        message = EmailMessage()
        message["From"] = self.settings.invitation_sender
        message["To"] = email
        message["Subject"] = "Reset your password"
        message.set_content(f"This single-use link expires in 20 minutes.\n\n{link}")
        self._deliver(message)

    def _deliver(self, message):
        with smtplib.SMTP(
            self.settings.smtp_host, self.settings.smtp_port, timeout=10
        ) as smtp:
            smtp.send_message(message)


def get_mailer() -> InvitationMailer:
    return SmtpMailer(get_settings())
