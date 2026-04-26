from __future__ import annotations

import asyncio
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr

from task_assistant.config import Settings
from task_assistant.schemas import DeliveryFailure, SendReport

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    recipient_email: str
    subject: str
    body: str


class SmtpMailer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def send_many(self, messages: list[OutgoingEmail]) -> SendReport:
        sent: list[str] = []
        failures: list[DeliveryFailure] = []

        for message in messages:
            try:
                await self.send_one(message)
                sent.append(message.recipient_email)
            except Exception as exc:
                failures.append(
                    DeliveryFailure(
                        recipient_email=message.recipient_email,
                        reason=str(exc),
                    )
                )

        return SendReport(
            sent_recipient_emails=tuple(sent),
            failures=tuple(failures),
        )

    async def send_one(self, message: OutgoingEmail) -> None:
        await asyncio.to_thread(self._send_blocking, message)

    def _send_blocking(self, message: OutgoingEmail) -> None:
        if self._settings.smtp_dry_run:
            logger.info(
                "SMTP_DRY_RUN enabled. Pretending to send email to %s: %s",
                message.recipient_email,
                message.subject,
            )
            return

        email = EmailMessage()
        email["Subject"] = message.subject
        email["From"] = formataddr(
            (self._settings.smtp_sender_name, self._settings.smtp_sender_email)
        )
        email["To"] = message.recipient_email
        email.set_content(message.body)

        if self._settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(self._settings.smtp_host, self._settings.smtp_port) as smtp:
                self._authenticate_and_send(smtp, email)
            return

        with smtplib.SMTP(self._settings.smtp_host, self._settings.smtp_port) as smtp:
            smtp.ehlo()
            if self._settings.smtp_starttls:
                smtp.starttls()
                smtp.ehlo()
            self._authenticate_and_send(smtp, email)

    def _authenticate_and_send(self, smtp: smtplib.SMTP, email: EmailMessage) -> None:
        if self._settings.smtp_username:
            smtp.login(self._settings.smtp_username, self._settings.smtp_password)
        smtp.send_message(email)

