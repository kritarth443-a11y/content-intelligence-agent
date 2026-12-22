from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_auth_service, get_db_session
from app.api.deps_auth import get_billing_provider, require_permission
from app.api.v1.auth_schemas import BillingSessionRequest, PlanListResponse
from app.core.config import Settings, get_settings
from app.core.exceptions import NotFoundError
from app.domain.tenant import TenantContext
from app.security.rbac import Permission
from app.services.auth_service import AuthService
from app.services.billing import BillingProvider, BillingWebhookProcessor

router = APIRouter(tags=["billing"])


@router.get("/plans", response_model=PlanListResponse, status_code=status.HTTP_200_OK)
async def list_public_plans(
    service: AuthService = Depends(get_auth_service),
) -> PlanListResponse:
    return await service.list_plans()


@router.post("/workspaces/{workspace_id}/billing/checkout", status_code=status.HTTP_200_OK)
async def create_billing_checkout_session(
    workspace_id: uuid.UUID,
    payload: BillingSessionRequest | None = Body(default=None),
    tenant: TenantContext = Depends(require_permission(Permission.BILLING_MANAGE)),
    billing: BillingProvider = Depends(get_billing_provider),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    if workspace_id != tenant.workspace_id:
        raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
    req = payload or BillingSessionRequest()
    res = await billing.create_checkout_session(
        workspace_id=workspace_id,
        plan_code=req.plan_code or "pro",
        success_url=f"{settings.app_base_url.rstrip('/')}/settings?tab=billing&status=success",
        cancel_url=f"{settings.app_base_url.rstrip('/')}/settings?tab=billing&status=cancelled",
    )
    return {"provider": res.provider, "url": res.url, "session_id": res.session_id}


@router.post("/workspaces/{workspace_id}/billing/portal", status_code=status.HTTP_200_OK)
async def create_billing_portal_session(
    workspace_id: uuid.UUID,
    payload: BillingSessionRequest | None = Body(default=None),
    tenant: TenantContext = Depends(require_permission(Permission.BILLING_MANAGE)),
    billing: BillingProvider = Depends(get_billing_provider),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    if workspace_id != tenant.workspace_id:
        raise NotFoundError(code="workspace_not_found", message="Workspace not found.")
    req = payload or BillingSessionRequest()
    res = await billing.create_portal_session(
        workspace_id=workspace_id,
        return_url=req.return_url or f"{settings.app_base_url.rstrip('/')}/settings?tab=billing",
    )
    return {"provider": res.provider, "url": res.url, "session_id": res.session_id}


@router.post("/billing/webhooks/{provider}", status_code=status.HTTP_200_OK)
async def receive_billing_webhook(
    provider: str,
    request: Request,
    stripe_sig: str | None = Header(default=None, alias="Stripe-Signature"),
    webhook_sig: str | None = Header(default=None, alias="X-Webhook-Signature"),
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    raw_bytes = await request.body()
    sig_header = stripe_sig or webhook_sig
    processor = BillingWebhookProcessor(session)
    event_status, already_processed = await processor.process_verified_webhook(
        provider=provider.strip().lower()[:32],
        payload_bytes=raw_bytes,
        signature_header=sig_header,
        webhook_secret=settings.billing_webhook_secret,
    )
    return {
        "received": True,
        "provider": provider.strip().lower(),
        "status": event_status,
        "already_processed": already_processed,
    }
