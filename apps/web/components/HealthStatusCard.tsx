"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchReadinessReport, type ReadinessReport } from "@/lib/api-client";

type LoadState =
  | { kind: "loading" }
  | { kind: "ready"; report: ReadinessReport }
  | { kind: "error"; message: string };

export function HealthStatusCard() {
  const [state, setState] = useState<LoadState>({ kind: "loading" });

  const load = useCallback(async (signal?: AbortSignal) => {
    setState({ kind: "loading" });
    try {
      const report = await fetchReadinessReport(signal);
      setState({ kind: "ready", report });
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") {
        return;
      }
      const message =
        err instanceof Error ? err.message : "Unable to reach the backend readiness endpoint.";
      setState({ kind: "error", message });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-6">
      <div className="flex items-center justify-between gap-4">
        <h2 className="text-base font-medium text-zinc-100">Backend Readiness</h2>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded-md border border-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-zinc-500 hover:bg-zinc-800"
        >
          Refresh
        </button>
      </div>

      {state.kind === "loading" && (
        <p className="mt-4 text-sm text-zinc-400" role="status">
          Checking backend API, PostgreSQL, and Redis connectivity...
        </p>
      )}

      {state.kind === "error" && (
        <div
          className="mt-4 rounded-lg border border-rose-500/40 bg-rose-950/30 p-3 text-sm text-rose-200"
          role="alert"
        >
          Backend unreachable: {state.message}
        </div>
      )}

      {state.kind === "ready" && (
        <div className="mt-4 space-y-3">
          <div className="flex items-center justify-between text-sm">
            <span className="text-zinc-400">Overall status</span>
            <span
              className={
                state.report.status === "ok"
                  ? "rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-semibold text-emerald-300"
                  : "rounded-full bg-amber-500/15 px-2.5 py-0.5 text-xs font-semibold text-amber-300"
              }
            >
              {state.report.status.toUpperCase()}
            </span>
          </div>
          <ul className="divide-y divide-zinc-800 text-sm">
            {Object.entries(state.report.dependencies).map(([name, dep]) => (
              <li key={name} className="flex items-center justify-between py-2">
                <span className="capitalize text-zinc-300">{name}</span>
                <span
                  className={
                    dep.status === "up"
                      ? "font-mono text-xs text-emerald-400"
                      : "font-mono text-xs text-rose-400"
                  }
                >
                  {dep.status.toUpperCase()}
                  {dep.latency_ms !== null ? ` (${dep.latency_ms} ms)` : ""}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
