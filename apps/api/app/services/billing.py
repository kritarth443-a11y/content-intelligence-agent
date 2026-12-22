from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import time
from typing import Protocol
import uuid

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.domain.ingestion import BillingProviderType, WebhookEventStatus


class BillingProviderNotConfiguredError(AppError):
    """Raised honestly when no external payment gateway has been activated."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            code="BILLING_PROVIDER_NOT_CONFIGURED",
            message=message
            or "Live payment billing activates once a target market and payment provider are configured.",
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
        )


class WebhookSignatureError(AppError):
    """Raised when an incoming billing webhook signature or replay timestamp is invalid."""

    def __init__(self, message: str = "Invalid or expired webhook signature.") -> None:
        super().__init__(
            code="invalid_webhook_signature",
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )


@dataclass(frozen=True, slots=True)
class BillingSessionResult:
    provider: str
    url: str
    session_id: str


@dataclass(frozen=True, slots=True)
class ParsedWebhookEvent:
    provider: str
    external_event_id: str
    event_type: str
    workspace_id: str | None
    plan_code: str | None
    subscription_status: str | None
    payload_sanitized: dict[str, object]


class BillingProvider(Protocol):
    @property
    def provider_name(self) -> str:
        ...

    @property
    def is_configured(self) -> bool:
        ...

    async def create_checkout_session(
        self,
        *,
        workspace_id: uuid.UUID,
        plan_code: str,
        success_url: str,
        cancel_url: str,
    ) -> BillingSessionResult:
        ...

    async def create_portal_session(
        self,
        *,
        workspace_id: uuid.UUID,
        return_url: str,
    ) -> BillingSessionResult:
        ...

    async def cancel_subscription(self, *, external_subscription_id: str) -> None:
        ...


class NoOpBillingProvider:
    """Default honest placeholder until Stripe/Razorpay credentials are configured."""

    @property
    def provider_name(self) -> str:
        return BillingProviderType.NONE.value

    @property
    def is_configured(self) -> bool:
        return False

    async def create_checkout_session(
        self,
        *,
        workspace_id: uuid.UUID,
        plan_code: str,
        success_url: str,
        cancel_url: str,
    ) -> BillingSessionResult:
        raise BillingProviderNotConfiguredError()

    async def create_portal_session(
        self,
        *,
        workspace_id: uuid.UUID,
        return_url: str,
    ) -> BillingSessionResult:
        raise BillingProviderNotConfiguredError()

    async def cancel_subscription(self, *, external_subscription_id: str) -> None:
        # Solo workspace deletion uses NoOp cleanly without claiming an external charge refund.
        return None


def verify_hmac_sha256_webhook_signature(
    *,
    payload_bytes: bytes,
    signature_header: str | None,
    secret: str | None,
    tolerance_seconds: int = 300,
    now_epoch: float | None = None,
) -> None:
    """Verify constant-time HMAC-SHA256 webhook signatures with replay timestamp guard.

    Supports either:
    - Timestamped scheme: `t=<unix_epoch>,v1=<hex_digest>` signing `"{t}.{raw_body}"`
    - Plain HMAC hex digest: `<hex_digest>` signing raw body directly
    """
    if not secret or not secret.strip():
        raise WebhookSignatureError("Webhook verification secret is not configured.")
    if not signature_header or not signature_header.strip():
        raise WebhookSignatureError("Missing webhook signature header.")

    header = signature_header.strip()
    key_bytes = secret.encode("utf-8")

    if "t=" in header and "v1=" in header:
        parts: dict[str, str] = {}
        for item in header.split(","):
            if "=" in item:
                k, v = item.split("=", 1)
                parts[k.strip()] = v.strip()
        raw_ts = parts.get("t", "")
        sig_v1 = parts.get("v1", "").lower()
        try:
            ts_val = int(raw_ts)
        except ValueError as exc:
            raise WebhookSignatureError("Malformed webhook timestamp.") from exc

        now_val = time.time() if now_epoch is None else now_epoch
        if abs(now_val - ts_val) > tolerance_seconds:
            raise WebhookSignatureError("Webhook timestamp outside replay tolerance window.")

        signed_payload = raw_ts.encode("utf-8") + b"." + payload_bytes
        expected = hmac.new(key_bytes, signed_payload, hashlib.sha256).hexdigest().lower()
        if not hmac.compare_digest(expected, sig_v1):
            raise WebhookSignatureError("Webhook signature verification failed.")
        return

    expected_raw = hmac.new(key_bytes, payload_bytes, hashlib.sha256).hexdigest().lower()
    if not hmac.compare_digest(expected_raw, header.lower()):
        raise WebhookSignatureError("Webhook signature verification failed.")


def sanitize_webhook_payload(raw_data: dict[str, object]) -> dict[str, object]:
    """Strip sensitive billing/token keys before persisting webhook audit state."""
    redacted_keys = {"secret", "token", "password", "card", "bank_account", "payment_method_details"}
    cleaned: dict[str, object] = {}
    for k, v in raw_data.items():
        if k.lower() in redacted_keys:
            continue
        if isinstance(v, dict):
            cleaned[k] = sanitize_webhook_payload(v)
        elif isinstance(v, (str, int, float, bool)) or v is None:
            cleaned[k] = v
        elif isinstance(v, list):
            cleaned[k] = v[:25]
    return cleaned


class BillingWebhookProcessor:
    """Idempotent webhook ledger recorder handling replay/duplicate events cleanly."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def process_verified_webhook(
        self,
        *,
        provider: str,
        payload_bytes: bytes,
        signature_header: str | None,
        webhook_secret: str | None,
        now_epoch: float | None = None,
    ) -> tuple[str, bool]:
        """Verify HMAC signature, deduplicate by (provider, external_event_id), and record status.

        Returns `(status, already_processed)`.
        """
        from app.infrastructure.db.models import BillingWebhookEvent

        verify_hmac_sha256_webhook_signature(
            payload_bytes=payload_bytes,
            signature_header=signature_header,
            secret=webhook_secret,
            now_epoch=now_epoch,
        )
        try:
            raw_obj = json.loads(payload_bytes.decode("utf-8"))
        except Exception as exc:
            raise AppError(
                code="invalid_webhook_payload",
                message="Webhook body must be valid UTF-8 JSON.",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc

        if not isinstance(raw_obj, dict) or not raw_obj.get("id") or not raw_obj.get("type"):
            raise AppError(
                code="invalid_webhook_payload",
                message="Webhook JSON must include event 'id' and 'type'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        external_event_id = str(raw_obj["id"]).strip()[:160]
        event_type = str(raw_obj["type"]).strip()[:120]

        existing = (
            await self._session.execute(
                select(BillingWebhookEvent).where(
                    BillingWebhookEvent.provider == provider,
                    BillingWebhookEvent.external_event_id == external_event_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing.status, True

        now = datetime.now(timezone.utc)
        ledger = BillingWebhookEvent(
            provider=provider,
            external_event_id=external_event_id,
            event_type=event_type,
            status=WebhookEventStatus.PROCESSED.value,
            payload_sanitized=sanitize_webhook_payload(raw_obj),
            received_at=now,
            processed_at=now,
        )
        self._session.add(ledger)
        await self._session.commit()
        return ledger.status, False
