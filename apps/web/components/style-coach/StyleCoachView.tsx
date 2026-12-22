"use client";

import { useState } from "react";
import { BlueprintsTab } from "@/components/style-coach/BlueprintsTab";
import { CoachingTab } from "@/components/style-coach/CoachingTab";
import type { ApiStyleBlueprint } from "@/lib/api-client";

export interface StyleCoachViewProps {
  initialProjectId?: string;
  initialVideoId?: string;
  initialTab?: "blueprints" | "coaching";
}

export function StyleCoachView({
  initialProjectId,
  initialVideoId,
  initialTab,
}: StyleCoachViewProps) {
  const [activeTab, setActiveTab] = useState<"blueprints" | "coaching">(
    initialTab ?? (initialProjectId ? "coaching" : "blueprints"),
  );
  const [blueprints, setBlueprints] = useState<ApiStyleBlueprint[]>([]);

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
          Phase 11.5 · Structural Style &amp; Pacing Coach
        </p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">
          Creator Style Blueprints &amp; Editing Coach
        </h1>
        <p className="mt-1 text-sm text-zinc-400">
          Extract structural pacing, cut rhythm, dead-air, loudness, and speech cadence targets from
          reference videos—then audit your own cut against them with honest gap analysis.
        </p>
      </div>

      <div
        role="tablist"
        aria-label="Style Coach Sections"
        className="flex flex-wrap gap-2 border-b border-zinc-800 pb-3"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "blueprints"}
          onClick={() => setActiveTab("blueprints")}
          className={[
            "rounded-lg px-3.5 py-2 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400",
            activeTab === "blueprints"
              ? "border border-sky-500/40 bg-sky-500/15 text-sky-300"
              : "border border-zinc-800 bg-zinc-900 text-zinc-300 hover:bg-zinc-800",
          ].join(" ")}
        >
          Creator Style Blueprints
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "coaching"}
          onClick={() => setActiveTab("coaching")}
          className={[
            "rounded-lg px-3.5 py-2 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400",
            activeTab === "coaching"
              ? "border border-sky-500/40 bg-sky-500/15 text-sky-300"
              : "border border-zinc-800 bg-zinc-900 text-zinc-300 hover:bg-zinc-800",
          ].join(" ")}
        >
          Coach My Video (Gap Analysis)
        </button>
      </div>

      <div className={activeTab === "blueprints" ? "block" : "hidden"}>
        <BlueprintsTab onBlueprintsChanged={setBlueprints} />
      </div>
      <div className={activeTab === "coaching" ? "block" : "hidden"}>
        <CoachingTab
          blueprints={blueprints}
          initialProjectId={initialProjectId}
          initialVideoId={initialVideoId}
        />
      </div>
    </div>
  );
}
