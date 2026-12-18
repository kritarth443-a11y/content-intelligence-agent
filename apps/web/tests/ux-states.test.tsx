import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Button, EmptyState, ErrorState, LoadingState, SuccessBanner } from "@/components/ui";
import {
  CLIP_SIGNAL_METADATA,
  DEV_FIXTURE_ACTIVITY_EVENTS,
  DEV_FIXTURE_BANNER,
  DEV_FIXTURE_CLIP_CANDIDATES,
  DEV_FIXTURE_CONTENT_INSIGHTS,
  DEV_FIXTURE_DEFAULT_SETTINGS,
  DEV_FIXTURE_JOBS,
  DEV_FIXTURE_JOB_EVENTS,
  DEV_FIXTURE_MEDIA_ASSETS,
  DEV_FIXTURE_PROJECTS,
  DEV_FIXTURE_TRANSCRIPTS_BY_PROJECT,
  DEV_FIXTURE_TRANSCRIPT_SEGMENTS,
  DEV_FIXTURE_VIDEOS,
  DEV_FIXTURE_WORKSPACE_PROFILE,
  formatDurationMs,
  formatFileSizeBytes,
  formatTimestampMs,
  getProjectFixturesBundle,
  parseTimestampToMs,
} from "@/lib/dev-fixtures";
import { CLIP_SIGNAL_KEYS } from "@/lib/types/domain";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("LoadingState", () => {
  it("renders spinner variant with polite status role and label", () => {
    render(<LoadingState label="Analyzing transcript..." />);

    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveTextContent("Analyzing transcript...");
  });

  it("renders skeleton variant with polite status role, aria-label, and clamped rows", () => {
    const { container } = render(
      <LoadingState variant="skeleton" label="Loading clip candidates" rows={4} />,
    );

    const status = screen.getByRole("status", { name: "Loading clip candidates" });
    expect(status).toHaveAttribute("aria-live", "polite");
    const skeletonLines = container.querySelectorAll(".animate-pulse");
    expect(skeletonLines).toHaveLength(4);
  });
});

describe("ErrorState", () => {
  it("renders alert role, message, and fires onRetry when retry button is clicked", () => {
    const onRetry = vi.fn();
    render(
      <ErrorState
        title="Backend unavailable"
        message="Could not load project details."
        onRetry={onRetry}
        retryLabel="Retry request"
      />,
    );

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Backend unavailable");
    expect(alert).toHaveTextContent("Could not load project details.");

    const retryBtn = screen.getByRole("button", { name: "Retry request" });
    fireEvent.click(retryBtn);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("omits retry button when onRetry is not provided", () => {
    render(<ErrorState message="Read-only error notice." />);
    expect(screen.getByRole("alert")).toHaveTextContent("Read-only error notice.");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("EmptyState", () => {
  it("renders title, description, and primary action slot", () => {
    render(
      <EmptyState
        title="No projects yet"
        description="Upload a long-form video to begin analysis."
        action={<Button variant="primary">Upload Video</Button>}
      />,
    );

    expect(screen.getByRole("heading", { name: "No projects yet" })).toBeInTheDocument();
    expect(screen.getByText("Upload a long-form video to begin analysis.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload Video" })).toBeInTheDocument();
  });
});

describe("SuccessBanner", () => {
  it("renders polite status role, title, message, action slot, and dismiss callback", () => {
    const onDismiss = vi.fn();
    render(
      <SuccessBanner
        title="Upload queued"
        message="Media validation started."
        action={<Button size="sm">View Job</Button>}
        onDismiss={onDismiss}
      />,
    );

    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveTextContent("Upload queued");
    expect(status).toHaveTextContent("Media validation started.");
    expect(screen.getByRole("button", { name: "View Job" })).toBeInTheDocument();

    const dismissBtn = screen.getByRole("button", { name: "Dismiss success banner" });
    fireEvent.click(dismissBtn);
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});

describe("lib/dev-fixtures contract invariants", () => {
  it("explicitly tags all controlled dev fixtures with source='dev-fixture'", () => {
    expect(DEV_FIXTURE_BANNER.source).toBe("dev-fixture");
    expect(DEV_FIXTURE_WORKSPACE_PROFILE.source).toBe("dev-fixture");
    expect(DEV_FIXTURE_WORKSPACE_PROFILE.isLocalDev).toBe(true);
    expect(DEV_FIXTURE_WORKSPACE_PROFILE.workspaceLabel).toBe("Local Dev Workspace");

    expect(DEV_FIXTURE_PROJECTS.length).toBeGreaterThan(0);
    for (const project of DEV_FIXTURE_PROJECTS) {
      expect(project.source).toBe("dev-fixture");
    }

    expect(DEV_FIXTURE_MEDIA_ASSETS.length).toBeGreaterThan(0);
    for (const asset of DEV_FIXTURE_MEDIA_ASSETS) {
      expect(asset.source).toBe("dev-fixture");
    }

    expect(DEV_FIXTURE_JOBS.length).toBeGreaterThan(0);
    for (const job of DEV_FIXTURE_JOBS) {
      expect(job.source).toBe("dev-fixture");
    }

    expect(DEV_FIXTURE_TRANSCRIPT_SEGMENTS.length).toBeGreaterThan(0);
    for (const segment of DEV_FIXTURE_TRANSCRIPT_SEGMENTS) {
      expect(segment.source).toBe("dev-fixture");
    }
  });

  it("ensures every clip candidate has all 7 CLIP_SIGNAL_KEYS with 0-100 integer scores, rationale, and evidenceTimestampsMs", () => {
    expect(CLIP_SIGNAL_KEYS).toEqual([
      "hook_strength",
      "context_completeness",
      "standalone_value",
      "information_density",
      "storytelling_quality",
      "opening_and_ending_quality",
      "duration_suitability",
    ]);

    expect(DEV_FIXTURE_CLIP_CANDIDATES.length).toBeGreaterThan(0);

    for (const candidate of DEV_FIXTURE_CLIP_CANDIDATES) {
      expect(candidate.source).toBe("dev-fixture");
      expect(candidate.endMs).toBeGreaterThan(candidate.startMs);
      expect(Number.isInteger(candidate.compositeScore)).toBe(true);
      expect(candidate.compositeScore).toBeGreaterThanOrEqual(0);
      expect(candidate.compositeScore).toBeLessThanOrEqual(100);

      for (const signalKey of CLIP_SIGNAL_KEYS) {
        const breakdown = candidate.signals[signalKey];
        expect(breakdown).toBeDefined();
        expect(breakdown.signal).toBe(signalKey);
        expect(Number.isInteger(breakdown.score)).toBe(true);
        expect(breakdown.score).toBeGreaterThanOrEqual(0);
        expect(breakdown.score).toBeLessThanOrEqual(100);
        expect(breakdown.rationale.trim().length).toBeGreaterThan(0);
        expect(breakdown.evidenceTimestampsMs.length).toBeGreaterThan(0);

        for (const ts of breakdown.evidenceTimestampsMs) {
          expect(Number.isFinite(ts)).toBe(true);
          expect(ts).toBeGreaterThanOrEqual(candidate.startMs);
          expect(ts).toBeLessThanOrEqual(candidate.endMs);
        }
      }
    }
  });

  it("provides 4 canonical projects, multi-clip proj-1/proj-2 sets, insights, events, and helpers", () => {
    expect(DEV_FIXTURE_PROJECTS.map((project) => project.id)).toEqual([
      "proj-1",
      "proj-2",
      "proj-3",
      "proj-4",
    ]);
    expect(DEV_FIXTURE_VIDEOS).toBe(DEV_FIXTURE_MEDIA_ASSETS);
    expect(DEV_FIXTURE_DEFAULT_SETTINGS.source).toBe("dev-fixture");

    const proj1Clips = DEV_FIXTURE_CLIP_CANDIDATES.filter((clip) => clip.projectId === "proj-1");
    const proj2Clips = DEV_FIXTURE_CLIP_CANDIDATES.filter((clip) => clip.projectId === "proj-2");
    expect(proj1Clips.length).toBeGreaterThanOrEqual(3);
    expect(proj2Clips.length).toBeGreaterThanOrEqual(2);
    expect(new Set(proj1Clips.map((clip) => clip.compositeScore)).size).toBe(proj1Clips.length);
    expect(new Set(proj2Clips.map((clip) => clip.compositeScore)).size).toBe(proj2Clips.length);

    for (const signalKey of CLIP_SIGNAL_KEYS) {
      expect(CLIP_SIGNAL_METADATA[signalKey].label.trim().length).toBeGreaterThan(0);
    }

    for (const event of DEV_FIXTURE_JOB_EVENTS) {
      expect(event.source).toBe("dev-fixture");
    }
    for (const activity of DEV_FIXTURE_ACTIVITY_EVENTS) {
      expect(activity.source).toBe("dev-fixture");
    }
    for (const insight of DEV_FIXTURE_CONTENT_INSIGHTS) {
      expect(insight.source).toBe("dev-fixture");
      expect(insight.unnecessarySections.length).toBeGreaterThan(0);
      for (const section of insight.unnecessarySections) {
        expect(section.contextPreservationNote.trim().length).toBeGreaterThan(0);
      }
    }

    expect(DEV_FIXTURE_TRANSCRIPTS_BY_PROJECT["proj-1"]).toEqual(DEV_FIXTURE_TRANSCRIPT_SEGMENTS);
    expect(formatTimestampMs(78000)).toBe("01:18");
    expect(formatTimestampMs(3661000)).toBe("01:01:01");
    expect(formatDurationMs(420000)).toBe("7m 00s");
    expect(parseTimestampToMs("01:18")).toBe(78000);
    expect(parseTimestampToMs("45")).toBe(45000);
    expect(parseTimestampToMs("invalid")).toBeNull();
    expect(formatFileSizeBytes(157286400)).toBe("150.0 MB");

    const bundle = getProjectFixturesBundle("proj-1");
    expect(bundle.project?.id).toBe("proj-1");
    expect(bundle.asset?.metadata?.audioCodec).toBe("aac");
    expect(bundle.asset?.metadata?.bitrateKbps).toBe(4800);
    expect(bundle.clipCandidates.length).toBeGreaterThanOrEqual(3);
    expect(getProjectFixturesBundle("nonexistent").project).toBeUndefined();
  });
});
