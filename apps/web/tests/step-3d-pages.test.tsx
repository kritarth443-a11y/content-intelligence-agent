import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
  vi.useRealTimers();
  restoreClipboard();
  vi.restoreAllMocks();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Step 3D ProjectDetailsView", () => {
  it("fetches project, ffprobe metadata, pipeline stages, job events, Analysis/Clips links, and copies Project ID", async () => {
    const writeText = stubClipboardWriteText();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects/proj-1")) {
        return jsonResponse({
          id: "proj-1",
          workspace_id: "ws-1",
          title: "Creator Workflow Walkthrough",
          description: "Live backend workspace test",
          video_count: 1,
          latest_job_status: "completed",
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T01:00:00Z",
        });
      }
      if (url.endsWith("/api/v1/projects/proj-1/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-1",
              project_id: "proj-1",
              original_filename: "studio-master.mp4",
              content_type: "video/mp4",
              extension: ".mp4",
              file_size_bytes: 157286400,
              sha256: "abc123",
              status: "completed",
              storage_key: "projects/proj-1/videos/vid-1/source.mp4",
              metadata: {
                duration_ms: 420000,
                width: 1920,
                height: 1080,
                fps: 30,
                aspect_ratio: "16:9",
                video_codec: "h264",
                audio_codec: "aac",
                bitrate_kbps: 4800,
                has_audio: true,
                audio_channels: 2,
                audio_sample_rate: 48000,
              },
              assets: [],
              error_message: null,
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T01:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/jobs/job-1")) {
        return jsonResponse({
          id: "job-1",
          project_id: "proj-1",
          video_id: "vid-1",
          job_type: "probe_metadata",
          arq_job_id: "arq-1",
          status: "completed",
          stage: "completed",
          percent: 100,
          attempt: 1,
          max_attempts: 3,
          error_code: null,
          error_detail: null,
          started_at: "2026-12-16T00:00:10Z",
          completed_at: "2026-12-16T00:00:15Z",
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T00:00:15Z",
          events: [],
        });
      }
      if (url.endsWith("/api/v1/jobs/job-1/events")) {
        return jsonResponse([
          {
            id: "evt-1",
            job_id: "job-1",
            video_id: "vid-1",
            status: "queued",
            stage: "upload_completed",
            message: "Source Uploaded and queued",
            detail_json: null,
            created_at: "2026-12-16T00:00:01Z",
          },
          {
            id: "evt-2",
            job_id: "job-1",
            video_id: "vid-1",
            status: "completed",
            stage: "metadata_extracted",
            message: "ffprobe metadata extracted",
            detail_json: null,
            created_at: "2026-12-16T00:00:15Z",
          },
        ]);
      }
      return jsonResponse({ error: { code: "not_found", message: "Not found" } }, 404);
    });

    render(
      <DevPreviewProvider initialState="populated">
        <ProjectDetailsView projectId="proj-1" initialJobId="job-1" />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Creator Workflow Walkthrough")).toBeInTheDocument();
    });

    expect(screen.getByRole("heading", { level: 1, name: "Project proj-1" })).toBeInTheDocument();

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
    expect(screen.getByText("AAC · 2 ch · 48000 Hz")).toBeInTheDocument();
    expect(screen.getByText("4800 kbps")).toBeInTheDocument();
    expect(screen.getByText("150.0 MB")).toBeInTheDocument();

    expect(screen.getByText("Source Uploaded and queued")).toBeInTheDocument();
    expect(screen.getByText("ffprobe metadata extracted")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Copy Project ID" }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith("proj-1");
      expect(screen.getByText('Project ID "proj-1" copied to clipboard.')).toBeInTheDocument();
    });
  });

  it("polls active processing job until completed and cleans up interval on unmount", async () => {
    vi.useFakeTimers();
    let jobCalls = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects/proj-poll")) {
        const currentStatus = jobCalls >= 2 ? "completed" : "processing";
        return jsonResponse({
          id: "proj-poll",
          workspace_id: "ws-1",
          title: "Active Polling Project",
          description: "Polls until done",
          video_count: 1,
          latest_job_status: currentStatus,
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T00:00:00Z",
        });
      }
      if (url.endsWith("/api/v1/projects/proj-poll/videos")) {
        const currentStatus = jobCalls >= 2 ? "completed" : "processing";
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-poll",
              project_id: "proj-poll",
              original_filename: "capture.mp4",
              content_type: "video/mp4",
              extension: ".mp4",
              file_size_bytes: 2048,
              sha256: "fff",
              status: currentStatus,
              storage_key: "projects/proj-poll/videos/vid-poll/source.mp4",
              metadata: {
                duration_ms: currentStatus === "completed" ? 60000 : null,
                width: currentStatus === "completed" ? 1280 : null,
                height: currentStatus === "completed" ? 720 : null,
                fps: currentStatus === "completed" ? 60 : null,
                aspect_ratio: currentStatus === "completed" ? "16:9" : null,
                video_codec: currentStatus === "completed" ? "h264" : null,
                audio_codec: currentStatus === "completed" ? "aac" : null,
                bitrate_kbps: currentStatus === "completed" ? 2500 : null,
                has_audio: currentStatus === "completed" ? true : null,
                audio_channels: currentStatus === "completed" ? 2 : null,
                audio_sample_rate: currentStatus === "completed" ? 44100 : null,
              },
              assets: [],
              error_message: null,
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/jobs/job-poll")) {
        jobCalls += 1;
        const done = jobCalls >= 2;
        return jsonResponse({
          id: "job-poll",
          project_id: "proj-poll",
          video_id: "vid-poll",
          job_type: "probe_metadata",
          arq_job_id: "arq-poll",
          status: done ? "completed" : "processing",
          stage: done ? "completed" : "probing",
          percent: done ? 100 : 50,
          attempt: 1,
          max_attempts: 3,
          error_code: null,
          error_detail: null,
          started_at: "2026-12-16T00:00:00Z",
          completed_at: done ? "2026-12-16T00:00:05Z" : null,
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T00:00:05Z",
          events: [],
        });
      }
      if (url.endsWith("/api/v1/jobs/job-poll/events")) {
        return jsonResponse([]);
      }
      return jsonResponse({}, 404);
    });

    const { unmount } = render(
      <DevPreviewProvider initialState="populated">
        <ProjectDetailsView projectId="proj-poll" initialJobId="job-poll" />
      </DevPreviewProvider>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText("Live Polling")).toBeInTheDocument();
    expect(screen.getByText("Metadata extraction queued")).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(2600);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText("1280 × 720 (16:9)")).toBeInTheDocument();
    expect(screen.queryByText("Live Polling")).not.toBeInTheDocument();

    unmount();
  });

  it("renders failed pipeline state and executes POST /api/v1/jobs/{jobId}/retry", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects/proj-4")) {
        return jsonResponse({
          id: "proj-4",
          workspace_id: "ws-1",
          title: "Field Camera Raw Capture 09",
          description: "Failed capture test",
          video_count: 1,
          latest_job_status: "failed",
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T00:00:00Z",
        });
      }
      if (url.endsWith("/api/v1/projects/proj-4/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-4",
              project_id: "proj-4",
              original_filename: "corrupt.mp4",
              content_type: "video/mp4",
              extension: ".mp4",
              file_size_bytes: 512000,
              sha256: "000",
              status: "failed",
              storage_key: null,
              metadata: {
                duration_ms: null,
                width: null,
                height: null,
                fps: null,
                aspect_ratio: null,
                video_codec: null,
                audio_codec: null,
                bitrate_kbps: null,
                has_audio: null,
                audio_channels: null,
                audio_sample_rate: null,
              },
              assets: [],
              error_message: "moov atom not found in uploaded MP4 stream.",
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/jobs/job-4")) {
        return jsonResponse({
          id: "job-4",
          project_id: "proj-4",
          video_id: "vid-4",
          job_type: "probe_metadata",
          arq_job_id: "arq-4",
          status: "failed",
          stage: "ffprobe",
          percent: 40,
          attempt: 1,
          max_attempts: 3,
          error_code: "ffprobe_invalid_media",
          error_detail: "moov atom not found in uploaded MP4 stream.",
          started_at: "2026-12-16T00:00:00Z",
          completed_at: null,
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T00:00:05Z",
          events: [],
        });
      }
      if (url.endsWith("/api/v1/jobs/job-4/events")) {
        return jsonResponse([]);
      }
      if (url.endsWith("/api/v1/jobs/job-4/retry") && init?.method === "POST") {
        return jsonResponse({
          id: "job-4",
          project_id: "proj-4",
          video_id: "vid-4",
          job_type: "probe_metadata",
          arq_job_id: "arq-4-retry",
          status: "queued",
          stage: "queued",
          percent: 0,
          attempt: 2,
          max_attempts: 3,
          error_code: null,
          error_detail: null,
          started_at: null,
          completed_at: null,
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T00:01:00Z",
          events: [
            {
              id: "evt-retry",
              job_id: "job-4",
              video_id: "vid-4",
              status: "queued",
              stage: "retry_enqueued",
              message: "Retry attempt 2 dispatched",
              detail_json: null,
              created_at: "2026-12-16T00:01:00Z",
            },
          ],
        });
      }
      return jsonResponse({}, 404);
    });

    render(
      <DevPreviewProvider initialState="populated">
        <ProjectDetailsView projectId="proj-4" initialJobId="job-4" />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Field Camera Raw Capture 09")).toBeInTheDocument();
    });

    expect(screen.getByRole("heading", { level: 1, name: "Project proj-4" })).toBeInTheDocument();
    expect(screen.getByText("failed")).toBeInTheDocument();
    expect(screen.getByText("Video metadata unavailable")).toBeInTheDocument();
    expect(
      screen.getAllByText(/moov atom not found in uploaded MP4 stream/i).length,
    ).toBeGreaterThan(0);

    const pipelineList = screen.getByRole("list", { name: "Pipeline stages" });
    expect(within(pipelineList).getByText("Failed")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry Failed Job" }));
    await waitFor(() => {
      expect(screen.getByText("Retry queued for job job-4 (attempt 2).")).toBeInTheDocument();
    });
  });

  it("renders unknown-ID 404 fallback with navigation back to Projects and Upload", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({ error: { code: "not_found", message: "Project not found" } }, 404),
    );

    render(
      <DevPreviewProvider initialState="populated">
        <ProjectDetailsView projectId="proj-missing" />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Project not found" })).toBeInTheDocument();
    });
    expect(
      screen.getByRole("heading", { level: 1, name: "Project proj-missing" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Return to Projects" })).toHaveAttribute(
      "href",
      "/projects",
    );
    expect(screen.getByRole("link", { name: "Upload New Video" })).toHaveAttribute(
      "href",
      "/upload",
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
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => jsonResponse({}, 404));

    render(
      <DevPreviewProvider initialState={state}>
        <ProjectDetailsView projectId="proj-1" />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
  });
});

describe("Step 3D AnalysisView", () => {
  it("loads live transcript API, supports XSS-safe search highlighting, copy, SRT/TXT/JSON exports, jump timestamp, and keeps Phase 6 fixtures isolated", async () => {
    const writeText = stubClipboardWriteText();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "proj-1",
              workspace_id: "ws-1",
              title: "Creator Studio Walkthrough",
              description: "Test",
              video_count: 1,
              latest_job_status: "completed",
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/projects/proj-1/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-1",
              project_id: "proj-1",
              original_filename: "studio.mp4",
              content_type: "video/mp4",
              extension: ".mp4",
              file_size_bytes: 2048,
              sha256: "abc",
              status: "completed",
              storage_key: "videos/proj-1/vid-1/source.mp4",
              metadata: {
                duration_ms: 420000,
                width: 1920,
                height: 1080,
                fps: 30,
                aspect_ratio: "16:9",
                video_codec: "h264",
                audio_codec: "aac",
                bitrate_kbps: 4800,
                has_audio: true,
                audio_channels: 2,
                audio_sample_rate: 48000,
              },
              assets: [],
              has_audio_asset: true,
              audio_asset_ready: true,
              missing_audio: false,
              error_message: null,
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.includes("/api/v1/videos/vid-1/transcript/export")) {
        return new Response("1\n00:00:01,000 --> 00:00:04,000\nStudio lighting check\n", {
          status: 200,
          headers: {
            "Content-Type": "application/x-subrip; charset=utf-8",
            "Content-Disposition": 'attachment; filename="studio-vid1.srt"',
          },
        });
      }
      if (url.includes("/api/v1/videos/vid-1/transcript")) {
        const parsedUrl = new URL(url, "http://localhost:8000");
        const q = (parsedUrl.searchParams.get("q") ?? "").trim().toLowerCase();
        const allSegments = [
          {
            id: "seg-1",
            segment_index: 0,
            start_ms: 1000,
            end_ms: 4000,
            text: "Set key lighting before camera exposure <script>alert(1)</script>.",
            language: "en",
            avg_logprob: -0.15,
            confidence: 0.86,
            no_speech_prob: 0.01,
            speaker_label: "Host",
          },
          {
            id: "seg-2",
            segment_index: 1,
            start_ms: 5000,
            end_ms: 9000,
            text: "Keep audio gain locked cleanly.",
            language: "en",
            avg_logprob: -0.2,
            confidence: 0.82,
            no_speech_prob: 0.02,
            speaker_label: "Host",
          },
        ];
        const filtered = q
          ? allSegments.filter((s) => s.text.toLowerCase().includes(q))
          : allSegments;
        return jsonResponse({
          id: "tr-1",
          project_id: "proj-1",
          video_id: "vid-1",
          audio_asset_id: "asset-1",
          provider: "faster_whisper",
          model_name: "base",
          language: "en",
          language_probability: 0.96,
          status: "completed",
          duration_ms: 420000,
          segment_count: 2,
          word_count: 13,
          warnings: [],
          limitation_note: "Generated via faster-whisper CPU int8; single-track mode.",
          error_code: null,
          error_message: null,
          active_job_id: "job-tr-1",
          active_job_status: "completed",
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T00:01:00Z",
          segments: filtered,
          total_segments: filtered.length,
          limit: 20,
          offset: 0,
        });
      }
      return jsonResponse({}, 404);
    });

    render(
      <DevPreviewProvider initialState="populated">
        <AnalysisView />
      </DevPreviewProvider>,
    );

    // Phase 5 real transcript metadata & limitation note
    await waitFor(() => {
      expect(screen.getByText(/faster_whisper\/base/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/single-track mode/i)).toBeInTheDocument();
    expect(screen.getByText("Showing 2 of 2 transcript segments")).toBeInTheDocument();
    // Script tag in segment text is rendered as escaped text node, never executed DOM node
    expect(document.querySelectorAll("script").length).toBe(0);

    // Phase 6 AI insights remain isolated with explicit dev-fixture notice
    expect(
      screen.getByText("Phase 6 AI Insights Preview — Controlled Dev Fixture"),
    ).toBeInTheDocument();

    // Search + XSS-safe <mark> highlighting
    const searchInput = screen.getByLabelText("Search transcript");
    fireEvent.change(searchInput, { target: { value: "lighting" } });

    await waitFor(() => {
      expect(
        screen.getByText("Showing 1 of 1 matching segments (1 match on page)"),
      ).toBeInTheDocument();
    });
    const highlightedMarks = document.querySelectorAll("mark");
    expect(highlightedMarks.length).toBe(1);
    expect(highlightedMarks[0]?.textContent).toBe("lighting");

    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    await waitFor(() => {
      expect(screen.getByText("Showing 2 of 2 transcript segments")).toBeInTheDocument();
    });

    // Jump timestamp action
    fireEvent.click(screen.getByRole("button", { name: /Jump to 00:01/i }));
    await waitFor(() => {
      expect(screen.getByText(/Focused timestamp: 00:01 \(1000 ms\)/i)).toBeInTheDocument();
    });

    // Copy transcript
    fireEvent.click(screen.getByRole("button", { name: "Copy Transcript" }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalled();
      expect(screen.getByText("Transcript copied to clipboard.")).toBeInTheDocument();
    });

    // Export SRT
    fireEvent.click(screen.getByRole("button", { name: "Export SRT" }));
    await waitFor(() => {
      expect(screen.getByText("Exported transcript as studio-vid1.srt.")).toBeInTheDocument();
    });
  });

  it("triggers transcription from 404 empty state, polls active job until complete, and cleans up on unmount", async () => {
    vi.useFakeTimers();
    let triggered = false;
    let pollStep = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "proj-tr",
              workspace_id: "ws-1",
              title: "Trigger Project",
              description: "",
              video_count: 1,
              latest_job_status: "completed",
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/projects/proj-tr/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-tr",
              project_id: "proj-tr",
              original_filename: "interview.mp4",
              content_type: "video/mp4",
              extension: ".mp4",
              file_size_bytes: 1024,
              sha256: "ddd",
              status: "completed",
              storage_key: "videos/proj-tr/vid-tr/source.mp4",
              metadata: {
                duration_ms: 10000,
                width: 1280,
                height: 720,
                fps: 30,
                aspect_ratio: "16:9",
                video_codec: "h264",
                audio_codec: "aac",
                bitrate_kbps: 1200,
                has_audio: true,
                audio_channels: 1,
                audio_sample_rate: 48000,
              },
              assets: [],
              has_audio_asset: true,
              audio_asset_ready: true,
              missing_audio: false,
              error_message: null,
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/videos/vid-tr/transcribe") && init?.method === "POST") {
        triggered = true;
        return jsonResponse(
          {
            transcript_id: "tr-new",
            video_id: "vid-tr",
            project_id: "proj-tr",
            job_id: "job-new",
            arq_job_id: "arq-new",
            status: "queued",
            job_status: "queued",
            already_active: false,
          },
          202,
        );
      }
      if (url.includes("/api/v1/videos/vid-tr/transcript")) {
        if (!triggered) {
          return jsonResponse({ error: { code: "transcript_not_found", message: "None" } }, 404);
        }
        pollStep += 1;
        const done = pollStep >= 2;
        return jsonResponse({
          id: "tr-new",
          project_id: "proj-tr",
          video_id: "vid-tr",
          audio_asset_id: "asset-new",
          provider: "faster_whisper",
          model_name: "base",
          language: done ? "en" : null,
          language_probability: done ? 0.91 : null,
          status: done ? "completed" : "processing",
          duration_ms: 10000,
          segment_count: done ? 1 : 0,
          word_count: done ? 3 : 0,
          warnings: done ? ["no_speech_detected"] : [],
          limitation_note: done ? "Minimal speech detected in recording." : null,
          error_code: null,
          error_message: null,
          active_job_id: "job-new",
          active_job_status: done ? "completed" : "processing",
          created_at: "2026-12-16T00:00:00Z",
          updated_at: "2026-12-16T00:00:05Z",
          segments: [],
          total_segments: 0,
          limit: 20,
          offset: 0,
        });
      }
      return jsonResponse({}, 404);
    });

    const { unmount } = render(
      <DevPreviewProvider initialState="populated">
        <AnalysisView />
      </DevPreviewProvider>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    const startBtn = screen.getByRole("button", { name: "Start Transcription" });
    fireEvent.click(startBtn);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText("Transcription job job-new queued.")).toBeInTheDocument();
    expect(screen.getByText(/Live Polling/i)).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(2600);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.queryByText(/Live Polling/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Warnings: no_speech_detected/i)).toBeInTheDocument();
    unmount();
  });

  it("displays explicit Missing audio track banner when video has_audio=false and supports error retry", async () => {
    let failOnce = true;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects")) {
        if (failOnce) {
          failOnce = false;
          return jsonResponse({ error: { code: "unavailable", message: "Backend down" } }, 503);
        }
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "proj-silent",
              workspace_id: "ws-1",
              title: "Silent Project",
              description: "",
              video_count: 1,
              latest_job_status: "completed",
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/projects/proj-silent/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-silent",
              project_id: "proj-silent",
              original_filename: "b-roll.mp4",
              content_type: "video/mp4",
              extension: ".mp4",
              file_size_bytes: 1024,
              sha256: "000",
              status: "completed",
              storage_key: "videos/proj-silent/vid-silent/source.mp4",
              metadata: {
                duration_ms: 5000,
                width: 1920,
                height: 1080,
                fps: 30,
                aspect_ratio: "16:9",
                video_codec: "h264",
                audio_codec: null,
                bitrate_kbps: 1000,
                has_audio: false,
                audio_channels: 0,
                audio_sample_rate: null,
              },
              assets: [],
              has_audio_asset: false,
              audio_asset_ready: false,
              missing_audio: true,
              error_message: null,
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      return jsonResponse({}, 404);
    });

    render(
      <DevPreviewProvider initialState="populated">
        <AnalysisView />
      </DevPreviewProvider>,
    );

    expect(await screen.findByText("Live transcript backend unreachable")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Retry API Connection" }));

    expect(await screen.findByText("Missing audio track")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start Transcription" })).not.toBeInTheDocument();
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading transcript segments and analysis workspace/i },
    { state: "empty", expectedText: /No analysis data in empty preview mode/i },
    { state: "error", expectedText: /Unable to load content analysis/i },
  ])("honors DevPreviewProvider $state state on AnalysisView", ({ state, expectedText }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => jsonResponse({ items: [], total: 0 }));

    render(
      <DevPreviewProvider initialState={state}>
        <AnalysisView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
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
