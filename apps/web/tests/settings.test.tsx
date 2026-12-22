import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { AuthProvider } from "@/components/auth";
import { SettingsView } from "@/components/settings";
import { DevPreviewProvider } from "@/components/shell";
import type { ApiAuthMe } from "@/lib/api-client";

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    refresh: vi.fn(),
  }),
}));

const MOCK_AUTH: ApiAuthMe = {
  user: {
    id: "user-1",
    email: "alex@studio.example",
    full_name: "Alex Rivera",
    avatar_url: null,
    timezone: "UTC",
    is_active: true,
    is_email_verified: false,
    last_login_at: "2026-12-16T00:00:00Z",
    created_at: "2026-12-16T00:00:00Z",
  },
  active_workspace: {
    id: "ws-1",
    name: "Creator Studio",
    slug: "creator-studio",
    role: "owner",
    plan_code: "free",
    is_personal: true,
    owner_user_id: "user-1",
    created_at: "2026-12-16T00:00:00Z",
  },
  role: "owner",
  permissions: [
    "projects:read",
    "projects:write",
    "workspace:write",
    "members:write",
    "billing:manage",
  ],
  workspaces: [
    {
      id: "ws-1",
      name: "Creator Studio",
      slug: "creator-studio",
      role: "owner",
      plan_code: "free",
      is_personal: true,
      owner_user_id: "user-1",
      created_at: "2026-12-16T00:00:00Z",
    },
  ],
  csrf_token: "csrf-settings",
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Phase 10 Settings Tabs (Profile/Security, Members/Audit, Plan/Quotas)", () => {
  it("surfaces sessions, DELETE account conflict workspaces, members, audit logs, and honest NoOp billing", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/health/ready")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            service: "api",
            version: "0.1.0",
            environment: "test",
            timestamp: "2026-12-16T00:00:00Z",
            dependencies: {},
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/auth/sessions")) {
        return new Response(
          JSON.stringify({
            total: 1,
            items: [
              {
                id: "sess-1",
                active_workspace_id: "ws-1",
                user_agent: "Mozilla/5.0 Chrome",
                ip_prefix: "127.0.0.0/24",
                is_current: true,
                created_at: "2026-12-16T00:00:00Z",
                last_seen_at: "2026-12-16T00:00:00Z",
                expires_at: "2026-12-23T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/users/me") && init?.method === "DELETE") {
        return new Response(
          JSON.stringify({
            error: {
              code: "ownership_transfer_required",
              message: "Transfer ownership of shared workspaces before deleting account.",
              details: { workspaces: [{ id: "ws-shared", name: "Shared Studio" }] },
            },
          }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/workspaces/ws-1/members")) {
        return new Response(
          JSON.stringify({
            workspace_id: "ws-1",
            total: 2,
            items: [
              {
                user_id: "user-1",
                email: "alex@studio.example",
                full_name: "Alex Rivera",
                role: "owner",
                joined_at: "2026-12-16T00:00:00Z",
              },
              {
                user_id: "user-2",
                email: "editor@studio.example",
                full_name: "Sam Editor",
                role: "editor",
                joined_at: "2026-12-16T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/workspaces/ws-1/invitations")) {
        return new Response(JSON.stringify({ workspace_id: "ws-1", total: 0, items: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/workspaces/ws-1/audit-logs")) {
        return new Response(
          JSON.stringify({
            workspace_id: "ws-1",
            total: 1,
            items: [
              {
                id: "log-1",
                workspace_id: "ws-1",
                actor_user_id: "user-1",
                action: "auth.login.succeeded",
                target_type: "session",
                target_id: "sess-1",
                metadata: {},
                ip_prefix: "127.0.0.0/24",
                created_at: "2026-12-16T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/workspaces/ws-1/usage")) {
        return new Response(
          JSON.stringify({
            workspace_id: "ws-1",
            plan: {
              code: "free",
              name: "Free",
              description: "Free starter workspace tier",
              is_public: true,
              max_workspaces: 2,
              max_members_per_workspace: 2,
              max_video_duration_seconds: 1800,
              max_monthly_videos: 5,
              max_storage_bytes: 2147483648,
              max_monthly_exports: 10,
              max_monthly_llm_cost_usd: "1.00",
              display_price_monthly_cents: 0,
              currency: "USD",
            },
            subscription_status: "active",
            billing_provider: "noop",
            billing_configured: false,
            period_key: "2026-12",
            videos_uploaded: 2,
            processing_jobs_started: 3,
            exports_rendered: 4,
            storage_bytes_used: 104857600,
            llm_cost_usd_used: "0.25",
            members_count: 2,
            owned_workspaces_count: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/plans")) {
        return new Response(
          JSON.stringify({
            pricing_note: "Preview limits only; no live billing processor configured.",
            items: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/workspaces/ws-1/billing/portal")) {
        return new Response(
          JSON.stringify({
            error: {
              code: "BILLING_PROVIDER_NOT_CONFIGURED",
              message: "Billing portal is not configured in this environment.",
            },
          }),
          { status: 501, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 200 });
    });

    render(
      <AuthProvider initialAuth={MOCK_AUTH}>
        <DevPreviewProvider initialState="populated">
          <SettingsView />
        </DevPreviewProvider>
      </AuthProvider>,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Profile & Security" }));
    await waitFor(() => {
      expect(screen.getByText(/Mozilla\/5\.0 Chrome/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Email address not verified/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Delete Account" }));
    const deleteDialog = screen.getByRole("dialog");
    fireEvent.change(within(deleteDialog).getByLabelText(/^Current password/), {
      target: { value: "MyPassword!123" },
    });
    fireEvent.change(within(deleteDialog).getByLabelText(/Confirmation phrase/i), {
      target: { value: "DELETE" },
    });
    fireEvent.click(within(deleteDialog).getByRole("button", { name: "Permanently Delete" }));

    await waitFor(() => {
      expect(screen.getByText("Shared Studio")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    fireEvent.click(screen.getByRole("tab", { name: "Members & Access" }));
    await waitFor(() => {
      expect(screen.getByText("Sam Editor")).toBeInTheDocument();
    });
    expect(screen.getByText("auth.login.succeeded")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Plan & Quotas" }));
    await waitFor(() => {
      expect(screen.getByText(/Monthly Usage & Quotas/i)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Billing Portal" }));
    await waitFor(() => {
      expect(
        screen.getByText(/Billing portal is not configured in this environment\./i),
      ).toBeInTheDocument();
    });
  });
});
