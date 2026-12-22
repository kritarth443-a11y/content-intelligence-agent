import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ExportStudioView } from "@/components/exports";
import { DevPreviewProvider, useDevPreview } from "@/components/shell/DevPreviewContext";

const PROJECT_ID = "proj-9";
const VIDEO_ID = "vid-9";
const CLIP_ID = "clip-9";
const TEMPLATE_ID = "00000000-0000-4000-9000-000000000001";

function PreviewController({ mode }: { mode: "populated" | "loading" | "empty" | "error" }) {
  const { setPreviewState } = useDevPreview();
  return (
    <button type="button" onClick={() => setPreviewState(mode)}>
      SwitchPreview
    </button>
  );
}

function makeJsonResponse(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockExportStudioFetch({
  approvedClips = true,
  completedExport = false,
}: {
  approvedClips?: boolean;
  completedExport?: boolean;
} = {}) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method ?? "GET").toUpperCase();

    if (url.endsWith("/api/v1/projects")) {
      return makeJsonResponse({
        items: [
          {
            id: PROJECT_ID,
            workspace_id: "ws-1",
            title: "Launch Walkthrough",
            description: "Phase 9 project",
            video_count: 1,
            created_at: "2026-12-22T00:00:00Z",
            updated_at: "2026-12-22T00:00:00Z",
          },
        ],
        total: 1,
      });
    }

    if (url.endsWith("/api/v1/export-templates")) {
      return makeJsonResponse({
        total: 1,
        items: [
          {
            id: TEMPLATE_ID,
            workspace_id: null,
            is_system: true,
            name: "Clean Vertical Minimal (9:16)",
            description: "Centered 9:16 crop",
            aspect_ratio: "9:16",
            background_style: "crop_fill",
            background_color: "#09090B",
            caption_style: {
              font_family: "DejaVu Sans",
              font_size: 52,
              bold: true,
              uppercase: false,
              primary_color: "#FFFFFF",
              outline_color: "#000000",
              back_color: "#09090B",
              outline_width: 3,
              shadow: 1,
              alignment: "bottom",
              margin_v: 160,
              max_chars_per_line: 26,
              max_lines: 2,
            },
            logo_asset_id: null,
            logo_placement: "none",
            logo_opacity: 0.85,
            logo_scale_pct: 14,
            logo_margin_px: 24,
            intro_asset_id: null,
            outro_asset_id: null,
            audio_normalize: true,
            audio_fade_ms: 150,
            created_at: "2026-12-22T00:00:00Z",
            updated_at: "2026-12-22T00:00:00Z",
          },
        ],
      });
    }

    if (url.endsWith("/api/v1/brand-assets")) {
      return makeJsonResponse({ total: 0, items: [] });
    }

    if (url.includes(`/api/v1/projects/${PROJECT_ID}/videos`)) {
      return makeJsonResponse({
        total: 1,
        items: [
          {
            id: VIDEO_ID,
            project_id: PROJECT_ID,
            original_filename: "podcast.mp4",
            content_type: "video/mp4",
            extension: ".mp4",
            file_size_bytes: 1024000,
            sha256: "a".repeat(64),
            status: "completed",
            storage_key: "videos/proj-9/vid-9/source.mp4",
            metadata: {
              duration_ms: 60000,
              width: 1920,
              height: 1080,
              fps: 30,
              aspect_ratio: "16:9",
              video_codec: "h264",
              audio_codec: "aac",
              bitrate_kbps: 1500,
              has_audio: true,
              audio_channels: 2,
              audio_sample_rate: 48000,
            },
            assets: [],
            error_message: null,
            created_at: "2026-12-22T00:00:00Z",
            updated_at: "2026-12-22T00:00:00Z",
          },
        ],
      });
    }

    if (url.includes(`/api/v1/videos/${VIDEO_ID}/clips`)) {
      return makeJsonResponse({
        run: {
          clip_run_id: "run-1",
          workspace_id: "ws-1",
          project_id: PROJECT_ID,
          video_id: VIDEO_ID,
          transcript_id: "tr-1",
          analysis_id: null,
          status: "completed",
          provider: "fake",
          model: "fake-clips-v1",
          prompt_version: "p7-v1",
          schema_version: "1.0.0",
          source_mode: "transcript_fallback",
          target_min_duration_ms: 15000,
          target_max_duration_ms: 60000,
          max_candidates: 12,
          input_fingerprint: null,
          candidate_count: approvedClips ? 1 : 0,
          suppressed_count: 0,
          rubric_weights: {},
          warnings: [],
          error_code: null,
          error_message: null,
          job_id: null,
          job_status: null,
          job_stage: null,
          job_percent: null,
          created_at: "2026-12-22T00:00:00Z",
          updated_at: "2026-12-22T00:00:00Z",
        },
        total_active: approvedClips ? 1 : 0,
        total_suppressed: 0,
        items: approvedClips
          ? [
              {
                id: CLIP_ID,
                clip_run_id: "run-1",
                video_id: VIDEO_ID,
                project_id: PROJECT_ID,
                rank_order: 1,
                candidate_index: 0,
                source_type: "analysis_moment",
                start_ms: 10000,
                end_ms: 25000,
                original_start_ms: 10000,
                original_end_ms: 25000,
                duration_ms: 15000,
                title_hint: "Approved Hook Clip",
                opening_hook_excerpt: "Always isolate deterministic stages.",
                transcript_excerpt: "Always isolate deterministic stages before FFmpeg export.",
                segment_ids: ["seg-1"],
                structure_markers: {
                  opening_start_ms: 10000,
                  opening_end_ms: 12000,
                  context_start_ms: 12000,
                  context_end_ms: 15000,
                  main_point_start_ms: 15000,
                  main_point_end_ms: 22000,
                  ending_start_ms: 22000,
                  ending_end_ms: 25000,
                },
                signals: {
                  hook_strength: 85,
                  context_completeness: 82,
                  standalone_value: 80,
                  information_density: 84,
                  storytelling_quality: 78,
                  opening_and_ending_quality: 86,
                  duration_suitability: 92,
                  score_reasoning: {},
                },
                overall_score: 84.1,
                strengths: ["Strong opening hook"],
                weaknesses: [],
                boundary_warnings: [],
                overlap_warnings: [],
                is_suppressed: false,
                suppressed_by_candidate_id: null,
                suppression_reason: null,
                review_status: "approved",
                reviewed_at: "2026-12-22T00:00:00Z",
                boundary_adjusted: false,
                created_at: "2026-12-22T00:00:00Z",
                updated_at: "2026-12-22T00:00:00Z",
              },
            ]
          : [],
      });
    }

    if (url.endsWith(`/api/v1/clips/${CLIP_ID}/subtitles`) && method === "GET") {
      return makeJsonResponse({
        id: "sub-1",
        workspace_id: "ws-1",
        project_id: PROJECT_ID,
        video_id: VIDEO_ID,
        clip_id: CLIP_ID,
        clip_duration_ms: 15000,
        source_transcript_id: "tr-1",
        cues: [
          {
            id: "cue-1",
            start_ms: 0,
            end_ms: 4000,
            text: "Always isolate deterministic stages.",
            speaker: "Host",
          },
          {
            id: "cue-2",
            start_ms: 4500,
            end_ms: 9000,
            text: "Verify output streams before publish.",
            speaker: "Host",
          },
        ],
        original_cues_available: true,
        is_edited: false,
        revision_number: 1,
        language: "en",
        created_at: "2026-12-22T00:00:00Z",
        updated_at: "2026-12-22T00:00:00Z",
      });
    }

    if (url.endsWith(`/api/v1/clips/${CLIP_ID}/exports`) && method === "GET") {
      return makeJsonResponse({
        project_id: PROJECT_ID,
        clip_id: CLIP_ID,
        total: completedExport ? 1 : 0,
        completed_count: completedExport ? 1 : 0,
        items: completedExport
          ? [
              {
                id: "exp-1",
                workspace_id: "ws-1",
                project_id: PROJECT_ID,
                video_id: VIDEO_ID,
                clip_id: CLIP_ID,
                clip_title: "Approved Hook Clip",
                processing_job_id: "job-1",
                template_id: TEMPLATE_ID,
                subtitle_track_id: "sub-1",
                status: "completed",
                current_stage: "completed",
                progress_pct: 100,
                eta_seconds: 0,
                fps: 30.0,
                out_time_ms: 15000,
                source_start_ms: 10000,
                source_end_ms: 25000,
                concat_segments: null,
                aspect_ratio: "9:16",
                resolution: "1080p",
                output_format: "mp4",
                quality_preset: "standard",
                burn_subtitles: true,
                export_srt_sidecar: true,
                template_snapshot: {},
                output_size_bytes: 2048000,
                output_duration_ms: 15000,
                output_width: 1080,
                output_height: 1920,
                output_sha256: "b".repeat(64),
                output_codec_video: "h264",
                output_codec_audio: "aac",
                quality_report: {
                  passed: true,
                  checks: [
                    {
                      name: "file_integrity",
                      status: "pass",
                      expected: ">0 bytes",
                      actual: "2048000 bytes",
                      message: "Valid output artifact",
                    },
                  ],
                  warnings: [],
                  failed_reasons: [],
                },
                warnings: [],
                error_code: null,
                error_message: null,
                download_ready: true,
                srt_ready: true,
                created_at: "2026-12-22T00:00:00Z",
                updated_at: "2026-12-22T00:00:00Z",
                completed_at: "2026-12-22T00:01:00Z",
              },
            ]
          : [],
      });
    }

    if (url.endsWith(`/api/v1/clips/${CLIP_ID}/exports`) && method === "POST") {
      return makeJsonResponse(
        {
          export_job_id: "exp-new",
          job_id: "job-new",
          clip_id: CLIP_ID,
          status: "queued",
          message: "Video export job queued successfully.",
        },
        202,
      );
    }

    return makeJsonResponse({});
  });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ExportStudioView", () => {
  it("renders Layout Preview before render completion and triggers POST /exports cleanly", async () => {
    const fetchSpy = mockExportStudioFetch({ approvedClips: true, completedExport: false });

    render(
      <DevPreviewProvider>
        <ExportStudioView
          initialProjectId={PROJECT_ID}
          initialVideoId={VIDEO_ID}
          initialClipId={CLIP_ID}
        />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Layout Preview (FFmpeg render pending)")).toBeInTheDocument();
    });
    expect(document.querySelector("video")).toBeNull();
    expect(screen.getByText("Clip Subtitle Cues (2)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Render Export" }));
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining(`/api/v1/clips/${CLIP_ID}/exports`),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("mounts <video> player and download links ONLY when a completed verified export exists", async () => {
    mockExportStudioFetch({ approvedClips: true, completedExport: true });

    render(
      <DevPreviewProvider>
        <ExportStudioView
          initialProjectId={PROJECT_ID}
          initialVideoId={VIDEO_ID}
          initialClipId={CLIP_ID}
        />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText("Rendered Export Preview")).toBeInTheDocument();
    });

    const videoEl = document.querySelector("video");
    expect(videoEl).not.toBeNull();
    expect(videoEl?.getAttribute("src")).toContain("/api/v1/exports/exp-1/download");
    expect(screen.getByRole("link", { name: "Download MP4" })).toHaveAttribute(
      "href",
      expect.stringContaining("/api/v1/exports/exp-1/download?download=true"),
    );
    const subtitleDownload = screen
      .getAllByRole("link", { name: "Download .SRT" })
      .find((link) => link.getAttribute("href")?.includes("/api/v1/exports/exp-1/subtitles.srt"));
    expect(subtitleDownload).toBeDefined();
    expect(subtitleDownload).toHaveAttribute(
      "href",
      expect.stringContaining("/api/v1/exports/exp-1/subtitles.srt"),
    );
  });

  it("blocks invalid overlapping subtitle cues client-side before PATCH", async () => {
    const fetchSpy = mockExportStudioFetch({ approvedClips: true, completedExport: false });

    render(
      <DevPreviewProvider>
        <ExportStudioView
          initialProjectId={PROJECT_ID}
          initialVideoId={VIDEO_ID}
          initialClipId={CLIP_ID}
        />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(screen.getByDisplayValue("Verify output streams before publish.")).toBeInTheDocument();
    });

    const startInputs = screen.getAllByRole("spinbutton");
    // Second cue start_ms overlaps first cue (0..4000) when set to 2000
    const secondCueStartInput = startInputs[2];
    expect(secondCueStartInput).toBeDefined();
    if (!secondCueStartInput) {
      throw new Error("Expected a start-time input for the second subtitle cue.");
    }
    fireEvent.change(secondCueStartInput, { target: { value: "2000" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Subtitles" }));

    expect(screen.getByText(/overlaps previous cue ending at 4000ms/i)).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalledWith(
      expect.stringContaining("/subtitles"),
      expect.objectContaining({ method: "PATCH" }),
    );
  });

  it("guards unapproved videos with clear empty state and supports DevPreview states", async () => {
    mockExportStudioFetch({ approvedClips: false });

    render(
      <DevPreviewProvider>
        <PreviewController mode="error" />
        <ExportStudioView initialProjectId={PROJECT_ID} initialVideoId={VIDEO_ID} />
      </DevPreviewProvider>,
    );

    await waitFor(() => {
      expect(
        screen.getByText("Approve a clip candidate before exporting video"),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "SwitchPreview" }));
    expect(screen.getByText("Unable to load Export Studio")).toBeInTheDocument();
  });
});
