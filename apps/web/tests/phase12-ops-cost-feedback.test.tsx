import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FeedbackDialog } from "@/components/feedback/FeedbackDialog";
import { OpsHealthPanel } from "@/components/ops/OpsHealthPanel";
import { CostManagementPanel } from "@/components/settings/CostManagementPanel";
import { SettingsView } from "@/components/settings/SettingsView";
import * as apiClient from "@/lib/api-client";

const mockAuthState = {
  status: "authenticated" as const,
  error: null,
  refreshAuth: vi.fn(),
  login: vi.fn(),
  register: vi.fn(),
  logout: vi.fn(),
  switchWorkspace: vi.fn(),
  hasPermission: vi.fn((perm: string) =>
    ["usage.read", "audit.read", "job.trigger", "workspace.update", "billing.manage"].includes(
      perm,
    ),
  ),
  auth: {
    user: {
      id: "u1",
      email: "owner@example.com",
      full_name: "Owner User",
      is_email_verified: true,
    },
    role: "owner",
    active_workspace: {
      id: "ws1",
      name: "Creator Studio",
      slug: "creator-studio",
      role: "owner",
      plan_code: "pro",
      is_personal: true,
    },
    workspaces: [],
    permissions: ["usage.read", "audit.read", "job.trigger", "workspace.update", "billing.manage"],
  },
};

vi.mock("@/components/auth", () => ({
  useOptionalAuth: () => mockAuthState,
}));

vi.mock("@/components/shell", () => ({
  useDevPreview: () => ({ previewState: "populated", resetPreviewState: vi.fn() }),
}));

vi.mock("@/components/system", () => ({
  HealthStatusCard: () => <div data-testid="health-card" />,
}));

vi.mock("@/components/settings/BillingQuotasTab", () => ({
  BillingQuotasTab: () => <div data-testid="billing-tab" />,
}));
vi.mock("@/components/settings/ProfileSecurityTab", () => ({
  ProfileSecurityTab: () => <div data-testid="profile-tab" />,
}));
vi.mock("@/components/settings/WorkspaceMembersTab", () => ({
  WorkspaceMembersTab: () => <div data-testid="members-tab" />,
}));

describe("Phase 12 Cost, Operations, and Feedback UI", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockAuthState.auth.role = "owner";
    mockAuthState.hasPermission.mockImplementation((perm: string) =>
      ["usage.read", "audit.read", "job.trigger", "workspace.update", "billing.manage"].includes(
        perm,
      ),
    );
  });

  it("validates and submits feedback via FeedbackDialog", async () => {
    const user = userEvent.setup();
    const submitSpy = vi.spyOn(apiClient, "submitFeedback").mockResolvedValue({
      id: "fb-12345678",
      workspace_id: "ws1",
      user_id: "u1",
      project_id: null,
      category: "bug",
      severity: "high",
      title: "Subtitle wrap overlap",
      description: "Bottom caption overlaps brand logo on 9:16 export.",
      page_route: "/exports",
      correlation_id: "corr-1",
      status: "open",
      triage_note: null,
      created_at: "2026-12-22T12:00:00Z",
      updated_at: "2026-12-22T12:00:00Z",
    });

    render(<FeedbackDialog open onClose={vi.fn()} pageRoute="/exports" />);
    await user.type(screen.getByLabelText("Summary"), "Subtitle wrap overlap");
    await user.type(
      screen.getByLabelText("Details"),
      "Bottom caption overlaps brand logo on 9:16 export.",
    );
    await user.click(screen.getByRole("button", { name: "Submit Feedback" }));

    await waitFor(() => expect(submitSpy).toHaveBeenCalledTimes(1));
    expect(screen.getByText(/Feedback submitted/i)).toBeInTheDocument();
  });

  it("renders workspace cost breakdown and lets owners update hard caps", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "getWorkspaceCostSummary").mockResolvedValue({
      workspace_id: "ws1",
      billing_period: "2026-12",
      monthly_total_usd: "4.250000",
      daily_total_usd: "1.100000",
      soft_cap_warning: true,
      policy: {
        workspace_id: "ws1",
        monthly_soft_cap_usd: "5.00",
        monthly_hard_cap_usd: "25.00",
        daily_hard_cap_usd: "10.00",
        per_job_max_cost_usd: "2.0000",
        max_concurrent_jobs: 5,
        enforce_hard_caps: true,
        alert_threshold_pct: 80,
        updated_at: null,
      },
      by_category: [
        {
          category: "llm_analysis",
          event_count: 3,
          total_units: "15000.000000",
          estimated_cost_usd: "3.000000",
        },
      ],
    });
    const updateSpy = vi.spyOn(apiClient, "updateWorkspaceCostPolicy").mockResolvedValue({
      workspace_id: "ws1",
      monthly_soft_cap_usd: "5.00",
      monthly_hard_cap_usd: "30.00",
      daily_hard_cap_usd: "10.00",
      per_job_max_cost_usd: "2.0000",
      max_concurrent_jobs: 5,
      enforce_hard_caps: true,
      alert_threshold_pct: 80,
      updated_at: "2026-12-22T12:00:00Z",
    });

    render(<CostManagementPanel />);
    await waitFor(() => expect(screen.getByText("llm_analysis")).toBeInTheDocument());
    expect(screen.getByText(/Monthly Soft Cap Threshold Reached/i)).toBeInTheDocument();

    const hardInput = screen.getByLabelText("Monthly Hard Cap (USD)");
    await user.clear(hardInput);
    await user.type(hardInput, "30.00");
    await user.click(screen.getByRole("button", { name: "Save Cost Policy" }));

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1));
  });

  it("displays deep health, replays DLQ job, and hides Ops tab without audit.read", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "getOpsDeepHealth").mockResolvedValue({
      overall_status: "ok",
      env: "production",
      version: "0.1.0",
      checks: [{ name: "postgres", status: "ok", latency_ms: 2.1, detail: "connected" }],
      pending_dead_letter_jobs: 1,
      active_worker_heartbeats: 2,
    });
    vi.spyOn(apiClient, "listDeadLetterJobs").mockResolvedValue({
      total: 1,
      items: [
        {
          id: "dlq-1",
          workspace_id: "ws1",
          project_id: "p1",
          processing_job_id: "j1",
          arq_job_id: "arq-1",
          task_name: "probe_video_metadata",
          payload_sanitized: {},
          error_code: "ffprobe_timeout",
          error_message: "Timed out",
          attempts: 3,
          max_attempts: 3,
          status: "pending_review",
          correlation_id: null,
          first_failed_at: "2026-12-22T10:00:00Z",
          last_failed_at: "2026-12-22T10:05:00Z",
          replayed_at: null,
          discarded_at: null,
          resolution_note: null,
        },
      ],
    });
    vi.spyOn(apiClient, "listOpsFeedback").mockResolvedValue({ total: 0, items: [] });
    const replaySpy = vi.spyOn(apiClient, "replayDeadLetterJob").mockResolvedValue({
      id: "dlq-1",
      workspace_id: "ws1",
      project_id: "p1",
      processing_job_id: "j1",
      arq_job_id: "arq-1",
      task_name: "probe_video_metadata",
      payload_sanitized: {},
      error_code: "ffprobe_timeout",
      error_message: "Timed out",
      attempts: 3,
      max_attempts: 3,
      status: "replayed",
      correlation_id: null,
      first_failed_at: "2026-12-22T10:00:00Z",
      last_failed_at: "2026-12-22T10:05:00Z",
      replayed_at: "2026-12-22T12:00:00Z",
      discarded_at: null,
      resolution_note: "Replayed",
    });

    render(<OpsHealthPanel />);
    await waitFor(() => expect(screen.getByText(/probe_video_metadata/)).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Replay" }));
    await waitFor(() => expect(replaySpy).toHaveBeenCalledWith("dlq-1", expect.any(String)));

    mockAuthState.hasPermission.mockReturnValue(false);
    render(<SettingsView />);
    expect(screen.queryByRole("tab", { name: "Operations & DLQ" })).not.toBeInTheDocument();
  });
});
