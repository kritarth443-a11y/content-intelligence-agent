import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { AnalysisView } from "@/components/analysis";
import { ClipsView } from "@/components/clips";
import { ProjectDetailsView } from "@/components/project-details";
import { SettingsView } from "@/components/settings";
import { DevPreviewProvider } from "@/components/shell";
import { CLIP_SIGNAL_METADATA } from "@/lib/dev-fixtures";
import { CLIP_SIGNAL_KEYS, type PreviewState } from "@/lib/types/domain";

vi.mock("next/navigation", () => ({
  usePathname: () => "/projects/proj-1",
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    prefetch: vi.fn(),
    back: vi.fn(),
    forward: vi.fn(),
    refresh: vi.fn(),
  }),
}));

const originalClipboardDescriptor = Object.getOwnPropertyDescriptor(navigator, "clipboard");

function stubClipboardWriteText() {
  const writeText = vi.fn(async () => undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  return writeText;
}

function restoreClipboard() {
  if (originalClipboardDescriptor) {
    Object.defineProperty(navigator, "clipboard", originalClipboardDescriptor);
  } else {
    Reflect.deleteProperty(navigator, "clipboard");
  }
}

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
  restoreClipboard();
  vi.restoreAllMocks();
});

describe("Step 3D ProjectDetailsView", () => {
  it("renders metadata panel, 4-step pipeline indicator, job events log, Analysis/Clips tabs, and Copy Project ID SuccessBanner for proj-1", async () => {
    const writeText = stubClipboardWriteText();

    render(
      <DevPreviewProvider initialState="populated">
        <ProjectDetailsView projectId="proj-1" />
      </DevPreviewProvider>,
    );

    expect(screen.getByRole("heading", { level: 1, name: "Project proj-1" })).toBeInTheDocument();
    expect(screen.getByText("Creator Workflow Walkthrough (Fixture)")).toBeInTheDocument();

    const sectionsNav = screen.getByRole("navigation", { name: "Project sections" });
    expect(within(sectionsNav).getByRole("link", { name: "Overview" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(sectionsNav).getByRole("link", { name: "Analysis" })).toHaveAttribute(
      "href",
      "/analysis?project=proj-1",
    );
    expect(within(sectionsNav).getByRole("link", { name: "Clips" })).toHaveAttribute(
      "href",
      "/clips?project=proj-1",
    );

    const pipelineList = screen.getByRole("list", { name: "Pipeline stages" });
    expect(within(pipelineList).getByText("Uploaded")).toBeInTheDocument();
    expect(within(pipelineList).getByText("Queued")).toBeInTheDocument();
    expect(within(pipelineList).getByText("Processing")).toBeInTheDocument();
    expect(within(pipelineList).getAllByText("Completed").length).toBeGreaterThanOrEqual(4);

    expect(screen.getByText("7m 00s")).toBeInTheDocument();
    expect(screen.getByText("1920 × 1080 (16:9)")).toBeInTheDocument();
    expect(screen.getByText("30 fps")).toBeInTheDocument();
    expect(screen.getByText("h264")).toBeInTheDocument();
    expect(screen.getByText("AAC · 2 ch")).toBeInTheDocument();
    expect(screen.getByText("4800 kbps")).toBeInTheDocument();
    expect(screen.getByText("150.0 MB")).toBeInTheDocument();

    expect(screen.getByText("Source Uploaded")).toBeInTheDocument();
    expect(screen.getByText("Pipeline Completed")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Copy Project ID" }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith("proj-1");
      expect(screen.getByText('Project ID "proj-1" copied to clipboard.')).toBeInTheDocument();
    });
  });

  it("renders failed pipeline state and Retry Failed Job (Preview) SuccessBanner for proj-4", () => {
    render(
      <DevPreviewProvider initialState="populated">
        <ProjectDetailsView projectId="proj-4" />
      </DevPreviewProvider>,
    );

    expect(screen.getByRole("heading", { level: 1, name: "Project proj-4" })).toBeInTheDocument();
    expect(screen.getByText("FAILED")).toBeInTheDocument();
    expect(screen.getByText("Video metadata unavailable")).toBeInTheDocument();
    expect(
      screen.getAllByText(/moov atom not found in uploaded MP4 stream/i).length,
    ).toBeGreaterThan(0);

    const pipelineList = screen.getByRole("list", { name: "Pipeline stages" });
    expect(within(pipelineList).getByText("Failed")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry Failed Job (Preview)" }));
    expect(
      screen.getByText("Preview retry queued — connects to ARQ in Phase 3/4"),
    ).toBeInTheDocument();
  });

  it("renders unknown-ID fallback with navigation back to Projects and proj-1", () => {
    render(
      <DevPreviewProvider initialState="populated">
        <ProjectDetailsView projectId="proj-missing" />
      </DevPreviewProvider>,
    );

    expect(
      screen.getByRole("heading", { level: 1, name: "Project proj-missing" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Project not found in controlled dev fixtures" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Return to Projects" })).toHaveAttribute(
      "href",
      "/projects",
    );
    expect(screen.getByRole("link", { name: "Open Sample Project (proj-1)" })).toHaveAttribute(
      "href",
      "/projects/proj-1",
    );
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    {
      state: "loading",
      expectedText: /Loading project metadata, pipeline stages, and job events/i,
    },
    { state: "empty", expectedText: /No project details in empty preview mode/i },
    { state: "error", expectedText: /Unable to load project workspace/i },
  ])("honors DevPreviewProvider $state state on ProjectDetailsView", ({ state, expectedText }) => {
    render(
      <DevPreviewProvider initialState={state}>
        <ProjectDetailsView projectId="proj-1" />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();

    if (state === "error") {
      fireEvent.click(screen.getByRole("button", { name: "Restore Preview" }));
      expect(screen.getByRole("heading", { name: "Pipeline Stage Progress" })).toBeInTheDocument();
    }
  });
});

describe("Step 3D AnalysisView", () => {
  it("switches projects, renders summary/topics/key moments/context notes, filters and highlights transcript, and copies transcript", async () => {
    const writeText = stubClipboardWriteText();

    render(
      <DevPreviewProvider initialState="populated">
        <AnalysisView />
      </DevPreviewProvider>,
    );

    expect(
      screen.getByText(
        /practical studio production walkthrough demonstrating three repeatable habits/i,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("45-Degree Key Lighting Geometry")).toBeInTheDocument();
    expect(screen.getByText("Key light angle")).toBeInTheDocument();
    expect(screen.getByText("45-degree key light placement rule")).toBeInTheDocument();
    expect(screen.getByText("Repeated tripod height recap")).toBeInTheDocument();
    expect(
      screen.getAllByText(/Context-preservation note \(what might be lost if removed\):/i).length,
    ).toBeGreaterThan(0);

    // Search transcript & verify <mark> highlighting + clear
    const searchInput = screen.getByLabelText("Search transcript");
    fireEvent.change(searchInput, { target: { value: "lighting" } });

    expect(screen.getByText("Showing 1 of 5 segments (1 match)")).toBeInTheDocument();
    const highlightedMarks = document.querySelectorAll("mark");
    expect(highlightedMarks.length).toBe(1);
    expect(highlightedMarks[0]?.textContent).toBe("lighting");

    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(screen.getByText("Showing all 5 transcript segments")).toBeInTheDocument();
    expect(document.querySelectorAll("mark").length).toBe(0);

    // Copy transcript triggers SuccessBanner
    fireEvent.click(screen.getByRole("button", { name: "Copy Transcript" }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Transcript copied to clipboard.")).toBeInTheDocument();
    });

    // Switch project selector from proj-1 to proj-2
    const projectSelect = screen.getByLabelText("Project") as HTMLSelectElement;
    fireEvent.change(projectSelect, { target: { value: "proj-2" } });

    expect(
      screen.getByText(
        /Architecture review detailing idempotent job state persistence in Postgres/i,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Durable Job State Checkpoints")).toBeInTheDocument();
    expect(screen.getByText("Showing all 3 transcript segments")).toBeInTheDocument();
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading transcript segments and topic insights/i },
    { state: "empty", expectedText: /No analysis data in empty preview mode/i },
    { state: "error", expectedText: /Unable to load content analysis/i },
  ])("honors DevPreviewProvider $state state on AnalysisView", ({ state, expectedText }) => {
    render(
      <DevPreviewProvider initialState={state}>
        <AnalysisView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();

    if (state === "error") {
      fireEvent.click(screen.getByRole("button", { name: "Restore Preview" }));
      expect(screen.getByRole("heading", { name: "Video Summary" })).toBeInTheDocument();
    }
  });
});

describe("Step 3D ClipsView", () => {
  it("switches projects, renders ranked clip cards with all 7 signals, validates boundaries, toggles approval, and makes zero viral guarantees", () => {
    render(
      <DevPreviewProvider initialState="populated">
        <ClipsView />
      </DevPreviewProvider>,
    );

    expect(screen.queryByText(/viral guarantee/i)).not.toBeInTheDocument();
    expect(screen.getByText("Explainable Scoring Indicators")).toBeInTheDocument();

    expect(screen.getByText("Rank #1")).toBeInTheDocument();
    expect(screen.getByText("Rank #2")).toBeInTheDocument();
    expect(screen.getByText("Rank #3")).toBeInTheDocument();
    expect(screen.getByText("Composite 88/100")).toBeInTheDocument();

    // All 7 explainable signal dimension labels must be rendered
    for (const signalKey of CLIP_SIGNAL_KEYS) {
      const label = CLIP_SIGNAL_METADATA[signalKey].label;
      expect(screen.getAllByText(label).length).toBeGreaterThanOrEqual(3);
    }

    // Boundary adjustment validation + live duration update + reset on first clip card
    const firstClipHeading = screen.getByRole("heading", {
      name: "Lock Audio Gain Before Touching Camera Exposure",
    });
    const firstCard = firstClipHeading.closest("section, div[aria-labelledby]") as HTMLElement;
    expect(firstCard).not.toBeNull();

    const startInput = within(firstCard).getByLabelText("Start timestamp");
    const endInput = within(firstCard).getByLabelText("End timestamp");

    expect(within(firstCard).getByText("Preview duration: 46s")).toBeInTheDocument();

    // Invalid range (start >= end)
    fireEvent.change(startInput, { target: { value: "03:00" } });
    expect(within(firstCard).getByRole("alert")).toHaveTextContent(
      /End timestamp must be strictly greater than start timestamp/i,
    );

    // Valid edit updates live duration
    fireEvent.change(startInput, { target: { value: "01:34" } });
    fireEvent.change(endInput, { target: { value: "02:04" } });
    expect(within(firstCard).queryByRole("alert")).not.toBeInTheDocument();
    expect(within(firstCard).getByText("Preview duration: 30s")).toBeInTheDocument();

    // Reset restores original duration
    fireEvent.click(within(firstCard).getByRole("button", { name: "Reset Boundaries" }));
    expect(within(firstCard).getByText("Preview duration: 46s")).toBeInTheDocument();

    // Approve / Reject toggle updates aria-pressed and displays SuccessBanner
    const approveBtn = within(firstCard).getByRole("button", { name: "Approve" });
    const rejectBtn = within(firstCard).getByRole("button", { name: "Reject" });
    expect(approveBtn).toHaveAttribute("aria-pressed", "true");
    expect(rejectBtn).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(rejectBtn);
    expect(rejectBtn).toHaveAttribute("aria-pressed", "true");
    expect(approveBtn).toHaveAttribute("aria-pressed", "false");
    expect(
      screen.getByText(
        'Clip rejected: "Lock Audio Gain Before Touching Camera Exposure" (Phase 2 local preview).',
      ),
    ).toBeInTheDocument();

    fireEvent.click(approveBtn);
    expect(approveBtn).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByText(
        'Clip approved: "Lock Audio Gain Before Touching Camera Exposure" (Phase 2 local preview).',
      ),
    ).toBeInTheDocument();

    // Switch project selector to proj-2
    const projectSelect = screen.getByLabelText("Project") as HTMLSelectElement;
    fireEvent.change(projectSelect, { target: { value: "proj-2" } });
    expect(
      screen.getByText("Why Explainable Clip Signals Beat Black-Box Scores"),
    ).toBeInTheDocument();
    expect(screen.getByText("Composite 82/100")).toBeInTheDocument();
    expect(screen.queryByText("Rank #3")).not.toBeInTheDocument();
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    {
      state: "loading",
      expectedText: /Loading ranked clip candidates and 7-dimension signal breakdowns/i,
    },
    { state: "empty", expectedText: /No clip candidates in empty preview mode/i },
    { state: "error", expectedText: /Unable to load clip candidates/i },
  ])("honors DevPreviewProvider $state state on ClipsView", ({ state, expectedText }) => {
    render(
      <DevPreviewProvider initialState={state}>
        <ClipsView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();

    if (state === "error") {
      fireEvent.click(screen.getByRole("button", { name: "Restore Preview" }));
      expect(screen.getByText("Explainable Scoring Indicators")).toBeInTheDocument();
    }
  });
});

describe("Step 3D SettingsView", () => {
  it("validates preference bounds, saves with SuccessBanner, resets defaults, shows Phase 5/6/10 placeholders, Workspace Profile, and live HealthStatusCard", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthyResponse());

    render(
      <DevPreviewProvider initialState="populated">
        <SettingsView />
      </DevPreviewProvider>,
    );

    const minInput = screen.getByLabelText("Minimum Clip Length (sec)") as HTMLInputElement;
    const maxInput = screen.getByLabelText("Maximum Clip Length (sec)") as HTMLInputElement;

    // Invalid bounds (min >= max)
    fireEvent.change(minInput, { target: { value: "90" } });
    fireEvent.change(maxInput, { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Preferences" }));

    expect(
      screen.getByText("Maximum clip length must be greater than minimum clip length."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Workspace preferences saved locally (Phase 2 preview)"),
    ).not.toBeInTheDocument();

    // Valid save
    fireEvent.change(minInput, { target: { value: "20" } });
    fireEvent.change(maxInput, { target: { value: "75" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Preferences" }));

    expect(
      screen.getByText("Workspace preferences saved locally (Phase 2 preview)"),
    ).toBeInTheDocument();

    // Reset defaults
    fireEvent.click(screen.getByRole("button", { name: "Reset Defaults" }));
    expect(minInput.value).toBe("25");
    expect(maxInput.value).toBe("60");
    expect(
      screen.getByText("Workspace preferences reset to Phase 2 defaults."),
    ).toBeInTheDocument();

    // Read-only Phase 5 / 6 / 10 placeholders
    expect(screen.getByText("Transcription Provider")).toBeInTheDocument();
    expect(screen.getByText("faster-whisper (local)")).toBeInTheDocument();
    expect(screen.getByText("Phase 5")).toBeInTheDocument();

    expect(screen.getByText("LLM Provider")).toBeInTheDocument();
    expect(screen.getByText("Vendor-neutral LLMProvider")).toBeInTheDocument();
    expect(screen.getByText("Phase 6")).toBeInTheDocument();

    expect(screen.getByText("Workspace Billing & Auth")).toBeInTheDocument();
    expect(screen.getByText("Single-tenant local mode")).toBeInTheDocument();
    expect(screen.getByText("Phase 10")).toBeInTheDocument();

    // Workspace Profile & live HealthStatusCard
    expect(screen.getByText("Local Dev Workspace")).toBeInTheDocument();
    expect(screen.getByText("Auth arrives in Phase 10")).toBeInTheDocument();
    expect(screen.getByText("Backend Readiness")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("OK")).toBeInTheDocument();
    });
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading workspace settings/i },
    { state: "empty", expectedText: /No custom preferences stored in empty preview mode/i },
    { state: "error", expectedText: /Unable to load workspace settings/i },
  ])("honors DevPreviewProvider $state state on SettingsView", async ({ state, expectedText }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => makeHealthyResponse());

    render(
      <DevPreviewProvider initialState={state}>
        <SettingsView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save Preferences" })).not.toBeInTheDocument();

    if (state === "error") {
      fireEvent.click(screen.getByRole("button", { name: "Restore Preview" }));
      expect(screen.getByRole("button", { name: "Save Preferences" })).toBeInTheDocument();
    }

    await waitFor(() => {
      expect(screen.getByText("OK")).toBeInTheDocument();
    });
  });
});
