import type {
  ClipCandidate,
  ContentInsight,
  JobEvent,
  MediaAsset,
  ProcessingJob,
  Project,
  TranscriptSegment,
} from "@/lib/types/domain";
import {
  DEV_FIXTURE_CLIP_CANDIDATES,
  DEV_FIXTURE_CONTENT_INSIGHTS,
  DEV_FIXTURE_JOBS,
  DEV_FIXTURE_JOB_EVENTS,
  DEV_FIXTURE_MEDIA_ASSETS,
  DEV_FIXTURE_PROJECTS,
  DEV_FIXTURE_TRANSCRIPTS_BY_PROJECT,
  type DevFixtureSource,
} from "./workspace";

function padTwoDigits(value: number): string {
  return String(value).padStart(2, "0");
}

export function formatTimestampMs(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) {
    return "00:00";
  }

  const totalSeconds = Math.floor(ms / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;

  if (hours > 0) {
    return `${padTwoDigits(hours)}:${padTwoDigits(minutes)}:${padTwoDigits(seconds)}`;
  }
  return `${padTwoDigits(minutes)}:${padTwoDigits(seconds)}`;
}

export function formatDurationMs(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) {
    return "0s";
  }

  const totalSeconds = Math.round(ms / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;

  if (hours > 0) {
    return `${hours}h ${padTwoDigits(minutes)}m ${padTwoDigits(seconds)}s`;
  }
  if (minutes > 0) {
    return `${minutes}m ${padTwoDigits(seconds)}s`;
  }
  return `${seconds}s`;
}

export function parseTimestampToMs(raw: string): number | null {
  const trimmed = raw.trim();
  if (trimmed.length === 0) {
    return null;
  }

  if (/^\d+(?:\.\d+)?$/.test(trimmed)) {
    const numericSeconds = Number(trimmed);
    if (!Number.isFinite(numericSeconds) || numericSeconds < 0) {
      return null;
    }
    const ms = Math.round(numericSeconds * 1000);
    return Number.isFinite(ms) ? ms : null;
  }

  const parts = trimmed.split(":");
  if (parts.length !== 2 && parts.length !== 3) {
    return null;
  }

  const parsedParts: number[] = [];
  for (const part of parts) {
    if (!/^\d+$/.test(part)) {
      return null;
    }
    parsedParts.push(Number(part));
  }

  if (parsedParts.length === 2) {
    const minutes = parsedParts[0];
    const seconds = parsedParts[1];
    if (minutes === undefined || seconds === undefined || seconds >= 60) {
      return null;
    }
    const ms = (minutes * 60 + seconds) * 1000;
    return Number.isFinite(ms) ? ms : null;
  }

  const hours = parsedParts[0];
  const minutes = parsedParts[1];
  const seconds = parsedParts[2];
  if (
    hours === undefined ||
    minutes === undefined ||
    seconds === undefined ||
    minutes >= 60 ||
    seconds >= 60
  ) {
    return null;
  }
  const ms = (hours * 3600 + minutes * 60 + seconds) * 1000;
  return Number.isFinite(ms) ? ms : null;
}

export function formatFileSizeBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) {
    return "0 B";
  }

  const units = ["B", "KB", "MB", "GB", "TB"] as const;
  let value = bytes;
  let unitIndex = 0;

  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024;
    unitIndex += 1;
  }

  const unit = units[unitIndex] ?? "B";
  if (unitIndex === 0) {
    return `${Math.round(value)} ${unit}`;
  }
  return `${value.toFixed(1)} ${unit}`;
}

export interface ProjectFixturesBundle {
  readonly project: (Project & { readonly source: DevFixtureSource }) | undefined;
  readonly asset: (MediaAsset & { readonly source: DevFixtureSource }) | undefined;
  readonly video: (MediaAsset & { readonly source: DevFixtureSource }) | undefined;
  readonly job: (ProcessingJob & { readonly source: DevFixtureSource }) | undefined;
  readonly jobEvents: ReadonlyArray<JobEvent & { readonly source: DevFixtureSource }>;
  readonly transcriptSegments: ReadonlyArray<
    TranscriptSegment & { readonly source: DevFixtureSource }
  >;
  readonly contentInsight: (ContentInsight & { readonly source: DevFixtureSource }) | undefined;
  readonly clipCandidates: ReadonlyArray<ClipCandidate & { readonly source: DevFixtureSource }>;
}

export function getProjectFixturesBundle(projectId: string): ProjectFixturesBundle {
  const project = DEV_FIXTURE_PROJECTS.find((item) => item.id === projectId);
  const asset = DEV_FIXTURE_MEDIA_ASSETS.find((item) => item.projectId === projectId);
  const job = DEV_FIXTURE_JOBS.find((item) => item.projectId === projectId);
  const jobEvents = DEV_FIXTURE_JOB_EVENTS.filter((item) => item.projectId === projectId);
  const transcriptSegments = DEV_FIXTURE_TRANSCRIPTS_BY_PROJECT[projectId] ?? [];
  const contentInsight = DEV_FIXTURE_CONTENT_INSIGHTS.find((item) => item.projectId === projectId);
  const clipCandidates = DEV_FIXTURE_CLIP_CANDIDATES.filter((item) => item.projectId === projectId);

  return {
    project,
    asset,
    video: asset,
    job,
    jobEvents,
    transcriptSegments,
    contentInsight,
    clipCandidates,
  };
}
