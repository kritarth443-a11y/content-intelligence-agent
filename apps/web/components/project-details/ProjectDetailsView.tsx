"use client";

import Link from "next/link";
import { useState } from "react";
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
  formatDurationMs,
  formatFileSizeBytes,
  getProjectFixturesBundle,
} from "@/lib/dev-fixtures";
import type { JobStatus, PipelineStepStage, ProcessingJob } from "@/lib/types/domain";

export interface ProjectDetailsViewProps {
  readonly projectId: string;
}

const JOB_STATUS_BADGE_CLASSES: Record<JobStatus | "DRAFT", string> = {
  COMPLETED: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  PROCESSING: "border-sky-500/40 bg-sky-500/15 text-sky-300",
  VALIDATING: "border-sky-500/40 bg-sky-500/15 text-sky-300",
  PENDING: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  FAILED: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  CANCELLED: "border-zinc-700 bg-zinc-800/80 text-zinc-300",
  DRAFT: "border-zinc-700 bg-zinc-800/80 text-zinc-300",
};

const EVENT_STAGE_BADGE_CLASSES: Record<PipelineStepStage, string> = {
  uploaded: "border-zinc-700 bg-zinc-800/80 text-zinc-200",
  queued: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  processing: "border-sky-500/40 bg-sky-500/15 text-sky-300",
  completed: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  failed: "border-rose-500/40 bg-rose-500/15 text-rose-300",
};

const PIPELINE_STEPS: ReadonlyArray<{
  readonly key: "uploaded" | "queued" | "processing" | "completed";
  readonly label: string;
  readonly description: string;
}> = [
  { key: "uploaded", label: "Uploaded", description: "Source media registered" },
  { key: "queued", label: "Queued", description: "Validation & worker dispatch" },
  { key: "processing", label: "Processing", description: "Audio, transcript & scoring" },
  { key: "completed", label: "Completed", description: "Ready for creator review" },
];

type StepVisualState = "done" | "active" | "failed" | "upcoming";

function resolvePipelineStepStates(
  job: ProcessingJob | undefined,
): Record<"uploaded" | "queued" | "processing" | "completed", StepVisualState> {
  if (!job) {
    return {
      uploaded: "upcoming",
      queued: "upcoming",
      processing: "upcoming",
      completed: "upcoming",
    };
  }

  switch (job.status) {
    case "COMPLETED":
      return {
        uploaded: "done",
        queued: "done",
        processing: "done",
        completed: "done",
      };
    case "PROCESSING":
    case "VALIDATING":
      return {
        uploaded: "done",
        queued: "done",
        processing: "active",
        completed: "upcoming",
      };
    case "PENDING":
      return {
        uploaded: "done",
        queued: "active",
        processing: "upcoming",
        completed: "upcoming",
      };
    case "FAILED":
    case "CANCELLED":
      return {
        uploaded: "done",
        queued: "done",
        processing: "failed",
        completed: "upcoming",
      };
  }
}

function formatUtcTimestamp(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return iso;
  }
  return parsed.toISOString().replace("T", " ").slice(0, 16) + " UTC";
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

export function ProjectDetailsView({ projectId }: ProjectDetailsViewProps) {
  const { previewState, resetPreviewState } = useDevPreview();
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);
  const [clipboardNotice, setClipboardNotice] = useState<string | null>(null);

  const bundle = getProjectFixturesBundle(projectId);
  const project = bundle.project;
  const asset = bundle.asset;
  const job = bundle.job;
  const statusKey: JobStatus | "DRAFT" = project?.activeJobStatus ?? "DRAFT";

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

  function handleRetryPreview() {
    setClipboardNotice(null);
    setBannerMessage("Preview retry queued — connects to ARQ in Phase 3/4");
  }

  const headerBlock = (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Project Workspace
          </p>
          <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[11px] font-medium text-zinc-300">
            Controlled Dev Fixture
          </span>
          {project ? (
            <span
              className={[
                "rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
                JOB_STATUS_BADGE_CLASSES[statusKey],
              ].join(" ")}
            >
              {statusKey}
            </span>
          ) : null}
        </div>
        <h1 className="break-all text-2xl font-semibold tracking-tight text-zinc-50">
          Project {projectId}
        </h1>
        {project ? (
          <div className="space-y-1">
            <p className="text-base font-medium text-zinc-200">{project.title}</p>
            <p className="text-sm text-zinc-400">{project.description}</p>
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
        {project?.activeJobStatus === "FAILED" ? (
          <Button type="button" variant="danger" size="sm" onClick={handleRetryPreview}>
            Retry Failed Job (Preview)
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

  if (previewState === "loading") {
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
          message="Simulated Phase 2 error state. Retry to restore controlled fixture workspace data."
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
          title="No project details in empty preview mode"
          description="Switch preview mode back to Populated or upload a new source video to inspect metadata and pipeline events."
          action={
            <>
              <Button type="button" variant="secondary" onClick={resetPreviewState}>
                Restore Fixture Data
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

  if (!project) {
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
          title="Project not found in controlled dev fixtures"
          description={`No fixture project matches ID "${projectId}". Live project persistence and backend lookup connect in Phase 3.`}
          action={
            <>
              <ButtonLink href="/projects" variant="secondary">
                Return to Projects
              </ButtonLink>
              <ButtonLink href="/projects/proj-1" variant="primary">
                Open Sample Project (proj-1)
              </ButtonLink>
            </>
          }
        />
      </div>
    );
  }

  const stepStates = resolvePipelineStepStates(job);
  const metadata = asset?.metadata ?? null;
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
      </nav>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle as="h2">Pipeline Stage Progress</CardTitle>
              <CardDescription>
                Ordered execution checkpoints from source upload through explainable clip scoring.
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

          {job?.errorDetail ? (
            <div className="mt-4">
              <Notification
                variant="error"
                title={job.message ?? "Processing error"}
                message={job.errorDetail}
              />
            </div>
          ) : job?.message ? (
            <p className="mt-4 text-xs text-zinc-400">
              Current stage ({job.stage}): <span className="text-zinc-200">{job.message}</span>
            </p>
          ) : null}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle as="h2">Extracted Video Metadata</CardTitle>
            <CardDescription>
              {asset
                ? `${asset.originalFilename} (${asset.mimeType})`
                : "Source media container details"}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {metadata ? (
              <dl className="divide-y divide-zinc-800 text-sm">
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Duration</dt>
                  <dd className="font-mono text-zinc-100">
                    {formatDurationMs(metadata.durationMs)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Resolution</dt>
                  <dd className="font-mono text-zinc-100">
                    {metadata.width} × {metadata.height} ({metadata.aspectRatio})
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Frame Rate (FPS)</dt>
                  <dd className="font-mono text-zinc-100">{metadata.fps} fps</dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Video Codec</dt>
                  <dd className="font-mono uppercase text-zinc-100">{metadata.codec}</dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Audio Codec &amp; Channels</dt>
                  <dd className="font-mono text-zinc-100">
                    {metadata.audioCodec.toUpperCase()} · {metadata.audioChannels} ch
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">Bitrate</dt>
                  <dd className="font-mono text-zinc-100">{metadata.bitrateKbps} kbps</dd>
                </div>
                <div className="flex items-center justify-between gap-4 py-2.5">
                  <dt className="text-zinc-400">File Size</dt>
                  <dd className="font-mono text-zinc-100">
                    {formatFileSizeBytes(metadata.fileSizeBytes)}
                  </dd>
                </div>
              </dl>
            ) : (
              <Notification
                variant="warning"
                title="Video metadata unavailable"
                message="ffprobe metadata could not be extracted for this asset because container validation failed."
              />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle as="h2">Recent Job Events Log</CardTitle>
            <CardDescription>
              Chronological stage checkpoints recorded for this project&apos;s processing job.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {bundle.jobEvents.length > 0 ? (
              <ol className="space-y-3">
                {bundle.jobEvents.map((event) => (
                  <li
                    key={event.id}
                    className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          className={[
                            "rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase",
                            EVENT_STAGE_BADGE_CLASSES[event.stage],
                          ].join(" ")}
                        >
                          {event.stage}
                        </span>
                        <span className="text-sm font-medium text-zinc-100">{event.label}</span>
                      </div>
                      <time dateTime={event.timestamp} className="font-mono text-xs text-zinc-400">
                        {formatUtcTimestamp(event.timestamp)}
                      </time>
                    </div>
                    <p className="mt-1.5 text-xs text-zinc-400">{event.detail}</p>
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
