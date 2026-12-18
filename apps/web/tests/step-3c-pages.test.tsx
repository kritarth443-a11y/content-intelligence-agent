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
  vi.restoreAllMocks();
});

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
  it("supports project selector and inline new project creation with validation", () => {
    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const select = screen.getByLabelText("Target Project") as HTMLSelectElement;
    expect(select.value).toBe("proj-1");

    fireEvent.click(screen.getByRole("button", { name: "Create new project" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Project to Selector" }));
    expect(screen.getByText("Project title is required.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/New Project Title/i), {
      target: { value: "Studio Episode 14" },
    });
    fireEvent.change(screen.getByLabelText(/Project Description/i), {
      target: { value: "Inline upload staging test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add Project to Selector" }));

    expect(screen.getByRole("option", { name: "Studio Episode 14" })).toBeInTheDocument();
    expect(select.selectedOptions[0]?.text).toBe("Studio Episode 14");
  });

  it.each([
    { name: "clip-a.mp4", mime: "video/mp4" },
    { name: "clip-b.mov", mime: "video/quicktime" },
    { name: "clip-c.mkv", mime: "video/x-matroska" },
    { name: "clip-d.webm", mime: "video/webm" },
  ])("accepts valid video format $name ($mime)", ({ name, mime }) => {
    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const fileInput = screen.getByLabelText("Choose Video File") as HTMLInputElement;
    const validFile = makeSizedFile(name, mime, 1024 * 1024);
    fireEvent.change(fileInput, { target: { files: [validFile] } });

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText(name)).toBeInTheDocument();
    expect(
      screen.getAllByText(/Phase 2 UI Preview — Backend ingestion connects in Phase 3/i).length,
    ).toBeGreaterThan(0);
    expect(screen.getByRole("progressbar", { name: "Simulated upload progress" })).toHaveAttribute(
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
      pattern: /exceeds the 2 GB preview upload limit/i,
    },
  ])("rejects $label with an accessible role='alert' error", ({ file, pattern }) => {
    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const fileInput = screen.getByLabelText("Choose Video File") as HTMLInputElement;
    fireEvent.change(fileInput, { target: { files: [file] } });

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(pattern);
    expect(
      screen.queryByRole("progressbar", { name: "Simulated upload progress" }),
    ).not.toBeInTheDocument();
  });

  it("advances simulated progress bar to completion SuccessBanner and supports cancel/reset", () => {
    vi.useFakeTimers();

    render(
      <DevPreviewProvider initialState="populated">
        <UploadView />
      </DevPreviewProvider>,
    );

    const fileInput = screen.getByLabelText("Choose Video File") as HTMLInputElement;
    const validFile = makeSizedFile("studio-take.mp4", "video/mp4", 5 * 1024 * 1024);
    fireEvent.change(fileInput, { target: { files: [validFile] } });

    fireEvent.click(screen.getByRole("button", { name: "Start Upload Preview" }));
    const progressbar = screen.getByRole("progressbar", { name: "Simulated upload progress" });
    expect(progressbar).toHaveAttribute("aria-valuenow", "15");

    // Cancel mid-upload
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText(/Simulated upload cancelled at 15%/i)).toBeInTheDocument();

    // Restart and complete
    fireEvent.click(screen.getByRole("button", { name: "Start Upload Preview" }));
    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(progressbar).toHaveAttribute("aria-valuenow", "100");
    expect(screen.getByText("Simulated upload complete")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Project" })).toHaveAttribute(
      "href",
      "/projects/proj-1",
    );

    // Reset clears staged file and progress
    fireEvent.click(screen.getByRole("button", { name: "Reset" }));
    expect(screen.queryByText("Simulated upload complete")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("progressbar", { name: "Simulated upload progress" }),
    ).not.toBeInTheDocument();
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading upload workspace and project selector/i },
    { state: "empty", expectedText: /No target projects available/i },
    { state: "error", expectedText: /Unable to initialize upload workspace/i },
  ])("honors DevPreviewProvider $state state on UploadView", ({ state, expectedText }) => {
    render(
      <DevPreviewProvider initialState={state}>
        <UploadView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
    expect(screen.queryByLabelText("Target Project")).not.toBeInTheDocument();

    if (state === "error") {
      fireEvent.click(screen.getByRole("button", { name: "Restore Upload Form" }));
      expect(screen.getByLabelText("Target Project")).toBeInTheDocument();
    }
  });
});

describe("Step 3C ProjectsView", () => {
  it("filters projects by search query and status controls and recovers via Clear filters", () => {
    render(
      <DevPreviewProvider initialState="populated">
        <ProjectsView />
      </DevPreviewProvider>,
    );

    const filterGroup = screen.getByRole("group", { name: "Project status filter" });
    const allBtn = within(filterGroup).getByRole("button", { name: "All" });
    const completedBtn = within(filterGroup).getByRole("button", { name: "Completed" });
    const processingBtn = within(filterGroup).getByRole("button", { name: "Processing" });
    const failedBtn = within(filterGroup).getByRole("button", { name: "Failed" });

    expect(allBtn).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getAllByText("Creator Workflow Walkthrough (Fixture)").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Field Camera Raw Capture 09 (Fixture)")).toBeInTheDocument();

    fireEvent.click(completedBtn);
    expect(completedBtn).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getAllByText("Creator Workflow Walkthrough (Fixture)").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Q4 Product Architecture Deep Dive (Fixture)")).toBeInTheDocument();
    expect(
      screen.queryByText("Podcast Episode 42: Creator Economics (Fixture)"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Field Camera Raw Capture 09 (Fixture)")).not.toBeInTheDocument();

    fireEvent.click(processingBtn);
    expect(screen.getByText("Podcast Episode 42: Creator Economics (Fixture)")).toBeInTheDocument();
    expect(screen.queryByText("Creator Workflow Walkthrough (Fixture)")).not.toBeInTheDocument();

    fireEvent.click(failedBtn);
    expect(screen.getByText("Field Camera Raw Capture 09 (Fixture)")).toBeInTheDocument();
    expect(
      screen.queryByText("Podcast Episode 42: Creator Economics (Fixture)"),
    ).not.toBeInTheDocument();

    fireEvent.click(allBtn);
    const searchInput = screen.getByLabelText("Search projects");
    fireEvent.change(searchInput, { target: { value: "architecture" } });
    expect(screen.getByText("Q4 Product Architecture Deep Dive (Fixture)")).toBeInTheDocument();
    expect(screen.queryByText("Creator Workflow Walkthrough (Fixture)")).not.toBeInTheDocument();

    fireEvent.change(searchInput, { target: { value: "nonexistent-query-xyz" } });
    expect(screen.getByRole("heading", { name: "No matching projects" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(
      screen.getAllByText("Creator Workflow Walkthrough (Fixture)").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Field Camera Raw Capture 09 (Fixture)")).toBeInTheDocument();
  });

  it("validates and creates a draft project via the accessible New Project Dialog with SuccessBanner", () => {
    render(
      <DevPreviewProvider initialState="populated">
        <ProjectsView />
      </DevPreviewProvider>,
    );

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

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByText("Project Created (Preview)")).toBeInTheDocument();
    expect(
      screen.getByText(/Created draft project "Creator Studio Session 12"/i),
    ).toBeInTheDocument();
    expect(screen.getByText("Creator Studio Session 12")).toBeInTheDocument();
    expect(screen.getByText("DRAFT")).toBeInTheDocument();
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading workspace projects/i },
    { state: "empty", expectedText: /No projects in this workspace yet/i },
    { state: "error", expectedText: /Unable to load projects/i },
  ])("honors DevPreviewProvider $state state on ProjectsView", ({ state, expectedText }) => {
    render(
      <DevPreviewProvider initialState={state}>
        <ProjectsView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
    expect(screen.queryByLabelText("Search projects")).not.toBeInTheDocument();

    if (state === "error") {
      fireEvent.click(screen.getByRole("button", { name: "Restore Projects" }));
      expect(screen.getByLabelText("Search projects")).toBeInTheDocument();
    }
  });
});
