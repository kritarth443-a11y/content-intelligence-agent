from __future__ import annotations

import asyncio
from dataclasses import dataclass
from email.message import EmailMessage as StdEmailMessage
import html
import logging
import re
import smtplib
from typing import Protocol

logger = logging.getLogger(__name__)

_HEADER_CTL_RE = re.compile(r"[\r\n\x00-\x1f\x7f]+")


class EmailDeliveryError(RuntimeError):
    """Raised when sending an outbound transactional email fails."""


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: str
    subject: str
    text_body: str
    html_body: str
    category: str


class EmailProvider(Protocol):
    async def send(self, message: EmailMessage) -> None:
        """Deliver an outbound email message."""
        ...


def mask_email_address(email: str) -> str:
    cleaned = email.strip().lower()
    if "@" not in cleaned:
        return "***"
    local, domain = cleaned.split("@", 1)
    if len(local) <= 1:
        masked_local = "*"
    else:
        masked_local = f"{local[0]}***"
    return f"{masked_local}@{domain}"


def _clean_subject(raw: str) -> str:
    return _HEADER_CTL_RE.sub(" ", raw).strip()[:200]


class ConsoleRedactedEmailProvider:
    """Dev-safe email provider logging only category & masked recipient (never raw tokens)."""

    def __init__(self, *, debug_local_outbox: bool = False, env: str = "development") -> None:
        self._debug_local_outbox = bool(debug_local_outbox and env == "development")

    async def send(self, message: EmailMessage) -> None:
        extra: dict[str, object] = {
            "category": message.category,
            "recipient": mask_email_address(message.to),
            "subject": _clean_subject(message.subject),
        }
        if self._debug_local_outbox:
            extra["debug_preview"] = message.text_body
        logger.info("Transactional email handled (console redacted)", extra={"extra_fields": extra})


class InMemoryEmailProvider:
    """Deterministic capture provider for unit & API integration tests."""

    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    async def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


class SMTPEmailProvider:
    """Lightweight stdlib SMTP + STARTTLS/TLS transactional email adapter."""

    def __init__(
        self,
        *,
        host: str,
        port: int = 587,
        username: str | None = None,
        password: str | None = None,
        from_address: str = "no-reply@contentintelligence.local",
        use_tls: bool = True,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from_address = from_address
        self._use_tls = use_tls
        self._timeout_seconds = timeout_seconds

    def _send_sync(self, message: EmailMessage) -> None:
        msg = StdEmailMessage()
        msg["From"] = self._from_address
        msg["To"] = _HEADER_CTL_RE.sub("", message.to).strip()
        msg["Subject"] = _clean_subject(message.subject)
        msg.set_content(message.text_body)
        msg.add_alternative(message.html_body, subtype="html")

        try:
            with smtplib.SMTP(self._host, self._port, timeout=self._timeout_seconds) as client:
                if self._use_tls:
                    client.starttls()
                if self._username and self._password:
                    client.login(self._username, self._password)
                client.send_message(msg)
        except Exception as exc:
            logger.warning(
                "SMTP email delivery failed",
                extra={
                    "extra_fields": {
                        "category": message.category,
                        "recipient": mask_email_address(message.to),
                        "error_type": type(exc).__name__,
                    }
                },
            )
            raise EmailDeliveryError("Failed to deliver transactional email.") from exc

    async def send(self, message: EmailMessage) -> None:
        await asyncio.to_thread(self._send_sync, message)


def build_email_verification_message(
    *,
    to_email: str,
    recipient_name: str,
    verification_url: str,
    ttl_minutes: int = 60,
) -> EmailMessage:
    safe_name = html.escape(recipient_name.strip() or "Creator")
    safe_url = html.escape(verification_url.strip(), quote=True)
    subject = "Verify your Content Intelligence Agent email"
    text_body = (
        f"Hi {recipient_name.strip() or 'Creator'},\n\n"
        f"Verify your email address within {ttl_minutes} minutes:\n{verification_url}\n\n"
        "If you did not create this account, you can safely ignore this message.\n"
    )
    html_body = (
        "<html><body>"
        f"<p>Hi {safe_name},</p>"
        f"<p>Verify your email address within {int(ttl_minutes)} minutes:</p>"
        f'<p><a href="{safe_url}">Verify Email Address</a></p>'
        "<p>If you did not create this account, you can safely ignore this message.</p>"
        "</body></html>"
    )
    return EmailMessage(
        to=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        category="email_verification",
    )


def build_password_reset_message(
    *,
    to_email: str,
    recipient_name: str,
    reset_url: str,
    ttl_minutes: int = 30,
) -> EmailMessage:
    safe_name = html.escape(recipient_name.strip() or "Creator")
    safe_url = html.escape(reset_url.strip(), quote=True)
    subject = "Reset your Content Intelligence Agent password"
    text_body = (
        f"Hi {recipient_name.strip() or 'Creator'},\n\n"
        f"A password reset was requested. Use this link within {ttl_minutes} minutes:\n"
        f"{reset_url}\n\n"
        "If you did not request a password reset, ignore this email.\n"
    )
    html_body = (
        "<html><body>"
        f"<p>Hi {safe_name},</p>"
        f"<p>Use this link within {int(ttl_minutes)} minutes to reset your password:</p>"
        f'<p><a href="{safe_url}">Reset Password</a></p>'
        "<p>If you did not request this reset, you can safely ignore this message.</p>"
        "</body></html>"
    )
    return EmailMessage(
        to=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        category="password_reset",
    )


def build_workspace_invitation_message(
    *,
    to_email: str,
    workspace_name: str,
    inviter_name: str,
    role: str,
    accept_url: str,
    ttl_days: int = 7,
) -> EmailMessage:
    safe_ws = html.escape(workspace_name.strip() or "Workspace")
    safe_inviter = html.escape(inviter_name.strip() or "A teammate")
    safe_role = html.escape(role.strip())
    safe_url = html.escape(accept_url.strip(), quote=True)
    subject = _clean_subject(f"Invitation to join {workspace_name.strip() or 'Workspace'}")
    text_body = (
        f"{inviter_name.strip() or 'A teammate'} invited you to join "
        f'"{workspace_name.strip() or "Workspace"}" as {role}.\n\n'
        f"Accept invitation within {ttl_days} days:\n{accept_url}\n"
    )
    html_body = (
        "<html><body>"
        f"<p><strong>{safe_inviter}</strong> invited you to join "
        f"<strong>{safe_ws}</strong> as <code>{safe_role}</code>.</p>"
        f"<p>This link expires in {int(ttl_days)} days:</p>"
        f'<p><a href="{safe_url}">Accept Workspace Invitation</a></p>'
        "</body></html>"
    )
    return EmailMessage(
        to=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        category="workspace_invitation",
    )
