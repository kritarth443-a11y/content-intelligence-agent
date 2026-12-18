"use client";

import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { fetchReadinessReport, type ReadinessReport } from "@/lib/api-client";

type HealthLoadState =
  | { kind: "checking" }
  | { kind: "ready"; report: ReadinessReport }
  | { kind: "error"; message: string };

export function BackendHealthIndicator() {
  const [state, setState] = useState<HealthLoadState>({ kind: "checking" });
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const activeControllerRef = useRef<AbortController | null>(null);

  const loadHealth = useCallback(async (externalSignal?: AbortSignal) => {
    activeControllerRef.current?.abort();
    const controller = new AbortController();
    activeControllerRef.current = controller;

    if (externalSignal) {
      if (externalSignal.aborted) {
        controller.abort();
        return;
      }
      externalSignal.addEventListener("abort", () => controller.abort(), { once: true });
    }

    setState({ kind: "checking" });
    try {
      const report = await fetchReadinessReport(controller.signal);
      if (controller.signal.aborted) {
        return;
      }
      setState({ kind: "ready", report });
    } catch (error) {
      if (controller.signal.aborted || (error instanceof Error && error.name === "AbortError")) {
        return;
      }
      const message =
        error instanceof Error ? error.message : "Unable to reach backend readiness endpoint.";
      setState({ kind: "error", message });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadHealth(controller.signal);
    return () => {
      controller.abort();
      activeControllerRef.current?.abort();
    };
  }, [loadHealth]);

  useEffect(() => {
    if (!open) {
      return;
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        triggerRef.current?.focus();
      }
    }

    function handleOutsidePointer(event: PointerEvent | MouseEvent) {
      const target = event.target;
      if (target instanceof Node && containerRef.current?.contains(target)) {
        return;
      }
      setOpen(false);
    }

    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("pointerdown", handleOutsidePointer);
    document.addEventListener("mousedown", handleOutsidePointer);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("pointerdown", handleOutsidePointer);
      document.removeEventListener("mousedown", handleOutsidePointer);
    };
  }, [open]);

  const statusMeta = (() => {
    if (state.kind === "checking") {
      return {
        label: "API Checking...",
        dotClass: "bg-sky-400 animate-pulse",
        pillClass: "border-zinc-700 bg-zinc-900 text-zinc-300",
      };
    }
    if (state.kind === "ready") {
      if (state.report.status === "ok") {
        return {
          label: "API Online",
          dotClass: "bg-emerald-400",
          pillClass: "border-emerald-500/40 bg-emerald-950/35 text-emerald-200",
        };
      }
      return {
        label: "API Degraded",
        dotClass: "bg-amber-400",
        pillClass: "border-amber-500/40 bg-amber-950/35 text-amber-200",
      };
    }
    return {
      label: "API Offline",
      dotClass: "bg-rose-400",
      pillClass: "border-rose-500/40 bg-rose-950/35 text-rose-200",
    };
  })();

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((prev) => !prev)}
        className={[
          "inline-flex h-9 items-center gap-2 rounded-lg border px-3 text-xs font-medium transition-colors hover:brightness-110 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950",
          statusMeta.pillClass,
        ].join(" ")}
      >
        <span aria-hidden="true" className={`h-2 w-2 rounded-full ${statusMeta.dotClass}`} />
        <span role={state.kind === "checking" ? "status" : undefined} aria-live="polite">
          {statusMeta.label}
        </span>
        <svg
          aria-hidden="true"
          className={["h-3.5 w-3.5 opacity-80 transition-transform", open ? "rotate-180" : ""]
            .filter(Boolean)
            .join(" ")}
          viewBox="0 0 20 20"
          fill="currentColor"
        >
          <path
            fillRule="evenodd"
            d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
            clipRule="evenodd"
          />
        </svg>
      </button>

      {open ? (
        <div
          id={panelId}
          aria-label="Backend readiness details"
          className="absolute right-0 z-40 mt-2 w-72 rounded-xl border border-zinc-700 bg-zinc-900 p-4 text-zinc-100 shadow-xl"
        >
          <div className="flex items-center justify-between gap-2 border-b border-zinc-800 pb-2.5">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                Backend Readiness
              </p>
              <p className="mt-0.5 text-sm font-medium text-zinc-100">{statusMeta.label}</p>
            </div>
            <button
              type="button"
              onClick={() => void loadHealth()}
              className="rounded-md border border-zinc-700 bg-zinc-800/80 px-2.5 py-1 text-xs font-medium text-zinc-200 transition-colors hover:bg-zinc-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              Refresh
            </button>
          </div>

          <div className="mt-3">
            {state.kind === "checking" ? (
              <p className="text-xs text-zinc-400" role="status">
                Checking API, PostgreSQL, and Redis readiness...
              </p>
            ) : null}

            {state.kind === "error" ? (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/40 bg-rose-950/30 p-2.5 text-xs text-rose-200"
              >
                {state.message}
              </div>
            ) : null}

            {state.kind === "ready" ? (
              <ul className="divide-y divide-zinc-800 text-xs">
                {Object.entries(state.report.dependencies).map(([name, dependency]) => (
                  <li key={name} className="flex items-center justify-between py-2">
                    <span className="capitalize text-zinc-300">{name}</span>
                    <span
                      className={
                        dependency.status === "up"
                          ? "font-mono text-emerald-400"
                          : "font-mono text-rose-400"
                      }
                    >
                      {dependency.status.toUpperCase()}
                      {dependency.latency_ms !== null ? ` (${dependency.latency_ms} ms)` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>

          <div className="mt-3 border-t border-zinc-800 pt-2.5">
            <Link
              href="/settings"
              onClick={() => setOpen(false)}
              className="inline-flex items-center text-xs font-medium text-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              View full diagnostics in Settings →
            </Link>
          </div>
        </div>
      ) : null}
    </div>
  );
}
