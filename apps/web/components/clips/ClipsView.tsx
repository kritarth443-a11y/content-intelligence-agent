"use client";

import { useCallback, useEffect, useId, useMemo, useState } from "react";
import { useDevPreview } from "@/components/shell/DevPreviewContext";
import {
  Button,
  ButtonLink,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  Notification,
  SuccessBanner,
} from "@/components/ui";
import {
  ApiClientError,
  getClipRunStatus,
  getClipUsageSummary,
  listClipCandidates,
  listProjectVideos,
  listProjects,
  resetClipBoundaries,
  reviewClipCandidate,
  triggerClipDiscovery,
  updateClipBoundaries,
  type ApiClipCandidate,
  type ApiClipCandidateListResponse,
  type ApiClipReviewStatus,
  type ApiClipRunSummary,
  type ApiClipRunUsageSummary,
  type ApiProject,
  type ApiVideo,
} from "@/lib/api-client";
import { formatDurationMs, formatTimestampMs, parseTimestampToMs } from "@/lib/format";
import { CLIP_SIGNAL_KEYS, type ClipSignalKey } from "@/lib/types/domain";

const POLL_INTERVAL_MS = 2500;

interface SignalMetadataEntry {
  readonly label: string;
  readonly weightLabel: string;
  readonly description: string;
}

const SIGNAL_METADATA: Record<ClipSignalKey, SignalMetadataEntry> = {
  hook_strength: {
    label: "Hook Strength",
    weightLabel: "20%",
    description: "Evaluates whether the first few seconds present a clear point of interest or question.",
  },
  context_completeness: {
    label: "Context Completeness",
    weightLabel: "20%",
    description: "Checks whether the clip provides enough setup to be understood on its own.",
  },
  standalone_value: {
    label: "Standalone Value",
    weightLabel: "15%",
    description: "Assesses whether a viewer gets a complete insight without watching the full episode.",
  },
  information_density: {
    label: "Information Density",
    weightLabel: "15%",
    description: "Measures useful takeaways and clarity per second relative to conversational filler.",
  },
  storytelling_quality: {
    label: "Storytelling Quality",
    weightLabel: "10%",
    description: "Evaluates setup, progression, and payoff across the selected timestamp window.",
  },
  opening_and_ending_quality: {
    label: "Opening & Ending Quality",
    weightLabel: "10%",
    description: "Checks whether entry and exit lines land cleanly on natural sentence boundaries.",
  },
  duration_suitability: {
    label: "Duration Suitability",
    weightLabel: "10%",
    description: "Deterministic score measuring alignment with the creator's target min/max window.",
  },
};

const DURATION_PRESETS = [
  { id: "short", label: "Short (15–30s)", minSec: "15", maxSec: "30" },
  { id: "standard", label: "Standard (20–60s)", minSec: "20", maxSec: "60" },
  { id: "deep", label: "Deep Dive (45–90s)", minSec: "45", maxSec: "90" },
] as const;

const APPROVAL_BADGE_CLASSES: Record<ApiClipReviewStatus, string> = {
  approved: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  rejected: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  pending: "border-zinc-700 bg-zinc-800/80 text-zinc-300",
};

const APPROVAL_LABELS: Record<ApiClipReviewStatus, string> = {
  approved: "Approved",
  rejected: "Rejected",
  pending: "Pending Review",
};

const SOURCE_LABELS: Record<string, string> = {
  analysis_moment: "Phase 6 Key Moment",
  topic_segment: "Phase 6 Topic Segment",
  transcript_fallback: "Transcript Fallback",
};

interface BoundaryDraft {
  readonly startInput: string;
  readonly endInput: string;
  readonly snapToSegments: boolean;
}

function validateBoundaryDraft(
  draft: BoundaryDraft,
  maxDurationMs: number,
): {
  readonly startMs: number | null;
  readonly endMs: number | null;
  readonly startError: string | undefined;
  readonly endError: string | undefined;
  readonly rangeError: string | undefined;
} {
  const parsedStart = parseTimestampToMs(draft.startInput);
  const parsedEnd = parseTimestampToMs(draft.endInput);

  const startError =
    parsedStart === null ? "Enter start time as MM:SS, HH:MM:SS, or seconds." : undefined;
  const endError =
    parsedEnd === null ? "Enter end time as MM:SS, HH:MM:SS, or seconds." : undefined;

  let rangeError: string | undefined;
  if (parsedStart !== null && parsedEnd !== null) {
    if (parsedStart < 0) {
      rangeError = "Start timestamp cannot be negative.";
    } else if (parsedStart >= parsedEnd) {
      rangeError = "End timestamp must be strictly greater than start timestamp.";
    } else if (parsedEnd > maxDurationMs) {
      rangeError = `End timestamp cannot exceed source duration (${formatTimestampMs(maxDurationMs)}).`;
    }
  }

  return {
    startMs: parsedStart,
    endMs: parsedEnd,
    startError,
    endError,
    rangeError,
  };
}

function formatCostUsd(value: string | number | undefined): string {
  const numeric = typeof value === "number" ? value : Number(value ?? 0);
  if (!Number.isFinite(numeric)) {
    return "0.000000";
  }
  return numeric.toFixed(6);
}

export function ClipsView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const projectSelectId = useId();
  const videoSelectId = useId();
  const minDurationId = useId();
  const maxDurationId = useId();
  const maxCandidatesId = useId();
  const filterStatusId = useId();
  const minScoreFilterId = useId();
  const sortById = useId();

  const [projects, setProjects] = useState<ApiProject[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [videos, setVideos] = useState<ApiVideo[]>([]);
  const [selectedVideoId, setSelectedVideoId] = useState<string>("");

  const [isLoadingWorkspace, setIsLoadingWorkspace] = useState<boolean>(true);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState<number>(0);

  // Discovery controls
  const [minDurationSec, setMinDurationSec] = useState<string>("20");
  const [maxDurationSec, setMaxDurationSec] = useState<string>("60");
  const [maxCandidatesInput, setMaxCandidatesInput] = useState<string>("12");
  const [isTriggering, setIsTriggering] = useState<boolean>(false);

  // Filters & sort
  const [filterReviewStatus, setFilterReviewStatus] = useState<"" | ApiClipReviewStatus>("");
  const [includeSuppressed, setIncludeSuppressed] = useState<boolean>(false);
  const [minScoreFilter, setMinScoreFilter] = useState<string>("");
  const [sortBy, setSortBy] = useState<"rank_order" | "overall_score" | "start_ms">("rank_order");

  // Run & candidate data
  const [runSummary, setRunSummary] = useState<ApiClipRunSummary | null>(null);
  const [clipList, setClipList] = useState<ApiClipCandidateListResponse | null>(null);
  const [usageSummary, setUsageSummary] = useState<ApiClipRunUsageSummary | null>(null);
  const [isLoadingClips, setIsLoadingClips] = useState<boolean>(false);
  const [clipsError, setClipsError] = useState<string | null>(null);

  // Candidate interactive state
  const [boundaryDrafts, setBoundaryDrafts] = useState<Record<string, BoundaryDraft>>({});
  const [savingClipId, setSavingClipId] = useState<string | null>(null);
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const selectedProject = useMemo(
    () => projects.find((p) => p.id === selectedProjectId) ?? null,
    [projects, selectedProjectId],
  );

  const selectedVideo = useMemo(
    () => videos.find((v) => v.id === selectedVideoId) ?? null,
    [videos, selectedVideoId],
  );

  // Load projects initially
  useEffect(() => {
    const controller = new AbortController();
    let mounted = true;

    async function loadProjects() {
      setIsLoadingWorkspace(true);
      setWorkspaceError(null);
      try {
        const res = await listProjects(undefined, controller.signal);
        if (!mounted) {
          return;
        }
        setProjects(res.items);

        let initialProjectId = res.items[0]?.id ?? "";
        if (typeof window !== "undefined") {
          const paramProject = new URLSearchParams(window.location.search).get("project");
          if (paramProject && res.items.some((item) => item.id === paramProject)) {
            initialProjectId = paramProject;
          }
        }
        setSelectedProjectId(initialProjectId);
      } catch (err) {
        if (!mounted || (err instanceof Error && err.name === "AbortError")) {
          return;
        }
        setWorkspaceError(
          err instanceof Error ? err.message : "Failed to load projects from the backend API.",
        );
      } finally {
        if (mounted) {
          setIsLoadingWorkspace(false);
        }
      }
    }

    void loadProjects();
    return () => {
      mounted = false;
      controller.abort();
    };
  }, [reloadNonce]);

  // Load videos when project changes
  useEffect(() => {
    if (!selectedProjectId) {
      setVideos([]);
      setSelectedVideoId("");
      return;
    }

    const controller = new AbortController();
    let mounted = true;

    async function loadVideos() {
      try {
        const res = await listProjectVideos(selectedProjectId, controller.signal);
        if (!mounted) {
          return;
        }
        setVideos(res.items);

        let nextVideoId = res.items[0]?.id ?? "";
        if (typeof window !== "undefined") {
          const paramVideo = new URLSearchParams(window.location.search).get("video");
          if (paramVideo && res.items.some((item) => item.id === paramVideo)) {
            nextVideoId = paramVideo;
          }
        }
        setSelectedVideoId(nextVideoId);
      } catch (err) {
        if (!mounted || (err instanceof Error && err.name === "AbortError")) {
          return;
        }
        setWorkspaceError(
          err instanceof Error ? err.message : "Failed to load project videos from backend.",
        );
      }
    }

    void loadVideos();
    return () => {
      mounted = false;
      controller.abort();
    };
  }, [selectedProjectId]);

  const loadClipState = useCallback(
    async (videoId: string, signal?: AbortSignal) => {
      if (!videoId) {
        return;
      }
      setIsLoadingClips(true);
      setClipsError(null);
      try {
        const statusRes = await getClipRunStatus(videoId, undefined, signal);
        setRunSummary(statusRes);

        if (statusRes.status === "completed") {
          const parsedMinScore =
            minScoreFilter.trim() !== "" && Number.isFinite(Number(minScoreFilter))
              ? Number(minScoreFilter)
              : undefined;
          const [listRes, usageRes] = await Promise.all([
            listClipCandidates(
              videoId,
              {
                run_id: statusRes.clip_run_id,
                review_status: filterReviewStatus || undefined,
                include_suppressed: includeSuppressed,
                min_score: parsedMinScore,
                sort_by: sortBy,
              },
              signal,
            ),
            getClipUsageSummary(videoId, statusRes.clip_run_id, signal),
          ]);
          setClipList(listRes);
          setUsageSummary(usageRes);
        } else {
          setClipList(null);
          setUsageSummary(null);
        }
      } catch (err) {
        if (err instanceof Error && err.name === "AbortError") {
          return;
        }
        if (err instanceof ApiClientError && err.statusCode === 404) {
          setRunSummary(null);
          setClipList(null);
          setUsageSummary(null);
          return;
        }
        setClipsError(
          err instanceof Error ? err.message : "Unable to load clip discovery results.",
        );
      } finally {
        setIsLoadingClips(false);
      }
    },
    [filterReviewStatus, includeSuppressed, minScoreFilter, sortBy],
  );

  useEffect(() => {
    if (!selectedVideoId) {
      setRunSummary(null);
      setClipList(null);
      setUsageSummary(null);
      return;
    }
    const controller = new AbortController();
    void loadClipState(selectedVideoId, controller.signal);
    return () => controller.abort();
  }, [selectedVideoId, loadClipState]);

  // Poll while clip discovery is active
  const isRunActive =
    runSummary !== null &&
    (runSummary.status === "queued" ||
      runSummary.status === "processing" ||
      runSummary.status === "retrying");

  useEffect(() => {
    if (!selectedVideoId || !isRunActive) {
      return;
    }

    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const nextStatus = await getClipRunStatus(selectedVideoId);
          setRunSummary(nextStatus);
          if (nextStatus.status === "completed") {
            await loadClipState(selectedVideoId);
          }
        } catch {
          // Transient polling errors surface only on explicit refresh.
        }
      })();
    }, POLL_INTERVAL_MS);

    return () => {
      window.clearInterval(timer);
    };
  }, [selectedVideoId, isRunActive, loadClipState]);

  const maxDurationMs = useMemo(() => {
    if (selectedVideo?.metadata?.duration_ms && selectedVideo.metadata.duration_ms > 0) {
      return selectedVideo.metadata.duration_ms;
    }
    const items = clipList?.items ?? [];
    const maxClipEnd = items.reduce((acc, clip) => Math.max(acc, clip.end_ms), 0);
    return maxClipEnd > 0 ? maxClipEnd : 3600000;
  }, [selectedVideo, clipList]);

  const discoveryBoundsValidation = useMemo(() => {
    const minVal = Number(minDurationSec);
    const maxVal = Number(maxDurationSec);
    const candVal = Number(maxCandidatesInput);
    if (!Number.isFinite(minVal) || minVal < 5 || minVal > 180) {
      return "Minimum duration must be between 5 and 180 seconds.";
    }
    if (!Number.isFinite(maxVal) || maxVal < 5 || maxVal > 180) {
      return "Maximum duration must be between 5 and 180 seconds.";
    }
    if (maxVal < minVal) {
      return "Maximum clip duration must be greater than or equal to minimum duration.";
    }
    if (!Number.isInteger(candVal) || candVal < 1 || candVal > 50) {
      return "Max candidates must be an integer between 1 and 50.";
    }
    return null;
  }, [minDurationSec, maxDurationSec, maxCandidatesInput]);

  async function handleDiscoverClips() {
    if (!selectedVideoId || discoveryBoundsValidation) {
      return;
    }
    setIsTriggering(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const triggered = await triggerClipDiscovery(selectedVideoId, {
        target_min_duration_ms: Math.round(Number(minDurationSec) * 1000),
        target_max_duration_ms: Math.round(Number(maxDurationSec) * 1000),
        max_candidates: Number(maxCandidatesInput),
      });
      setBannerMessage(`Clip discovery job ${triggered.job_id} queued.`);
      await loadClipState(selectedVideoId);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to queue clip discovery job.",
      );
    } finally {
      setIsTriggering(false);
    }
  }

  function handleBoundaryInputChange(
    clip: ApiClipCandidate,
    field: "startInput" | "endInput",
    value: string,
  ) {
    setBoundaryDrafts((prev) => {
      const existing = prev[clip.id] ?? {
        startInput: formatTimestampMs(clip.start_ms),
        endInput: formatTimestampMs(clip.end_ms),
        snapToSegments: false,
      };
      return {
        ...prev,
        [clip.id]: {
          ...existing,
          [field]: value,
        },
      };
    });
  }

  function handleSnapToggle(clip: ApiClipCandidate, checked: boolean) {
    setBoundaryDrafts((prev) => {
      const existing = prev[clip.id] ?? {
        startInput: formatTimestampMs(clip.start_ms),
        endInput: formatTimestampMs(clip.end_ms),
        snapToSegments: false,
      };
      return {
        ...prev,
        [clip.id]: {
          ...existing,
          snapToSegments: checked,
        },
      };
    });
  }

  async function handleSaveBoundaries(
    clip: ApiClipCandidate,
    startMs: number,
    endMs: number,
    snapToSegments: boolean,
  ) {
    if (!selectedVideoId) {
      return;
    }
    setSavingClipId(clip.id);
    setActionError(null);
    setBannerMessage(null);
    try {
      const updated = await updateClipBoundaries(selectedVideoId, clip.id, {
        start_ms: startMs,
        end_ms: endMs,
        snap_to_segments: snapToSegments,
      });
      setClipList((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((item) => (item.id === updated.id ? updated : item)),
            }
          : prev,
      );
      setBoundaryDrafts((prev) => ({
        ...prev,
        [updated.id]: {
          startInput: formatTimestampMs(updated.start_ms),
          endInput: formatTimestampMs(updated.end_ms),
          snapToSegments,
        },
      }));
      setBannerMessage(
        `Updated clip boundaries for "${updated.title_hint}" (${formatDurationMs(updated.duration_ms)}, Overall ${updated.overall_score.toFixed(1)}/100).`,
      );
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to save updated clip boundaries.",
      );
    } finally {
      setSavingClipId(null);
    }
  }

  async function handleResetBoundaries(clip: ApiClipCandidate) {
    if (!selectedVideoId) {
      return;
    }
    setSavingClipId(clip.id);
    setActionError(null);
    setBannerMessage(null);
    try {
      const updated = await resetClipBoundaries(selectedVideoId, clip.id);
      setClipList((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((item) => (item.id === updated.id ? updated : item)),
            }
          : prev,
      );
      setBoundaryDrafts((prev) => ({
        ...prev,
        [updated.id]: {
          startInput: formatTimestampMs(updated.start_ms),
          endInput: formatTimestampMs(updated.end_ms),
          snapToSegments: false,
        },
      }));
      setBannerMessage(`Reset boundaries for "${updated.title_hint}" to original recommendation.`);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to reset clip boundaries.",
      );
    } finally {
      setSavingClipId(null);
    }
  }

  async function handleReviewDecision(
    clip: ApiClipCandidate,
    decision: ApiClipReviewStatus,
  ) {
    if (!selectedVideoId) {
      return;
    }
    setSavingClipId(clip.id);
    setActionError(null);
    setBannerMessage(null);
    try {
      const updated = await reviewClipCandidate(selectedVideoId, clip.id, { decision });
      setClipList((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((item) => (item.id === updated.id ? updated : item)),
            }
          : prev,
      );
      setBannerMessage(
        decision === "approved"
          ? `Clip approved: "${updated.title_hint}".`
          : decision === "rejected"
            ? `Clip rejected: "${updated.title_hint}".`
            : `Clip returned to pending review: "${updated.title_hint}".`,
      );
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to save creator clip review decision.",
      );
    } finally {
      setSavingClipId(null);
    }
  }

  const headerBlock = (
    <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Clip Intelligence
          </p>
          <span className="rounded-md border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 text-[11px] font-medium text-sky-300">
            Phase 7 Live API
          </span>
          {isRunActive ? (
            <span className="rounded-md border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-300">
              Live Polling
            </span>
          ) : null}
        </div>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">Clip Candidates</h1>
        <p className="mt-1 text-sm text-zinc-400">
          Ranked short-form clip candidates with 7 independent explainable scoring dimensions and
          timestamp boundary refinement.
        </p>
      </div>

      <div className="grid w-full gap-3 sm:grid-cols-2 lg:w-[32rem]">
        <div>
          <label htmlFor={projectSelectId} className="mb-1.5 block text-xs font-medium text-zinc-300">
            Project
          </label>
          <select
            id={projectSelectId}
            value={selectedProjectId}
            onChange={(event) => {
              setSelectedProjectId(event.target.value);
              setBannerMessage(null);
              setActionError(null);
              setBoundaryDrafts({});
            }}
            className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
          >
            {projects.length === 0 ? (
              <option value="">No projects available</option>
            ) : (
              projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.title}
                </option>
              ))
            )}
          </select>
        </div>

        <div>
          <label htmlFor={videoSelectId} className="mb-1.5 block text-xs font-medium text-zinc-300">
            Video
          </label>
          <select
            id={videoSelectId}
            value={selectedVideoId}
            onChange={(event) => {
              setSelectedVideoId(event.target.value);
              setBannerMessage(null);
              setActionError(null);
              setBoundaryDrafts({});
            }}
            disabled={videos.length === 0}
            className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950 disabled:opacity-50"
          >
            {videos.length === 0 ? (
              <option value="">No videos uploaded</option>
            ) : (
              videos.map((video) => (
                <option key={video.id} value={video.id}>
                  {video.original_filename}
                </option>
              ))
            )}
          </select>
        </div>
      </div>
    </div>
  );

  if (previewState === "loading") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <LoadingState
          variant="skeleton"
          rows={6}
          label="Loading ranked clip candidates and 7-dimension signal breakdowns..."
        />
      </div>
    );
  }

  if (previewState === "error") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <ErrorState
          title="Unable to load clip candidates"
          message="Simulated Phase 2 error state. Retry to restore interactive clip discovery workspace."
          onRetry={resetPreviewState}
          retryLabel="Restore View"
        />
      </div>
    );
  }

  if (previewState === "empty") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <EmptyState
          title="No clip candidates in empty preview mode"
          description="Switch preview mode back to Populated to discover clips, inspect 7-dimension explainable scores, and adjust boundaries."
          action={
            <Button type="button" variant="secondary" onClick={resetPreviewState}>
              Restore View
            </Button>
          }
        />
      </div>
    );
  }

  if (isLoadingWorkspace) {
    return (
      <div className="space-y-6">
        {headerBlock}
        <LoadingState variant="skeleton" rows={4} label="Loading projects and video catalog..." />
      </div>
    );
  }

  if (workspaceError) {
    return (
      <div className="space-y-6">
        {headerBlock}
        <ErrorState
          title="Unable to load workspace catalog"
          message={workspaceError}
          onRetry={() => setReloadNonce((n) => n + 1)}
          retryLabel="Retry"
        />
      </div>
    );
  }

  if (projects.length === 0 || !selectedVideoId) {
    return (
      <div className="space-y-6">
        {headerBlock}
        <EmptyState
          title={
            projects.length === 0
              ? "No projects found"
              : `No uploaded videos in ${selectedProject?.title ?? "this project"}`
          }
          description="Create a project and upload & transcribe a long-form video before discovering short-form clip candidates."
          action={
            <ButtonLink href="/upload" variant="primary">
              Upload Long-Form Video
            </ButtonLink>
          }
        />
      </div>
    );
  }

  const displayedClips = clipList?.items ?? [];

  return (
    <div className="space-y-6">
      {headerBlock}

      <Notification
        variant="info"
        title="Explainable Scoring & Scope Notice"
        message="Each clip shows 7 independent quality indicators — never a guaranteed viral prediction. Rendered MP4 clip export and vertical framing arrive in Phase 9, while social captions/hashtags belong to Phase 8."
      />

      {bannerMessage ? (
        <SuccessBanner
          message={bannerMessage}
          action={
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setBannerMessage(null)}
            >
              Dismiss
            </Button>
          }
        />
      ) : null}

      {actionError ? (
        <Notification variant="warning" title="Clip Action Error" message={actionError} />
      ) : null}

      {/* Discovery Configuration & Telemetry Card */}
      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <CardTitle>Discover Short-Form Clip Candidates</CardTitle>
              <CardDescription>
                Uses completed Phase 6 intelligence when available, or falls back to transcript
                thought-unit clustering cleanly.
              </CardDescription>
            </div>
            <div className="flex flex-wrap gap-2">
              {DURATION_PRESETS.map((preset) => (
                <Button
                  key={preset.id}
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    setMinDurationSec(preset.minSec);
                    setMaxDurationSec(preset.maxSec);
                  }}
                >
                  {preset.label}
                </Button>
              ))}
            </div>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-4">
            <Input
              id={minDurationId}
              label="Target Min Duration (s)"
              type="number"
              min={5}
              max={180}
              value={minDurationSec}
              onChange={(event) => setMinDurationSec(event.target.value)}
            />
            <Input
              id={maxDurationId}
              label="Target Max Duration (s)"
              type="number"
              min={5}
              max={180}
              value={maxDurationSec}
              onChange={(event) => setMaxDurationSec(event.target.value)}
            />
            <Input
              id={maxCandidatesId}
              label="Max Active Candidates"
              type="number"
              min={1}
              max={50}
              value={maxCandidatesInput}
              onChange={(event) => setMaxCandidatesInput(event.target.value)}
            />
            <div className="flex items-end">
              <Button
                type="button"
                variant="primary"
                className="w-full"
                loading={isTriggering}
                disabled={Boolean(discoveryBoundsValidation) || isRunActive}
                onClick={() => void handleDiscoverClips()}
              >
                {runSummary ? "Re-run Clip Discovery" : "Discover Clip Candidates"}
              </Button>
            </div>
          </div>

          {discoveryBoundsValidation ? (
            <p role="alert" className="text-xs font-medium text-rose-400">
              {discoveryBoundsValidation}
            </p>
          ) : null}

          {runSummary ? (
            <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 text-xs text-zinc-300">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-zinc-100">
                    Run Status: {(runSummary.status ?? "unknown").toUpperCase()}
                  </span>
                  <span className="rounded border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[11px]">
                    {runSummary.source_mode === "analysis_plus_transcript"
                      ? "Source: Phase 6 Analysis + Transcript"
                      : "Source: Transcript Fallback"}
                  </span>
                  <span className="rounded border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[11px]">
                    {runSummary.provider}/{runSummary.model}
                  </span>
                  {runSummary.job_stage ? (
                    <span className="text-zinc-400">
                      Stage: {runSummary.job_stage} ({runSummary.job_percent ?? 0}%)
                    </span>
                  ) : null}
                </div>
                {usageSummary ? (
                  <span className="font-mono text-[11px] text-zinc-400">
                    {usageSummary.total_input_tokens} in / {usageSummary.total_output_tokens} out · $
                    {formatCostUsd(usageSummary.total_estimated_cost_usd)} ({usageSummary.call_count}{" "}
                    calls)
                  </span>
                ) : null}
              </div>
              {(runSummary.warnings ?? []).length > 0 ? (
                <ul className="mt-2 list-disc space-y-1 pl-4 text-amber-300">
                  {(runSummary.warnings ?? []).map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              ) : null}
              {runSummary.error_message ? (
                <p role="alert" className="mt-2 text-rose-400">
                  {runSummary.error_message}
                </p>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* Filters Bar */}
      {runSummary && runSummary.status === "completed" ? (
        <Card>
          <CardContent className="pt-5">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label
                  htmlFor={filterStatusId}
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Review Decision Filter
                </label>
                <select
                  id={filterStatusId}
                  value={filterReviewStatus}
                  onChange={(e) =>
                    setFilterReviewStatus(e.target.value as "" | ApiClipReviewStatus)
                  }
                  className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                >
                  <option value="">All Decisions</option>
                  <option value="pending">Pending Review</option>
                  <option value="approved">Approved</option>
                  <option value="rejected">Rejected</option>
                </select>
              </div>

              <Input
                id={minScoreFilterId}
                label="Minimum Score Filter"
                type="number"
                min={0}
                max={100}
                placeholder="e.g. 70"
                value={minScoreFilter}
                onChange={(e) => setMinScoreFilter(e.target.value)}
              />

              <div>
                <label
                  htmlFor={sortById}
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Sort Candidates By
                </label>
                <select
                  id={sortById}
                  value={sortBy}
                  onChange={(e) =>
                    setSortBy(e.target.value as "rank_order" | "overall_score" | "start_ms")
                  }
                  className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                >
                  <option value="rank_order">Recommended Rank</option>
                  <option value="overall_score">Highest Score</option>
                  <option value="start_ms">Video Timeline Order</option>
                </select>
              </div>

              <div className="flex items-end">
                <label className="flex h-10 w-full cursor-pointer items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-3 text-xs text-zinc-200">
                  <input
                    type="checkbox"
                    checked={includeSuppressed}
                    onChange={(e) => setIncludeSuppressed(e.target.checked)}
                    className="h-4 w-4 rounded border-zinc-600 bg-zinc-900"
                  />
                  Show Suppressed Overlaps ({clipList?.total_suppressed ?? 0})
                </label>
              </div>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Candidate List States */}
      {clipsError ? (
        <ErrorState
          title="Unable to load clip candidates"
          message={clipsError}
          onRetry={() => void loadClipState(selectedVideoId)}
          retryLabel="Retry"
        />
      ) : isLoadingClips && !clipList ? (
        <LoadingState
          variant="skeleton"
          rows={4}
          label="Loading ranked clip candidates..."
        />
      ) : isRunActive ? (
        <LoadingState
          variant="spinner"
          label={`Discovering and scoring short-form clips (${runSummary?.job_stage ?? "queued"} · ${runSummary?.job_percent ?? 0}%)...`}
        />
      ) : !runSummary ? (
        <EmptyState
          title="No clip discovery run yet for this video"
          description="Set your target short-form duration window above and click Discover Clip Candidates once transcription is completed."
          action={
            <Button
              type="button"
              variant="primary"
              loading={isTriggering}
              disabled={Boolean(discoveryBoundsValidation)}
              onClick={() => void handleDiscoverClips()}
            >
              Discover Clip Candidates
            </Button>
          }
        />
      ) : displayedClips.length === 0 ? (
        <EmptyState
          title="No clip candidates match the current filters"
          description="Try clearing your score/decision filters, toggling suppressed overlaps, or re-running discovery with a wider duration range."
          action={
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setFilterReviewStatus("");
                setMinScoreFilter("");
                setIncludeSuppressed(false);
              }}
            >
              Clear Filters
            </Button>
          }
        />
      ) : (
        <div className="space-y-6">
          {displayedClips.map((clip) => {
            const draft = boundaryDrafts[clip.id] ?? {
              startInput: formatTimestampMs(clip.start_ms),
              endInput: formatTimestampMs(clip.end_ms),
              snapToSegments: false,
            };
            const validation = validateBoundaryDraft(draft, maxDurationMs);
            const hasValidRange =
              validation.startMs !== null &&
              validation.endMs !== null &&
              !validation.startError &&
              !validation.endError &&
              !validation.rangeError;
            const draftDurationMs = hasValidRange
              ? (validation.endMs as number) - (validation.startMs as number)
              : clip.duration_ms;

            const isSavingThis = savingClipId === clip.id;

            return (
              <Card key={clip.id} aria-labelledby={`clip-heading-${clip.id}`}>
                <CardHeader>
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex items-center rounded-md border border-sky-500/40 bg-sky-500/15 px-2.5 py-0.5 text-xs font-semibold text-sky-300">
                          Rank #{clip.rank_order}
                        </span>
                        <span className="inline-flex items-center rounded-md border border-zinc-700 bg-zinc-900 px-2.5 py-0.5 text-xs font-semibold text-zinc-100">
                          Overall {clip.overall_score.toFixed(1)}/100
                        </span>
                        <span className="inline-flex items-center rounded-md border border-zinc-800 bg-zinc-950 px-2.5 py-0.5 text-[11px] font-medium text-zinc-300">
                          {SOURCE_LABELS[clip.source_type] ?? clip.source_type}
                        </span>
                        <span
                          className={`inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-medium ${APPROVAL_BADGE_CLASSES[clip.review_status]}`}
                        >
                          {APPROVAL_LABELS[clip.review_status]}
                        </span>
                        {clip.is_suppressed ? (
                          <span className="inline-flex items-center rounded-md border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
                            Suppressed Duplicate
                          </span>
                        ) : null}
                        {clip.boundary_adjusted ? (
                          <span className="inline-flex items-center rounded-md border border-violet-500/40 bg-violet-500/15 px-2.5 py-0.5 text-[11px] font-medium text-violet-300">
                            Edited Bounds
                          </span>
                        ) : null}
                      </div>

                      <CardTitle id={`clip-heading-${clip.id}`}>{clip.title_hint}</CardTitle>
                      <CardDescription>
                        Window {formatTimestampMs(clip.start_ms)} – {formatTimestampMs(clip.end_ms)}{" "}
                        ({formatDurationMs(clip.duration_ms)}) · Preview only — rendered video
                        export arrives in Phase 9.
                      </CardDescription>
                    </div>

                    <div className="flex flex-wrap gap-2">
                      <Button
                        type="button"
                        variant={clip.review_status === "approved" ? "primary" : "secondary"}
                        size="sm"
                        aria-pressed={clip.review_status === "approved"}
                        disabled={isSavingThis}
                        onClick={() => void handleReviewDecision(clip, "approved")}
                      >
                        Approve
                      </Button>
                      <Button
                        type="button"
                        variant={clip.review_status === "rejected" ? "danger" : "secondary"}
                        size="sm"
                        aria-pressed={clip.review_status === "rejected"}
                        disabled={isSavingThis}
                        onClick={() => void handleReviewDecision(clip, "rejected")}
                      >
                        Reject
                      </Button>
                      {clip.review_status !== "pending" ? (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={isSavingThis}
                          onClick={() => void handleReviewDecision(clip, "pending")}
                        >
                          Reset Review
                        </Button>
                      ) : null}
                      {clip.review_status === "approved" ? (
                        <>
                          <ButtonLink
                            href={`/clips/${encodeURIComponent(clip.id)}/publishing?project=${encodeURIComponent(clip.project_id)}&video=${encodeURIComponent(clip.video_id)}`}
                            variant="primary"
                            size="sm"
                          >
                            Open Publishing Studio
                          </ButtonLink>
                          <ButtonLink
                            href={`/exports?project=${encodeURIComponent(clip.project_id)}&video=${encodeURIComponent(clip.video_id)}&clip=${encodeURIComponent(clip.id)}`}
                            variant="secondary"
                            size="sm"
                          >
                            Export Video
                          </ButtonLink>
                        </>
                      ) : (
                        <>
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled
                            title="Approve this clip candidate first to generate publishing copy"
                          >
                            Approve to Publish
                          </Button>
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled
                            title="Approve this clip candidate first to export video"
                          >
                            Approve to Export
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                </CardHeader>

                <CardContent className="space-y-6">
                  {clip.suppression_reason ? (
                    <div className="rounded-lg border border-amber-500/30 bg-amber-950/20 px-3 py-2 text-xs text-amber-200">
                      Suppression reason: {clip.suppression_reason}
                    </div>
                  ) : null}

                  {/* Hook & Transcript Excerpt */}
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-4 space-y-2">
                    <p className="text-xs font-semibold uppercase tracking-wide text-zinc-400">
                      Opening Hook & Transcript Excerpt
                    </p>
                    <p className="text-sm font-medium text-sky-200">
                      &ldquo;{clip.opening_hook_excerpt}&rdquo;
                    </p>
                    <p className="text-xs leading-relaxed text-zinc-300">{clip.transcript_excerpt}</p>
                  </div>

                  {/* Narrative Structure Markers */}
                  <div className="grid gap-2 sm:grid-cols-4">
                    <div className="rounded border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs">
                      <span className="text-zinc-400">Opening: </span>
                      <span className="font-mono text-zinc-200">
                        {formatTimestampMs(clip.structure_markers.opening_start_ms)}–
                        {formatTimestampMs(clip.structure_markers.opening_end_ms)}
                      </span>
                    </div>
                    <div className="rounded border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs">
                      <span className="text-zinc-400">Context: </span>
                      <span className="font-mono text-zinc-200">
                        {formatTimestampMs(clip.structure_markers.context_start_ms)}–
                        {formatTimestampMs(clip.structure_markers.context_end_ms)}
                      </span>
                    </div>
                    <div className="rounded border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs">
                      <span className="text-zinc-400">Main Point: </span>
                      <span className="font-mono text-zinc-200">
                        {formatTimestampMs(clip.structure_markers.main_point_start_ms)}–
                        {formatTimestampMs(clip.structure_markers.main_point_end_ms)}
                      </span>
                    </div>
                    <div className="rounded border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs">
                      <span className="text-zinc-400">Ending: </span>
                      <span className="font-mono text-zinc-200">
                        {formatTimestampMs(clip.structure_markers.ending_start_ms)}–
                        {formatTimestampMs(clip.structure_markers.ending_end_ms)}
                      </span>
                    </div>
                  </div>

                  {/* 7-Dimension Explainable Rubric */}
                  <div className="space-y-3">
                    <h3 className="text-sm font-semibold text-zinc-100">
                      7-Dimension Explainable Score Breakdown
                    </h3>
                    <div className="grid gap-3 md:grid-cols-2">
                      {CLIP_SIGNAL_KEYS.map((signalKey) => {
                        const meta = SIGNAL_METADATA[signalKey];
                        const value = clip.signals[signalKey];
                        const reason = clip.signals.score_reasoning?.[signalKey];
                        return (
                          <div
                            key={signalKey}
                            className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3"
                          >
                            <div className="flex items-center justify-between gap-2 text-sm">
                              <span className="font-medium text-zinc-100">
                                {meta.label}{" "}
                                <span className="text-[11px] font-normal text-zinc-500">
                                  ({meta.weightLabel})
                                </span>
                              </span>
                              <span className="font-semibold text-sky-300">
                                {Math.round(value)}/100
                              </span>
                            </div>
                            <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                              <div
                                className="h-full rounded-full bg-sky-400"
                                style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
                              />
                            </div>
                            <p className="mt-2 text-xs leading-relaxed text-zinc-400">
                              {reason || meta.description}
                            </p>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {/* Strengths, Weaknesses & Warnings */}
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-4">
                      <h4 className="text-xs font-semibold uppercase tracking-wide text-emerald-300">
                        Strengths
                      </h4>
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-zinc-300">
                        {clip.strengths.map((s) => (
                          <li key={s}>{s}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-4">
                      <h4 className="text-xs font-semibold uppercase tracking-wide text-amber-300">
                        Weaknesses & Caveats
                      </h4>
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-zinc-300">
                        {clip.weaknesses.map((w) => (
                          <li key={w}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  {clip.boundary_warnings.length > 0 || clip.overlap_warnings.length > 0 ? (
                    <div className="rounded-lg border border-amber-500/30 bg-amber-950/20 p-3 text-xs text-amber-200 space-y-1">
                      <p className="font-semibold">Boundary & Overlap Warnings</p>
                      <ul className="list-disc pl-4 space-y-1">
                        {clip.boundary_warnings.map((w) => (
                          <li key={`bw-${w}`}>{w}</li>
                        ))}
                        {clip.overlap_warnings.map((w) => (
                          <li key={`ov-${w}`}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {/* Interactive Boundary Editor */}
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="text-sm font-semibold text-zinc-100">
                          Interactive Boundary Adjustment
                        </h3>
                        <p className="text-xs text-zinc-400">
                          Persisted duration:{" "}
                          <span className="font-medium text-zinc-200">
                            {formatDurationMs(draftDurationMs)}
                          </span>{" "}
                          (originally {formatTimestampMs(clip.original_start_ms)} –{" "}
                          {formatTimestampMs(clip.original_end_ms)})
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          loading={isSavingThis}
                          disabled={!hasValidRange}
                          onClick={() => {
                            if (hasValidRange) {
                              void handleSaveBoundaries(
                                clip,
                                validation.startMs as number,
                                validation.endMs as number,
                                draft.snapToSegments,
                              );
                            }
                          }}
                        >
                          Save Boundaries
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          disabled={isSavingThis}
                          onClick={() => void handleResetBoundaries(clip)}
                        >
                          Reset Boundaries
                        </Button>
                      </div>
                    </div>

                    <div className="mt-4 grid gap-4 sm:grid-cols-3">
                      <Input
                        id={`start-${clip.id}`}
                        label="Start timestamp"
                        value={draft.startInput}
                        error={validation.startError}
                        onChange={(event) =>
                          handleBoundaryInputChange(clip, "startInput", event.target.value)
                        }
                        hint="Format: MM:SS, HH:MM:SS, or seconds"
                      />
                      <Input
                        id={`end-${clip.id}`}
                        label="End timestamp"
                        value={draft.endInput}
                        error={validation.endError}
                        onChange={(event) =>
                          handleBoundaryInputChange(clip, "endInput", event.target.value)
                        }
                        hint={`Max ${formatTimestampMs(maxDurationMs)}`}
                      />
                      <div className="flex items-center sm:pt-5">
                        <label className="flex cursor-pointer items-center gap-2 text-xs text-zinc-300">
                          <input
                            type="checkbox"
                            checked={draft.snapToSegments}
                            onChange={(event) => handleSnapToggle(clip, event.target.checked)}
                            className="h-4 w-4 rounded border-zinc-600 bg-zinc-900"
                          />
                          Snap to transcript segments
                        </label>
                      </div>
                    </div>

                    {validation.rangeError ? (
                      <p role="alert" className="mt-3 text-xs font-medium text-rose-400">
                        {validation.rangeError}
                      </p>
                    ) : null}
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
