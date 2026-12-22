import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import AnalysisPage from "@/app/analysis/page";
import ClipsPage from "@/app/clips/page";
import ClipPublishingPage from "@/app/clips/[clipId]/publishing/page";
import DashboardPage from "@/app/dashboard/page";
import ExportsPage from "@/app/exports/page";
import HomePage from "@/app/page";
import ProjectDetailPage from "@/app/projects/[projectId]/page";
import ProjectsPage from "@/app/projects/page";
import PublishingPage from "@/app/publishing/page";
import SettingsPage from "@/app/settings/page";
import UploadPage from "@/app/upload/page";
import { AppShell } from "@/components/shell";
import type { ApiAuthMe } from "@/lib/api-client";

const MOCK_AUTH: ApiAuthMe = {
  user: {
    id: "user-1",
    email: "alex@studio.example",
    full_name: "Alex Rivera",
    avatar_url: null,
    timezone: "UTC",
    is_active: true,
    is_email_verified: true,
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
  permissions: ["projects:read", "projects:write"],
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
  csrf_token: "csrf-route-test",
};

const { mockRedirect, getPathname, setPathname } = vi.hoisted(() => {
  let pathname = "/dashboard";
  return {
    mockRedirect: vi.fn((url: string) => {
      throw new Error(`NEXT_REDIRECT:${url}`);
    }),
    getPathname: () => pathname,
    setPathname: (next: string) => {
      pathname = next;
    },
  };
});

vi.mock("next/navigation", () => ({
  redirect: mockRedirect,
  usePathname: () => getPathname(),
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    prefetch: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
  }),
}));

function makeHealthyResponse() {
  return new Response(
    JSON.stringify({
      status: "ok",
      service: "Content Intelligence Agent",
      version: "0.1.0",
      environment: "test",
      timestamp: "2026-12-16T00:00:00Z",
      dependencies: {
        database: { status: "up", latency_ms: 1.5, detail: null },
        redis: { status: "up", latency_ms: 0.9, detail: null },
      },
    }),
    { status: 200, headers: { "Content-Type": "application/json" } },
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  mockRedirect.mockClear();
  setPathname("/dashboard");
});

describe("Route pages", () => {
  it("redirects '/' (HomePage) to '/dashboard'", () => {
    expect(() => HomePage()).toThrow("NEXT_REDIRECT:/dashboard");
    expect(mockRedirect).toHaveBeenCalledWith("/dashboard");
  });

  it("renders DashboardPage inside AppShell with live HealthStatusCard and Step 3C overview", async () => {
    setPathname("/dashboard");
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthyResponse());

    render(
      <AppShell initialAuth={MOCK_AUTH}>
        <DashboardPage />
      </AppShell>,
    );

    expect(
      screen.getByRole("heading", { level: 1, name: "Creator Dashboard" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Phase 2 UI Preview")).toBeInTheDocument();
    expect(screen.getByText("Controlled Dev Fixture")).toBeInTheDocument();
    expect(screen.getByText("Total Projects")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Recent Projects" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Recent Activity" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Quick Upload" })).toHaveAttribute("href", "/upload");
    expect(screen.getByText("Backend Readiness")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("API Online")).toBeInTheDocument();
      expect(screen.getByText("OK")).toBeInTheDocument();
    });
  });

  it("renders UploadPage wired to backend projects and ingestion safeguards", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            total: 1,
            items: [
              {
                id: "proj-1",
                workspace_id: "ws-1",
                title: "Creator Workflow Walkthrough",
                description: "Test",
                video_count: 0,
                latest_job_status: null,
                created_at: "2026-12-16T00:00:00Z",
                updated_at: "2026-12-16T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
    );

    render(<UploadPage />);

    expect(screen.getByRole("heading", { level: 1, name: "Upload Video" })).toBeInTheDocument();
    expect(await screen.findByLabelText("Target Project")).toBeInTheDocument();
    expect(screen.getByText("Magic-Byte & ffprobe Check")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View Projects Workspace" })).toHaveAttribute(
      "href",
      "/projects",
    );
  });

  it("renders ProjectsPage with search, status filters, and API project list", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () =>
        new Response(
          JSON.stringify({
            total: 1,
            items: [
              {
                id: "proj-1",
                workspace_id: "ws-1",
                title: "Creator Workflow Walkthrough",
                description: "Live API test project",
                video_count: 1,
                latest_job_status: "completed",
                created_at: "2026-12-16T00:00:00Z",
                updated_at: "2026-12-16T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
    );

    render(<ProjectsPage />);

    expect(screen.getByRole("heading", { level: 1, name: "Projects" })).toBeInTheDocument();
    expect(await screen.findByText("Creator Workflow Walkthrough")).toBeInTheDocument();
    expect(screen.getByLabelText("Search projects")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New Project" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Upload Video" })).toHaveAttribute("href", "/upload");
  });

  it("renders async ProjectDetailPage from API and safely decodes/sanitizes projectId", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects/proj-1")) {
        return new Response(
          JSON.stringify({
            id: "proj-1",
            workspace_id: "ws-1",
            title: "Creator Workflow Walkthrough",
            description: "Live project detail",
            video_count: 0,
            latest_job_status: null,
            created_at: "2026-12-16T00:00:00Z",
            updated_at: "2026-12-16T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/projects/proj-1/videos")) {
        return new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ error: { code: "not_found", message: "Not found" } }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      });
    });

    const knownElement = await ProjectDetailPage({
      params: Promise.resolve({ projectId: "proj-1" }),
    });
    const { unmount: unmountKnown } = render(knownElement);

    expect(screen.getByRole("heading", { level: 1, name: "Project proj-1" })).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Pipeline Stage Progress" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Extracted Video Metadata" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Recent Job Events Log" })).toBeInTheDocument();
    unmountKnown();

    const validElement = await ProjectDetailPage({
      params: Promise.resolve({ projectId: "proj%2D123" }),
    });
    const { unmount } = render(validElement);

    expect(screen.getByRole("heading", { level: 1, name: "Project proj-123" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Project not found" })).toBeInTheDocument();
    unmount();

    // Malformed percent sequence and control characters must not throw and must be sanitized
    const malformedElement = await ProjectDetailPage({
      params: Promise.resolve({ projectId: "%E0%A4%A\u0000\u0007" }),
    });
    const { unmount: unmountMalformed } = render(malformedElement);
    expect(screen.getByRole("heading", { level: 1, name: "Project %E0%A4%A" })).toBeInTheDocument();
    unmountMalformed();

    // Overlong ID is clamped to 64 characters
    const longId = "a".repeat(80);
    const longElement = await ProjectDetailPage({
      params: Promise.resolve({ projectId: longId }),
    });
    render(longElement);
    expect(
      screen.getByRole("heading", { level: 1, name: `Project ${"a".repeat(64)}` }),
    ).toBeInTheDocument();
  });

  it("renders AnalysisPage wired to live Phase 5 & 6 panels", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () =>
        new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    );

    render(<AnalysisPage />);

    expect(screen.getByRole("heading", { level: 1, name: "Content Analysis" })).toBeInTheDocument();
    expect(screen.getByLabelText("Project")).toBeInTheDocument();
    expect(screen.getByText("Phase 5 & 6 Live API")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Content Intelligence" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Timestamped Transcript" })).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Review Clip Candidates \(Phase 7 Preview\)/i }),
    ).toHaveAttribute("href", "/clips?project=proj-1");
  });

  it("renders ClipsPage wired to live Phase 7 clip intelligence", () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () =>
        new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    );

    render(<ClipsPage />);

    expect(screen.getByRole("heading", { level: 1, name: "Clip Candidates" })).toBeInTheDocument();
    expect(screen.getByText("Phase 7 Live API")).toBeInTheDocument();
    expect(screen.getByLabelText("Project")).toBeInTheDocument();
    expect(screen.getByLabelText("Video")).toBeInTheDocument();
    expect(screen.queryByText(/viral guarantee/i)).not.toBeInTheDocument();
  });

  it("renders PublishingPage and dynamic ClipPublishingPage routes safely", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () =>
        new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    );

    const { unmount } = render(<PublishingPage />);
    expect(
      screen.getByRole("heading", { level: 1, name: "Publishing Studio" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Phase 8 Live API")).toBeInTheDocument();
    unmount();

    const clipElement = await ClipPublishingPage({
      params: Promise.resolve({ clipId: "clip-123" }),
      searchParams: Promise.resolve({ project: "proj-1", video: "vid-1" }),
    });
    render(clipElement);
    expect(
      screen.getByRole("heading", { level: 1, name: "Publishing Studio" }),
    ).toBeInTheDocument();
  });

  it("renders ExportsPage wired to live Phase 9 Export Studio", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () =>
        new Response(JSON.stringify({ items: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    );

    render(<ExportsPage />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Video Export Studio" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Phase 9 Export Studio")).toBeInTheDocument();
    expect(screen.getByLabelText("Approved Clip")).toBeInTheDocument();
  });

  it("renders SettingsPage with preferences, workspace profile, and live HealthStatusCard", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthyResponse());

    render(<SettingsPage />);

    expect(
      screen.getByRole("heading", { level: 1, name: "Workspace Settings" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Clip & Subtitle Defaults" })).toBeInTheDocument();
    expect(screen.getByText("Local Dev Workspace")).toBeInTheDocument();
    expect(screen.getByText("Multi-user cookie + CSRF (Phase 10)")).toBeInTheDocument();
    expect(screen.getByText("Backend Readiness")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("OK")).toBeInTheDocument();
    });
  });
});
