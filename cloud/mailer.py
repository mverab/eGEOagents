"""Outgoing email. ``console`` keeps messages in memory and logs them (development
and tests); ``smtp`` works with any provider that offers SMTP."""
from __future__ import annotations

import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import List

from .settings import Settings

log = logging.getLogger("egeo.cloud.mailer")


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    text: str


class Mailer:
    def send(self, message: Email) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class ConsoleMailer(Mailer):
    def __init__(self) -> None:
        self.outbox: List[Email] = []

    def send(self, message: Email) -> None:
        self.outbox.append(message)
        log.info("email to %s: %s\n%s", message.to, message.subject, message.text)


class SMTPMailer(Mailer):
    def __init__(self, host: str, port: int, user: str, password: str, sender: str, timeout: float = 20.0) -> None:
        self.host, self.port, self.user, self.password = host, port, user, password
        self.sender, self.timeout = sender, timeout

    def send(self, message: Email) -> None:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = message.to
        msg["Subject"] = message.subject
        msg.set_content(message.text)
        context = ssl.create_default_context()
        if self.port == 465:
            with smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout, context=context) as smtp:
                self._deliver(smtp, msg)
        else:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                smtp.starttls(context=context)
                self._deliver(smtp, msg)

    def _deliver(self, smtp: smtplib.SMTP, msg: EmailMessage) -> None:
        if self.user:
            smtp.login(self.user, self.password)
        smtp.send_message(msg)


def build_mailer(settings: Settings) -> Mailer:
    if settings.mailer == "smtp":
        if not settings.smtp_host:
            raise ValueError("EGEO_CLOUD_MAILER=smtp needs EGEO_CLOUD_SMTP_HOST")
        return SMTPMailer(
            settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.smtp_password, settings.mail_from
        )
    if settings.mailer != "console":
        raise ValueError(f"unknown EGEO_CLOUD_MAILER: {settings.mailer!r}")
    if settings.secure_cookies:
        log.warning("console mailer on an https deployment: sign-in links go to the log, not to users")
    return ConsoleMailer()
