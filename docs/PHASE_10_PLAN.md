# Phase 10 Implementation Plan — SaaS Authentication, Multi-Tenant RBAC, Quotas & Billing Seam

**Status:** Approved for execution (Checkpoints **10A**, **10B**, **10C**)  
**Target Revision Chain:** `0007_phase9_video_editing_export_tables` → `0008_phase10_auth_workspace_quota_tables`

---

## 1. Security & Architecture Principles

1. **Zero Dev-Bypass in Production:** `AUTH_MODE` defaults to `"strict"`. `AUTH_MODE="dev_bypass"` is allowed **only** when `env == "development"` AND `allow_dev_auth_bypass == True`. Starting API in `env == "production"` with `auth_mode == "dev_bypass"` or `allow_dev_auth_bypass == True` raises a hard startup error.
2. **Stdlib Crypto First (No Heavy Wheel Bloat):**
   - Passwords hashed with versioned stdlib `hashlib.scrypt` (`$scrypt$n=16384,r=8,p=1$<salt_b64>$<dk_b64>`, 16-byte CSPRNG salt, constant-time `hmac.compare_digest` verify, clean optional `argon2` seam).
   - Timing-safe login: precomputed dummy `scrypt` verification executes even when an email does not exist.
   - Opaque CSPRNG tokens (`secrets.token_urlsafe(32)`) stored exclusively as SHA-256 hex digests across `AuthSession`, `AuthToken`, and `WorkspaceInvitation`.
3. **Cookies & CSRF Double-Submit:**
   - Session cookie (`cia_session`): `HttpOnly`, `SameSite=Lax`, `Secure` (`True` whenever `env != "development"` or configured explicitly).
   - Readable CSRF cookie (`cia_csrf`) verified against `X-CSRF-Token` header + SHA-256 session `csrf_token_hash`, plus `Origin`/`Referer` allowlist validation on unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`).
   - FastAPI `CORSMiddleware` configured with explicit `cors_origins` and `allow_credentials=True`.
   - Zero session/auth tokens written to `localStorage` or `sessionStorage`.
4. **Enumeration, Lockout & Open-Redirect Defenses:**
   - `POST /api/v1/auth/forgot-password` ALWAYS returns an identical `202` payload regardless of account presence.
   - `POST /api/v1/auth/login` ALWAYS returns a generic invalid-credentials message on failure, enforces sliding-window rate limits + progressive account lockout (`failed_login_attempts`, `locked_until`).
   - `POST /api/v1/auth/reset-password` revokes ALL `AuthSession` rows for the user.
   - Open-redirect validator allows ONLY single-leading-slash relative paths (`/dashboard`, `/clips`), rejecting `//`, `http:`, `\`, and control chars.
5. **Cross-Tenant IDOR & Storage Prefix Isolation:**
   - Every tenant-scoped API route resolves active workspace exclusively via `get_current_tenant` (`X-Workspace-Id` header or session `active_workspace_id` validated against `WorkspaceMember` membership — never trusting raw client workspace IDs).
   - Every SQL query filters explicitly by `workspace_id == tenant.workspace_id`, returning `404` for foreign-tenant resources.
   - Every new object storage key uses canonical `workspaces/{workspace_id}/...` prefix, and `assert_storage_key_belongs_to_workspace(key, workspace_id)` checks traversal + workspace ownership on both API and Worker sides (while cleanly keeping a mirrored helper in `apps/worker/app/security/` so `apps/api/` never imports `apps/worker/` internals).
   - All ARQ jobs verify `record.workspace_id == payload.workspace_id` and `assert_storage_key_belongs_to_workspace` before touching files or mutating records.

---

## 2. Database Schema & Reversible Alembic Migration (`0008`)

- **Extend `users`** (backward-compatible defaults/nullable columns):
  - `password_hash`, `full_name`, `avatar_url`, `timezone`, `is_email_verified`, `email_verified_at`, `password_changed_at`, `failed_login_attempts`, `locked_until`, `last_login_at`, `deleted_at`, `is_dev_placeholder`
- **Extend `workspaces`** (backward-compatible defaults):
  - `owner_user_id` (backfilled from `owner_id`), `plan_code` (`free`), `storage_prefix` (`workspaces/{id}/`), `is_personal`, `deleted_at`
- **New Tables:**
  - `auth_sessions`, `auth_tokens`, `workspace_members` (unique `(workspace_id, user_id)`), `workspace_invitations` (`admin`/`editor`/`viewer` only — direct `owner` invite disallowed), `plan_definitions` (`free`, `pro`, `team`), `workspace_subscriptions`, `usage_counters` (unique `(workspace_id, period_key)`), `billing_webhook_events` (unique `(provider, external_event_id)`), `security_audit_logs`.
- **Safe Backfill in `0008.upgrade()`:** Populate `workspaces.owner_user_id` / `storage_prefix`, seed `free`/`pro`/`team` `plan_definitions` (clearly marked placeholder catalog limits), and backfill existing dev workspaces with `WorkspaceMember(role="owner")` + `WorkspaceSubscription(plan_code="free")`.

---

## 3. Centralized Fail-Closed RBAC Permission Matrix

| Permission | `viewer` | `editor` | `admin` | `owner` |
| --- | :---: | :---: | :---: | :---: |
| `project.read` / `media.read` / `export.read` | Yes | Yes | Yes | Yes |
| `project.write` / `upload.write` / `job.trigger` | No | Yes | Yes | Yes |
| `clip.review` / `publishing.edit` / `subtitle.edit` | No | Yes | Yes | Yes |
| `project.delete` / `export.delete` / `brand.manage` / `template.manage` | No | No | Yes | Yes |
| `member.read` | Yes | Yes | Yes | Yes |
| `member.invite` / `member.manage_non_owner` / `audit.read` | No | No | Yes | Yes |
| `workspace.update` / `workspace.delete` / `member.manage_admin` / `ownership.transfer` / `billing.manage` | No | No | No | Yes |

Guards:
- Unknown role → fail closed (`False`).
- Last-owner check blocks removing or demoting the sole remaining `owner` of a workspace.
- `admin` cannot modify or remove an `owner`.
- Wrong-email invitation acceptance blocked (`403 Forbidden`).

---

## 4. Quota & Billing Seam

- **`QuotaService`:** Check & atomic conditional reservation (`UPDATE usage_counters SET counter = counter + delta WHERE ... AND counter + delta <= limit RETURNING ...`) + compensating release helper on upload/enqueue failure, raising structured `QuotaExceededError` (`402`/`429` with metric, used, limit, plan_code, reset_period).
- **`BillingProvider`:** Protocol (`create_checkout_session`, `create_portal_session`, `verify_and_parse_webhook`, `cancel_subscription`) defaulting to `NoOpBillingProvider` (honestly returning `BILLING_PROVIDER_NOT_CONFIGURED` / HTTP `501` until a target market and payment provider are configured), paired with a constant-time HMAC-SHA256 webhook signature & replay-window verifier + idempotent `BillingWebhookEvent` log.

---

## 5. Checkpoint Execution Split

1. **Checkpoint 10A:** `docs/PHASE_10_PLAN.md`, ORM models & enums, Alembic `0008`, `apps/api/app/security/{passwords.py,tokens.py,rbac.py,tenant_storage.py}`, `apps/worker/app/security/tenant_storage.py`, `apps/api/app/services/{email.py,quotas.py,billing.py}`, `apps/api/tests/test_auth_security_core.py`.
2. **Checkpoint 10B:** Settings & CORS `allow_credentials=True` + startup `dev_bypass` guard, `deps_auth.py`, `RateLimiter`, Auth/User/Workspace/Member/Invitation/Plans/Usage/Billing/Audit routes, cross-tenant `workspace_id` + `workspaces/{id}/` storage + quota retrofit across ALL Phases 3–9 routers, ARQ worker tenant verification + `cleanup_deleted_workspace_storage`, `apps/api/tests/test_auth_api_and_isolation.py`, `apps/worker/tests/test_worker_tenant_isolation.py`.
3. **Checkpoint 10C:** Frontend `AuthProvider` + CSRF/workspace-header `api-client.ts`, route-protection wrapper with validated `?next=` redirect, `/login`, `/register`, `/verify-email`, `/forgot-password`, `/reset-password`, `/accept-invite`, AppShell real workspace switcher & user menu, upgraded multi-tab `/settings` (Profile & Security + Sessions + Account Delete modal; Workspace & Members + Invites + Audit; Plan/Quotas & honest `NoOp` Billing panel), Vitest tests, static security audit, `IMPLEMENTATION_STATUS.md` & `KNOWN_ISSUES.md`, push to `origin/main`.
