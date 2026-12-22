"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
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
  LoadingState,
  Notification,
  SuccessBanner,
} from "@/components/ui";
import {
  ApiClientError,
  getJob,
  getProject,
  listJobEvents,
  listProjectVideos,
  retryJob,
  type ApiJobEvent,
  type ApiProcessingJob,
  type ApiProject,
  type ApiVideo,
  type BackendPipelineJobStatus,
} from "@/lib/api-client";
import { formatDurationMs, formatFileSizeBytes, formatUtcTimestamp } from "@/lib/format";

export interface ProjectDetailsViewProps {
  readonly projectId: string;
  readonly initialJobId?: string;
}

const POLL_INTERVAL_MS = 2500;

const PIPELINE_STEPS: ReadonlyArray<{
  readonly key: "uploaded" | "queued" | "processing" | "completed";
  readonly label: string;
  readonly description: string;
}> = [
  { key: "uploaded", label: "Uploaded", description: "Source media stored" },
  { key: "queued", label: "Queued", description: "Validation & worker dispatch" },
  { key: "processing", label: "Processing", description: "ffprobe inspection & pipeline" },
  { key: "completed", label: "Completed", description: "Metadata ready" },
];

type StepVisualState = "done" | "active" | "failed" | "upcoming";

function isPipelineActive(status: string | null | undefined): boolean {
  return (
    status === "uploaded" ||
    status === "queued" ||
    status === "processing" ||
    status === "retrying"
  );
}

function getStatusBadgeClasses(status: BackendPipelineJobStatus | "draft"): string {
  switch (status) {
    case "completed":
      return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
    case "processing":
    case "retrying":
      return "border-sky-500/40 bg-sky-500/15 text-sky-300";
    case "queued":
    case "uploaded":
      return "border-amber-500/40 bg-amber-500/15 text-amber-300";
    case "failed":
      return "border-rose-500/40 bg-rose-500/15 text-rose-300";
    case "cancelled":
    case "draft":
      return "border-zinc-700 bg-zinc-800/80 text-zinc-300";
  }
}

function getEventBadgeClasses(status: BackendPipelineJobStatus): string {
  switch (status) {
    case "completed":
      return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
    case "processing":
    case "retrying":
      return "border-sky-500/40 bg-sky-500/15 text-sky-300";
    case "queued":
    case "uploaded":
      return "border-amber-500/40 bg-amber-500/15 text-amber-300";
    case "failed":
      return "border-rose-500/40 bg-rose-500/15 text-rose-300";
    case "cancelled":
      return "border-zinc-700 bg-zinc-800/80 text-zinc-300";
  }
}

function resolvePipelineStepStates(
  status: BackendPipelineJobStatus | "draft",
): Record<"uploaded" | "queued" | "processing" | "completed", StepVisualState> {
  switch (status) {
    case "draft":
      return {
        uploaded: "upcoming",
        queued: "upcoming",
        processing: "upcoming",
        completed: "upcoming",
      };
    case "uploaded":
      return {
        uploaded: "done",
        queued: "upcoming",
        processing: "upcoming",
        completed: "upcoming",
      };
    case "queued":
      return {
        uploaded: "done",
        queued: "active",
        processing: "upcoming",
        completed: "upcoming",
      };
    case "processing":
    case "retrying":
      return {
        uploaded: "done",
        queued: "done",
        processing: "active",
        completed: "upcoming",
      };
    case "completed":
      return {
        uploaded: "done",
        queued: "done",
        processing: "done",
        completed: "done",
      };
    case "failed":
    case "cancelled":
      return {
        uploaded: "done",
        queued: "done",
        processing: "failed",
        completed: "upcoming",
      };
  }
}

async function copyTextToClipboard(text: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below for restricted or non-secure browser contexts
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

export function ProjectDetailsView({ projectId, initialJobId }: ProjectDetailsViewProps) {
  const { previewState, resetPreviewState } = useDevPreview();

  const [project, setProject] = useState<ApiProject | null>(null);
  const [videos, setVideos] = useState<ReadonlyArray<ApiVideo>>([]);
  const [job, setJob] = useState<ApiProcessingJob | null>(null);
  const [jobEvents, setJobEvents] = useState<ReadonlyArray<ApiJobEvent>>([]);
  const [trackedJobId, setTrackedJobId] = useState<string | undefined>(initialJobId);

  const [loadStatus, setLoadStatus] = useState<"loading" | "ready" | "error">("loading");
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [isRetrying, setIsRetrying] = useState(false);
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);
  const [clipboardNotice, setClipboardNotice] = useState<string | null>(null);

  const trackedJobIdRef = useRef<string | undefined>(initialJobId);

  useEffect(() => {
    trackedJobIdRef.current = trackedJobId;
  }, [trackedJobId]);

  useEffect(() => {
    setTrackedJobId(initialJobId);
    trackedJobIdRef.current = initialJobId;
  }, [initialJobId, projectId]);

  const loadWorkspace = useCallback(
    async (options?: { readonly silent?: boolean; readonly signal?: AbortSignal }) => {
      if (!options?.silent) {
        setLoadStatus("loading");
        setNotFound(false);
        setLoadError(null);
      }

      try {
        const [projectRes, videosRes] = await Promise.all([
          getProject(projectId, options?.signal),
          listProjectVideos(projectId, options?.signal),
        ]);

        setProject(projectRes);
        setVideos(videosRes.items);

        const jobIdToFetch = trackedJobIdRef.current;
        if (jobIdToFetch) {
          try {
            const [jobRes, eventsRes] = await Promise.all([
              getJob(jobIdToFetch, options?.signal),
              listJobEvents(jobIdToFetch, options?.signal),
            ]);
            setJob(jobRes);
            setJobEvents(eventsRes.length > 0 ? eventsRes : jobRes.events);
          } catch (jobErr) {
            if (jobErr instanceof Error && jobErr.name === "AbortError") {
              return;
            }
            if (!(jobErr instanceof ApiClientError && jobErr.statusCode === 404)) {
              throw jobErr;
            }
          }
        } else {
          setJob(null);
          setJobEvents([]);
        }

        setNotFound(false);
        setLoadError(null);
        setLoadStatus("ready");
      } catch (err) {
        if (err instanceof Error && err.name === "AbortError") {
          return;
        }
        if (err instanceof ApiClientError && err.statusCode === 404) {
          setProject(null);
          setVideos([]);
          setJob(null);
          setJobEvents([]);
          setNotFound(true);
          setLoadStatus("ready");
          return;
        }
        if (!options?.silent) {
          setLoadError(
            err instanceof Error
              ? err.message
              : "Unable to load project details from the backend API.",
          );
          setLoadStatus("error");
        }
      }
    },
    [projectId],
  );

  useEffect(() => {
    if (previewState !== "populated") {
      return;
    }
    const controller = new AbortController();
    void loadWorkspace({ signal: controller.signal });
    return () => {
      controller.abort();
    };
  }, [loadWorkspace, previewState]);

  const primaryVideo = videos[0] ?? null;
  const effectiveStatus: BackendPipelineJobStatus | "draft" =
    job?.status ?? project?.latest_job_status ?? primaryVideo?.status ?? "draft";
  const shouldPoll =
    previewState === "populated" &&
    loadStatus === "ready" &&
    !notFound &&
    project !== null &&
    (isPipelineActive(job?.status) ||
      isPipelineActive(project.latest_job_status) ||
      isPipelineActive(primaryVideo?.status));

  useEffect(() => {
    if (!shouldPoll) {
      return;
    }

    let cancelled = false;
    const pollController = new AbortController();
    const timer = window.setInterval(() => {
      if (!cancelled) {
        void loadWorkspace({ silent: true, signal: pollController.signal });
      }
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
      pollController.abort();
    };
  }, [loadWorkspace, shouldPoll]);

  async function handleCopyProjectId() {
    setClipboardNotice(null);
    const copied = await copyTextToClipboard(projectId);
    if (copied) {
      setBannerMessage(`Project ID "${projectId}" copied to clipboard.`);
    } else {
      setBannerMessage(null);
      setClipboardNotice(
        `Clipboard access is unavailable in this environment. Project ID: ${projectId}`,
      );
    }
  }

  async function handleRetryFailedJob() {
    if (!job) {
      return;
    }
    setIsRetrying(true);
    setClipboardNotice(null);
    try {
      const retried = await retryJob(job.id);
      setJob(retried);
      setJobEvents(retried.events);
      setBannerMessage(`Retry queued for job ${retried.id} (attempt ${retried.attempt}).`);
      void loadWorkspace({ silent: true });
    } catch (err) {
      setClipboardNotice(
        err instanceof Error ? err.message : "Failed to re-enqueue background processing job.",
      );
    } finally {
      setIsRetrying(false);
    }
  }

  const headerBlock = (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Project Workspace
          </p>
          {project ? (
            <span
              className={[
                "rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase",
                getStatusBadgeClasses(effectiveStatus),
              ].join(" ")}
            >
              {effectiveStatus}
            </span>
          ) : null}
          {shouldPoll ? (
            <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-[11px] font-medium text-sky-300">
              Live Polling
            </span>
          ) : null}
        </div>
        <h1 className="break-all text-2xl font-semibold tracking-tight text-zinc-50">
          Project {projectId}
        </h1>
        {project ? (
          <div className="space-y-1">
            <p className="text-base font-medium text-zinc-200">{project.title}</p>
            <p className="text-sm text-zinc-400">
              {project.description || "No description provided."}
            </p>
          </div>
        ) : (
          <p className="text-sm text-zinc-400">
            Dedicated workspace for source media inspection, pipeline events, and clip review.
          </p>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => void handleCopyProjectId()}
        >
          Copy Project ID
        </Button>
        {job && (job.status === "failed" || job.status === "cancelled") ? (
          <Button
            type="button"
            variant="danger"
            size="sm"
            disabled={isRetrying}
            onClick={() => void handleRetryFailedJob()}
          >
            {isRetrying ? "Retrying Job..." : "Retry Failed Job"}
          </Button>
        ) : null}
        <ButtonLink href="/projects" variant="secondary" size="sm">
          All Projects
        </ButtonLink>
        <ButtonLink href="/upload" variant="primary" size="sm">
          Upload Video
        </ButtonLink>
      </div>
    </div>
  );

  if (previewState === "loading" || (previewState === "populated" && loadStatus === "loading")) {
    return (
      <div className="space-y-6">
        {headerBlock}
        <LoadingState
          variant="skeleton"
          rows={5}
          label="Loading project metadata, pipeline stages, and job events..."
        />
      </div>
    );
  }

  if (previewState === "error") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <ErrorState
          title="Unable to load project workspace"
          message="Simulated Phase 2 error state. Retry to restore live workspace data."
          onRetry={resetPreviewState}
          retryLabel="Restore Preview"
        />
      </div>
    );
  }

  if (previewState === "populated" && loadStatus === "error") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <ErrorState
          title="Unable to load project workspace"
          message={
            loadError ?? "Failed to fetch project workspace from the backend API. Check readiness."
          }
          onRetry={() => void loadWorkspace()}
          retryLabel="Retry"
        />
      </div>
    );
  }

  if (previewState === "empty") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <EmptyState
          title="No project details in empty preview mode"
          description="Switch preview mode back to Populated or upload a new source video to inspect metadata and pipeline events."
          action={
            <>
              <Button type="button" variant="secondary" onClick={resetPreviewState}>
                Restore Live Workspace
              </Button>
              <ButtonLink href="/projects" variant="primary">
                Return to Projects
              </ButtonLink>
            </>
          }
        />
      </div>
    );
  }

  if (notFound || !project) {
    return (
      <div className="space-y-6">
        {headerBlock}
        {bannerMessage ? (
          <SuccessBanner message={bannerMessage} onDismiss={() => setBannerMessage(null)} />
        ) : null}
        {clipboardNotice ? (
          <Notification
            variant="info"
            message={clipboardNotice}
            onDismiss={() => setClipboardNotice(null)}
          />
        ) : null}
        <EmptyState
          title="Project not found"
          description={`No project matches ID "${projectId}". Verify the project link or return to your workspace list.`}
          action={
            <>
              <ButtonLink href="/projects" variant="secondary">
                Return to Projects
              </ButtonLink>
              <ButtonLink href="/upload" variant="primary">
                Upload New Video
              </ButtonLink>
            </>
          }
        />
      </div>
    );
  }

  const stepStates = resolvePipelineStepStates(effectiveStatus);
  const metadata = primaryVideo?.metadata ?? null;
  const hasExtractedVideoMetadata =
    metadata !== null &&
    (metadata.duration_ms !== null || metadata.width !== null || metadata.video_codec !== null);
  const encodedProjectId = encodeURIComponent(project.id);

  return (
    <div className="space-y-6">
      {headerBlock}

      {bannerMessage ? (
        <SuccessBanner message={bannerMessage} onDismiss={() => setBannerMessage(null)} />
      ) : null}

      {clipboardNotice ? (
        <Notification
          variant="info"
          message={clipboardNotice}
          onDismiss={() => setClipboardNotice(null)}
        />
      ) : null}

      <nav
        aria-label="Project sections"
        className="flex flex-wrap items-center gap-2 border-b border-zinc-800 pb-3"
      >
        <Link
          href={`/projects/${encodedProjectId}`}
          aria-current="page"
          className="rounded-lg border border-sky-500/40 bg-sky-500/15 px-3.5 py-1.5 text-sm font-medium text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
        >
          Overview
        </Link>
        <Link
          href={`/analysis?project=${encodedProjectId}`}
          className="rounded-lg border border-zinc-800 bg-zinc-900/70 px-3.5 py-1.5 text-sm font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:bg-zinc-800 hover:text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
        >
          Analysis
        </Link>
        <Link
          href={`/clips?project=${encodedProjectId}`}
          className="rounded-lg border border-zinc-800 bg-zinc-900/70 px-3.5 py-1.5 text-sm font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:bg-zinc-800 hover:text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
        >
          Clips
        </Link>
        <Link
          href={`/style-coach?project=${encodedProjectId}${primaryVideo ? `&video=${encodeURIComponent(primaryVideo.id)}` : ""}`}
          className="rounded-lg border border-zinc-800 bg-zinc-900/70 px-3.5 py-1.5 text-sm font-medium text-sky-300 transition-colors hover:border-sky-500/40 hover:bg-sky-500/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
        >
          Compare with Style Blueprint
        </Link>
      </nav>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle as="h2">Pipeline Stage Progress</CardTitle>
              <CardDescription>
                Live execution checkpoints from source upload through ffprobe container validation.
              </CardDescription>
            </div>
            {job ? (
              <span className="font-mono text-xs text-zinc-300">
                Job {job.id} · {job.percent}%
              </span>
            ) : null}
          </div>
        </CardHeader>
        <CardContent>
          <ol aria-label="Pipeline stages" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {PIPELINE_STEPS.map((step, index) => {
              const stepState = stepStates[step.key];
              const cardStyle =
                stepState === "done"
                  ? "border-emerald-500/40 bg-emerald-950/20"
                  : stepState === "active"
                    ? "border-sky-500/50 bg-sky-950/25"
                    : stepState === "failed"
                      ? "border-rose-500/50 bg-rose-950/30"
                      : "border-zinc-800 bg-zinc-950/60";

              const badgeStyle =
                stepState === "done"
                  ? "text-emerald-300"
                  : stepState === "active"
                    ? "text-sky-300"
                    : stepState === "failed"
                      ? "text-rose-300"
                      : "text-zinc-500";

              const statusLabel =
                stepState === "done"
                  ? "Completed"
                  : stepState === "active"
                    ? "In Progress"
                    : stepState === "failed"
                      ? "Failed"
                      : "Pending";

              return (
                <li
                  key={step.key}
                  aria-current={
                    stepState === "active" || stepState === "failed" ? "step" : undefined
                  }
                  className={["rounded-lg border p-3.5", cardStyle].join(" ")}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-zinc-400">Step {index + 1}</span>
                    <span className={["text-xs font-semibold", badgeStyle].join(" ")}>
                      {statusLabel}
                    </span>
                  </div>
                  <p className="mt-1.5 text-sm font-semibold text-zinc-100">{step.label}</p>
                  <p className="mt-0.5 text-xs text-zinc-400">{step.description}</p>
                </li>
              );
            })}
          </ol>

          {job?.error_detail ? (
            <div className="mt-4">
              <Notification
                variant="error"
                title={job.error_code ? `Processing error (${job.error_code})` : "Processing error"}
                message={job.error_detail}
              />
            </div>
          ) : job?.stage ? (
            <p className="mt-4 text-xs text-zinc-400">
              Current stage: <span className="font-mono text-zinc-200">{job.stage}</span> ·{" "}
              Attempt {job.attempt} of {job.max_attempts}
            </p>
          ) : primaryVideo?.error_message ? (
            <div className="mt-4">
              <Notification
                variant="error"
                title="Video processing failed"
                message={primaryVideo.error_message}
              />
            </div>
          ) : null}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle as="h2">Extracted Video Metadata</CardTitle>
            <CardDescription>
              {primaryVideo
                ? `${primaryVideo.original_filename} (${primaryVideo.content_type})`
                : "No source video registered for this project yet"}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!primaryVideo ? (
              <EmptyState
                title="No video uploaded yet"
                description="Upload a source recording to populate technical container metadata and dispatch worker inspection."
                action={
                  <ButtonLink href="/upload" variant="primary" size="sm">
                    Upload Video
                  </ButtonLink>
                }
              />
            ) : hasExtractedVideoMetadata && metadata ? (
              <dl className="divide-y divide-zinc-800 text-sm">
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Duration</dt>
                  <dd className="font-mono text-zinc-100">
                    {metadata.duration_ms !== null ? formatDurationMs(metadata.duration_ms) : "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Resolution</dt>
                  <dd className="font-mono text-zinc-100">
                    {metadata.width !== null && metadata.height !== null
                      ? `${metadata.width} × ${metadata.height}${metadata.aspect_ratio ? ` (${metadata.aspect_ratio})` : ""}`
                      : "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Frame Rate (FPS)</dt>
                  <dd className="font-mono text-zinc-100">
                    {metadata.fps !== null ? `${metadata.fps} fps` : "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Video Codec</dt>
                  <dd className="font-mono uppercase text-zinc-100">
                    {metadata.video_codec ?? "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Audio Stream</dt>
                  <dd className="font-mono text-zinc-100">
                    {metadata.has_audio === false
                      ? "No audio track"
                      : metadata.audio_codec
                        ? `${metadata.audio_codec.toUpperCase()} · ${metadata.audio_channels ?? "?"} ch${metadata.audio_sample_rate ? ` · ${metadata.audio_sample_rate} Hz` : ""}`
                        : "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Bitrate</dt>
                  <dd className="font-mono text-zinc-100">
                    {metadata.bitrate_kbps !== null ? `${metadata.bitrate_kbps} kbps` : "—"}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">File Size</dt>
                  <dd className="font-mono text-zinc-100">
                    {formatFileSizeBytes(primaryVideo.file_size_bytes)}
                  </dd>
                </div>
              </dl>
            ) : isPipelineActive(primaryVideo.status) ? (
              <Notification
                variant="info"
                title="Metadata extraction queued"
                message="ffprobe inspection is currently pending or running on the ARQ worker. This view refreshes automatically."
              />
            ) : (
              <Notification
                variant="warning"
                title="Video metadata unavailable"
                message={
                  primaryVideo.error_message ??
                  "ffprobe metadata could not be extracted for this asset."
                }
              />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle as="h2">Recent Job Events Log</CardTitle>
            <CardDescription>
              {job
                ? `Chronological stage checkpoints recorded for job ${job.id}.`
                : "Pass ?job=<job_id> or launch from Upload to inspect detailed stage events."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {jobEvents.length > 0 ? (
              <ol className="space-y-3">
                {jobEvents.map((event) => (
                  <li
                    key={event.id}
                    className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          className={[
                            "rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase",
                            getEventBadgeClasses(event.status),
                          ].join(" ")}
                        >
                          {event.status}
                        </span>
                        <span className="text-sm font-medium text-zinc-100">{event.stage}</span>
                      </div>
                      <time dateTime={event.created_at} className="font-mono text-xs text-zinc-400">
                        {formatUtcTimestamp(event.created_at)}
                      </time>
                    </div>
                    <p className="mt-1.5 text-xs text-zinc-400">{event.message}</p>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-sm text-zinc-400">No job events recorded yet.</p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
