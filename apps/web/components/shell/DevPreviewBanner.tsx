"use client";

import { useDevPreview } from "@/components/shell/DevPreviewContext";
import { DEV_FIXTURE_BANNER } from "@/lib/dev-fixtures/workspace";
import type { PreviewState } from "@/lib/types/domain";

const PREVIEW_STATES: ReadonlyArray<{ readonly value: PreviewState; readonly label: string }> = [
  { value: "populated", label: "Populated" },
  { value: "loading", label: "Loading" },
  { value: "empty", label: "Empty" },
  { value: "error", label: "Error" },
];

export function DevPreviewBanner() {
  const { previewState, setPreviewState } = useDevPreview();

  return (
    <section
      aria-label="Development preview controls"
      className="mb-5 flex flex-col gap-3 rounded-xl border border-zinc-800/90 bg-zinc-900/70 px-3.5 py-2.5 text-xs text-zinc-300 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center rounded-md border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-[11px] font-semibold text-sky-300">
          Phase 2 UI Preview
        </span>
        <span className="font-medium text-zinc-200">{DEV_FIXTURE_BANNER.label}</span>
        <span className="hidden text-zinc-400 md:inline">· {DEV_FIXTURE_BANNER.notice}</span>
      </div>

      <div
        role="group"
        aria-label="Preview state"
        className="inline-flex flex-wrap items-center gap-1 rounded-lg border border-zinc-800 bg-zinc-950/80 p-1"
      >
        {PREVIEW_STATES.map((item) => {
          const isActive = previewState === item.value;
          return (
            <button
              key={item.value}
              type="button"
              aria-pressed={isActive}
              onClick={() => setPreviewState(item.value)}
              className={[
                "rounded-md px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-1 focus-visible:ring-offset-zinc-950",
                isActive
                  ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-500/40"
                  : "text-zinc-400 hover:bg-zinc-800/80 hover:text-zinc-200",
              ].join(" ")}
            >
              {item.label}
            </button>
          );
        })}
      </div>
    </section>
  );
}
