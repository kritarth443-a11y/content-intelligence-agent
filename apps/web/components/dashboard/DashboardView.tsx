"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { HealthStatusCard } from "@/components/HealthStatusCard";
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
  DEV_FIXTURE_ACTIVITY_EVENTS,
  DEV_FIXTURE_JOBS,
  DEV_FIXTURE_PROJECTS,
  DEV_FIXTURE_VIDEOS,
} from "@/lib/dev-fixtures";
import type { ActivityEventType, JobStatus } from "@/lib/types/domain";

const ACTIVE_JOB_STATUSES = new Set<JobStatus>(["PENDING", "VALIDATING", "PROCESSING"]);
const FAILED_JOB_STATUSES = new Set<JobStatus>(["FAILED", "CANCELLED"]);

function getStatusBadgeClass(status: JobStatus | undefined): string {
  switch (status) {
    case "COMPLETED":
      return "border-emerald-500/30 bg-emerald-500/15 text-emerald-300";
    case "PROCESSING":
    case "VALIDATING":
    case "PENDING":
      return "border-sky-500/30 bg-sky-500/15 text-sky-300";
    case "FAILED":
    case "CANCELLED":
      return "border-rose-500/30 bg-rose-500/15 text-rose-300";
    default:
      return "border-zinc-700 bg-zinc-800/80 text-zinc-300";
  }
}

function getActivityTypeLabel(type: ActivityEventType): string {
  switch (type) {
    case "upload":
      return "Upload";
    case "processing":
      return "Processing";
    case "analysis":
      return "Analysis";
    case "clip_review":
      return "Clip Review";
    case "error":
      return "Error";
  }
}

function getActivityTypeBadgeClass(type: ActivityEventType): string {
  switch (type) {
    case "error":
      return "border-rose-500/30 bg-rose-500/15 text-rose-300";
    case "processing":
      return "border-sky-500/30 bg-sky-500/15 text-sky-300";
    case "clip_review":
      return "border-violet-500/30 bg-violet-500/15 text-violet-300";
    case "analysis":
      return "border-emerald-500/30 bg-emerald-500/15 text-emerald-300";
    case "upload":
      return "border-zinc-700 bg-zinc-800 text-zinc-300";
  }
}

function formatUtcTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
    hour12: false,
  });
}

export function DashboardView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const [retryNotice, setRetryNotice] = useState<string | null>(null);
  const [retriedJobIds, setRetriedJobIds] = useState<ReadonlyArray<string>>([]);

  const metrics = useMemo(() => {
    const totalProjects = DEV_FIXTURE_PROJECTS.length;
    const totalVideos = DEV_FIXTURE_VIDEOS.length;
    const activeProcessingJobs = DEV_FIXTURE_JOBS.filter((job) =>
      ACTIVE_JOB_STATUSES.has(job.status),
    ).length;
    const failedJobs = DEV_FIXTURE_JOBS.filter((job) => FAILED_JOB_STATUSES.has(job.status)).length;

    return [
      {
        label: "Total Projects",
        value: totalProjects,
        hint: "Controlled dev fixtures",
        tone: "text-zinc-50",
      },
      {
        label: "Total Videos",
        value: totalVideos,
        hint: "Registered source media",
        tone: "text-zinc-50",
      },
      {
        label: "Active Processing Jobs",
        value: activeProcessingJobs,
        hint: "Pending, validating, or running",
        tone: "text-sky-300",
      },
      {
        label: "Failed Jobs",
        value: failedJobs,
        hint: "Require inspection or retry",
        tone: failedJobs > 0 ? "text-rose-300" : "text-zinc-50",
      },
    ] as const;
  }, []);

  const failedJobs = useMemo(
    () => DEV_FIXTURE_JOBS.filter((job) => FAILED_JOB_STATUSES.has(job.status)),
    [],
  );

  const assetById = useMemo(
    () => new Map(DEV_FIXTURE_VIDEOS.map((video) => [video.id, video])),
    [],
  );

  function handleRetryFailedJob(jobId: string, filename: string) {
    setRetriedJobIds((prev) => (prev.includes(jobId) ? prev : [...prev, jobId]));
    setRetryNotice(`Preview retry queued for ${filename} — connects to ARQ in Phase 3/4.`);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Workspace Overview
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">
            Creator Dashboard
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Central launchpad for video ingestion, topic intelligence, and explainable short-form
            clip review.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <ButtonLink href="/projects" variant="secondary" size="sm">
            Browse Projects
          </ButtonLink>
          <ButtonLink href="/upload" variant="primary" size="sm">
            Quick Upload
          </ButtonLink>
        </div>
      </div>

      {retryNotice ? (
        <SuccessBanner
          title="Retry Queued (Preview)"
          message={retryNotice}
          onDismiss={() => setRetryNotice(null)}
        />
      ) : null}

      {previewState === "loading" ? (
        <LoadingState
          variant="skeleton"
          rows={5}
          label="Loading creator dashboard metrics and recent activity..."
        />
      ) : null}

      {previewState === "error" ? (
        <ErrorState
          title="Unable to load workspace overview"
          message="Simulated preview error while loading dashboard fixtures. Retry to restore the populated preview."
          onRetry={resetPreviewState}
          retryLabel="Restore Populated Preview"
        />
      ) : null}

      {previewState === "empty" ? (
        <EmptyState
          title="No projects in this workspace yet"
          description="Upload a long-form recording to inspect metadata extraction, transcript generation, and 7-signal clip recommendations."
          action={
            <>
              <ButtonLink href="/upload" variant="primary" size="md">
                Upload First Video
              </ButtonLink>
              <ButtonLink href="/projects" variant="secondary" size="md">
                View Projects
              </ButtonLink>
            </>
          }
        />
      ) : null}

      {previewState === "populated" ? (
        <div className="space-y-6">
          <section aria-label="Workspace Summary Metrics">
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {metrics.map((metric) => (
                <Card key={metric.label} padding="sm">
                  <p className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    {metric.label}
                  </p>
                  <p className={`mt-2 text-3xl font-semibold tracking-tight ${metric.tone}`}>
                    {metric.value}
                  </p>
                  <p className="mt-1 text-xs text-zinc-400">{metric.hint}</p>
                </Card>
              ))}
            </div>
          </section>

          {failedJobs.length > 0 ? (
            <section aria-label="Failed Jobs Alert" className="space-y-3">
              <div
                role="alert"
                className="rounded-xl border border-rose-500/40 bg-rose-950/30 p-5 text-rose-100"
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="space-y-1">
                    <h2 className="text-base font-semibold text-rose-100">
                      Failed Jobs Attention Needed ({failedJobs.length})
                    </h2>
                    <p className="text-sm text-rose-200/90">
                      Inspect failed validation or worker runs before re-queuing source media.
                    </p>
                  </div>
                </div>

                <ul className="mt-4 space-y-3">
                  {failedJobs.map((job) => {
                    const asset = assetById.get(job.mediaAssetId);
                    const filename = asset?.originalFilename ?? job.mediaAssetId;
                    const alreadyRetried = retriedJobIds.includes(job.id);

                    return (
                      <li
                        key={job.id}
                        className="flex flex-col gap-3 rounded-lg border border-rose-500/30 bg-zinc-950/70 p-4 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-sm font-medium text-zinc-100">
                              {filename}
                            </span>
                            <span className="rounded-full border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-[11px] font-semibold text-rose-300">
                              {job.status}
                            </span>
                          </div>
                          <p className="text-xs text-rose-200/90">
                            {job.errorDetail ??
                              job.message ??
                              "Processing failed during validation."}
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-2 shrink-0">
                          <ButtonLink
                            href={`/projects/${job.projectId}`}
                            variant="secondary"
                            size="sm"
                          >
                            Inspect Project
                          </ButtonLink>
                          <Button
                            variant="danger"
                            size="sm"
                            onClick={() => handleRetryFailedJob(job.id, filename)}
                          >
                            {alreadyRetried
                              ? "Retry Queued (Preview)"
                              : "Retry Failed Job (Preview)"}
                          </Button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
              <Notification
                variant="warning"
                title="Phase 2 UI Preview Notice"
                message="Job retry actions run locally in preview mode. Live ARQ task dispatch connects in Phase 3/4."
              />
            </section>
          ) : null}

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <CardTitle as="h2">Recent Projects</CardTitle>
                    <CardDescription>
                      Fixture workspace projects with current processing status.
                    </CardDescription>
                  </div>
                  <ButtonLink href="/projects" variant="ghost" size="sm">
                    View All
                  </ButtonLink>
                </div>
              </CardHeader>
              <CardContent>
                <ul className="divide-y divide-zinc-800">
                  {DEV_FIXTURE_PROJECTS.map((project) => {
                    const statusLabel = project.activeJobStatus ?? "DRAFT";
                    return (
                      <li key={project.id} className="py-3.5 first:pt-0 last:pb-0">
                        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                          <div className="min-w-0">
                            <Link
                              href={`/projects/${project.id}`}
                              className="text-sm font-semibold text-zinc-100 transition-colors hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded"
                            >
                              {project.title}
                            </Link>
                            <p className="mt-1 line-clamp-2 text-xs text-zinc-400">
                              {project.description}
                            </p>
                            <p className="mt-1.5 text-[11px] text-zinc-500">
                              {project.assetCount} {project.assetCount === 1 ? "video" : "videos"} ·
                              Updated {formatUtcTimestamp(project.updatedAt)} UTC
                            </p>
                          </div>
                          <span
                            className={`inline-flex shrink-0 self-start rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${getStatusBadgeClass(project.activeJobStatus)}`}
                          >
                            {statusLabel}
                          </span>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle as="h2">Recent Activity</CardTitle>
                <CardDescription>
                  Chronological fixture log across uploads, analysis, and clip scoring.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <ul className="space-y-3">
                  {DEV_FIXTURE_ACTIVITY_EVENTS.map((event) => (
                    <li
                      key={event.id}
                      className="rounded-lg border border-zinc-800/90 bg-zinc-950/60 p-3.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span
                          className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${getActivityTypeBadgeClass(event.type)}`}
                        >
                          {getActivityTypeLabel(event.type)}
                        </span>
                        <time dateTime={event.timestamp} className="text-[11px] text-zinc-500">
                          {formatUtcTimestamp(event.timestamp)} UTC
                        </time>
                      </div>
                      <p className="mt-2 text-sm text-zinc-200">{event.message}</p>
                      <Link
                        href={`/projects/${event.projectId}`}
                        className="mt-1.5 inline-block text-xs font-medium text-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded"
                      >
                        {event.projectTitle}
                      </Link>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          </div>
        </div>
      ) : null}

      <section aria-label="Backend Connectivity" className="space-y-3">
        <Card>
          <CardHeader>
            <CardTitle as="h2">Backend Connectivity &amp; System Readiness</CardTitle>
            <CardDescription>
              Live readiness probe against the FastAPI, PostgreSQL, and Redis health endpoint.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <HealthStatusCard />
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
