"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useOptionalAuth } from "@/components/auth";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Input,
  LoadingState,
  Notification,
  SuccessBanner,
} from "@/components/ui";
import {
  ApiClientError,
  getWorkspaceCostCsvExportUrl,
  getWorkspaceCostSummary,
  updateWorkspaceCostPolicy,
  type ApiWorkspaceCostSummary,
} from "@/lib/api-client";

export function CostManagementPanel() {
  const authCtx = useOptionalAuth();
  const auth = authCtx?.auth ?? null;
  const workspaceId = auth?.active_workspace?.id ?? null;
  const isOwner = auth?.role === "owner";

  const [summary, setSummary] = useState<ApiWorkspaceCostSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedBanner, setSavedBanner] = useState<string | null>(null);

  const [softCap, setSoftCap] = useState("10.00");
  const [hardCap, setHardCap] = useState("25.00");
  const [dailyCap, setDailyCap] = useState("10.00");
  const [perJobCap, setPerJobCap] = useState("2.0000");
  const [maxConcurrent, setMaxConcurrent] = useState("5");
  const [alertPct, setAlertPct] = useState("80");
  const [enforceHardCaps, setEnforceHardCaps] = useState(true);

  const loadSummary = useCallback(async () => {
    if (!workspaceId) {
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await getWorkspaceCostSummary(workspaceId);
      setSummary(data);
      setSoftCap(data.policy.monthly_soft_cap_usd ?? "");
      setHardCap(data.policy.monthly_hard_cap_usd ?? "");
      setDailyCap(data.policy.daily_hard_cap_usd ?? "");
      setPerJobCap(data.policy.per_job_max_cost_usd ?? "");
      setMaxConcurrent(
        data.policy.max_concurrent_jobs != null ? String(data.policy.max_concurrent_jobs) : "",
      );
      setAlertPct(String(data.policy.alert_threshold_pct));
      setEnforceHardCaps(data.policy.enforce_hard_caps);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiClientError ? err.message : "Unable to load workspace cost summary.",
      );
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  async function handleSavePolicy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workspaceId || !isOwner) {
      return;
    }
    setSaving(true);
    setErrorMsg(null);
    setSavedBanner(null);
    try {
      await updateWorkspaceCostPolicy(workspaceId, {
        monthly_soft_cap_usd: softCap.trim() ? softCap.trim() : null,
        monthly_hard_cap_usd: hardCap.trim() ? hardCap.trim() : null,
        daily_hard_cap_usd: dailyCap.trim() ? dailyCap.trim() : null,
        per_job_max_cost_usd: perJobCap.trim() ? perJobCap.trim() : null,
        max_concurrent_jobs: maxConcurrent.trim() ? Number.parseInt(maxConcurrent, 10) : null,
        enforce_hard_caps: enforceHardCaps,
        alert_threshold_pct: Number.parseInt(alertPct, 10) || 80,
      });
      setSavedBanner("Workspace cost caps and concurrency circuit-breakers updated.");
      await loadSummary();
    } catch (err) {
      setErrorMsg(err instanceof ApiClientError ? err.message : "Failed to save cost policy.");
    } finally {
      setSaving(false);
    }
  }

  if (!workspaceId) {
    return (
      <Notification
        variant="info"
        title="Sign in required for live cost telemetry"
        message="Authenticate with a workspace account to view live cost attribution and spending caps."
      />
    );
  }

  if (loading && !summary) {
    return <LoadingState variant="skeleton" rows={4} label="Loading cost ledger..." />;
  }

  return (
    <div className="space-y-6">
      {savedBanner ? (
        <SuccessBanner message={savedBanner} onDismiss={() => setSavedBanner(null)} />
      ) : null}
      {errorMsg ? (
        <Notification variant="error" title="Cost telemetry error" message={errorMsg} />
      ) : null}

      {summary?.soft_cap_warning ? (
        <Notification
          variant="warning"
          title="Monthly Soft Cap Threshold Reached"
          message={`Current period spend ($${summary.monthly_total_usd}) reached ${summary.policy.alert_threshold_pct}% of your soft warning limit.`}
        />
      ) : null}

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle as="h2">
              Cost Breakdown ({summary?.billing_period ?? "Current Month"})
            </CardTitle>
            <CardDescription>
              Estimated spend across LLM intelligence, transcription, FFmpeg compute, exports, and
              storage.
            </CardDescription>
          </div>
          <a
            href={getWorkspaceCostCsvExportUrl(workspaceId, summary?.billing_period)}
            className="inline-flex h-9 items-center rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-xs font-medium text-zinc-100 hover:bg-zinc-800"
          >
            Export Safe CSV
          </a>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
              <p className="text-xs text-zinc-400">Monthly Estimated Total</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-zinc-50">
                ${summary?.monthly_total_usd ?? "0.000000"}
              </p>
            </div>
            <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4">
              <p className="text-xs text-zinc-400">Today&apos;s Estimated Spend</p>
              <p className="mt-1 font-mono text-2xl font-semibold text-zinc-50">
                ${summary?.daily_total_usd ?? "0.000000"}
              </p>
            </div>
          </div>

          <div className="overflow-x-auto rounded-lg border border-zinc-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-zinc-900/90 text-zinc-400">
                <tr>
                  <th className="px-3 py-2 font-medium">Category</th>
                  <th className="px-3 py-2 font-medium">Events</th>
                  <th className="px-3 py-2 font-medium">Total Units</th>
                  <th className="px-3 py-2 font-medium text-right">Est. Cost (USD)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800 text-zinc-200">
                {summary && summary.by_category.length > 0 ? (
                  summary.by_category.map((row) => (
                    <tr key={row.category}>
                      <td className="px-3 py-2 font-mono">{row.category}</td>
                      <td className="px-3 py-2">{row.event_count}</td>
                      <td className="px-3 py-2 font-mono">{row.total_units}</td>
                      <td className="px-3 py-2 text-right font-mono">${row.estimated_cost_usd}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={4} className="px-3 py-4 text-center text-zinc-400">
                      No cost events recorded for this period yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <form onSubmit={handleSavePolicy} noValidate>
        <Card>
          <CardHeader>
            <CardTitle as="h2">Cost Circuit-Breakers &amp; Caps</CardTitle>
            <CardDescription>
              {isOwner
                ? "Configure hard spending caps and concurrent job limits for this workspace."
                : "Read-only view. Only the workspace owner may modify hard cost caps."}
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 md:grid-cols-2">
            <Input
              label="Monthly Soft Warning (USD)"
              value={softCap}
              disabled={!isOwner}
              onChange={(e) => setSoftCap(e.target.value)}
            />
            <Input
              label="Monthly Hard Cap (USD)"
              value={hardCap}
              disabled={!isOwner}
              onChange={(e) => setHardCap(e.target.value)}
            />
            <Input
              label="Daily Hard Cap (USD)"
              value={dailyCap}
              disabled={!isOwner}
              onChange={(e) => setDailyCap(e.target.value)}
            />
            <Input
              label="Per-Job Max Cost (USD)"
              value={perJobCap}
              disabled={!isOwner}
              onChange={(e) => setPerJobCap(e.target.value)}
            />
            <Input
              label="Max Concurrent Jobs"
              type="number"
              min={1}
              max={200}
              value={maxConcurrent}
              disabled={!isOwner}
              onChange={(e) => setMaxConcurrent(e.target.value)}
            />
            <Input
              label="Soft Alert Threshold (%)"
              type="number"
              min={1}
              max={100}
              value={alertPct}
              disabled={!isOwner}
              onChange={(e) => setAlertPct(e.target.value)}
            />
            <div className="md:col-span-2">
              <label className="flex items-center gap-2 text-sm text-zinc-200">
                <input
                  type="checkbox"
                  checked={enforceHardCaps}
                  disabled={!isOwner}
                  onChange={(e) => setEnforceHardCaps(e.target.checked)}
                  className="h-4 w-4 rounded border-zinc-600 bg-zinc-950"
                />
                Enforce hard cost &amp; concurrency caps (block new jobs when exceeded)
              </label>
            </div>
          </CardContent>
          {isOwner ? (
            <CardFooter className="justify-end">
              <Button type="submit" variant="primary" loading={saving}>
                Save Cost Policy
              </Button>
            </CardFooter>
          ) : null}
        </Card>
      </form>
    </div>
  );
}
