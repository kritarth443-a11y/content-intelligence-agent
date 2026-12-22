import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { DashboardView } from "@/components/dashboard";
import { ProjectsView } from "@/components/projects";
import { DevPreviewProvider, useDevPreview } from "@/components/shell";
import { UploadView } from "@/components/upload";
import type { PreviewState } from "@/lib/types/domain";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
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

function PreviewStateProbe() {
  const { previewState } = useDevPreview();
  return <span data-testid="preview-state">{previewState}</span>;
}

function makeSizedFile(name: string, type: string, sizeBytes: number): File {
  const file = new File(["sample"], name, { type });
  Object.defineProperty(file, "size", {
    configurable: true,
    value: sizeBytes,
  });
  return file;
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function makeApiProject(
  overrides?: Partial<{
    id: string;
    title: string;
    description: string;
    video_count: number;
    latest_job_status:
      | "uploaded"
      | "queued"
      | "processing"
      | "completed"
      | "failed"
      | "cancelled"
      | "retrying"
      | null;
  }>,
) {
  return {
    id: overrides?.id ?? "proj-1",
    workspace_id: "ws-1",
    title: overrides?.title ?? "Creator Workflow Walkthrough",
    description: overrides?.description ?? "Long-form studio walkthrough recording.",
    video_count: overrides?.video_count ?? 1,
    latest_job_status:
      overrides?.latest_job_status === undefined ? "completed" : overrides.latest_job_status,
    created_at: "2026-12-16T00:00:00Z",
    updated_at: "2026-12-16T01:00:00Z",
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_API_PROJECTS = [
  makeApiProject({
    id: "proj-1",
    title: "Creator Workflow Walkthrough",
    description: "Long-form studio lighting walkthrough.",
    latest_job_status: "completed",
  }),
  makeApiProject({
    id: "proj-2",
    title: "Q4 Product Architecture Deep Dive",
    description: "Architecture breakdown for backend pipelines.",
    latest_job_status: "completed",
  }),
  makeApiProject({
    id: "proj-3",
    title: "Podcast Episode 42: Creator Economics",
    description: "Multi-speaker interview recording.",
    latest_job_status: "processing",
  }),
  makeApiProject({
    id: "proj-4",
    title: "Field Camera Raw Capture 09",
    description: "Corrupted container failure test.",
    latest_job_status: "failed",
  }),
];

describe("Step 3C DashboardView", () => {
  it("renders 4 summary metric cards, Recent Projects, Recent Activity, Failed Jobs alert with retry banner, Quick Upload CTA, and live HealthStatusCard", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthyResponse());

    render(
      <DevPreviewProvider initialState="populated">
        <DashboardView />
      </DevPreviewProvider>,
    );

    const metricsSection = screen.getByRole("region", { name: "Workspace Summary Metrics" });
    expect(within(metricsSection).getByText("Total Projects")).toBeInTheDocument();
    expect(within(metricsSection).getByText("Total Videos")).toBeInTheDocument();
    expect(within(metricsSection).getByText("Active Processing Jobs")).toBeInTheDocument();
    expect(within(metricsSection).getByText("Failed Jobs")).toBeInTheDocument();

    expect(screen.getByRole("link", { name: "Quick Upload" })).toHaveAttribute("href", "/upload");
    expect(screen.getByRole("heading", { name: "Recent Projects" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Recent Activity" })).toBeInTheDocument();
    expect(
      screen.getAllByText("Creator Workflow Walkthrough (Fixture)").length,
    ).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText("Transcription reached 62% on podcast-ep42-master.mkv."),
    ).toBeInTheDocument();

    const failedSection = screen.getByRole("region", { name: "Failed Jobs Alert" });
    const failedAlert = within(failedSection).getAllByRole("alert")[0];
    expect(failedAlert).toBeDefined();
    if (!failedAlert) {
      throw new Error("Expected failed jobs alert element");
    }
    expect(within(failedAlert).getByText("Failed Jobs Attention Needed (1)")).toBeInTheDocument();
    expect(within(failedAlert).getByText("field-capture-09.mp4")).toBeInTheDocument();
    expect(within(failedAlert).getByText(/moov atom not found/i)).toBeInTheDocument();
    expect(within(failedAlert).getByRole("link", { name: "Inspect Project" })).toHaveAttribute(
      "href",
      "/projects/proj-4",
    );

    fireEvent.click(
      within(failedAlert).getByRole("button", { name: "Retry Failed Job (Preview)" }),
    );
    const retryMessage = screen.getByText(
      /Preview retry queued for field-capture-09\.mp4 — connects to ARQ in Phase 3\/4/i,
    );
    expect(retryMessage).toBeInTheDocument();
    const banner = retryMessage.closest('[role="status"]');
    expect(banner).not.toBeNull();
    if (banner instanceof HTMLElement) {
      expect(within(banner).getByText("Retry Queued (Preview)")).toBeInTheDocument();
    }
    expect(
      within(failedAlert).getByRole("button", { name: "Retry Queued (Preview)" }),
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("OK")).toBeInTheDocument();
    });
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading creator dashboard metrics and recent activity/i },
    { state: "empty", expectedText: /No projects in this workspace yet/i },
    { state: "error", expectedText: /Unable to load workspace overview/i },
  ])("honors DevPreviewProvider $state state on DashboardView", async ({ state, expectedText }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthyResponse());

    render(
      <DevPreviewProvider initialState={state}>
        <PreviewStateProbe />
        <DashboardView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
    expect(
      screen.queryByRole("region", { name: "Workspace Summary Metrics" }),
    ).not.toBeInTheDocument();

    if (state === "empty") {
      expect(screen.getByRole("link", { name: "Upload First Video" })).toHaveAttribute(
        "href",
        "/upload",
      );
    }

    if (state === "error") {
      fireEvent.click(screen.getByRole("button", { name: "Restore Populated Preview" }));
      expect(screen.getByTestId("preview-state")).toHaveTextContent("populated");
      expect(screen.getByRole("region", { name: "Workspace Summary Metrics" })).toBeInTheDocument();
    }

    await waitFor(() => {
      expect(screen.getByText("OK")).toBeInTheDocument();
    });
  });
});

describe("Step 3C UploadView", () => {
  it("loads projects from API and supports inline project creation via POST /api/v1/projects", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects") && (!init?.method || init.method === "GET")) {
        return jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 2), total: 2 });
      }
      if (url.endsWith("/api/v1/projects") && init?.method === "POST") {
        return jsonResponse(
          makeApiProject({
            id: "proj-new-14",
            title: "Studio Episode 14",
            description: "Inline upload staging test",
            video_count: 0,
            latest_job_status: null,
          }),
          201,
        );
      }
      return jsonResponse({ error: { code: "not_found", message: "Not found" } }, 404);
    });

    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const select = (await screen.findByLabelText("Target Project")) as HTMLSelectElement;
    expect(select.value).toBe("proj-1");

    fireEvent.click(screen.getByRole("button", { name: "Create new project" }));
    fireEvent.click(screen.getByRole("button", { name: "Create and Select Project" }));
    expect(screen.getByText("Project title is required.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/New Project Title/i), {
      target: { value: "Studio Episode 14" },
    });
    fireEvent.change(screen.getByLabelText(/Project Description/i), {
      target: { value: "Inline upload staging test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create and Select Project" }));

    await waitFor(() => {
      expect(screen.getByRole("option", { name: "Studio Episode 14" })).toBeInTheDocument();
    });
    expect(select.value).toBe("proj-new-14");
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/projects"),
      expect.objectContaining({ method: "POST" }),
    );
  });

  it.each([
    { name: "clip-a.mp4", mime: "video/mp4" },
    { name: "clip-b.mov", mime: "video/quicktime" },
    { name: "clip-c.mkv", mime: "video/x-matroska" },
    { name: "clip-d.webm", mime: "video/webm" },
  ])("accepts valid video format $name ($mime)", async ({ name, mime }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 1), total: 1 }),
    );

    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const fileInput = (await screen.findByLabelText("Choose Video File")) as HTMLInputElement;
    const validFile = makeSizedFile(name, mime, 1024 * 1024);
    fireEvent.change(fileInput, { target: { files: [validFile] } });

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText(name)).toBeInTheDocument();
    expect(screen.getByText("Phase 3 Live Ingestion")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Video upload progress" })).toHaveAttribute(
      "aria-valuenow",
      "0",
    );
  });

  it.each([
    {
      label: "unsupported extension",
      file: makeSizedFile("notes.txt", "text/plain", 1024),
      pattern: /Unsupported file format/i,
    },
    {
      label: "invalid MIME type",
      file: makeSizedFile("fake.mp4", "image/png", 1024),
      pattern: /Unsupported MIME type/i,
    },
    {
      label: "empty 0-byte file",
      file: makeSizedFile("empty.mp4", "video/mp4", 0),
      pattern: /Selected file is empty \(0 bytes\)/i,
    },
    {
      label: "oversized file (> 2 GB)",
      file: makeSizedFile("huge.mp4", "video/mp4", 2 * 1024 * 1024 * 1024 + 1),
      pattern: /exceeds the 2 GB upload limit/i,
    },
  ])("rejects $label with an accessible role='alert' error", async ({ file, pattern }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 1), total: 1 }),
    );

    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const fileInput = (await screen.findByLabelText("Choose Video File")) as HTMLInputElement;
    fireEvent.change(fileInput, { target: { files: [file] } });

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(pattern);
    expect(
      screen.queryByRole("progressbar", { name: "Video upload progress" }),
    ).not.toBeInTheDocument();
  });

  it("executes 3-step upload via XMLHttpRequest progress, complete endpoint, and deep-links to ProjectDetailsView", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 1), total: 1 });
      }
      if (url.endsWith("/api/v1/projects/proj-1/uploads/initiate") && init?.method === "POST") {
        return jsonResponse({
          upload_id: "upl-100",
          video_id: "vid-100",
          project_id: "proj-1",
          extension: ".mp4",
          content_type: "video/mp4",
          status: "uploaded",
          staging_key: "uploads/staging/upl-100.mp4",
        });
      }
      if (url.endsWith("/api/v1/uploads/upl-100/complete") && init?.method === "POST") {
        return jsonResponse({
          video_id: "vid-100",
          job_id: "job-100",
          arq_job_id: "arq-100",
          storage_key: "projects/proj-1/videos/vid-100/source.mp4",
          status: "queued",
        });
      }
      return jsonResponse({ error: { code: "not_found", message: "Unexpected endpoint" } }, 404);
    });

    class MockSuccessXHR {
      status = 200;
      responseText = JSON.stringify({
        upload_id: "upl-100",
        video_id: "vid-100",
        file_size_bytes: 5 * 1024 * 1024,
        sha256: "abc123",
        status: "uploaded",
      });
      upload: { onprogress: ((e: ProgressEvent) => void) | null } = { onprogress: null };
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      onabort: (() => void) | null = null;

      open() {}
      setRequestHeader() {}
      abort() {
        this.onabort?.();
      }
      send() {
        this.upload.onprogress?.({
          lengthComputable: true,
          loaded: 2 * 1024 * 1024,
          total: 4 * 1024 * 1024,
        } as ProgressEvent);
        this.onload?.();
      }
    }

    vi.stubGlobal("XMLHttpRequest", MockSuccessXHR);

    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const fileInput = (await screen.findByLabelText("Choose Video File")) as HTMLInputElement;
    const validFile = makeSizedFile("studio-take.mp4", "video/mp4", 4 * 1024 * 1024);
    fireEvent.change(fileInput, { target: { files: [validFile] } });

    fireEvent.click(screen.getByRole("button", { name: "Start Upload" }));

    await waitFor(() => {
      expect(screen.getByText("Upload complete & pipeline queued")).toBeInTheDocument();
    });
    expect(screen.getByRole("progressbar", { name: "Video upload progress" })).toHaveAttribute(
      "aria-valuenow",
      "100",
    );
    expect(screen.getByRole("link", { name: "Open Project" })).toHaveAttribute(
      "href",
      "/projects/proj-1?job=job-100",
    );
  });

  it("displays duplicate SHA256 (409) server error cleanly and supports cancel + abort", async () => {
    const cancelSpy = vi.fn();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 1), total: 1 });
      }
      if (url.endsWith("/api/v1/projects/proj-1/uploads/initiate") && init?.method === "POST") {
        return jsonResponse({
          upload_id: "upl-dup",
          video_id: "vid-dup",
          project_id: "proj-1",
          extension: ".mp4",
          content_type: "video/mp4",
          status: "uploaded",
          staging_key: "uploads/staging/upl-dup.mp4",
        });
      }
      if (url.endsWith("/api/v1/uploads/upl-dup/cancel") && init?.method === "POST") {
        cancelSpy();
        return jsonResponse({ upload_id: "upl-dup", status: "cancelled" });
      }
      if (url.endsWith("/api/v1/uploads/upl-dup/complete") && init?.method === "POST") {
        return jsonResponse(
          {
            error: {
              code: "duplicate_video",
              message: "An identical video with SHA256 deadbeef already exists in this project.",
            },
          },
          409,
        );
      }
      return jsonResponse({}, 404);
    });

    class MockSlowThenCompleteXHR {
      static triggerComplete = true;
      status = 200;
      responseText = JSON.stringify({
        upload_id: "upl-dup",
        video_id: "vid-dup",
        file_size_bytes: 1024,
        sha256: "deadbeef",
        status: "uploaded",
      });
      upload: { onprogress: ((e: ProgressEvent) => void) | null } = { onprogress: null };
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      onabort: (() => void) | null = null;

      open() {}
      setRequestHeader() {}
      abort() {
        this.onabort?.();
      }
      send() {
        this.upload.onprogress?.({
          lengthComputable: true,
          loaded: 256,
          total: 1024,
        } as ProgressEvent);
        if (MockSlowThenCompleteXHR.triggerComplete) {
          this.onload?.();
        }
      }
    }

    vi.stubGlobal("XMLHttpRequest", MockSlowThenCompleteXHR);

    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const fileInput = (await screen.findByLabelText("Choose Video File")) as HTMLInputElement;
    fireEvent.change(fileInput, {
      target: { files: [makeSizedFile("dup.mp4", "video/mp4", 1024)] },
    });

    // Duplicate SHA256 conflict from /complete
    MockSlowThenCompleteXHR.triggerComplete = true;
    fireEvent.click(screen.getByRole("button", { name: "Start Upload" }));

    const dupAlert = await screen.findByRole("alert");
    expect(dupAlert).toHaveTextContent("Duplicate video already exists (SHA256 match)");
    expect(dupAlert).toHaveTextContent(/SHA256 deadbeef/i);

    // Retry and abort mid-stream
    MockSlowThenCompleteXHR.triggerComplete = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry Upload" }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled();
    });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => {
      expect(screen.getByText(/Upload cancelled at/i)).toBeInTheDocument();
      expect(cancelSpy).toHaveBeenCalledTimes(1);
    });
  });

  it("shows ErrorState with retry when loading projects fails", async () => {
    let attempts = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      attempts += 1;
      if (attempts === 1) {
        return jsonResponse({ error: { code: "unavailable", message: "API offline" } }, 503);
      }
      return jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 1), total: 1 });
    });

    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Unable to load target projects")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(screen.getByLabelText("Target Project")).toBeInTheDocument();
    });
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading upload workspace and project selector/i },
    { state: "empty", expectedText: /No target projects available/i },
    { state: "error", expectedText: /Unable to initialize upload workspace/i },
  ])("honors DevPreviewProvider $state state on UploadView", ({ state, expectedText }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 1), total: 1 }),
    );

    render(
      <DevPreviewProvider initialState={state}>
        <UploadView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
    expect(screen.queryByLabelText("Target Project")).not.toBeInTheDocument();
  });
});

describe("Step 3C ProjectsView", () => {
  it("loads live projects, filters by search query and status controls, and recovers via Clear filters", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({ items: SAMPLE_API_PROJECTS, total: SAMPLE_API_PROJECTS.length }),
    );

    render(
      <DevPreviewProvider initialState="populated">
        <ProjectsView />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Creator Workflow Walkthrough")).toBeInTheDocument();
    });

    const filterGroup = screen.getByRole("group", { name: "Project status filter" });
    const allBtn = within(filterGroup).getByRole("button", { name: "All" });
    const completedBtn = within(filterGroup).getByRole("button", { name: "Completed" });
    const processingBtn = within(filterGroup).getByRole("button", { name: "Processing" });
    const failedBtn = within(filterGroup).getByRole("button", { name: "Failed" });

    expect(allBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Field Camera Raw Capture 09")).toBeInTheDocument();

    fireEvent.click(completedBtn);
    expect(completedBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Creator Workflow Walkthrough")).toBeInTheDocument();
    expect(screen.getByText("Q4 Product Architecture Deep Dive")).toBeInTheDocument();
    expect(screen.queryByText("Podcast Episode 42: Creator Economics")).not.toBeInTheDocument();
    expect(screen.queryByText("Field Camera Raw Capture 09")).not.toBeInTheDocument();

    fireEvent.click(processingBtn);
    expect(screen.getByText("Podcast Episode 42: Creator Economics")).toBeInTheDocument();
    expect(screen.queryByText("Creator Workflow Walkthrough")).not.toBeInTheDocument();

    fireEvent.click(failedBtn);
    expect(screen.getByText("Field Camera Raw Capture 09")).toBeInTheDocument();
    expect(screen.queryByText("Podcast Episode 42: Creator Economics")).not.toBeInTheDocument();

    fireEvent.click(allBtn);
    const searchInput = screen.getByLabelText("Search projects");
    fireEvent.change(searchInput, { target: { value: "architecture" } });
    expect(screen.getByText("Q4 Product Architecture Deep Dive")).toBeInTheDocument();
    expect(screen.queryByText("Creator Workflow Walkthrough")).not.toBeInTheDocument();

    fireEvent.change(searchInput, { target: { value: "nonexistent-query-xyz" } });
    expect(screen.getByRole("heading", { name: "No matching projects" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getByText("Creator Workflow Walkthrough")).toBeInTheDocument();
    expect(screen.getByText("Field Camera Raw Capture 09")).toBeInTheDocument();
  });

  it("validates, persists via POST /api/v1/projects, and handles backend error in New Project Dialog", async () => {
    let failCreateOnce = true;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects") && init?.method === "POST") {
        if (failCreateOnce) {
          failCreateOnce = false;
          return jsonResponse(
            { error: { code: "service_unavailable", message: "Backend database unreachable." } },
            503,
          );
        }
        return jsonResponse(
          makeApiProject({
            id: "proj-created-12",
            title: "Creator Studio Session 12",
            description: "Studio audio and lighting teardown",
            video_count: 0,
            latest_job_status: null,
          }),
          201,
        );
      }
      return jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 2), total: 2 });
    });

    render(
      <DevPreviewProvider initialState="populated">
        <ProjectsView />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Creator Workflow Walkthrough")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "New Project" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");

    fireEvent.click(within(dialog).getByRole("button", { name: "Create Project" }));
    expect(within(dialog).getByText("Project title is required.")).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText(/Project Title/i), {
      target: { value: "Creator Studio Session 12" },
    });
    fireEvent.change(within(dialog).getByLabelText(/Description/i), {
      target: { value: "Studio audio and lighting teardown" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Create Project" }));

    // Keeps dialog open and displays backend error first
    await waitFor(() => {
      expect(within(dialog).getByRole("alert")).toHaveTextContent("Backend database unreachable.");
    });

    // Retry submit succeeds
    fireEvent.click(within(dialog).getByRole("button", { name: "Create Project" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Project Created")).toBeInTheDocument();
    expect(screen.getByText('Created project "Creator Studio Session 12".')).toBeInTheDocument();
    expect(screen.getByText("Creator Studio Session 12")).toBeInTheDocument();
    expect(screen.getByText("DRAFT")).toBeInTheDocument();
  });

  it("shows ErrorState and retries when GET /api/v1/projects fails", async () => {
    let attempts = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
      attempts += 1;
      if (attempts === 1) {
        return jsonResponse({ error: { code: "error", message: "API connection refused" } }, 500);
      }
      return jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 1), total: 1 });
    });

    render(
      <DevPreviewProvider initialState="populated">
        <ProjectsView />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Unable to load projects")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => {
      expect(screen.getByText("Creator Workflow Walkthrough")).toBeInTheDocument();
    });
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading workspace projects/i },
    { state: "empty", expectedText: /No projects in this workspace yet/i },
    { state: "error", expectedText: /Unable to load projects/i },
  ])("honors DevPreviewProvider $state state on ProjectsView", ({ state, expectedText }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({ items: SAMPLE_API_PROJECTS.slice(0, 1), total: 1 }),
    );

    render(
      <DevPreviewProvider initialState={state}>
        <ProjectsView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
    expect(screen.queryByLabelText("Search projects")).not.toBeInTheDocument();
  });
});
