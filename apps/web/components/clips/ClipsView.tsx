"use client";

import { useEffect, useId, useMemo, useState } from "react";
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
  CLIP_SIGNAL_METADATA,
  DEV_FIXTURE_PROJECTS,
  formatDurationMs,
  formatTimestampMs,
  getProjectFixturesBundle,
  parseTimestampToMs,
} from "@/lib/dev-fixtures";
import { CLIP_SIGNAL_KEYS, type ClipApprovalStatus } from "@/lib/types/domain";

const DEFAULT_PROJECT_ID = "proj-1";

interface BoundaryDraft {
  readonly startInput: string;
  readonly endInput: string;
}

const APPROVAL_BADGE_CLASSES: Record<ClipApprovalStatus, string> = {
  approved: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  rejected: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  pending: "border-zinc-700 bg-zinc-800/80 text-zinc-300",
};

const APPROVAL_LABELS: Record<ClipApprovalStatus, string> = {
  approved: "Approved",
  rejected: "Rejected",
  pending: "Pending Review",
};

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

export function ClipsView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const selectId = useId();
  const [selectedProjectId, setSelectedProjectId] = useState<string>(DEFAULT_PROJECT_ID);
  const [approvalByClipId, setApprovalByClipId] = useState<Record<string, ClipApprovalStatus>>({});
  const [boundaryDrafts, setBoundaryDrafts] = useState<Record<string, BoundaryDraft>>({});
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const paramProject = new URLSearchParams(window.location.search).get("project");
    if (paramProject && DEV_FIXTURE_PROJECTS.some((item) => item.id === paramProject)) {
      setSelectedProjectId(paramProject);
    }
  }, []);

  const bundle = getProjectFixturesBundle(selectedProjectId);
  const selectedProject = bundle.project;
  const asset = bundle.asset;

  const rankedClips = useMemo(
    () => [...bundle.clipCandidates].sort((a, b) => b.compositeScore - a.compositeScore),
    [bundle.clipCandidates],
  );

  const maxDurationMs = useMemo(() => {
    if (asset?.metadata?.durationMs !== undefined) {
      return asset.metadata.durationMs;
    }
    const maxClipEnd = rankedClips.reduce((max, clip) => Math.max(max, clip.endMs), 0);
    return maxClipEnd > 0 ? maxClipEnd : 600000;
  }, [asset, rankedClips]);

  function handleApprovalChange(clipId: string, clipTitle: string, nextStatus: ClipApprovalStatus) {
    setApprovalByClipId((prev) => ({
      ...prev,
      [clipId]: nextStatus,
    }));
    setBannerMessage(
      nextStatus === "approved"
        ? `Clip approved: "${clipTitle}" (Phase 2 local preview).`
        : `Clip rejected: "${clipTitle}" (Phase 2 local preview).`,
    );
  }

  function handleBoundaryInputChange(
    clipId: string,
    defaultStartMs: number,
    defaultEndMs: number,
    field: "startInput" | "endInput",
    value: string,
  ) {
    setBoundaryDrafts((prev) => {
      const existing = prev[clipId] ?? {
        startInput: formatTimestampMs(defaultStartMs),
        endInput: formatTimestampMs(defaultEndMs),
      };
      return {
        ...prev,
        [clipId]: {
          ...existing,
          [field]: value,
        },
      };
    });
  }

  function handleResetBoundaries(clipId: string, defaultStartMs: number, defaultEndMs: number) {
    setBoundaryDrafts((prev) => ({
      ...prev,
      [clipId]: {
        startInput: formatTimestampMs(defaultStartMs),
        endInput: formatTimestampMs(defaultEndMs),
      },
    }));
  }

  const headerBlock = (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Clip Intelligence
          </p>
          <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[11px] font-medium text-zinc-300">
            Controlled Dev Fixture
          </span>
        </div>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">Clip Candidates</h1>
        <p className="mt-1 text-sm text-zinc-400">
          Ranked short-form candidates with 7 independent explainable quality signals and
          timestamped evidence.
        </p>
      </div>

      <div className="w-full sm:w-80">
        <label htmlFor={selectId} className="mb-1.5 block text-xs font-medium text-zinc-300">
          Project
        </label>
        <select
          id={selectId}
          value={selectedProjectId}
          onChange={(event) => {
            setSelectedProjectId(event.target.value);
            setBannerMessage(null);
          }}
          className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
        >
          {DEV_FIXTURE_PROJECTS.map((project) => (
            <option key={project.id} value={project.id}>
              {project.title}
            </option>
          ))}
        </select>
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
          message="Simulated Phase 2 error state. Retry to restore controlled fixture clip scoring data."
          onRetry={resetPreviewState}
          retryLabel="Restore Preview"
        />
      </div>
    );
  }

  if (previewState === "empty" || rankedClips.length === 0) {
    return (
      <div className="space-y-6">
        {headerBlock}
        <EmptyState
          title={
            previewState === "empty"
              ? "No clip candidates in empty preview mode"
              : `No scored clips yet for ${selectedProject?.title ?? selectedProjectId}`
          }
          description={
            previewState === "empty"
              ? "Switch preview mode back to Populated to review ranked candidates, boundary controls, and 7-dimension signal breakdowns."
              : "This fixture project has not completed clip scoring yet. Select a completed project such as proj-1 or inspect its job status."
          }
          action={
            <>
              {previewState === "empty" ? (
                <Button type="button" variant="secondary" onClick={resetPreviewState}>
                  Restore Fixture Data
                </Button>
              ) : (
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => setSelectedProjectId(DEFAULT_PROJECT_ID)}
                >
                  Switch to Completed Fixture (proj-1)
                </Button>
              )}
              <ButtonLink href="/upload" variant="primary">
                Upload Source Video
              </ButtonLink>
            </>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {headerBlock}

      <Notification
        variant="info"
        title="Explainable Scoring Indicators"
        message="All 7 dimensions are transparent editorial quality indicators backed by timestamped evidence—never opaque predictions or guaranteed performance outcomes. Source media remains immutable; boundary and approval edits are Phase 2 client-side preview actions."
      />

      {bannerMessage ? (
        <SuccessBanner message={bannerMessage} onDismiss={() => setBannerMessage(null)} />
      ) : null}

      <div className="space-y-6">
        {rankedClips.map((clip, index) => {
          const currentStatus = approvalByClipId[clip.id] ?? clip.approvalStatus;
          const draft = boundaryDrafts[clip.id] ?? {
            startInput: formatTimestampMs(clip.startMs),
            endInput: formatTimestampMs(clip.endMs),
          };
          const validation = validateBoundaryDraft(draft, maxDurationMs);
          const isValidRange =
            validation.startError === undefined &&
            validation.endError === undefined &&
            validation.rangeError === undefined &&
            validation.startMs !== null &&
            validation.endMs !== null;

          const effectiveStartMs =
            isValidRange && validation.startMs !== null ? validation.startMs : clip.startMs;
          const effectiveEndMs =
            isValidRange && validation.endMs !== null ? validation.endMs : clip.endMs;
          const durationMs = Math.max(0, effectiveEndMs - effectiveStartMs);
          const hasEditedBoundaries =
            draft.startInput !== formatTimestampMs(clip.startMs) ||
            draft.endInput !== formatTimestampMs(clip.endMs);

          return (
            <Card key={clip.id} aria-labelledby={`clip-title-${clip.id}`}>
              <CardHeader>
                <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-md border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 font-mono text-xs font-semibold text-sky-300">
                        Rank #{index + 1}
                      </span>
                      <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2.5 py-0.5 font-mono text-xs font-semibold text-zinc-100">
                        Composite {clip.compositeScore}/100
                      </span>
                      <span
                        className={[
                          "rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
                          APPROVAL_BADGE_CLASSES[currentStatus],
                        ].join(" ")}
                      >
                        {APPROVAL_LABELS[currentStatus]}
                      </span>
                      <span className="font-mono text-xs text-zinc-400">
                        {formatTimestampMs(effectiveStartMs)} – {formatTimestampMs(effectiveEndMs)}{" "}
                        ({formatDurationMs(durationMs)})
                      </span>
                    </div>
                    <CardTitle id={`clip-title-${clip.id}`} as="h2" className="text-lg">
                      {clip.title}
                    </CardTitle>
                    <CardDescription>{clip.rationale}</CardDescription>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      variant={currentStatus === "approved" ? "primary" : "secondary"}
                      size="sm"
                      aria-pressed={currentStatus === "approved"}
                      onClick={() => handleApprovalChange(clip.id, clip.title, "approved")}
                    >
                      Approve
                    </Button>
                    <Button
                      type="button"
                      variant={currentStatus === "rejected" ? "danger" : "secondary"}
                      size="sm"
                      aria-pressed={currentStatus === "rejected"}
                      onClick={() => handleApprovalChange(clip.id, clip.title, "rejected")}
                    >
                      Reject
                    </Button>
                  </div>
                </div>
              </CardHeader>

              <CardContent className="space-y-5">
                <div className="grid gap-4 lg:grid-cols-2">
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      Transcript Excerpt
                    </h3>
                    <blockquote className="mt-2 text-sm leading-relaxed text-zinc-200">
                      &ldquo;{clip.transcriptExcerpt}&rdquo;
                    </blockquote>
                  </div>

                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      Potential Weaknesses &amp; Context Notes
                    </h3>
                    {clip.potentialWeaknesses.length > 0 ? (
                      <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs text-zinc-300">
                        {clip.potentialWeaknesses.map((weakness) => (
                          <li key={weakness}>{weakness}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-2 text-xs text-zinc-400">No major weaknesses noted.</p>
                    )}
                  </div>
                </div>

                <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-zinc-100">
                        Boundary Preview Controls
                      </h3>
                      <p className="text-xs text-zinc-400">
                        Adjust start/end timestamps (MM:SS or seconds) within 00:00 –{" "}
                        {formatTimestampMs(maxDurationMs)}. Source media stays untouched.
                      </p>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-xs text-sky-300">
                        Preview duration: {formatDurationMs(durationMs)}
                      </span>
                      {hasEditedBoundaries ? (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => handleResetBoundaries(clip.id, clip.startMs, clip.endMs)}
                        >
                          Reset Boundaries
                        </Button>
                      ) : null}
                    </div>
                  </div>

                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    <Input
                      label="Start timestamp"
                      value={draft.startInput}
                      error={validation.startError}
                      onChange={(event) =>
                        handleBoundaryInputChange(
                          clip.id,
                          clip.startMs,
                          clip.endMs,
                          "startInput",
                          event.target.value,
                        )
                      }
                      placeholder="01:18"
                    />
                    <Input
                      label="End timestamp"
                      value={draft.endInput}
                      error={validation.endError}
                      onChange={(event) =>
                        handleBoundaryInputChange(
                          clip.id,
                          clip.startMs,
                          clip.endMs,
                          "endInput",
                          event.target.value,
                        )
                      }
                      placeholder="02:04"
                    />
                  </div>

                  {validation.rangeError ? (
                    <p role="alert" className="mt-2 text-xs font-medium text-rose-400">
                      {validation.rangeError}
                    </p>
                  ) : null}
                </div>

                <div>
                  <h3 className="text-sm font-semibold text-zinc-100">
                    7-Dimension Explainable Score Breakdown
                  </h3>
                  <div className="mt-3 grid gap-3 md:grid-cols-2">
                    {CLIP_SIGNAL_KEYS.map((signalKey) => {
                      const signal = clip.signals[signalKey];
                      const meta = CLIP_SIGNAL_METADATA[signalKey];
                      return (
                        <div
                          key={signalKey}
                          className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-semibold text-zinc-100">
                              {meta.label}
                            </span>
                            <span className="font-mono text-xs font-semibold text-sky-300">
                              {signal.score}/100
                            </span>
                          </div>
                          <div
                            role="progressbar"
                            aria-label={`${meta.label} score`}
                            aria-valuemin={0}
                            aria-valuemax={100}
                            aria-valuenow={signal.score}
                            className="mt-2 h-2 w-full overflow-hidden rounded-full bg-zinc-800"
                          >
                            <div
                              className="h-full rounded-full bg-sky-400 transition-all"
                              style={{ width: `${Math.max(0, Math.min(100, signal.score))}%` }}
                            />
                          </div>
                          <p className="mt-2 text-xs text-zinc-300">{signal.rationale}</p>
                          <div className="mt-2 flex flex-wrap items-center gap-1.5">
                            <span className="text-[11px] text-zinc-500">Evidence:</span>
                            {signal.evidenceTimestampsMs.map((tsMs) => (
                              <span
                                key={tsMs}
                                className="rounded bg-zinc-900 px-1.5 py-0.5 font-mono text-[11px] text-zinc-300"
                              >
                                {formatTimestampMs(tsMs)}
                              </span>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
