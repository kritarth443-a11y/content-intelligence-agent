"use client";

import { useCallback, useEffect, useState } from "react";
import { useOptionalAuth } from "@/components/auth";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  LoadingState,
  Notification,
  SuccessBanner,
} from "@/components/ui";
import {
  ApiClientError,
  discardDeadLetterJob,
  getOpsDeepHealth,
  listDeadLetterJobs,
  listOpsFeedback,
  replayDeadLetterJob,
  triageFeedback,
  type ApiDeadLetterJob,
  type ApiDeepHealthResponse,
  type ApiFeedbackItem,
  type FeedbackStatus,
} from "@/lib/api-client";

export function OpsHealthPanel() {
  const authCtx = useOptionalAuth();
  const canInspectOps = authCtx?.hasPermission("audit.read") ?? false;
  const canReplay = authCtx?.hasPermission("job.trigger") ?? false;
  const canTriage = authCtx?.hasPermission("workspace.update") ?? false;

  const [health, setHealth] = useState<ApiDeepHealthResponse | null>(null);
  const [dlqJobs, setDlqJobs] = useState<ApiDeadLetterJob[]>([]);
  const [feedbackItems, setFeedbackItems] = useState<ApiFeedbackItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!canInspectOps) {
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const [h, dlq, fb] = await Promise.all([
        getOpsDeepHealth(),
        listDeadLetterJobs(),
        listOpsFeedback(),
      ]);
      setHealth(h);
      setDlqJobs(dlq.items);
      setFeedbackItems(fb.items);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError ? err.message : "Unable to load operational telemetry.",
      );
    } finally {
      setLoading(false);
    }
  }, [canInspectOps]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleReplay(dlqId: string) {
    setErrorMsg(null);
    try {
      await replayDeadLetterJob(dlqId, "Replayed from Operations console");
      setBanner("Dead-letter job re-queued for execution.");
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to replay DLQ job.");
    }
  }

  async function handleDiscard(dlqId: string) {
    setErrorMsg(null);
    try {
      await discardDeadLetterJob(dlqId, "Discarded from Operations console");
      setBanner("Dead-letter job marked discarded.");
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to discard DLQ job.");
    }
  }

  async function handleFeedbackStatus(feedbackId: string, nextStatus: FeedbackStatus) {
    setErrorMsg(null);
    try {
      await triageFeedback(feedbackId, nextStatus);
      setBanner(`Feedback updated to ${nextStatus}.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to update feedback.");
    }
  }

  if (!canInspectOps) {
    return (
      <Notification
        variant="info"
        title="Admin / Owner Access Required"
        message="Operational diagnostics, DLQ replay, and feedback triage require audit.read permissions."
      />
    );
  }

  if (loading && !health) {
    return <LoadingState variant="skeleton" rows={4} label="Running deep health checks..." />;
  }

  return (
    <div className="space-y-6">
      {banner ? <SuccessBanner message={banner} onDismiss={() => setBanner(null)} /> : null}
      {errorMsg ? (
        <Notification variant="error" title="Operations error" message={errorMsg} />
      ) : null}

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle as="h2">Deep Dependency Health</CardTitle>
            <CardDescription>
              Live PostgreSQL, Redis, Storage, Malware Scanner, and active worker heartbeats.
            </CardDescription>
          </div>
          <Button type="button" variant="secondary" size="sm" onClick={() => void loadAll()}>
            Refresh
          </Button>
        </CardHeader>
        <CardContent className="space-y-4">
          {health ? (
            <>
              <div className="flex flex-wrap gap-3 text-xs">
                <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2.5 py-1 font-mono text-zinc-200">
                  status: {health.overall_status}
                </span>
                <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2.5 py-1 font-mono text-zinc-200">
                  active_workers: {health.active_worker_heartbeats}
                </span>
                <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2.5 py-1 font-mono text-zinc-200">
                  pending_dlq: {health.pending_dead_letter_jobs}
                </span>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {health.checks.map((chk) => (
                  <div
                    key={chk.name}
                    className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-zinc-100">{chk.name}</span>
                      <span
                        className={
                          chk.status === "ok"
                            ? "font-mono text-emerald-300"
                            : "font-mono text-rose-300"
                        }
                      >
                        {chk.status}
                      </span>
                    </div>
                    {chk.detail ? <p className="mt-1 text-zinc-400">{chk.detail}</p> : null}
                  </div>
                ))}
              </div>
            </>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle as="h2">Dead-Letter Queue ({dlqJobs.length})</CardTitle>
          <CardDescription>
            Failed worker tasks exceeding retry thresholds; replay or discard after root-cause
            inspection.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {dlqJobs.length === 0 ? (
            <p className="text-xs text-zinc-400">
              No dead-letter jobs recorded for this workspace.
            </p>
          ) : (
            dlqJobs.map((job) => (
              <div
                key={job.id}
                className="flex flex-col gap-2 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-xs sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="space-y-1">
                  <p className="font-mono font-semibold text-zinc-100">
                    {job.task_name} · <span className="text-amber-300">{job.error_code}</span> ·{" "}
                    <span className="uppercase text-zinc-400">{job.status}</span>
                  </p>
                  <p className="text-zinc-400">{job.error_message}</p>
                </div>
                {job.status === "pending_review" ? (
                  <div className="flex shrink-0 gap-2">
                    {canReplay ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={() => void handleReplay(job.id)}
                      >
                        Replay
                      </Button>
                    ) : null}
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => void handleDiscard(job.id)}
                    >
                      Discard
                    </Button>
                  </div>
                ) : null}
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle as="h2">Submitted Feedback ({feedbackItems.length})</CardTitle>
          <CardDescription>
            User-reported issues and quality notes scoped to this workspace.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {feedbackItems.length === 0 ? (
            <p className="text-xs text-zinc-400">No feedback submissions yet.</p>
          ) : (
            feedbackItems.map((fb) => (
              <div
                key={fb.id}
                className="flex flex-col gap-2 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 text-xs sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="space-y-1">
                  <p className="font-semibold text-zinc-100">
                    [{fb.severity.toUpperCase()}] {fb.title}
                  </p>
                  <p className="text-zinc-400">{fb.description}</p>
                  <p className="font-mono text-[11px] text-zinc-500">
                    status={fb.status} · route={fb.page_route ?? "-"}
                  </p>
                </div>
                {canTriage && fb.status !== "resolved" ? (
                  <div className="flex shrink-0 gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => void handleFeedbackStatus(fb.id, "triaged")}
                    >
                      Triage
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="primary"
                      onClick={() => void handleFeedbackStatus(fb.id, "resolved")}
                    >
                      Resolve
                    </Button>
                  </div>
                ) : null}
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
