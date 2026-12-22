import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { AuthProvider } from "@/components/auth";
import { StyleCoachView } from "@/components/style-coach";
import type { ApiAuthMe, ApiStyleBlueprint, ApiStyleCoachingReport } from "@/lib/api-client";

vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    refresh: vi.fn(),
  }),
}));

function makeAuth(role: "editor" | "viewer"): ApiAuthMe {
  return {
    user: {
      id: "user-1",
      email: "creator@studio.example",
      full_name: "Alex Creator",
      avatar_url: null,
      timezone: "UTC",
      is_active: true,
      is_email_verified: true,
      last_login_at: "2026-12-22T00:00:00Z",
      created_at: "2026-12-22T00:00:00Z",
    },
    active_workspace: {
      id: "ws-1",
      name: "Creator Studio",
      slug: "creator-studio",
      role,
      plan_code: "free",
      is_personal: true,
      owner_user_id: "user-1",
      created_at: "2026-12-22T00:00:00Z",
    },
    role,
    permissions:
      role === "viewer"
        ? ["project.read", "media.read"]
        : ["project.read", "project.write", "upload.write", "job.trigger", "template.manage"],
    workspaces: [
      {
        id: "ws-1",
        name: "Creator Studio",
        slug: "creator-studio",
        role,
        plan_code: "free",
        is_personal: true,
        owner_user_id: "user-1",
        created_at: "2026-12-22T00:00:00Z",
      },
    ],
    csrf_token: "csrf-style-test",
  };
}

const READY_BLUEPRINT: ApiStyleBlueprint = {
  id: "bp-1",
  workspace_id: "ws-1",
  created_by_user_id: "user-1",
  name: "Punchy Explainer",
  description: "Fast pacing benchmark",
  creator_label: null,
  status: "ready",
  inspiration_attestation_accepted: true,
  auto_delete_references_after_extract: true,
  reference_count: 1,
  quantitative_profile: {
    cuts_per_min: { min: 18, median: 20, max: 22 },
    avg_shot_length_sec: { min: 2.7, median: 3.0, max: 3.3 },
    dead_air_pct: { min: 1.5, median: 2.5, max: 4.0 },
    wpm: { min: 150, median: 160, max: 175 },
    integrated_lufs: { min: -15, median: -14, max: -13 },
    first_10s_cuts: { min: 2, median: 3, max: 4 },
  },
  narrative_profile: {
    editing_signature_summary: "Tight openings and frequent visual resets.",
  },
  generated_export_template_id: null,
  provider: "fake",
  model: "fake-intelligence-v1",
  prompt_version: "p11.5-v1",
  schema_version: "1.0.0",
  limitations_disclosure:
    "Scope disclosure (v1): Coaches structural pacing only, not After Effects curves or virality.",
  validation_warnings: [],
  error_code: null,
  references: [
    {
      id: "ref-1",
      workspace_id: "ws-1",
      blueprint_id: "bp-1",
      original_filename: "ref-sample.mp4",
      storage_key: null,
      is_source_deleted: true,
      sha256: "abc",
      file_size_bytes: 1024000,
      duration_ms: 45000,
      width: 1080,
      height: 1920,
      fps: 30,
      has_audio: true,
      status: "cleaned_up",
      extracted_metrics: {},
      error_code: null,
      created_at: "2026-12-22T00:00:00Z",
      updated_at: "2026-12-22T00:00:00Z",
    },
  ],
  created_at: "2026-12-22T00:00:00Z",
  updated_at: "2026-12-22T00:00:00Z",
};

const COMPLETED_REPORT: ApiStyleCoachingReport = {
  id: "rep-1",
  workspace_id: "ws-1",
  project_id: "proj-1",
  video_id: "vid-1",
  transcript_id: "tr-1",
  blueprint_id: "bp-1",
  created_by_user_id: "user-1",
  status: "completed",
  user_video_metrics: { recoverable_dead_air_sec: 4.8 },
  gap_analysis: [
    {
      metric: "cuts_per_min",
      label: "Cuts per Minute",
      actual: 8,
      target_min: 18,
      target_max: 22,
      delta: -10,
      severity: "major_gap",
      unit: "cuts/min",
      note: "Pacing delta",
    },
  ],
  alignment_score: "74.50",
  dimension_scores: { hook_speed: 82.0, cut_rhythm: 55.0 },
  timestamped_actions: [
    {
      id: "act-1",
      category: "dead_air",
      priority: "high",
      start_ms: 12000,
      end_ms: 14500,
      segment_ids: ["seg-1"],
      observation: "Detected 2.5s pause <script>alert(1)</script>",
      recommended_edit: "Tighten breath pause cleanly",
      expected_structural_effect: "Reduces dead-air share",
      reference_target_summary: "Target 1.5-4.0%",
      status: "open",
    },
  ],
  phase_handoff_presets: {},
  generated_export_template_id: null,
  provider: "fake",
  model: "fake-intelligence-v1",
  prompt_version: "p11.5-v1",
  schema_version: "1.0.0",
  limitations_disclosure: "Structural fit only; never a view guarantee.",
  validation_warnings: [],
  error_code: null,
  created_at: "2026-12-22T00:00:00Z",
  updated_at: "2026-12-22T00:00:00Z",
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Phase 11.5 StyleCoachView UI & Guardrails", () => {
  it("gates blueprint creation on attestation checkbox, shows Source deleted badge, generates template, and toggles coaching actions", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/style-blueprints") && (!init?.method || init.method === "GET")) {
        return new Response(JSON.stringify({ total: 1, items: [READY_BLUEPRINT] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/style-blueprints/bp-1/usage")) {
        return new Response(
          JSON.stringify({
            blueprint_id: "bp-1",
            total_calls: 1,
            total_input_tokens: 400,
            total_output_tokens: 150,
            total_estimated_cost_usd: "0.0005",
            records: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/style-blueprints/bp-1/generate-export-template")) {
        return new Response(
          JSON.stringify({
            blueprint_id: "bp-1",
            export_template_id: "tpl-1",
            name: "Punchy Explainer Preset",
            aspect_ratio: "9:16",
            audio_normalize: true,
          }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/projects?")) {
        return new Response(
          JSON.stringify({
            total: 1,
            items: [
              {
                id: "proj-1",
                workspace_id: "ws-1",
                title: "Creator Long Video",
                description: "",
                video_count: 1,
                latest_job_status: "completed",
                created_at: "2026-12-22T00:00:00Z",
                updated_at: "2026-12-22T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/v1/projects/proj-1/videos")) {
        return new Response(
          JSON.stringify({
            total: 1,
            items: [
              {
                id: "vid-1",
                project_id: "proj-1",
                original_filename: "cut-v1.mp4",
                content_type: "video/mp4",
                extension: ".mp4",
                file_size_bytes: 2048000,
                sha256: "def",
                status: "completed",
                error_message: null,
                metadata: null,
                created_at: "2026-12-22T00:00:00Z",
                updated_at: "2026-12-22T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (
        url.includes("/api/v1/projects/proj-1/style-coaching") &&
        (!init?.method || init.method === "GET")
      ) {
        return new Response(JSON.stringify({ total: 1, items: [COMPLETED_REPORT] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/api/v1/style-coaching/rep-1/actions/act-1")) {
        const body = JSON.parse(String(init?.body ?? "{}"));
        return new Response(
          JSON.stringify({
            ...COMPLETED_REPORT,
            timestamped_actions: [
              { ...COMPLETED_REPORT.timestamped_actions[0], status: body.status },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 200 });
    });

    render(
      <AuthProvider initialAuth={makeAuth("editor")}>
        <StyleCoachView />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Source deleted to save storage")).toBeInTheDocument();
    });
    expect(screen.getByText(/Low sample size/i)).toBeInTheDocument();

    // Attestation gate in New Style Blueprint modal
    fireEvent.click(screen.getByRole("button", { name: "New Style Blueprint" }));
    const dialog = screen.getByRole("dialog");
    const submitBtn = within(dialog).getByRole("button", { name: "Create Blueprint" });
    expect(submitBtn).toBeDisabled();
    fireEvent.click(
      within(dialog).getByLabelText(/Reference videos are used for structural pacing/i),
    );
    expect(submitBtn).not.toBeDisabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    // Generate Phase 9 Export Template
    fireEvent.click(screen.getByRole("button", { name: "Save as Export Template" }));
    await waitFor(() => {
      expect(
        screen.getByText('Saved Phase 9 Export Template "Punchy Explainer Preset".'),
      ).toBeInTheDocument();
    });

    // Switch to Coach My Video tab
    fireEvent.click(screen.getByRole("tab", { name: /Coach My Video/i }));
    await waitFor(() => {
      expect(screen.getByText("74.5")).toBeInTheDocument();
    });
    expect(screen.getByText(/not a view or virality guarantee/i)).toBeInTheDocument();
    expect(screen.getByText("4.8s")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /00:12 – 00:14/i })).toHaveAttribute(
      "href",
      "/analysis?project=proj-1&t=12",
    );

    // Toggle coaching action Mark Applied -> Reopen
    fireEvent.click(screen.getByRole("button", { name: "Mark Applied" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Reopen" })).toBeInTheDocument();
    });
  });

  it("enforces viewer read-only RBAC and offers error retry", async () => {
    let failFirst = true;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/style-blueprints")) {
        if (failFirst) {
          failFirst = false;
          return new Response(
            JSON.stringify({ error: { code: "unavailable", message: "Backend error" } }),
            { status: 503, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(JSON.stringify({ total: 1, items: [READY_BLUEPRINT] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ total: 0, items: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(
      <AuthProvider initialAuth={makeAuth("viewer")}>
        <StyleCoachView />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Unable to load style blueprints")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(screen.getByText("Read-only role")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "New Style Blueprint" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Extract Style Blueprint" }),
    ).not.toBeInTheDocument();
  });
});
