"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useOptionalAuth } from "@/components/auth";
import {
  Button,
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
  getStyleCoachingReport,
  listProjectStyleCoaching,
  listProjects,
  listProjectVideos,
  triggerStyleCoaching,
  updateStyleCoachingAction,
  type ApiProject,
  type ApiStyleBlueprint,
  type ApiStyleCoachingAction,
  type ApiStyleCoachingReport,
  type ApiVideo,
  type StyleActionCategory,
  type StyleActionStatus,
} from "@/lib/api-client";
import { formatTimestampMs } from "@/lib/format";

const POLL_INTERVAL_MS = 2500;

const CATEGORY_OPTIONS: ReadonlyArray<{ value: "all" | StyleActionCategory; label: string }> = [
  { value: "all", label: "All Categories" },
  { value: "hook_delay", label: "Hook Delay" },
  { value: "cut_rhythm", label: "Cut Rhythm" },
  { value: "dead_air", label: "Dead Air" },
  { value: "speaking_pace", label: "Speaking Pace" },
  { value: "loudness", label: "Loudness" },
  { value: "narrative_structure", label: "Narrative" },
  { value: "caption_pacing", label: "Captions" },
  { value: "cta_placement", label: "CTA" },
];

const SEVERITY_BADGES: Record<
  "on_target" | "minor_gap" | "major_gap",
  { label: string; cls: string }
> = {
  on_target: {
    label: "On Target",
    cls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  },
  minor_gap: {
    label: "Minor Gap",
    cls: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  },
  major_gap: {
    label: "Major Gap",
    cls: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  },
};

export interface CoachingTabProps {
  blueprints: ApiStyleBlueprint[];
  initialProjectId?: string;
  initialVideoId?: string;
}

export function CoachingTab({ blueprints, initialProjectId, initialVideoId }: CoachingTabProps) {
  const authCtx = useOptionalAuth();
  const auth = authCtx?.auth ?? null;
  const canTrigger = !auth || authCtx?.hasPermission("job.trigger");
  const canWrite = !auth || authCtx?.hasPermission("project.write");

  const readyBlueprints = blueprints.filter((b) => b.status === "ready");

  const [projects, setProjects] = useState<ApiProject[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>(initialProjectId ?? "");
  const [videos, setVideos] = useState<ApiVideo[]>([]);
  const [selectedVideoId, setSelectedVideoId] = useState<string>(initialVideoId ?? "");
  const [selectedBlueprintId, setSelectedBlueprintId] = useState<string>(
    readyBlueprints[0]?.id ?? "",
  );

  const [reports, setReports] = useState<ApiStyleCoachingReport[]>([]);
  const [activeReportId, setActiveReportId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [categoryFilter, setCategoryFilter] = useState<"all" | StyleActionCategory>("all");
  const [priorityFilter, setPriorityFilter] = useState<"all" | "high" | "medium" | "low">("all");
  const [running, setRunning] = useState(false);
  const [updatingActionId, setUpdatingActionId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedBlueprintId && readyBlueprints[0]) {
      setSelectedBlueprintId(readyBlueprints[0].id);
    }
  }, [readyBlueprints, selectedBlueprintId]);

  const loadProjectsAndContext = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const projRes = await listProjects({ limit: 50 });
      setProjects(projRes.items);
      const targetProjId =
        initialProjectId && projRes.items.some((p) => p.id === initialProjectId)
          ? initialProjectId
          : (projRes.items[0]?.id ?? "");
      setSelectedProjectId(targetProjId);

      if (targetProjId) {
        const [vidRes, repRes] = await Promise.all([
          listProjectVideos(targetProjId),
          listProjectStyleCoaching(targetProjId),
        ]);
        setVideos(vidRes.items);
        setSelectedVideoId(
          initialVideoId && vidRes.items.some((v) => v.id === initialVideoId)
            ? initialVideoId
            : (vidRes.items[0]?.id ?? ""),
        );
        setReports(repRes.items);
        setActiveReportId(repRes.items[0]?.id ?? "");
      } else {
        setVideos([]);
        setReports([]);
      }
    } catch (err) {
      setLoadError(
        err instanceof ApiClientError ? err.message : "Could not load projects for style coaching.",
      );
    } finally {
      setLoading(false);
    }
  }, [initialProjectId, initialVideoId]);

  useEffect(() => {
    void loadProjectsAndContext();
  }, [loadProjectsAndContext]);

  async function handleProjectChange(projectId: string) {
    setSelectedProjectId(projectId);
    setActionError(null);
    if (!projectId) {
      setVideos([]);
      setReports([]);
      return;
    }
    try {
      const [vidRes, repRes] = await Promise.all([
        listProjectVideos(projectId),
        listProjectStyleCoaching(projectId),
      ]);
      setVideos(vidRes.items);
      setSelectedVideoId(vidRes.items[0]?.id ?? "");
      setReports(repRes.items);
      setActiveReportId(repRes.items[0]?.id ?? "");
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not load videos for selected project.",
      );
    }
  }

  const activeReport = reports.find((r) => r.id === activeReportId) ?? reports[0] ?? null;
  const activeReportIdToPoll = activeReport?.id;
  const activeReportStatus = activeReport?.status;

  useEffect(() => {
    if (
      !activeReportIdToPoll ||
      (activeReportStatus !== "queued" &&
        activeReportStatus !== "processing" &&
        activeReportStatus !== "retrying")
    ) {
      return;
    }
    const timer = setInterval(() => {
      void getStyleCoachingReport(activeReportIdToPoll)
        .then((fresh) => {
          setReports((prev) => prev.map((r) => (r.id === fresh.id ? fresh : r)));
        })
        .catch(() => {
          // Next poll interval retries
        });
    }, POLL_INTERVAL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [activeReportIdToPoll, activeReportStatus]);

  async function handleRunCoaching() {
    if (!selectedProjectId || !selectedVideoId || !selectedBlueprintId) {
      return;
    }
    setActionError(null);
    setSuccessMsg(null);
    setRunning(true);
    try {
      const triggered = await triggerStyleCoaching(selectedProjectId, {
        video_id: selectedVideoId,
        blueprint_id: selectedBlueprintId,
      });
      const rep = await getStyleCoachingReport(triggered.report_id);
      setReports((prev) => [rep, ...prev.filter((r) => r.id !== rep.id)]);
      setActiveReportId(rep.id);
      setSuccessMsg("Style Gap Analysis queued.");
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not trigger style gap analysis.",
      );
    } finally {
      setRunning(false);
    }
  }

  async function handleActionStatusChange(actionId: string, nextStatus: StyleActionStatus) {
    if (!activeReport) {
      return;
    }
    setUpdatingActionId(actionId);
    setActionError(null);
    try {
      const updated = await updateStyleCoachingAction(activeReport.id, actionId, nextStatus);
      setReports((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not update coaching action status.",
      );
    } finally {
      setUpdatingActionId(null);
    }
  }

  if (loading) {
    return <LoadingState variant="skeleton" rows={4} label="Loading style coaching workspace..." />;
  }

  if (loadError) {
    return (
      <ErrorState
        title="Unable to load Style Coach"
        message={loadError}
        onRetry={() => void loadProjectsAndContext()}
        retryLabel="Retry"
      />
    );
  }

  const recoverableDeadAir =
    activeReport && typeof activeReport.user_video_metrics.recoverable_dead_air_sec === "number"
      ? activeReport.user_video_metrics.recoverable_dead_air_sec
      : 0;

  const filteredActions: ApiStyleCoachingAction[] = (
    activeReport?.timestamped_actions ?? []
  ).filter((act) => {
    if (categoryFilter !== "all" && act.category !== categoryFilter) {
      return false;
    }
    if (priorityFilter !== "all" && act.priority !== priorityFilter) {
      return false;
    }
    return true;
  });

  return (
    <div className="space-y-6">
      {successMsg ? (
        <SuccessBanner message={successMsg} onDismiss={() => setSuccessMsg(null)} />
      ) : null}
      {actionError ? (
        <Notification variant="error" title="Style Coaching Error" description={actionError} />
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle as="h2">Compare Your Video Against a Blueprint</CardTitle>
          <CardDescription>
            Select a processed project video with a completed transcript and a ready Style
            Blueprint.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {readyBlueprints.length === 0 ? (
            <Notification
              variant="warning"
              title="No ready Style Blueprints"
              description="Create and extract at least one Style Blueprint in the Creator Style Blueprints tab before running gap analysis."
            />
          ) : null}

          <div className="grid gap-4 md:grid-cols-3">
            <div>
              <label
                htmlFor="coach-project-select"
                className="mb-1.5 block text-xs font-medium text-zinc-200"
              >
                Project
              </label>
              <select
                id="coach-project-select"
                value={selectedProjectId}
                onChange={(event) => void handleProjectChange(event.target.value)}
                className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                {projects.length === 0 ? <option value="">No projects found</option> : null}
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="coach-video-select"
                className="mb-1.5 block text-xs font-medium text-zinc-200"
              >
                Source Video
              </label>
              <select
                id="coach-video-select"
                value={selectedVideoId}
                onChange={(event) => setSelectedVideoId(event.target.value)}
                className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                {videos.length === 0 ? <option value="">No videos in project</option> : null}
                {videos.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.original_filename} ({v.status})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="coach-blueprint-select"
                className="mb-1.5 block text-xs font-medium text-zinc-200"
              >
                Ready Style Blueprint
              </label>
              <select
                id="coach-blueprint-select"
                value={selectedBlueprintId}
                onChange={(event) => setSelectedBlueprintId(event.target.value)}
                className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                {readyBlueprints.length === 0 ? (
                  <option value="">No ready blueprints</option>
                ) : null}
                {readyBlueprints.map((bp) => (
                  <option key={bp.id} value={bp.id}>
                    {bp.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            {canTrigger ? (
              <Button
                type="button"
                variant="primary"
                loading={running}
                disabled={!selectedProjectId || !selectedVideoId || !selectedBlueprintId}
                onClick={() => void handleRunCoaching()}
              >
                Run Style Gap Analysis
              </Button>
            ) : (
              <p className="text-xs text-zinc-400">Viewer role cannot launch new coaching runs.</p>
            )}

            {selectedProjectId ? (
              <div className="flex flex-wrap gap-2 text-xs">
                <Link
                  href={`/clips?project=${encodeURIComponent(selectedProjectId)}`}
                  className="rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 font-medium text-zinc-200 hover:bg-zinc-800"
                >
                  Open Clips (Phase 7)
                </Link>
                <Link
                  href={`/publishing?project=${encodeURIComponent(selectedProjectId)}`}
                  className="rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 font-medium text-zinc-200 hover:bg-zinc-800"
                >
                  Open Publishing (Phase 8)
                </Link>
                <Link
                  href="/exports"
                  className="rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 font-medium text-sky-300 hover:bg-zinc-800"
                >
                  Open Export Studio (Phase 9)
                </Link>
              </div>
            ) : null}
          </div>
        </CardContent>
      </Card>

      {!activeReport ? (
        <EmptyState
          title="No style coaching report yet"
          description="Run Style Gap Analysis to get a deterministic Style Alignment Score, side-by-side target table, and timestamped editing checklist."
        />
      ) : activeReport.status === "queued" || activeReport.status === "processing" ? (
        <LoadingState
          variant="skeleton"
          rows={4}
          label={`Style Gap Analysis ${activeReport.status}... measuring cuts, silence, loudness, and speech cadence.`}
        />
      ) : (
        <>
          <div className="grid gap-6 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle as="h2">Style Alignment Score</CardTitle>
                <CardDescription>
                  Style Alignment Fit — measures how closely pacing &amp; structure match your
                  blueprint, not a view or virality guarantee.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-baseline gap-2">
                  <span className="font-mono text-4xl font-bold text-sky-300">
                    {activeReport.alignment_score !== null
                      ? Number(activeReport.alignment_score).toFixed(1)
                      : "—"}
                  </span>
                  <span className="text-sm text-zinc-400">/ 100</span>
                </div>

                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                  Recoverable Dead Air:{" "}
                  <span className="font-mono font-semibold">{recoverableDeadAir.toFixed(1)}s</span>
                </div>

                <dl className="space-y-1.5 text-xs">
                  {Object.entries(activeReport.dimension_scores).map(([dim, score]) => (
                    <div key={dim} className="flex items-center justify-between">
                      <dt className="capitalize text-zinc-400">{dim.replace(/_/g, " ")}</dt>
                      <dd className="font-mono text-zinc-100">{Number(score).toFixed(1)} / 100</dd>
                    </div>
                  ))}
                </dl>
              </CardContent>
            </Card>

            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle as="h2">Your Video vs. Blueprint Target</CardTitle>
                <CardDescription>
                  Objective numeric pacing, dead air, loudness, and hook speed comparison.
                </CardDescription>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-zinc-800 text-zinc-400">
                      <th className="py-2 pr-3 font-medium">Metric</th>
                      <th className="py-2 pr-3 font-medium">Actual</th>
                      <th className="py-2 pr-3 font-medium">Reference Target</th>
                      <th className="py-2 pr-3 font-medium">Delta</th>
                      <th className="py-2 font-medium">Severity</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-800">
                    {activeReport.gap_analysis.map((item) => {
                      const badge = SEVERITY_BADGES[item.severity];
                      return (
                        <tr key={item.metric}>
                          <td className="py-2.5 pr-3 font-medium text-zinc-100">{item.label}</td>
                          <td className="py-2.5 pr-3 font-mono text-zinc-200">
                            {item.actual !== null ? `${item.actual} ${item.unit}` : "—"}
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-zinc-400">
                            {item.target_min !== null && item.target_max !== null
                              ? `${item.target_min}–${item.target_max} ${item.unit}`
                              : "—"}
                          </td>
                          <td className="py-2.5 pr-3 font-mono text-zinc-300">
                            {item.delta !== null
                              ? `${item.delta > 0 ? "+" : ""}${item.delta} ${item.unit}`
                              : "—"}
                          </td>
                          <td className="py-2.5">
                            <span
                              className={[
                                "inline-block rounded-full border px-2 py-0.5 text-[11px] font-semibold",
                                badge.cls,
                              ].join(" ")}
                            >
                              {badge.label}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle as="h2">
                  Timestamped Editing Coach Checklist ({filteredActions.length})
                </CardTitle>
                <CardDescription>
                  Actionable edits anchored to timestamps in your video transcript.
                </CardDescription>
              </div>
              <div className="flex flex-wrap gap-2">
                <select
                  aria-label="Filter coaching category"
                  value={categoryFilter}
                  onChange={(event) =>
                    setCategoryFilter(event.target.value as "all" | StyleActionCategory)
                  }
                  className="h-9 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 text-xs text-zinc-100"
                >
                  {CATEGORY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter coaching priority"
                  value={priorityFilter}
                  onChange={(event) =>
                    setPriorityFilter(event.target.value as "all" | "high" | "medium" | "low")
                  }
                  className="h-9 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 text-xs text-zinc-100"
                >
                  <option value="all">All Priorities</option>
                  <option value="high">High Priority</option>
                  <option value="medium">Medium Priority</option>
                  <option value="low">Low Priority</option>
                </select>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {filteredActions.length === 0 ? (
                <p className="text-xs text-zinc-400">
                  No coaching actions match the current filters.
                </p>
              ) : (
                filteredActions.map((act) => (
                  <article
                    key={act.id}
                    className="rounded-xl border border-zinc-800 bg-zinc-950/60 p-4 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <Link
                          href={`/analysis?project=${encodeURIComponent(activeReport.project_id)}&t=${Math.floor(act.start_ms / 1000)}`}
                          className="rounded bg-sky-500/15 px-2 py-0.5 font-mono font-semibold text-sky-300 hover:bg-sky-500/25"
                        >
                          {formatTimestampMs(act.start_ms)} – {formatTimestampMs(act.end_ms)}
                        </Link>
                        <span className="rounded border border-zinc-700 px-2 py-0.5 font-mono uppercase text-zinc-300">
                          {act.category}
                        </span>
                        <span className="rounded border border-zinc-700 px-2 py-0.5 font-mono uppercase text-amber-300">
                          {act.priority}
                        </span>
                        <span className="rounded bg-zinc-800 px-2 py-0.5 font-mono uppercase text-zinc-200">
                          {act.status}
                        </span>
                      </div>

                      {canWrite ? (
                        <div className="flex items-center gap-1.5">
                          {act.status !== "applied" ? (
                            <Button
                              type="button"
                              size="sm"
                              variant="primary"
                              loading={updatingActionId === act.id}
                              onClick={() => void handleActionStatusChange(act.id, "applied")}
                            >
                              Mark Applied
                            </Button>
                          ) : null}
                          {act.status !== "dismissed" ? (
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              loading={updatingActionId === act.id}
                              onClick={() => void handleActionStatusChange(act.id, "dismissed")}
                            >
                              Dismiss
                            </Button>
                          ) : null}
                          {act.status !== "open" ? (
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              loading={updatingActionId === act.id}
                              onClick={() => void handleActionStatusChange(act.id, "open")}
                            >
                              Reopen
                            </Button>
                          ) : null}
                        </div>
                      ) : null}
                    </div>

                    <p className="text-xs text-zinc-400">{act.observation}</p>
                    <p className="text-sm font-medium text-zinc-100">{act.recommended_edit}</p>
                    <p className="text-xs text-emerald-300">
                      Expected structural effect: {act.expected_structural_effect} (
                      {act.reference_target_summary})
                    </p>
                  </article>
                ))
              )}

              {activeReport.limitations_disclosure ? (
                <Notification
                  variant="info"
                  title="Coaching Scope Disclosure"
                  description={activeReport.limitations_disclosure}
                />
              ) : null}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
