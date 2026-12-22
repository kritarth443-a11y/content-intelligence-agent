import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { ClipsView } from "@/components/clips";
import { PublishingView } from "@/components/publishing";
import { DevPreviewProvider } from "@/components/shell";

vi.mock("next/navigation", () => ({
  usePathname: () => "/publishing",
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

function stubClipboard() {
  const writeText = vi.fn(async () => undefined);
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText },
  });
  return writeText;
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  if (originalClipboardDescriptor) {
    Object.defineProperty(navigator, "clipboard", originalClipboardDescriptor);
  } else {
    Reflect.deleteProperty(navigator, "clipboard");
  }
  vi.restoreAllMocks();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeClipCandidate(reviewStatus: "pending" | "approved" | "rejected", id = "clip-1") {
  return {
    id,
    clip_run_id: "run-1",
    video_id: "vid-1",
    project_id: "proj-1",
    rank_order: 1,
    candidate_index: 0,
    source_type: "analysis_moment",
    start_ms: 5000,
    end_ms: 35000,
    original_start_ms: 5000,
    original_end_ms: 35000,
    duration_ms: 30000,
    title_hint: "Audio Extraction Checklist",
    opening_hook_excerpt: "Always extract 16 kHz mono WAV before running Whisper.",
    transcript_excerpt:
      "Always extract 16 kHz mono WAV before running Whisper to keep timing stable.",
    segment_ids: ["seg-1"],
    structure_markers: {
      opening_start_ms: 5000,
      opening_end_ms: 10000,
      context_start_ms: 10000,
      context_end_ms: 15000,
      main_point_start_ms: 15000,
      main_point_end_ms: 30000,
      ending_start_ms: 30000,
      ending_end_ms: 35000,
    },
    signals: {
      hook_strength: 86,
      context_completeness: 84,
      standalone_value: 88,
      information_density: 85,
      storytelling_quality: 80,
      opening_and_ending_quality: 82,
      duration_suitability: 100,
      score_reasoning: {},
    },
    overall_score: 86.2,
    strengths: ["Clear action step"],
    weaknesses: ["Could trim closing pause"],
    boundary_warnings: [],
    overlap_warnings: [],
    is_suppressed: false,
    suppressed_by_candidate_id: null,
    suppression_reason: null,
    review_status: reviewStatus,
    reviewed_at: reviewStatus === "pending" ? null : "2026-12-22T00:00:00Z",
    boundary_adjusted: false,
    created_at: "2026-12-22T00:00:00Z",
    updated_at: "2026-12-22T00:00:00Z",
  };
}

function makePublishingPackage(overrides?: Record<string, unknown>) {
  return {
    id: "pkg-1",
    workspace_id: "ws-1",
    project_id: "proj-1",
    video_id: "vid-1",
    transcript_id: "tr-1",
    clip_id: "clip-1",
    clip_title: "Audio Extraction Checklist",
    analysis_id: null,
    status: "completed",
    approval_status: "draft",
    approved_at: null,
    warnings_acknowledged: false,
    video_purpose: "tutorial",
    target_platforms: ["youtube_shorts", "instagram_reels", "linkedin"],
    tone: "informative",
    audience: "ML Engineers",
    provider: "fake",
    model: "fake-publishing-v1",
    prompt_version: "p8-v1",
    schema_version: "1.0.0",
    revision_number: 1,
    hooks: [
      {
        id: "h1",
        style: "direct_value",
        text: "Extract 16 kHz mono WAV before transcription <script>alert('xss')</script>.",
        grounded_segment_ids: ["seg-1"],
        rationale: "Grounded opening statement.",
      },
      {
        id: "h2",
        style: "question",
        text: "Why lock sample rates before Whisper?",
        grounded_segment_ids: ["seg-1"],
        rationale: "Clear engineering question.",
      },
      {
        id: "h3",
        style: "curiosity_gap",
        text: "The audio normalization step teams skip.",
        grounded_segment_ids: ["seg-1"],
        rationale: "Highlights practical takeaway.",
      },
    ],
    titles: [
      {
        id: "t1",
        platform: "youtube_shorts",
        audience_focus: "ML Engineers",
        text: "Deterministic 16 kHz Audio Prep for Whisper",
        char_count: 42,
        platform_limit_status: "within_limit",
        grounded_segment_ids: ["seg-1"],
      },
    ],
    captions: {
      short: { text: "Short grounded caption.", char_count: 23, grounded_segment_ids: ["seg-1"] },
      long: {
        text: "Long detailed workflow caption.",
        char_count: 31,
        grounded_segment_ids: ["seg-1"],
      },
      informative: {
        text: "Informative audio prep breakdown.",
        char_count: 33,
        grounded_segment_ids: ["seg-1"],
      },
      conversational: {
        text: "How do you normalize audio streams?",
        char_count: 35,
        grounded_segment_ids: ["seg-1"],
      },
      platform_specific: {
        youtube_shorts: {
          platform: "youtube_shorts",
          text: "YouTube Shorts grounded caption.",
          char_count: 32,
          platform_limit_status: "within_limit",
          grounded_segment_ids: ["seg-1"],
        },
      },
    },
    description: {
      text: "Grounded clip description covering 16 kHz WAV extraction.",
      summary_bullets: ["Convert streams to 16 kHz mono WAV."],
      grounded_segment_ids: ["seg-1"],
      unsupported_claim_flags: ["ungrounded_numeric_claim:95%"],
    },
    hashtags: {
      tags: [
        { tag: "#AudioPrep", category: "topic", relevance_reason: "Core topic" },
        { tag: "#WhisperPipeline", category: "niche", relevance_reason: "Workflow context" },
      ],
      platform_sets: {
        youtube_shorts: ["#AudioPrep", "#WhisperPipeline"],
      },
      rejected_tags: [{ tag: "#viral", reason: "generic_spam_stuffing_denylist" }],
    },
    ctas: [
      {
        id: "c1",
        cta_type: "apply_step",
        text: "Check your audio sample rate before your next batch.",
        fits_purpose_reason: "Tutorial action.",
      },
      {
        id: "c2",
        cta_type: "save_reference",
        text: "Save this audio prep checklist.",
        fits_purpose_reason: "Reference retention.",
      },
    ],
    user_edited_sections: [],
    validation_warnings: ["ungrounded_numeric_claim:95%", "rejected_spam_hashtag:#viral"],
    unsupported_claim_flags: ["ungrounded_numeric_claim:95%"],
    is_edited: false,
    ai_baseline_available: true,
    error_code: null,
    error_message: null,
    job_id: "job-pub-1",
    job_status: "completed",
    job_stage: "completed",
    job_percent: 100,
    created_at: "2026-12-22T00:00:00Z",
    updated_at: "2026-12-22T00:00:00Z",
    ...overrides,
  };
}

describe("Phase 8 ClipsView handoff and Publishing Studio", () => {
  it("guards publishing handoff on unapproved clips and enables link on approved clips in ClipsView", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({
          total: 1,
          items: [{ id: "proj-1", workspace_id: "ws-1", title: "Demo Project" }],
        });
      }
      if (url.endsWith("/api/v1/projects/proj-1/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-1",
              project_id: "proj-1",
              original_filename: "master.mp4",
              status: "completed",
              metadata: { duration_ms: 60000 },
            },
          ],
        });
      }
      if (url.includes("/clips/usage")) {
        return jsonResponse({
          video_id: "vid-1",
          call_count: 0,
          total_input_tokens: 0,
          total_output_tokens: 0,
          total_estimated_cost_usd: "0",
          by_stage: [],
          records: [],
        });
      }
      if (url.includes("/clips/status")) {
        return jsonResponse({
          clip_run_id: "run-1",
          workspace_id: "ws-1",
          project_id: "proj-1",
          video_id: "vid-1",
          transcript_id: "tr-1",
          status: "completed",
          provider: "fake",
          model: "fake-clips-v1",
          prompt_version: "p7-v1",
          schema_version: "1.0.0",
          source_mode: "analysis_plus_transcript",
          target_min_duration_ms: 20000,
          target_max_duration_ms: 60000,
          max_candidates: 12,
          candidate_count: 2,
          suppressed_count: 0,
          rubric_weights: {},
          warnings: [],
          created_at: "2026-12-22T00:00:00Z",
          updated_at: "2026-12-22T00:00:00Z",
        });
      }
      if (url.includes("/clips")) {
        return jsonResponse({
          run: {
            clip_run_id: "run-1",
            workspace_id: "ws-1",
            project_id: "proj-1",
            video_id: "vid-1",
            transcript_id: "tr-1",
            status: "completed",
            provider: "fake",
            model: "fake-clips-v1",
            prompt_version: "p7-v1",
            schema_version: "1.0.0",
            source_mode: "analysis_plus_transcript",
            target_min_duration_ms: 20000,
            target_max_duration_ms: 60000,
            max_candidates: 12,
            candidate_count: 2,
            suppressed_count: 0,
            rubric_weights: {},
            warnings: [],
            created_at: "2026-12-22T00:00:00Z",
            updated_at: "2026-12-22T00:00:00Z",
          },
          total_active: 2,
          total_suppressed: 0,
          items: [
            makeClipCandidate("pending", "clip-pending"),
            makeClipCandidate("approved", "clip-approved"),
          ],
        });
      }
      return jsonResponse({}, 404);
    });

    render(
      <DevPreviewProvider initialState="populated">
        <ClipsView />
      </DevPreviewProvider>,
    );

    const publishLink = await screen.findByRole("link", { name: "Open Publishing Studio" });
    expect(publishLink).toHaveAttribute(
      "href",
      "/clips/clip-approved/publishing?project=proj-1&video=vid-1",
    );
    expect(screen.getByRole("button", { name: "Approve to Publish" })).toBeDisabled();
  });

  it("covers all 6 publishing blocks, 5 caption modes, dirty save draft, overwrite dialog, warning-ack approval, copy, export, revert, polling, and XSS safety", async () => {
    vi.useFakeTimers();
    const writeText = stubClipboard();
    const createObjectUrlSpy = vi.fn(() => "blob:mock-url");
    const revokeObjectUrlSpy = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: createObjectUrlSpy,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: revokeObjectUrlSpy,
    });

    let pkgState: Record<string, unknown> | null = null;
    let pollStageCount = 0;

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url.endsWith("/api/v1/projects")) {
        return jsonResponse({
          total: 1,
          items: [{ id: "proj-1", workspace_id: "ws-1", title: "Demo Project" }],
        });
      }
      if (url.endsWith("/api/v1/projects/proj-1/videos")) {
        return jsonResponse({
          total: 1,
          items: [
            {
              id: "vid-1",
              project_id: "proj-1",
              original_filename: "master.mp4",
              status: "completed",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/projects/proj-1/publishing")) {
        return jsonResponse({
          project_id: "proj-1",
          total: pkgState ? 1 : 0,
          approved_count: pkgState?.approval_status === "approved" ? 1 : 0,
          items: pkgState ? [pkgState] : [],
        });
      }
      if (url.includes("/api/v1/videos/vid-1/clips")) {
        return jsonResponse({
          run: { status: "completed" },
          total_active: 1,
          total_suppressed: 0,
          items: [makeClipCandidate("approved", "clip-1")],
        });
      }
      if (url.endsWith("/api/v1/clips/clip-1/publishing/generate") && method === "POST") {
        pkgState = makePublishingPackage({ status: "queued", job_stage: "queued", job_percent: 0 });
        return jsonResponse(
          {
            publishing_package_id: "pkg-1",
            clip_id: "clip-1",
            video_id: "vid-1",
            project_id: "proj-1",
            job_id: "job-pub-1",
            status: "queued",
            mode: "full",
            section_key: null,
            already_queued: false,
          },
          202,
        );
      }
      if (url.endsWith("/api/v1/clips/clip-1/publishing/regenerate") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as { overwrite_user_edits?: boolean };
        if (!body.overwrite_user_edits) {
          return jsonResponse({ error: { code: "user_edits_conflict", message: "Edited" } }, 409);
        }
        pkgState = makePublishingPackage({
          revision_number: 3,
          user_edited_sections: [],
          is_edited: false,
        });
        return jsonResponse(
          {
            publishing_package_id: "pkg-1",
            clip_id: "clip-1",
            video_id: "vid-1",
            project_id: "proj-1",
            job_id: "job-pub-2",
            status: "completed",
            mode: "section",
            section_key: "hooks",
            already_queued: false,
          },
          202,
        );
      }
      if (url.endsWith("/api/v1/clips/clip-1/publishing/revisions")) {
        return jsonResponse({
          publishing_package_id: "pkg-1",
          clip_id: "clip-1",
          total: pkgState ? 1 : 0,
          items: pkgState
            ? [
                {
                  id: "rev-1",
                  publishing_package_id: "pkg-1",
                  revision_number: 1,
                  change_type: "ai_generated",
                  changed_sections: ["hooks"],
                  snapshot: {},
                  note: "Initial",
                  created_at: "2026-12-22T00:00:00Z",
                },
              ]
            : [],
        });
      }
      if (url.endsWith("/api/v1/clips/clip-1/publishing/usage")) {
        return jsonResponse({
          project_id: "proj-1",
          clip_id: "clip-1",
          publishing_package_id: "pkg-1",
          call_count: 1,
          total_input_tokens: 450,
          total_output_tokens: 320,
          total_estimated_cost_usd: "0.0003",
          by_stage: [],
          records: [],
        });
      }
      if (url.endsWith("/api/v1/clips/clip-1/publishing/approval") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          approval_status: string;
          acknowledge_warnings?: boolean;
        };
        pkgState = makePublishingPackage({
          ...(pkgState ?? {}),
          approval_status: body.approval_status,
          warnings_acknowledged: Boolean(body.acknowledge_warnings),
          revision_number: 3,
        });
        return jsonResponse(pkgState);
      }
      if (url.endsWith("/api/v1/clips/clip-1/publishing/revert") && method === "POST") {
        pkgState = makePublishingPackage({
          revision_number: 4,
          approval_status: "draft",
          is_edited: false,
          user_edited_sections: [],
        });
        return jsonResponse(pkgState);
      }
      if (url.includes("/api/v1/clips/clip-1/publishing/export")) {
        return new Response("# Publishing Copy", {
          status: 200,
          headers: {
            "Content-Type": "text/markdown; charset=utf-8",
            "Content-Disposition": 'attachment; filename="audio-extraction-checklist.md"',
          },
        });
      }
      if (url.endsWith("/api/v1/clips/clip-1/publishing") && method === "PATCH") {
        pkgState = makePublishingPackage({
          ...(pkgState ?? {}),
          revision_number: 2,
          is_edited: true,
          user_edited_sections: ["hooks"],
        });
        return jsonResponse(pkgState);
      }
      if (url.endsWith("/api/v1/clips/clip-1/publishing") && method === "GET") {
        if (!pkgState) {
          return jsonResponse(
            { error: { code: "publishing_package_not_found", message: "Not generated" } },
            404,
          );
        }
        if (pkgState.status === "queued") {
          pollStageCount += 1;
          if (pollStageCount >= 2) {
            pkgState = makePublishingPackage();
          }
        }
        return jsonResponse(pkgState);
      }
      return jsonResponse({}, 404);
    });

    const { unmount } = render(
      <DevPreviewProvider initialState="populated">
        <PublishingView initialClipId="clip-1" initialProjectId="proj-1" initialVideoId="vid-1" />
      </DevPreviewProvider>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    // Empty package state -> generate copy
    const genBtn = screen.getByRole("button", { name: "Generate Publishing Copy" });
    await act(async () => {
      fireEvent.click(genBtn);
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText(/Live Polling/i)).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(2600);
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    // All 6 sections + grounding/spam transparency rendered; no <script> tag execution
    expect(screen.getByRole("heading", { name: /1\. Hooks/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /2\. Platform Titles/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /3\. Captions/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /4\. Grounded Description/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /5\. Hashtags/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /6\. Calls to Action/i })).toBeInTheDocument();
    expect(screen.getByText(/Ungrounded Claim \/ Numeric Flags/i)).toBeInTheDocument();
    expect(screen.getByText(/Filtered Spam \/ Duplicate Hashtags/i)).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();

    // Switch through all 5 caption modes
    fireEvent.click(screen.getByRole("tab", { name: "Long" }));
    expect(screen.getByLabelText("long caption")).toHaveValue("Long detailed workflow caption.");
    fireEvent.click(screen.getByRole("tab", { name: "Informative" }));
    expect(screen.getByLabelText("informative caption")).toHaveValue(
      "Informative audio prep breakdown.",
    );
    fireEvent.click(screen.getByRole("tab", { name: "Conversational" }));
    expect(screen.getByLabelText("conversational caption")).toHaveValue(
      "How do you normalize audio streams?",
    );
    fireEvent.click(screen.getByRole("tab", { name: "Platform-Specific" }));
    expect(screen.getByLabelText("YouTube Shorts platform caption")).toHaveValue(
      "YouTube Shorts grounded caption.",
    );

    // Edit Hook -> Dirty indicator + Save Draft
    const hookInput = screen.getByLabelText(/Hook 1/i);
    fireEvent.change(hookInput, { target: { value: "Creator edited hook text." } });
    expect(screen.getByText(/Unsaved Changes/i)).toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save Draft" }));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText(/Saved draft revision v2/i)).toBeInTheDocument();

    // Overwrite protection dialog when regenerating edited hooks section
    fireEvent.click(screen.getByRole("button", { name: "Regenerate Hooks" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/Overwrite Edited Sections\?/i)).toBeInTheDocument();
    await act(async () => {
      fireEvent.click(within(dialog).getByRole("button", { name: /Overwrite & Regenerate/i }));
      await Promise.resolve();
      await Promise.resolve();
    });

    // Approval requires warning acknowledgement checkbox when claim flags exist
    const approveBtn = screen.getByRole("button", { name: "Approve Copy" });
    expect(approveBtn).toBeDisabled();
    fireEvent.click(
      screen.getByLabelText(/I verified flagged numeric\/claim warnings against the transcript/i),
    );
    expect(approveBtn).not.toBeDisabled();
    await act(async () => {
      fireEvent.click(approveBtn);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText(/Publishing package approved/i)).toBeInTheDocument();

    // Copy All & Export .md & Revert to AI
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Copy All" }));
      await Promise.resolve();
    });
    expect(writeText).toHaveBeenCalled();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Export .md" }));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(createObjectUrlSpy).toHaveBeenCalled();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Revert to AI" }));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(screen.getByText(/Reverted publishing copy to AI baseline/i)).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalled();

    unmount();
  });

  it.each(["loading", "empty", "error"] as const)(
    "honors DevPreviewProvider %s state on PublishingView",
    (state) => {
      vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
        jsonResponse({ items: [], total: 0 }),
      );

      render(
        <DevPreviewProvider initialState={state}>
          <PublishingView />
        </DevPreviewProvider>,
      );

      if (state === "loading") {
        expect(screen.getByText(/Loading Publishing Studio/i)).toBeInTheDocument();
      } else if (state === "empty") {
        expect(
          screen.getByText(/No publishing packages in empty preview mode/i),
        ).toBeInTheDocument();
      } else {
        expect(screen.getByText(/Unable to load Publishing Studio/i)).toBeInTheDocument();
      }
    },
  );
});
