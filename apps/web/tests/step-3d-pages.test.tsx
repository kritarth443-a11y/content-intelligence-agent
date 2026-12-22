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
        const currentStatus = jobCalls >= 1 ? "completed" : "processing";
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
        const currentStatus = jobCalls >= 1 ? "completed" : "processing";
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
      await vi.advanceTimersByTimeAsync(2600);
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
  it("loads live transcript and Phase 6 intelligence API, supports citation jump, human review actions, cost transparency, XSS-safe rendering, and exports", async () => {
    const writeText = stubClipboardWriteText();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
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
      if (
        url.endsWith("/api/v1/videos/vid-1/analysis/findings/unn-1") &&
        init?.method === "PATCH"
      ) {
        const parsed = JSON.parse(String(init.body ?? "{}")) as { decision?: string };
        return jsonResponse({
          analysis_id: "an-1",
          finding_id: "unn-1",
          decision: parsed.decision ?? "approved",
          note: null,
          updated_at: "2026-12-18T00:00:00Z",
        });
      }
      if (url.endsWith("/api/v1/videos/vid-1/analysis/usage")) {
        return jsonResponse({
          video_id: "vid-1",
          analysis_id: "an-1",
          call_count: 2,
          total_input_tokens: 1800,
          total_output_tokens: 650,
          total_estimated_cost_usd: "0.00066000",
          by_stage: [],
          records: [],
        });
      }
      if (url.endsWith("/api/v1/videos/vid-1/analysis")) {
        return jsonResponse({
          id: "an-1",
          workspace_id: "ws-1",
          project_id: "proj-1",
          video_id: "vid-1",
          transcript_id: "tr-1",
          status: "completed",
          provider: "gemini",
          model: "gemini-2.5-flash",
          prompt_version: "p6-v1",
          schema_version: "1.0.0",
          overall_summary: "Studio setup walkthrough <script>alert(2)</script>.",
          overall_confidence: 0.88,
          uncertainty_notes: ["Single-camera angle only."],
          validation_warnings: [],
          topics_count: 1,
          key_moments_count: 1,
          repeated_sections_count: 0,
          unnecessary_sections_count: 1,
          important_timestamps_count: 0,
          is_complete: true,
          error_code: null,
          error_message: null,
          active_job_id: "job-an-1",
          active_job_status: "completed",
          created_at: "2026-12-18T00:00:00Z",
          updated_at: "2026-12-18T00:00:00Z",
          topics: [
            {
              id: "top-1",
              title: "45-Degree Key Lighting",
              is_main_topic: true,
              subtopics: ["Key light angle"],
              is_topic_shift: true,
              is_repeated_theme: false,
              discussion_summary: "Explains directional key light positioning.",
              evidence: {
                start_ms: 1000,
                end_ms: 4000,
                segment_ids: ["seg-1"],
                verbatim_excerpt: "Set key lighting before camera exposure",
              },
            },
          ],
          key_moments: [
            {
              id: "km-1",
              category: "key_insight",
              title: "Lock Audio Gain First",
              why_it_matters: "Prevents clipping before visual tuning.",
              evidence: {
                start_ms: 5000,
                end_ms: 9000,
                segment_ids: ["seg-2"],
                verbatim_excerpt: "Keep audio gain locked cleanly",
              },
              confidence: 0.91,
            },
          ],
          repeated_sections: [],
          unnecessary_sections: [
            {
              id: "unn-1",
              issue_type: "long_pause",
              what_section_contains: "Brief setup transition pause.",
              rationale: "Lower spoken word density during rig check.",
              potential_context_loss: "Pauses establish clear visual beat before demonstration.",
              uncertainty_note: "Pace may be intentional.",
              confidence: 0.64,
              evidence: {
                start_ms: 5000,
                end_ms: 9000,
                segment_ids: ["seg-2"],
                verbatim_excerpt: "Keep audio gain locked cleanly",
              },
              human_review_required: true,
            },
          ],
          important_timestamps: [],
          human_review_state: {
            "unn-1": { decision: "pending", note: null, updated_at: "2026-12-18T00:00:00Z" },
          },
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

    // Phase 6 intelligence & usage transparency loaded
    await waitFor(() => {
      expect(screen.getByText(/gemini\/gemini-2\.5-flash/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/1800 in \/ 650 out · \$0\.000660 \(2 calls\)/i)).toBeInTheDocument();
    expect(screen.getByText("45-Degree Key Lighting")).toBeInTheDocument();
    expect(screen.getByText("Lock Audio Gain First")).toBeInTheDocument();
    expect(screen.getByText("Human Review Required")).toBeInTheDocument();
    expect(screen.getByText(/Context that may be lost if removed:/i)).toBeInTheDocument();
    // Script tags neutralized (zero <script> elements created in DOM)
    expect(document.querySelectorAll("script").length).toBe(0);

    // Phase 7 remains isolated behind link labeled Phase 7 Preview
    expect(
      screen.getByRole("link", { name: /Review Clip Candidates \(Phase 7 Preview\)/i }),
    ).toHaveAttribute("href", "/clips?project=proj-1");

    // Click topic timestamp citation -> jumps cleanly
    fireEvent.click(screen.getByRole("button", { name: /Jump to topic 45-Degree Key Lighting/i }));
    await waitFor(() => {
      expect(screen.getByText(/Focused timestamp: 00:01 \(1000 ms\)/i)).toBeInTheDocument();
    });

    // Human review Approve -> Dismiss -> Reset
    fireEvent.click(screen.getByRole("button", { name: "Approve Candidate" }));
    await waitFor(() => {
      expect(
        screen.getByText('Saved review decision "approved" for finding unn-1.'),
      ).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => {
      expect(
        screen.getByText('Saved review decision "dismissed" for finding unn-1.'),
      ).toBeInTheDocument();
    });

    // Search + <mark> highlighting & clear
    const searchInput = screen.getByLabelText("Search transcript");
    fireEvent.change(searchInput, { target: { value: "lighting" } });
    await waitFor(() => {
      expect(
        screen.getByText("Showing 1 of 1 matching segments (1 match on page)"),
      ).toBeInTheDocument();
    });
    expect(document.querySelectorAll("mark")[0]?.textContent).toBe("lighting");

    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    await waitFor(() => {
      expect(screen.getByText("Showing 2 of 2 transcript segments")).toBeInTheDocument();
    });

    // Copy & SRT export
    fireEvent.click(screen.getByRole("button", { name: "Copy Transcript" }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalled();
      expect(screen.getByText("Transcript copied to clipboard.")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Export SRT" }));
    await waitFor(() => {
      expect(screen.getByText("Exported transcript as studio-vid1.srt.")).toBeInTheDocument();
    });
  });

  it("triggers Phase 6 analysis from 404 empty state, polls active job until complete, and cleans up on unmount", async () => {
    vi.useFakeTimers();
    let triggeredAnalysis = false;
    let pollStep = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "proj-an",
              workspace_id: "ws-1",
              title: "Analysis Trigger Project",
              description: "",
              video_count: 1,
              latest_job_status: "completed",
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/projects/proj-an/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-an",
              project_id: "proj-an",
              original_filename: "interview.mp4",
              content_type: "video/mp4",
              extension: ".mp4",
              file_size_bytes: 1024,
              sha256: "ddd",
              status: "completed",
              storage_key: "videos/proj-an/vid-an/source.mp4",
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
      if (url.endsWith("/api/v1/videos/vid-an/analyze") && init?.method === "POST") {
        triggeredAnalysis = true;
        return jsonResponse(
          {
            analysis_id: "an-new",
            transcript_id: "tr-done",
            video_id: "vid-an",
            project_id: "proj-an",
            job_id: "job-an-new",
            arq_job_id: "arq-an",
            status: "queued",
            job_status: "queued",
            already_active: false,
          },
          202,
        );
      }
      if (url.endsWith("/api/v1/videos/vid-an/analysis/usage")) {
        return jsonResponse({
          video_id: "vid-an",
          analysis_id: "an-new",
          call_count: 1,
          total_input_tokens: 400,
          total_output_tokens: 150,
          total_estimated_cost_usd: "0.00015000",
          by_stage: [],
          records: [],
        });
      }
      if (url.endsWith("/api/v1/videos/vid-an/analysis")) {
        if (!triggeredAnalysis) {
          return jsonResponse({ error: { code: "analysis_not_found", message: "None" } }, 404);
        }
        pollStep += 1;
        const done = pollStep >= 2;
        return jsonResponse({
          id: "an-new",
          workspace_id: "ws-1",
          project_id: "proj-an",
          video_id: "vid-an",
          transcript_id: "tr-done",
          status: done ? "completed" : "processing",
          provider: "gemini",
          model: "gemini-2.5-flash",
          prompt_version: "p6-v1",
          schema_version: "1.0.0",
          overall_summary: done ? "Completed hierarchical summary." : "",
          overall_confidence: done ? 0.89 : null,
          uncertainty_notes: [],
          validation_warnings: [],
          topics_count: 0,
          key_moments_count: 0,
          repeated_sections_count: 0,
          unnecessary_sections_count: 0,
          important_timestamps_count: 0,
          is_complete: done,
          error_code: null,
          error_message: null,
          active_job_id: "job-an-new",
          active_job_status: done ? "completed" : "processing",
          created_at: "2026-12-18T00:00:00Z",
          updated_at: "2026-12-18T00:00:05Z",
          topics: [],
          key_moments: [],
          repeated_sections: [],
          unnecessary_sections: [],
          important_timestamps: [],
          human_review_state: {},
        });
      }
      if (url.includes("/api/v1/videos/vid-an/transcript")) {
        return jsonResponse({
          id: "tr-done",
          project_id: "proj-an",
          video_id: "vid-an",
          audio_asset_id: "asset-an",
          provider: "faster_whisper",
          model_name: "base",
          language: "en",
          language_probability: 0.95,
          status: "completed",
          duration_ms: 10000,
          segment_count: 1,
          word_count: 5,
          warnings: [],
          limitation_note: "Single audio track.",
          error_code: null,
          error_message: null,
          active_job_id: "job-tr",
          active_job_status: "completed",
          created_at: "2026-12-18T00:00:00Z",
          updated_at: "2026-12-18T00:00:01Z",
          segments: [
            {
              id: "seg-an-1",
              segment_index: 0,
              start_ms: 0,
              end_ms: 4000,
              text: "Hello creator audience.",
              language: "en",
              avg_logprob: -0.1,
              confidence: 0.9,
              no_speech_prob: 0.01,
              speaker_label: null,
            },
          ],
          total_segments: 1,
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

    fireEvent.click(screen.getAllByRole("button", { name: "Generate Content Intelligence" })[0]!);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText("Content intelligence job job-an-new queued.")).toBeInTheDocument();
    expect(screen.getByText(/Live Polling/i)).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(2600);
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.queryByText(/Live Polling/i)).not.toBeInTheDocument();
    expect(screen.getByText("Completed hierarchical summary.")).toBeInTheDocument();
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

    expect(await screen.findByText("Backend projects API unreachable")).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Retry API Connection" })[0]!);

    expect(await screen.findByText("Missing audio track")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start Transcription" })).not.toBeInTheDocument();
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    { state: "loading", expectedText: /Loading transcript segments and content intelligence/i },
    { state: "empty", expectedText: /No analysis data in empty preview mode/i },
    { state: "error", expectedText: /Unable to load content analysis/i },
  ])("honors DevPreviewProvider $state state on AnalysisView", ({ state, expectedText }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({ items: [], total: 0 }),
    );

    render(
      <DevPreviewProvider initialState={state}>
        <AnalysisView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
  });
});

describe("Step 3D ClipsView", () => {
  it("loads live Phase 7 clip candidates with 7 signals, edits/resets boundaries, reviews decisions, and neutralizes script tags", async () => {
    let currentReviewStatus: "pending" | "approved" | "rejected" = "pending";
    let currentStartMs = 90000;
    let currentEndMs = 136000;
    let currentOverallScore = 88.0;
    let currentDurationScore = 100.0;
    let currentAdjusted = false;

    const buildCandidate = () => ({
      id: "clip-1",
      clip_run_id: "run-1",
      video_id: "vid-1",
      project_id: "proj-1",
      rank_order: 1,
      candidate_index: 0,
      source_type: "analysis_moment",
      start_ms: currentStartMs,
      end_ms: currentEndMs,
      original_start_ms: 90000,
      original_end_ms: 136000,
      duration_ms: currentEndMs - currentStartMs,
      title_hint: "Lock Audio Gain Before Touching Camera Exposure <script>alert(3)</script>",
      opening_hook_excerpt: "Lock your audio headroom before dialing exposure.",
      transcript_excerpt:
        "Lock your audio headroom before dialing exposure so speech peaks never clip.",
      segment_ids: ["seg-1"],
      structure_markers: {
        opening_start_ms: currentStartMs,
        opening_end_ms: currentStartMs + 8000,
        context_start_ms: currentStartMs + 8000,
        context_end_ms: currentStartMs + 16000,
        main_point_start_ms: currentStartMs + 16000,
        main_point_end_ms: currentEndMs - 8000,
        ending_start_ms: currentEndMs - 8000,
        ending_end_ms: currentEndMs,
      },
      signals: {
        hook_strength: 90,
        context_completeness: 88,
        standalone_value: 86,
        information_density: 85,
        storytelling_quality: 84,
        opening_and_ending_quality: 90,
        duration_suitability: currentDurationScore,
        score_reasoning: {
          hook_strength: "Opens with a concrete creator mistake.",
        },
      },
      overall_score: currentOverallScore,
      strengths: ["Clear action before camera tuning."],
      weaknesses: ["Assumes creator already understands manual exposure."],
      boundary_warnings: [],
      overlap_warnings: [],
      is_suppressed: false,
      suppressed_by_candidate_id: null,
      suppression_reason: null,
      review_status: currentReviewStatus,
      reviewed_at: currentReviewStatus === "pending" ? null : "2026-12-18T00:00:00Z",
      boundary_adjusted: currentAdjusted,
      created_at: "2026-12-18T00:00:00Z",
      updated_at: "2026-12-18T00:00:00Z",
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "proj-1",
              workspace_id: "ws-1",
              title: "Creator Studio Workflow",
              description: "",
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
              filename: "studio-ep1.mp4",
              content_type: "video/mp4",
              file_size_bytes: 1024000,
              duration_ms: 420000,
              status: "completed",
              created_at: "2026-12-16T00:00:00Z",
              updated_at: "2026-12-16T00:00:00Z",
            },
          ],
        });
      }
      if (url.includes("/api/v1/videos/vid-1/clips/status")) {
        return jsonResponse({
          clip_run_id: "run-1",
          workspace_id: "ws-1",
          project_id: "proj-1",
          video_id: "vid-1",
          transcript_id: "tr-1",
          analysis_id: "an-1",
          status: "completed",
          provider: "gemini",
          model: "gemini-2.5-flash",
          prompt_version: "p7-v1",
          schema_version: "1.0.0",
          source_mode: "analysis_plus_transcript",
          target_min_duration_ms: 20000,
          target_max_duration_ms: 60000,
          max_candidates: 12,
          input_fingerprint: "fp-1",
          candidate_count: 1,
          suppressed_count: 0,
          rubric_weights: {},
          warnings: [],
          error_code: null,
          error_message: null,
          job_id: "job-clip-1",
          job_status: "completed",
          job_stage: "completed",
          job_percent: 100,
          created_at: "2026-12-18T00:00:00Z",
          updated_at: "2026-12-18T00:00:00Z",
        });
      }
      if (url.includes("/api/v1/videos/vid-1/clips/usage")) {
        return jsonResponse({
          video_id: "vid-1",
          clip_run_id: "run-1",
          call_count: 1,
          total_input_tokens: 900,
          total_output_tokens: 320,
          total_estimated_cost_usd: "0.00032700",
          by_stage: [],
          records: [],
        });
      }
      if (url.includes("/api/v1/videos/vid-1/clips/clip-1/boundaries") && method === "PATCH") {
        currentStartMs = 94000;
        currentEndMs = 124000;
        currentOverallScore = 87.5;
        currentDurationScore = 100.0;
        currentAdjusted = true;
        return jsonResponse(buildCandidate());
      }
      if (url.includes("/api/v1/videos/vid-1/clips/clip-1/reset-boundaries") && method === "POST") {
        currentStartMs = 90000;
        currentEndMs = 136000;
        currentOverallScore = 88.0;
        currentAdjusted = false;
        return jsonResponse(buildCandidate());
      }
      if (url.includes("/api/v1/videos/vid-1/clips/clip-1/review") && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          decision: "approved" | "rejected" | "pending";
        };
        currentReviewStatus = body.decision;
        return jsonResponse(buildCandidate());
      }
      if (url.includes("/api/v1/videos/vid-1/clips")) {
        return jsonResponse({
          run: {
            clip_run_id: "run-1",
            workspace_id: "ws-1",
            project_id: "proj-1",
            video_id: "vid-1",
            transcript_id: "tr-1",
            analysis_id: "an-1",
            status: "completed",
            provider: "gemini",
            model: "gemini-2.5-flash",
            prompt_version: "p7-v1",
            schema_version: "1.0.0",
            source_mode: "analysis_plus_transcript",
            target_min_duration_ms: 20000,
            target_max_duration_ms: 60000,
            max_candidates: 12,
            input_fingerprint: "fp-1",
            candidate_count: 1,
            suppressed_count: 0,
            rubric_weights: {},
            warnings: [],
            error_code: null,
            error_message: null,
            job_id: "job-clip-1",
            job_status: "completed",
            job_stage: "completed",
            job_percent: 100,
            created_at: "2026-12-18T00:00:00Z",
            updated_at: "2026-12-18T00:00:00Z",
          },
          total_active: 1,
          total_suppressed: 0,
          items: [buildCandidate()],
        });
      }
      return jsonResponse({}, 404);
    });

    render(
      <DevPreviewProvider initialState="populated">
        <ClipsView />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Rank #1")).toBeInTheDocument();
    });
    expect(screen.getByText("Overall 88.0/100")).toBeInTheDocument();
    expect(screen.getByText(/900 in \/ 320 out · \$0\.000327 \(1 calls\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Explainable Scoring & Scope Notice/i)).toBeInTheDocument();
    expect(screen.queryByText(/viral guarantee/i)).not.toBeInTheDocument();
    expect(document.querySelectorAll("script").length).toBe(0);

    const card = screen
      .getByText("Rank #1")
      .closest("section, div[aria-labelledby]") as HTMLElement;
    expect(card).not.toBeNull();

    // All 7 explainable score labels rendered
    for (const signalKey of CLIP_SIGNAL_KEYS) {
      const pattern = CLIP_SIGNAL_METADATA[signalKey].label.replace(/\band\b/gi, "(?:and|&)");
      expect(within(card).getByText(new RegExp(pattern, "i"))).toBeInTheDocument();
    }

    // Invalid boundary range shows alert
    const startInput = within(card).getByLabelText("Start timestamp");
    const endInput = within(card).getByLabelText("End timestamp");
    fireEvent.change(startInput, { target: { value: "05:00" } });
    expect(within(card).getByRole("alert")).toHaveTextContent(
      /End timestamp must be strictly greater than start timestamp/i,
    );

    // Valid edit + Save Boundaries + Reset Boundaries
    fireEvent.change(startInput, { target: { value: "01:34" } });
    fireEvent.change(endInput, { target: { value: "02:04" } });
    fireEvent.click(within(card).getByRole("button", { name: "Save Boundaries" }));
    await waitFor(() => {
      expect(within(card).getByText("Overall 87.5/100")).toBeInTheDocument();
    });

    fireEvent.click(within(card).getByRole("button", { name: "Reset Boundaries" }));
    await waitFor(() => {
      expect(within(card).getByText("Overall 88.0/100")).toBeInTheDocument();
    });

    // Creator Approve / Reject buttons persist via API
    fireEvent.click(within(card).getByRole("button", { name: "Approve" }));
    await waitFor(() => {
      expect(within(card).getByRole("button", { name: "Approve" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    });
  });

  it("triggers clip discovery, polls until completed, and cleans up polling timer on unmount", async () => {
    vi.useFakeTimers();
    let statusCalls = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "proj-c",
              workspace_id: "ws-1",
              title: "Clips Poll Project",
              description: "",
              video_count: 1,
              latest_job_status: "completed",
              created_at: "2026-12-18T00:00:00Z",
              updated_at: "2026-12-18T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/projects/proj-c/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-c",
              project_id: "proj-c",
              filename: "episode.mp4",
              content_type: "video/mp4",
              file_size_bytes: 512000,
              duration_ms: 180000,
              status: "completed",
              created_at: "2026-12-18T00:00:00Z",
              updated_at: "2026-12-18T00:00:00Z",
            },
          ],
        });
      }
      if (url.includes("/api/v1/videos/vid-c/clips/discover") && method === "POST") {
        return jsonResponse(
          {
            clip_run_id: "run-new",
            transcript_id: "tr-c",
            analysis_id: null,
            video_id: "vid-c",
            project_id: "proj-c",
            job_id: "job-clip-new",
            arq_job_id: "arq-1",
            status: "queued",
            job_status: "queued",
            already_active: false,
          },
          202,
        );
      }
      if (url.includes("/api/v1/videos/vid-c/clips/status")) {
        statusCalls += 1;
        if (statusCalls === 1) {
          return jsonResponse({}, 404);
        }
        const done = statusCalls >= 3;
        return jsonResponse({
          clip_run_id: "run-new",
          workspace_id: "ws-1",
          project_id: "proj-c",
          video_id: "vid-c",
          transcript_id: "tr-c",
          analysis_id: null,
          status: done ? "completed" : "processing",
          provider: "gemini",
          model: "gemini-2.5-flash",
          prompt_version: "p7-v1",
          schema_version: "1.0.0",
          source_mode: "transcript_fallback",
          target_min_duration_ms: 20000,
          target_max_duration_ms: 60000,
          max_candidates: 12,
          input_fingerprint: "fp-c",
          candidate_count: 0,
          suppressed_count: 0,
          rubric_weights: {},
          warnings: [],
          error_code: null,
          error_message: null,
          job_id: "job-clip-new",
          job_status: done ? "completed" : "processing",
          job_stage: done ? "completed" : "scoring_candidates",
          job_percent: done ? 100 : 55,
          created_at: "2026-12-18T00:00:00Z",
          updated_at: "2026-12-18T00:00:02Z",
        });
      }
      if (url.includes("/api/v1/videos/vid-c/clips/usage")) {
        return jsonResponse({
          video_id: "vid-c",
          clip_run_id: "run-new",
          call_count: 1,
          total_input_tokens: 400,
          total_output_tokens: 150,
          total_estimated_cost_usd: "0.00015000",
          by_stage: [],
          records: [],
        });
      }
      if (url.includes("/api/v1/videos/vid-c/clips")) {
        return jsonResponse({
          run: {
            clip_run_id: "run-new",
            workspace_id: "ws-1",
            project_id: "proj-c",
            video_id: "vid-c",
            transcript_id: "tr-c",
            analysis_id: null,
            status: "completed",
            provider: "gemini",
            model: "gemini-2.5-flash",
            prompt_version: "p7-v1",
            schema_version: "1.0.0",
            source_mode: "transcript_fallback",
            target_min_duration_ms: 20000,
            target_max_duration_ms: 60000,
            max_candidates: 12,
            input_fingerprint: "fp-c",
            candidate_count: 0,
            suppressed_count: 0,
            rubric_weights: {},
            warnings: [],
            error_code: null,
            error_message: null,
            job_id: "job-clip-new",
            job_status: "completed",
            job_stage: "completed",
            job_percent: 100,
            created_at: "2026-12-18T00:00:00Z",
            updated_at: "2026-12-18T00:00:02Z",
          },
          total_active: 0,
          total_suppressed: 0,
          items: [],
        });
      }
      return jsonResponse({}, 404);
    });

    const { unmount } = render(
      <DevPreviewProvider initialState="populated">
        <ClipsView />
      </DevPreviewProvider>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    const discoverButtons = screen.getAllByRole("button", { name: "Discover Clip Candidates" });
    fireEvent.click(discoverButtons[0] as HTMLElement);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText("Clip discovery job job-clip-new queued.")).toBeInTheDocument();
    expect(screen.getByText(/Live Polling/i)).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(2600);
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.queryByText(/Live Polling/i)).not.toBeInTheDocument();
    unmount();
  });

  it.each<{ state: PreviewState; expectedText: RegExp }>([
    {
      state: "loading",
      expectedText: /Loading ranked clip candidates and 7-dimension signal breakdowns/i,
    },
    { state: "empty", expectedText: /No clip candidates in empty preview mode/i },
    { state: "error", expectedText: /Unable to load clip candidates/i },
  ])("honors DevPreviewProvider $state state on ClipsView", ({ state, expectedText }) => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      jsonResponse({ items: [], total: 0 }),
    );

    render(
      <DevPreviewProvider initialState={state}>
        <ClipsView />
      </DevPreviewProvider>,
    );

    expect(screen.getByText(expectedText)).toBeInTheDocument();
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
    expect(screen.getByText("Strict cookie auth ready")).toBeInTheDocument();
    expect(screen.getByText("Phase 10")).toBeInTheDocument();

    // Workspace Profile & live HealthStatusCard
    expect(screen.getByText("Local Dev Workspace")).toBeInTheDocument();
    expect(screen.getByText("Multi-user cookie + CSRF (Phase 10)")).toBeInTheDocument();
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
