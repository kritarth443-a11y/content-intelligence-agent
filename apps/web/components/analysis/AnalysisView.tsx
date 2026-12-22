"use client";

import { useCallback, useEffect, useId, useMemo, useState, type ReactNode } from "react";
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
  downloadTranscriptExport,
  getAnalysisUsage,
  getContentAnalysis,
  getVideoTranscript,
  listProjectVideos,
  listProjects,
  reviewAnalysisFinding,
  triggerContentAnalysis,
  triggerTranscription,
  type ApiContentAnalysisDetail,
  type ApiLLMUsageSummary,
  type ApiProject,
  type ApiTranscriptDetailResponse,
  type ApiVideo,
  type ReviewDecisionStatus,
  type TranscriptExportFormat,
} from "@/lib/api-client";
import { formatDurationMs, formatTimestampMs } from "@/lib/format";

const TRANSCRIPT_PAGE_LIMIT = 20;
const POLL_INTERVAL_MS = 2500;

function formatMomentCategoryLabel(raw: string): string {
  return raw
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function getMomentBadgeClasses(category: string): string {
  switch (category) {
    case "key_insight":
    case "insight":
      return "border-sky-500/40 bg-sky-500/15 text-sky-300";
    case "strong_argument":
    case "turning_point":
      return "border-amber-500/40 bg-amber-500/15 text-amber-300";
    case "example":
    case "explanation":
    case "demonstration":
      return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
    default:
      return "border-violet-500/40 bg-violet-500/15 text-violet-300";
  }
}

function getReviewBadgeClasses(decision: ReviewDecisionStatus): string {
  switch (decision) {
    case "approved":
      return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
    case "dismissed":
      return "border-zinc-700 bg-zinc-800/80 text-zinc-300";
    default:
      return "border-amber-500/40 bg-amber-500/15 text-amber-300";
  }
}

/**
 * Safely highlights matched substrings using pure React JSX spans (never dangerouslySetInnerHTML)
 * so untrusted spoken words or LLM excerpts can never execute injected HTML/script tags.
 */
function renderHighlightedText(
  text: string,
  query: string,
): { nodes: ReactNode; matchCount: number } {
  const trimmed = query.trim();
  if (!trimmed) {
    return { nodes: text, matchCount: 0 };
  }

  const lowerText = text.toLowerCase();
  const lowerQuery = trimmed.toLowerCase();
  const parts: ReactNode[] = [];
  let cursor = 0;
  let matchCount = 0;

  while (cursor < text.length) {
    const matchIndex = lowerText.indexOf(lowerQuery, cursor);
    if (matchIndex === -1) {
      parts.push(text.slice(cursor));
      break;
    }

    if (matchIndex > cursor) {
      parts.push(text.slice(cursor, matchIndex));
    }

    const matchedSlice = text.slice(matchIndex, matchIndex + trimmed.length);
    parts.push(
      <mark
        key={`${matchIndex}-${matchCount}`}
        className="rounded bg-amber-400/30 px-0.5 text-amber-100 ring-1 ring-amber-400/50"
      >
        {matchedSlice}
      </mark>,
    );
    matchCount += 1;
    cursor = matchIndex + trimmed.length;
  }

  return { nodes: parts, matchCount };
}

async function copyTextToClipboard(text: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below
    }
  }

  if (typeof document !== "undefined" && typeof document.execCommand === "function") {
    try {
      const textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.setAttribute("readonly", "");
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      textarea.select();
      const copied = document.execCommand("copy");
      document.body.removeChild(textarea);
      return copied;
    } catch {
      return false;
    }
  }

  return false;
}

function triggerBrowserFileDownload(content: string, filename: string, contentType: string): void {
  if (typeof document === "undefined" || typeof URL === "undefined" || !URL.createObjectURL) {
    return;
  }
  const blob = new Blob([content], { type: contentType });
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(objectUrl);
}

function formatUsdCost(raw: string | number): string {
  const num = typeof raw === "number" ? raw : Number(raw);
  if (!Number.isFinite(num)) {
    return "$0.0000";
  }
  return `$${num.toFixed(6)}`;
}

export function AnalysisView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const projectSelectId = useId();
  const videoSelectId = useId();

  // Live project/video selectors
  const [apiProjects, setApiProjects] = useState<ReadonlyArray<ApiProject>>([]);
  const [projectsStatus, setProjectsStatus] = useState<"loading" | "ready" | "error">("loading");
  const [projectsError, setProjectsError] = useState<string | null>(null);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");

  const [videos, setVideos] = useState<ReadonlyArray<ApiVideo>>([]);
  const [selectedVideoId, setSelectedVideoId] = useState<string>("");
  const [videosLoading, setVideosLoading] = useState(false);

  // Live Phase 5 transcript state
  const [transcript, setTranscript] = useState<ApiTranscriptDetailResponse | null>(null);
  const [transcriptState, setTranscriptState] = useState<
    "idle" | "loading" | "ready" | "not_found" | "error"
  >("idle");
  const [transcriptError, setTranscriptError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [offset, setOffset] = useState<number>(0);
  const [isTriggeringTranscript, setIsTriggeringTranscript] = useState(false);
  const [isExporting, setIsExporting] = useState<TranscriptExportFormat | null>(null);

  // Live Phase 6 Content Intelligence state
  const [analysis, setAnalysis] = useState<ApiContentAnalysisDetail | null>(null);
  const [analysisState, setAnalysisState] = useState<
    "idle" | "loading" | "ready" | "not_found" | "error"
  >("idle");
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [usageSummary, setUsageSummary] = useState<ApiLLMUsageSummary | null>(null);
  const [isTriggeringAnalysis, setIsTriggeringAnalysis] = useState(false);
  const [reviewingFindingId, setReviewingFindingId] = useState<string | null>(null);

  // Interactive citation focus bridging Phase 6 findings <-> Phase 5 transcript viewer
  const [activeTimestampMs, setActiveTimestampMs] = useState<number | null>(null);
  const [highlightedSegmentIds, setHighlightedSegmentIds] = useState<ReadonlyArray<string>>([]);

  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const paramProject = new URLSearchParams(window.location.search).get("project");
    if (paramProject) {
      setSelectedProjectId(paramProject);
    }
  }, []);

  const loadProjects = useCallback(async (signal?: AbortSignal) => {
    setProjectsStatus("loading");
    setProjectsError(null);
    try {
      const response = await listProjects(undefined, signal);
      setApiProjects(response.items);
      setSelectedProjectId((prev) => {
        if (prev && response.items.some((item) => item.id === prev)) {
          return prev;
        }
        return response.items[0]?.id ?? "";
      });
      setProjectsStatus("ready");
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") {
        return;
      }
      setProjectsError(
        err instanceof Error
          ? err.message
          : "Unable to connect to the backend projects API for analysis.",
      );
      setProjectsStatus("error");
    }
  }, []);

  useEffect(() => {
    if (previewState !== "populated") {
      return;
    }
    const controller = new AbortController();
    void loadProjects(controller.signal);
    return () => controller.abort();
  }, [loadProjects, previewState]);

  useEffect(() => {
    if (previewState !== "populated" || projectsStatus !== "ready" || !selectedProjectId) {
      setVideos([]);
      setSelectedVideoId("");
      return;
    }

    const controller = new AbortController();
    setVideosLoading(true);
    setTranscript(null);
    setTranscriptState("idle");
    setAnalysis(null);
    setAnalysisState("idle");
    setUsageSummary(null);

    void listProjectVideos(selectedProjectId, controller.signal)
      .then((res) => {
        setVideos(res.items);
        setSelectedVideoId((prev) => {
          if (prev && res.items.some((v) => v.id === prev)) {
            return prev;
          }
          return res.items[0]?.id ?? "";
        });
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") {
          return;
        }
        setVideos([]);
        setSelectedVideoId("");
      })
      .finally(() => {
        setVideosLoading(false);
      });

    return () => controller.abort();
  }, [previewState, projectsStatus, selectedProjectId]);

  const fetchTranscript = useCallback(
    async (options?: { readonly silent?: boolean; readonly signal?: AbortSignal }) => {
      if (!selectedVideoId) {
        return;
      }
      if (!options?.silent) {
        setTranscriptState("loading");
        setTranscriptError(null);
      }

      try {
        const res = await getVideoTranscript(
          selectedVideoId,
          {
            q: searchQuery.trim() || undefined,
            offset,
            limit: TRANSCRIPT_PAGE_LIMIT,
          },
          options?.signal,
        );
        setTranscript(res);
        setTranscriptError(null);
        setTranscriptState("ready");
      } catch (err) {
        if (err instanceof Error && err.name === "AbortError") {
          return;
        }
        if (err instanceof ApiClientError && err.statusCode === 404) {
          setTranscript(null);
          setTranscriptState("not_found");
          return;
        }
        if (!options?.silent) {
          setTranscriptError(
            err instanceof Error ? err.message : "Failed to load transcript from backend API.",
          );
          setTranscriptState("error");
        }
      }
    },
    [offset, searchQuery, selectedVideoId],
  );

  const fetchIntelligence = useCallback(
    async (options?: { readonly silent?: boolean; readonly signal?: AbortSignal }) => {
      if (!selectedVideoId) {
        return;
      }
      if (!options?.silent) {
        setAnalysisState("loading");
        setAnalysisError(null);
      }

      try {
        const detail = await getContentAnalysis(selectedVideoId, options?.signal);
        setAnalysis(detail);
        setAnalysisError(null);
        setAnalysisState("ready");

        if (detail.status === "completed" || detail.status === "failed") {
          try {
            const usage = await getAnalysisUsage(selectedVideoId, options?.signal);
            setUsageSummary(usage);
          } catch {
            // Usage summary is optional telemetry; do not break primary insights view
          }
        }
      } catch (err) {
        if (err instanceof Error && err.name === "AbortError") {
          return;
        }
        if (err instanceof ApiClientError && err.statusCode === 404) {
          setAnalysis(null);
          setUsageSummary(null);
          setAnalysisState("not_found");
          return;
        }
        if (!options?.silent) {
          setAnalysisError(
            err instanceof Error ? err.message : "Failed to fetch content intelligence analysis.",
          );
          setAnalysisState("error");
        }
      }
    },
    [selectedVideoId],
  );

  useEffect(() => {
    if (previewState !== "populated" || !selectedVideoId) {
      return;
    }
    const controller = new AbortController();
    void fetchTranscript({ signal: controller.signal });
    return () => controller.abort();
  }, [fetchTranscript, previewState, selectedVideoId]);

  useEffect(() => {
    if (previewState !== "populated" || !selectedVideoId) {
      return;
    }
    const controller = new AbortController();
    void fetchIntelligence({ signal: controller.signal });
    return () => controller.abort();
  }, [fetchIntelligence, previewState, selectedVideoId]);

  const isTranscriptPolling =
    previewState === "populated" &&
    transcriptState === "ready" &&
    transcript !== null &&
    (transcript.status === "queued" || transcript.status === "processing");

  useEffect(() => {
    if (!isTranscriptPolling) {
      return;
    }
    let cancelled = false;
    const pollController = new AbortController();
    const timer = window.setInterval(() => {
      if (!cancelled) {
        void fetchTranscript({ silent: true, signal: pollController.signal });
      }
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
      pollController.abort();
    };
  }, [fetchTranscript, isTranscriptPolling]);

  const isAnalysisPolling =
    previewState === "populated" &&
    analysisState === "ready" &&
    analysis !== null &&
    (analysis.status === "queued" ||
      analysis.status === "processing" ||
      analysis.status === "retrying");

  useEffect(() => {
    if (!isAnalysisPolling) {
      return;
    }
    let cancelled = false;
    const pollController = new AbortController();
    const timer = window.setInterval(() => {
      if (!cancelled) {
        void fetchIntelligence({ silent: true, signal: pollController.signal });
      }
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
      pollController.abort();
    };
  }, [fetchIntelligence, isAnalysisPolling]);

  const selectedApiProject = useMemo(
    () => apiProjects.find((p) => p.id === selectedProjectId) ?? null,
    [apiProjects, selectedProjectId],
  );
  const selectedVideo = useMemo(
    () => videos.find((v) => v.id === selectedVideoId) ?? null,
    [videos, selectedVideoId],
  );

  const selectedHasMissingAudio =
    selectedVideo !== null &&
    (selectedVideo.missing_audio === true || selectedVideo.metadata.has_audio === false);

  const transcriptReadyForAnalysis =
    transcript !== null && transcript.status === "completed" && transcript.segment_count > 0;

  const trimmedQuery = searchQuery.trim();
  const renderedSegments = useMemo(() => {
    const items = transcript?.segments ?? [];
    if (!trimmedQuery) {
      return items.map((segment) => ({
        segment,
        highlighted: segment.text as ReactNode,
        matches: 0,
      }));
    }
    return items.map((segment) => {
      const { nodes, matchCount } = renderHighlightedText(segment.text, trimmedQuery);
      return {
        segment,
        highlighted: nodes,
        matches: matchCount,
      };
    });
  }, [transcript, trimmedQuery]);

  const totalMatches = useMemo(
    () => renderedSegments.reduce((sum, item) => sum + item.matches, 0),
    [renderedSegments],
  );

  async function handleStartTranscription() {
    if (!selectedVideoId || isTriggeringTranscript) {
      return;
    }
    setIsTriggeringTranscript(true);
    setActionNotice(null);
    setActionSuccess(null);
    try {
      const res = await triggerTranscription(selectedVideoId);
      setActionSuccess(
        res.already_active
          ? `Transcription already active (job ${res.job_id}).`
          : `Transcription job ${res.job_id} queued.`,
      );
      setOffset(0);
      await fetchTranscript();
    } catch (err) {
      setActionNotice(err instanceof Error ? err.message : "Failed to trigger transcription job.");
    } finally {
      setIsTriggeringTranscript(false);
    }
  }

  async function handleStartAnalysis(forceRerun = false) {
    if (!selectedVideoId || isTriggeringAnalysis) {
      return;
    }
    setIsTriggeringAnalysis(true);
    setActionNotice(null);
    setActionSuccess(null);
    try {
      const res = await triggerContentAnalysis(selectedVideoId, { force_rerun: forceRerun });
      setActionSuccess(
        res.already_active
          ? `Content intelligence already running (job ${res.job_id}).`
          : `Content intelligence job ${res.job_id} queued.`,
      );
      await fetchIntelligence();
    } catch (err) {
      setActionNotice(
        err instanceof Error ? err.message : "Failed to trigger content intelligence analysis.",
      );
    } finally {
      setIsTriggeringAnalysis(false);
    }
  }

  async function handleReviewFinding(findingId: string, decision: ReviewDecisionStatus) {
    if (!selectedVideoId || reviewingFindingId !== null) {
      return;
    }
    setReviewingFindingId(findingId);
    setActionNotice(null);
    try {
      const updated = await reviewAnalysisFinding(selectedVideoId, findingId, { decision });
      setAnalysis((prev) =>
        prev
          ? {
              ...prev,
              human_review_state: {
                ...prev.human_review_state,
                [findingId]: {
                  decision: updated.decision,
                  note: updated.note,
                  updated_at: updated.updated_at,
                },
              },
            }
          : prev,
      );
      setActionSuccess(`Saved review decision "${updated.decision}" for finding ${findingId}.`);
    } catch (err) {
      setActionNotice(
        err instanceof Error ? err.message : `Unable to save review decision for ${findingId}.`,
      );
    } finally {
      setReviewingFindingId(null);
    }
  }

  async function handleCopyTranscript() {
    setActionNotice(null);
    const items = transcript?.segments ?? [];
    if (items.length === 0) {
      setActionNotice("No transcript segments loaded to copy.");
      return;
    }
    const formatted = items
      .map(
        (segment) =>
          `[${formatTimestampMs(segment.start_ms)} - ${formatTimestampMs(segment.end_ms)}] ${
            segment.speaker_label ?? "speaker"
          }: ${segment.text}`,
      )
      .join("\n");

    const copied = await copyTextToClipboard(formatted);
    if (copied) {
      setActionSuccess("Transcript copied to clipboard.");
    } else {
      setActionSuccess(null);
      setActionNotice("Clipboard copy is unavailable in this browser context.");
    }
  }

  async function handleExport(format: TranscriptExportFormat) {
    if (!selectedVideoId || isExporting) {
      return;
    }
    setIsExporting(format);
    setActionNotice(null);
    try {
      const exported = await downloadTranscriptExport(selectedVideoId, format);
      triggerBrowserFileDownload(exported.content, exported.filename, exported.contentType);
      setActionSuccess(`Exported transcript as ${exported.filename}.`);
    } catch (err) {
      setActionNotice(
        err instanceof Error
          ? err.message
          : `Failed to export transcript as ${format.toUpperCase()}.`,
      );
    } finally {
      setIsExporting(null);
    }
  }

  async function handleJumpTimestamp(startMs: number, citedSegmentIds: ReadonlyArray<string> = []) {
    setActiveTimestampMs(startMs);
    setHighlightedSegmentIds(citedSegmentIds);
    const label = formatTimestampMs(startMs);
    const copied = await copyTextToClipboard(label);
    if (copied) {
      setActionSuccess(`Selected timestamp ${label} (${startMs} ms) — copied to clipboard.`);
    } else {
      setActionSuccess(`Selected timestamp ${label} (${startMs} ms).`);
    }
  }

  const headerBlock = (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Transcript &amp; Content Intelligence
          </p>
          <span className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
            Phase 5 &amp; 6 Live API
          </span>
        </div>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">
          Content Analysis
        </h1>
        <p className="mt-1 text-sm text-zinc-400">
          Timestamped speech transcripts, grounded topic analysis, context-preserving candidate
          review, and LLM usage transparency.
        </p>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <div className="w-full sm:w-64">
          <label
            htmlFor={projectSelectId}
            className="mb-1.5 block text-xs font-medium text-zinc-300"
          >
            Project
          </label>
          <select
            id={projectSelectId}
            value={selectedProjectId}
            disabled={projectsStatus !== "ready" || apiProjects.length === 0}
            onChange={(event) => {
              setSelectedProjectId(event.target.value);
              setOffset(0);
              setSearchQuery("");
              setActiveTimestampMs(null);
              setHighlightedSegmentIds([]);
              setActionSuccess(null);
              setActionNotice(null);
            }}
            className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950 disabled:opacity-60"
          >
            {apiProjects.length === 0 ? (
              <option value="">
                {projectsStatus === "loading" ? "Loading projects..." : "No backend projects"}
              </option>
            ) : (
              apiProjects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.title}
                </option>
              ))
            )}
          </select>
        </div>

        {videos.length > 0 ? (
          <div className="w-full sm:w-56">
            <label
              htmlFor={videoSelectId}
              className="mb-1.5 block text-xs font-medium text-zinc-300"
            >
              Source Video
            </label>
            <select
              id={videoSelectId}
              value={selectedVideoId}
              onChange={(event) => {
                setSelectedVideoId(event.target.value);
                setOffset(0);
                setSearchQuery("");
                setActiveTimestampMs(null);
                setHighlightedSegmentIds([]);
                setActionSuccess(null);
                setActionNotice(null);
              }}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
            >
              {videos.map((video) => (
                <option key={video.id} value={video.id}>
                  {video.original_filename}
                </option>
              ))}
            </select>
          </div>
        ) : null}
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
          label="Loading transcript segments and content intelligence workspace..."
        />
      </div>
    );
  }

  if (previewState === "error") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <ErrorState
          title="Unable to load content analysis"
          message="Simulated Phase 2 error state. Retry to restore analysis workspace."
          onRetry={resetPreviewState}
          retryLabel="Restore Preview"
        />
      </div>
    );
  }

  if (previewState === "empty") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <EmptyState
          title="No analysis data in empty preview mode"
          description="Switch preview mode back to Populated to review live transcripts and content intelligence."
          action={
            <Button type="button" variant="secondary" onClick={resetPreviewState}>
              Restore Analysis View
            </Button>
          }
        />
      </div>
    );
  }

  const totalSegments = transcript?.total_segments ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalSegments / TRANSCRIPT_PAGE_LIMIT));
  const currentPage = Math.floor(offset / TRANSCRIPT_PAGE_LIMIT) + 1;

  return (
    <div className="space-y-6">
      {headerBlock}

      {actionSuccess ? (
        <SuccessBanner message={actionSuccess} onDismiss={() => setActionSuccess(null)} />
      ) : null}

      {actionNotice ? (
        <Notification
          variant="info"
          message={actionNotice}
          onDismiss={() => setActionNotice(null)}
        />
      ) : null}

      {/* Phase 6 Live Content Intelligence Section */}
      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle as="h2">Content Intelligence</CardTitle>
                {analysis ? (
                  <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-sky-300">
                    {analysis.status}
                  </span>
                ) : null}
                {isAnalysisPolling ? (
                  <span className="text-xs font-medium text-sky-300">Live Polling…</span>
                ) : null}
              </div>
              <CardDescription>
                Topics, key moments, repeated themes, and context-preserving candidate review backed
                by Phase 6 APIs.
              </CardDescription>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {transcriptReadyForAnalysis ? (
                <Button
                  type="button"
                  variant={analysisState === "not_found" ? "primary" : "secondary"}
                  size="sm"
                  disabled={isTriggeringAnalysis || isAnalysisPolling}
                  onClick={() => void handleStartAnalysis(analysis !== null)}
                >
                  {isTriggeringAnalysis
                    ? "Queueing Analysis..."
                    : analysis
                      ? "Re-run Analysis"
                      : "Generate Content Intelligence"}
                </Button>
              ) : null}
              <ButtonLink
                href={`/clips?project=${encodeURIComponent(selectedProjectId || "proj-1")}`}
                variant="secondary"
                size="sm"
              >
                Review Clip Candidates (Phase 7 Preview)
              </ButtonLink>
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-6">
          {projectsStatus === "loading" || videosLoading ? (
            <LoadingState
              variant="skeleton"
              rows={3}
              label="Loading workspace projects for intelligence analysis..."
            />
          ) : projectsStatus === "error" ? (
            <ErrorState
              title="Backend projects API unreachable"
              message={projectsError ?? "Could not reach FastAPI projects endpoint."}
              onRetry={() => void loadProjects()}
              retryLabel="Retry API Connection"
            />
          ) : !selectedVideo ? (
            <EmptyState
              title="Select or upload a video"
              description="Upload a video and generate a completed speech transcript before running Content Intelligence."
              action={
                <ButtonLink href="/upload" variant="primary" size="sm">
                  Upload Video
                </ButtonLink>
              }
            />
          ) : analysisState === "loading" ? (
            <LoadingState
              variant="skeleton"
              rows={4}
              label="Loading content intelligence insights..."
            />
          ) : analysisState === "error" ? (
            <ErrorState
              title="Unable to load content intelligence"
              message={analysisError ?? "Failed loading analysis from backend API."}
              onRetry={() => void fetchIntelligence()}
              retryLabel="Retry"
            />
          ) : analysisState === "not_found" ? (
            <EmptyState
              title="No content intelligence analysis generated yet"
              description={
                transcriptReadyForAnalysis
                  ? "Generate structured topics, key moments, repetition checks, and context-preserving trim candidates."
                  : "Complete speech transcription below before generating Phase 6 content intelligence."
              }
              action={
                transcriptReadyForAnalysis ? (
                  <Button
                    type="button"
                    variant="primary"
                    disabled={isTriggeringAnalysis}
                    onClick={() => void handleStartAnalysis(false)}
                  >
                    {isTriggeringAnalysis
                      ? "Queueing Analysis..."
                      : "Generate Content Intelligence"}
                  </Button>
                ) : undefined
              }
            />
          ) : analysis &&
            (analysis.status === "queued" ||
              analysis.status === "processing" ||
              analysis.status === "retrying") ? (
            <div className="space-y-4">
              <Notification
                variant="info"
                title={`Content intelligence ${analysis.status}`}
                message="Chunking transcript, extracting grounded insights, and validating citations. This view refreshes automatically."
              />
              <LoadingState variant="spinner" label="Analyzing transcript content..." />
            </div>
          ) : analysis && (analysis.status === "failed" || analysis.status === "cancelled") ? (
            <ErrorState
              title="Content intelligence job failed"
              message={
                analysis.error_message ??
                `Analysis ended with status "${analysis.status}" (${analysis.error_code ?? "unknown"}).`
              }
              onRetry={() => void handleStartAnalysis(true)}
              retryLabel={isTriggeringAnalysis ? "Retrying..." : "Retry Analysis"}
            />
          ) : analysis ? (
            <div className="space-y-6">
              {/* Model, Prompt Version, Grounding Warnings & Usage Cost Transparency Header */}
              <div className="space-y-2 rounded-lg border border-zinc-800 bg-zinc-950/70 p-3.5 text-xs text-zinc-300">
                <div className="flex flex-wrap items-center gap-3">
                  <span>
                    Provider:{" "}
                    <strong className="font-mono text-zinc-100">
                      {analysis.provider}/{analysis.model}
                    </strong>
                  </span>
                  <span>
                    Prompt / Schema:{" "}
                    <strong className="font-mono text-zinc-100">
                      {analysis.prompt_version} / {analysis.schema_version}
                    </strong>
                  </span>
                  {analysis.overall_confidence !== null ? (
                    <span>
                      Confidence:{" "}
                      <strong className="font-mono text-zinc-100">
                        {Math.round(analysis.overall_confidence * 100)}%
                      </strong>
                    </span>
                  ) : null}
                  {usageSummary ? (
                    <span>
                      Usage:{" "}
                      <strong className="font-mono text-zinc-100">
                        {usageSummary.total_input_tokens} in / {usageSummary.total_output_tokens}{" "}
                        out · {formatUsdCost(usageSummary.total_estimated_cost_usd)} (
                        {usageSummary.call_count} calls)
                      </strong>
                    </span>
                  ) : null}
                </div>

                {analysis.uncertainty_notes.length > 0 ? (
                  <p className="text-zinc-400">
                    Uncertainty notes: {analysis.uncertainty_notes.join(" | ")}
                  </p>
                ) : null}

                {analysis.validation_warnings.length > 0 ? (
                  <p className="text-amber-300">
                    Validation warnings: {analysis.validation_warnings.join(", ")}
                  </p>
                ) : null}
              </div>

              {/* Overall Summary */}
              <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
                <h3 className="text-sm font-semibold text-zinc-100">Overall Summary</h3>
                <p className="mt-2 text-sm leading-relaxed text-zinc-200">
                  {analysis.overall_summary || "No summary generated."}
                </p>
              </div>

              {/* Main Topics & Key Moments */}
              <div className="grid gap-6 lg:grid-cols-2">
                <div className="space-y-3">
                  <h3 className="text-sm font-semibold text-zinc-100">
                    Main Topics &amp; Subtopics
                  </h3>
                  {analysis.topics.length > 0 ? (
                    <ul className="space-y-3">
                      {analysis.topics.map((topic) => (
                        <li
                          key={topic.id}
                          className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <h4 className="text-sm font-semibold text-zinc-100">{topic.title}</h4>
                            <button
                              type="button"
                              onClick={() =>
                                void handleJumpTimestamp(
                                  topic.evidence.start_ms,
                                  topic.evidence.segment_ids,
                                )
                              }
                              aria-label={`Jump to topic ${topic.title} at ${formatTimestampMs(topic.evidence.start_ms)}`}
                              className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 font-mono text-xs text-sky-300 hover:bg-sky-500/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                            >
                              {formatTimestampMs(topic.evidence.start_ms)} –{" "}
                              {formatTimestampMs(topic.evidence.end_ms)}
                            </button>
                          </div>
                          <div className="mt-1.5 flex flex-wrap gap-1.5">
                            {topic.is_topic_shift ? (
                              <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-[11px] font-medium text-sky-300">
                                Topic Shift
                              </span>
                            ) : null}
                            {topic.is_repeated_theme ? (
                              <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-300">
                                Repeated Theme
                              </span>
                            ) : null}
                          </div>
                          <p className="mt-2 text-xs text-zinc-300">{topic.discussion_summary}</p>
                          <p className="mt-1.5 font-mono text-[11px] text-zinc-400">
                            Evidence: &ldquo;{topic.evidence.verbatim_excerpt}&rdquo;
                          </p>
                          {topic.subtopics.length > 0 ? (
                            <div className="mt-2 flex flex-wrap gap-1.5">
                              {topic.subtopics.map((subtopic) => (
                                <span
                                  key={subtopic}
                                  className="rounded-full border border-zinc-700 bg-zinc-900 px-2.5 py-0.5 text-[11px] text-zinc-300"
                                >
                                  {subtopic}
                                </span>
                              ))}
                            </div>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-zinc-400">No topic segments extracted.</p>
                  )}
                </div>

                <div className="space-y-3">
                  <h3 className="text-sm font-semibold text-zinc-100">Key Moments</h3>
                  {analysis.key_moments.length > 0 ? (
                    <ul className="space-y-3">
                      {analysis.key_moments.map((moment) => (
                        <li
                          key={moment.id}
                          className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <button
                                type="button"
                                onClick={() =>
                                  void handleJumpTimestamp(
                                    moment.evidence.start_ms,
                                    moment.evidence.segment_ids,
                                  )
                                }
                                aria-label={`Jump to moment ${moment.title} at ${formatTimestampMs(moment.evidence.start_ms)}`}
                                className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 font-mono text-xs text-sky-300 hover:bg-sky-500/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                              >
                                {formatTimestampMs(moment.evidence.start_ms)}
                              </button>
                              <span
                                className={[
                                  "rounded-full border px-2 py-0.5 text-[11px] font-semibold",
                                  getMomentBadgeClasses(moment.category),
                                ].join(" ")}
                              >
                                {formatMomentCategoryLabel(moment.category)}
                              </span>
                            </div>
                            <span className="font-mono text-[11px] text-zinc-400">
                              {Math.round(moment.confidence * 100)}% conf
                            </span>
                          </div>
                          <h4 className="mt-2 text-sm font-semibold text-zinc-100">
                            {moment.title}
                          </h4>
                          <p className="mt-1 text-xs text-zinc-300">{moment.why_it_matters}</p>
                          <p className="mt-1.5 font-mono text-[11px] text-zinc-400">
                            Evidence: &ldquo;{moment.evidence.verbatim_excerpt}&rdquo;
                          </p>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-zinc-400">No key moments identified.</p>
                  )}
                </div>
              </div>

              {/* Repeated Sections & Potentially Unnecessary Candidates (Mandatory Human Review) */}
              <div className="space-y-4">
                <h3 className="text-sm font-semibold text-zinc-100">
                  Repeated &amp; Potentially Unnecessary Sections (Human Review Required)
                </h3>

                {analysis.repeated_sections.length === 0 &&
                analysis.unnecessary_sections.length === 0 ? (
                  <p className="text-xs text-zinc-400">
                    No repetitive or unnecessary candidate sections flagged in this recording.
                  </p>
                ) : (
                  <ul className="space-y-3">
                    {analysis.repeated_sections.map((rep) => {
                      const decision = analysis.human_review_state[rep.id]?.decision ?? "pending";
                      return (
                        <li
                          key={rep.id}
                          className="space-y-2.5 rounded-lg border border-zinc-800 bg-zinc-950/60 p-4"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-sm font-semibold text-zinc-100">
                                {formatMomentCategoryLabel(rep.repetition_type)}
                              </span>
                              <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
                                {rep.human_review_required
                                  ? "Human Review Required"
                                  : "Review Candidate"}
                              </span>
                              <span
                                className={[
                                  "rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase",
                                  getReviewBadgeClasses(decision),
                                ].join(" ")}
                              >
                                {decision}
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={() =>
                                void handleJumpTimestamp(
                                  rep.evidence.start_ms,
                                  rep.evidence.segment_ids,
                                )
                              }
                              className="font-mono text-xs text-sky-300 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                            >
                              {formatTimestampMs(rep.evidence.start_ms)} –{" "}
                              {formatTimestampMs(rep.evidence.end_ms)}
                            </button>
                          </div>
                          <p className="text-xs text-zinc-200">{rep.what_section_contains}</p>
                          <p className="text-xs text-zinc-400">{rep.rationale}</p>
                          <div className="rounded-lg border border-amber-500/30 bg-amber-950/25 px-3 py-2 text-xs text-amber-100">
                            <span className="font-semibold">
                              Context that may be lost if removed:{" "}
                            </span>
                            <span>{rep.potential_context_loss}</span>
                          </div>
                          <div className="flex flex-wrap items-center gap-2">
                            <Button
                              type="button"
                              size="sm"
                              variant={decision === "approved" ? "primary" : "secondary"}
                              aria-pressed={decision === "approved"}
                              disabled={reviewingFindingId === rep.id}
                              onClick={() => void handleReviewFinding(rep.id, "approved")}
                            >
                              Approve Candidate
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant={decision === "dismissed" ? "danger" : "secondary"}
                              aria-pressed={decision === "dismissed"}
                              disabled={reviewingFindingId === rep.id}
                              onClick={() => void handleReviewFinding(rep.id, "dismissed")}
                            >
                              Dismiss
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              disabled={reviewingFindingId === rep.id || decision === "pending"}
                              onClick={() => void handleReviewFinding(rep.id, "pending")}
                            >
                              Reset
                            </Button>
                          </div>
                        </li>
                      );
                    })}

                    {analysis.unnecessary_sections.map((item) => {
                      const decision = analysis.human_review_state[item.id]?.decision ?? "pending";
                      return (
                        <li
                          key={item.id}
                          className="space-y-2.5 rounded-lg border border-zinc-800 bg-zinc-950/60 p-4"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-sm font-semibold text-zinc-100">
                                {formatMomentCategoryLabel(item.issue_type)}
                              </span>
                              <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[11px] font-semibold text-amber-300">
                                {item.human_review_required
                                  ? "Human Review Required"
                                  : "Review Candidate"}
                              </span>
                              <span
                                className={[
                                  "rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase",
                                  getReviewBadgeClasses(decision),
                                ].join(" ")}
                              >
                                {decision}
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={() =>
                                void handleJumpTimestamp(
                                  item.evidence.start_ms,
                                  item.evidence.segment_ids,
                                )
                              }
                              className="font-mono text-xs text-sky-300 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                            >
                              {formatTimestampMs(item.evidence.start_ms)} –{" "}
                              {formatTimestampMs(item.evidence.end_ms)}
                            </button>
                          </div>
                          <p className="text-xs text-zinc-200">{item.what_section_contains}</p>
                          <p className="text-xs text-zinc-400">{item.rationale}</p>
                          <div className="rounded-lg border border-amber-500/30 bg-amber-950/25 px-3 py-2 text-xs text-amber-100">
                            <span className="font-semibold">
                              Context that may be lost if removed:{" "}
                            </span>
                            <span>{item.potential_context_loss}</span>
                          </div>
                          <p className="text-xs text-zinc-400">
                            Uncertainty note: {item.uncertainty_note}
                          </p>
                          <div className="flex flex-wrap items-center gap-2">
                            <Button
                              type="button"
                              size="sm"
                              variant={decision === "approved" ? "primary" : "secondary"}
                              aria-pressed={decision === "approved"}
                              disabled={reviewingFindingId === item.id}
                              onClick={() => void handleReviewFinding(item.id, "approved")}
                            >
                              Approve Candidate
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant={decision === "dismissed" ? "danger" : "secondary"}
                              aria-pressed={decision === "dismissed"}
                              disabled={reviewingFindingId === item.id}
                              onClick={() => void handleReviewFinding(item.id, "dismissed")}
                            >
                              Dismiss
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              disabled={reviewingFindingId === item.id || decision === "pending"}
                              onClick={() => void handleReviewFinding(item.id, "pending")}
                            >
                              Reset
                            </Button>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* Phase 5 Real Speech Transcript Viewer */}
      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle as="h2">Timestamped Transcript</CardTitle>
                {transcript ? (
                  <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-sky-300">
                    {transcript.status}
                  </span>
                ) : null}
                {isTranscriptPolling ? (
                  <span className="text-xs font-medium text-sky-300">Live Polling…</span>
                ) : null}
              </div>
              <CardDescription>
                Live Phase 5 transcription segments, keyword search, clipboard copy, and
                SRT/TXT/JSON exports.
              </CardDescription>
            </div>

            {transcript && transcript.status === "completed" ? (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => void handleCopyTranscript()}
                >
                  Copy Transcript
                </Button>
                {(["srt", "txt", "json"] as const).map((fmt) => (
                  <Button
                    key={fmt}
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={isExporting !== null}
                    onClick={() => void handleExport(fmt)}
                  >
                    {isExporting === fmt
                      ? `Exporting ${fmt.toUpperCase()}...`
                      : `Export ${fmt.toUpperCase()}`}
                  </Button>
                ))}
              </div>
            ) : null}
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {projectsStatus === "loading" || videosLoading ? (
            <LoadingState
              variant="skeleton"
              rows={4}
              label="Loading workspace projects and source videos..."
            />
          ) : projectsStatus === "error" ? (
            <ErrorState
              title="Live transcript backend unreachable"
              message={projectsError ?? "Could not load projects from FastAPI."}
              onRetry={() => void loadProjects()}
              retryLabel="Retry API Connection"
            />
          ) : apiProjects.length === 0 ? (
            <EmptyState
              title="No workspace projects found"
              description="Create a project and upload a video with audio to run Phase 5 transcription."
              action={
                <ButtonLink href="/upload" variant="primary" size="sm">
                  Upload Video
                </ButtonLink>
              }
            />
          ) : videos.length === 0 ? (
            <EmptyState
              title={`No videos uploaded in ${selectedApiProject?.title ?? "project"}`}
              description="Upload a video recording first so the media worker can extract normalized 16 kHz WAV audio."
              action={
                <ButtonLink href="/upload" variant="primary" size="sm">
                  Upload Video
                </ButtonLink>
              }
            />
          ) : selectedHasMissingAudio ? (
            <Notification
              variant="warning"
              title="Missing audio track"
              message="This video has no audio stream (has_audio = false), so speech transcription cannot run."
            />
          ) : transcriptState === "loading" ? (
            <LoadingState
              variant="skeleton"
              rows={4}
              label="Fetching transcript segments from Phase 5 API..."
            />
          ) : transcriptState === "error" ? (
            <ErrorState
              title="Unable to fetch transcript"
              message={transcriptError ?? "Failed loading transcript from backend API."}
              onRetry={() => void fetchTranscript()}
              retryLabel="Retry"
            />
          ) : transcriptState === "not_found" ? (
            <EmptyState
              title="No transcript generated yet"
              description={`Ready to transcribe "${selectedVideo?.original_filename ?? "selected video"}" using the backend speech-to-text queue.`}
              action={
                <Button
                  type="button"
                  variant="primary"
                  disabled={isTriggeringTranscript}
                  onClick={() => void handleStartTranscription()}
                >
                  {isTriggeringTranscript ? "Queueing Transcription..." : "Start Transcription"}
                </Button>
              }
            />
          ) : transcript &&
            (transcript.status === "queued" || transcript.status === "processing") ? (
            <div className="space-y-4">
              <Notification
                variant="info"
                title={`Transcription ${transcript.status}`}
                message="The background worker is generating timestamped transcript segments. This view updates automatically."
              />
              <LoadingState variant="spinner" label="Transcribing audio..." />
            </div>
          ) : transcript &&
            (transcript.status === "failed" || transcript.status === "cancelled") ? (
            <ErrorState
              title="Transcription job failed"
              message={
                transcript.error_message ??
                `Transcript ended with status "${transcript.status}" (${transcript.error_code ?? "unknown"}).`
              }
              onRetry={() => void handleStartTranscription()}
              retryLabel={isTriggeringTranscript ? "Retrying..." : "Retry Transcription"}
            />
          ) : transcript ? (
            <div className="space-y-4">
              <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3.5 text-xs text-zinc-300">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-3">
                    <span>
                      Language:{" "}
                      <strong className="font-mono text-zinc-100">
                        {transcript.language ?? "unknown"}
                      </strong>
                      {transcript.language_probability !== null
                        ? ` (${Math.round(transcript.language_probability * 100)}%)`
                        : ""}
                    </span>
                    <span>
                      Engine:{" "}
                      <strong className="font-mono text-zinc-100">
                        {transcript.provider}/{transcript.model_name}
                      </strong>
                    </span>
                    <span>
                      Segments:{" "}
                      <strong className="font-mono text-zinc-100">
                        {transcript.segment_count}
                      </strong>{" "}
                      · Words:{" "}
                      <strong className="font-mono text-zinc-100">{transcript.word_count}</strong>
                    </span>
                    {transcript.duration_ms !== null ? (
                      <span>
                        Duration:{" "}
                        <strong className="font-mono text-zinc-100">
                          {formatDurationMs(transcript.duration_ms)}
                        </strong>
                      </span>
                    ) : null}
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={isTriggeringTranscript}
                    onClick={() => void handleStartTranscription()}
                  >
                    Re-run Transcription
                  </Button>
                </div>

                {transcript.warnings.length > 0 ? (
                  <p className="mt-2 text-amber-300">Warnings: {transcript.warnings.join(", ")}</p>
                ) : null}
                {transcript.limitation_note ? (
                  <p className="mt-1.5 text-zinc-400">Note: {transcript.limitation_note}</p>
                ) : null}
              </div>

              <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                <Input
                  label="Search transcript"
                  type="search"
                  value={searchQuery}
                  onChange={(event) => {
                    setSearchQuery(event.target.value);
                    setOffset(0);
                  }}
                  placeholder="Search spoken keywords..."
                  wrapperClassName="flex-1"
                />
                {trimmedQuery ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="md"
                    onClick={() => {
                      setSearchQuery("");
                      setOffset(0);
                    }}
                  >
                    Clear search
                  </Button>
                ) : null}
              </div>

              <p className="text-xs text-zinc-400" aria-live="polite">
                {trimmedQuery
                  ? `Showing ${renderedSegments.length} of ${totalSegments} matching segments (${totalMatches} ${
                      totalMatches === 1 ? "match" : "matches"
                    } on page)`
                  : `Showing ${renderedSegments.length} of ${totalSegments} transcript segments`}
              </p>

              {activeTimestampMs !== null ? (
                <p role="status" className="font-mono text-xs text-sky-300">
                  Focused timestamp: {formatTimestampMs(activeTimestampMs)} ({activeTimestampMs} ms)
                </p>
              ) : null}

              {renderedSegments.length > 0 ? (
                <ol className="space-y-2.5">
                  {renderedSegments.map(({ segment, highlighted }) => {
                    const isCited = highlightedSegmentIds.includes(segment.id);
                    return (
                      <li
                        key={segment.id}
                        className={[
                          "rounded-lg border p-3.5",
                          isCited
                            ? "border-sky-500/60 bg-sky-950/20"
                            : "border-zinc-800 bg-zinc-950/60",
                        ].join(" ")}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-400">
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                void handleJumpTimestamp(segment.start_ms, [segment.id])
                              }
                              aria-label={`Jump to ${formatTimestampMs(segment.start_ms)}`}
                              className="rounded bg-zinc-900 px-2 py-0.5 font-mono text-sky-300 transition-colors hover:bg-sky-500/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                            >
                              {formatTimestampMs(segment.start_ms)} –{" "}
                              {formatTimestampMs(segment.end_ms)}
                            </button>
                            {segment.speaker_label ? (
                              <span className="font-medium text-zinc-300">
                                {segment.speaker_label}
                              </span>
                            ) : null}
                          </div>
                          {segment.confidence !== null ? (
                            <span className="font-mono text-[11px] text-zinc-500">
                              {Math.round(segment.confidence * 100)}% conf
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-2 text-sm leading-relaxed text-zinc-100">{highlighted}</p>
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <EmptyState
                  title={
                    trimmedQuery
                      ? "No transcript segments match your search"
                      : "Transcript contains zero speech segments"
                  }
                  description={
                    trimmedQuery
                      ? `No spoken segments contained "${trimmedQuery}".`
                      : (transcript.limitation_note ??
                        "The audio track yielded no speech segments.")
                  }
                  action={
                    trimmedQuery ? (
                      <Button
                        type="button"
                        variant="secondary"
                        onClick={() => {
                          setSearchQuery("");
                          setOffset(0);
                        }}
                      >
                        Clear search
                      </Button>
                    ) : undefined
                  }
                />
              )}

              {totalSegments > TRANSCRIPT_PAGE_LIMIT ? (
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-zinc-800 pt-3 text-xs text-zinc-400">
                  <span>
                    Page {currentPage} of {totalPages}
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={offset <= 0}
                      onClick={() => setOffset((prev) => Math.max(0, prev - TRANSCRIPT_PAGE_LIMIT))}
                    >
                      Previous
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={offset + TRANSCRIPT_PAGE_LIMIT >= totalSegments}
                      onClick={() => setOffset((prev) => prev + TRANSCRIPT_PAGE_LIMIT)}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
