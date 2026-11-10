"""Email provider abstraction (Phase 22, spec §25/§26/§55).

One protocol, swappable providers — no vendor SDK is required for any of them:

- ``LoggingEmailProvider`` — the development/test default when a provider IS
  configured but no real credentials exist: it logs the email and reports
  success, so the whole delivery pipeline is exercisable locally.
- ``SMTPEmailProvider``    — standard-library SMTP (STARTTLS), covering any
  provider with an SMTP gateway without adding a dependency.

``get_email_provider()`` returns ``None`` when EMAIL_PROVIDER is unset: callers
then treat email delivery as disabled with a friendly message instead of
failing (spec §55 — the app must work without any external credentials).

Emails carry ONLY the report name, a view link, and (optionally) the generated
PDF. Raw datasets and raw report contents are never emailed (spec §25).
"""

import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol

from app.config import get_settings
from app.utils.errors import SoulyError

logger = logging.getLogger(__name__)


class EmailDeliveryError(SoulyError):
    def __init__(self, message: str = "The email provider could not deliver this message."):
        super().__init__(code="EMAIL_DELIVERY_FAILED", message=message, status_code=502)


@dataclass
class EmailAttachment:
    filename: str
    content: bytes
    mime_type: str = "application/pdf"


@dataclass
class SentEmail:
    to: str
    subject: str
    body: str
    attachment_names: list[str] = field(default_factory=list)


class EmailProvider(Protocol):
    def send_email(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        attachments: list[EmailAttachment] | None = None,
    ) -> SentEmail:
        """Sends one email; raises EmailDeliveryError on failure. Never logs
        credentials, and callers must not put tokens in subject/body."""
        ...


class LoggingEmailProvider:
    """Dev/test provider: records and logs the email instead of sending."""

    def __init__(self) -> None:
        self.sent: list[SentEmail] = []

    def send_email(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        attachments: list[EmailAttachment] | None = None,
    ) -> SentEmail:
        names = [a.filename for a in (attachments or [])]
        record = SentEmail(to=to, subject=subject, body=body, attachment_names=names)
        self.sent.append(record)
        logger.info(
            "email_sent_via_logging to=%s subject=%r attachments=%s",
            to,
            subject,
            names or "none",
        )
        return record


class SMTPEmailProvider:
    """Standard-library SMTP provider (STARTTLS when enabled)."""

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.smtp_host:
            raise EmailDeliveryError("SMTP is selected as the email provider but SMTP_HOST is not set.")
        self._host = settings.smtp_host
        self._port = settings.smtp_port
        self._user = settings.smtp_user
        self._password = settings.smtp_password
        self._use_tls = settings.smtp_use_tls
        self._from = settings.email_from or "souly@localhost"

    def send_email(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        attachments: list[EmailAttachment] | None = None,
    ) -> SentEmail:
        message = EmailMessage()
        message["From"] = self._from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        for attachment in attachments or []:
            maintype, _, subtype = attachment.mime_type.partition("/")
            message.add_attachment(
                attachment.content,
                maintype=maintype or "application",
                subtype=subtype or "octet-stream",
                filename=attachment.filename,
            )
        try:
            with smtplib.SMTP(self._host, self._port, timeout=30) as server:
                if self._use_tls:
                    server.starttls()
                if self._user and self._password:
                    server.login(self._user, self._password)
                server.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning("email_send_failed to=%s error=%s", to, type(exc).__name__)
            raise EmailDeliveryError() from exc
        logger.info("email_sent_via_smtp to=%s subject=%r", to, subject)
        return SentEmail(to=to, subject=subject, body=body, attachment_names=[a.filename for a in (attachments or [])])


def get_email_provider() -> EmailProvider | None:
    """App-level accessor. None means email is intentionally unconfigured."""
    choice = get_settings().email_provider.strip().lower()
    if not choice:
        return None
    if choice == "logging":
        return LoggingEmailProvider()
    if choice == "smtp":
        return SMTPEmailProvider()
    logger.warning("unknown EMAIL_PROVIDER %r; email delivery disabled", choice)
    return None


def build_report_email(report_name: str, view_url: str | None) -> tuple[str, str]:
    """The standard report-ready subject/body (spec §25). Returns (subject, body)."""
    subject = f"{report_name} Report"
    lines = [
        "Your requested Souly report is ready.",
        "",
        f"Report: {report_name}",
    ]
    if view_url:
        lines += ["", f"View Report: {view_url}"]
    lines += [
        "",
        "Generated with Souly AI — every number in this report comes from",
        "analyses that passed Souly's validation and execution pipeline.",
    ]
    return subject, "\n".join(lines)
