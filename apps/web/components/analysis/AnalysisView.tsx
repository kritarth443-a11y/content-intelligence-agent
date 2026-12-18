"use client";

import { useEffect, useId, useMemo, useState, type ReactNode } from "react";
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
  DEV_FIXTURE_PROJECTS,
  formatTimestampMs,
  getProjectFixturesBundle,
} from "@/lib/dev-fixtures";
import type { KeyMomentCategory } from "@/lib/types/domain";

const DEFAULT_PROJECT_ID = "proj-1";

const CATEGORY_LABELS: Record<KeyMomentCategory, string> = {
  insight: "Insight",
  turning_point: "Turning Point",
  demonstration: "Demonstration",
  takeaway: "Takeaway",
};

const CATEGORY_BADGE_CLASSES: Record<KeyMomentCategory, string> = {
  insight: "border-sky-500/40 bg-sky-500/15 text-sky-300",
  turning_point: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  demonstration: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  takeaway: "border-violet-500/40 bg-violet-500/15 text-violet-300",
};

function renderHighlightedText(
  text: string,
  query: string,
): { nodes: ReactNode; matchCount: number } {
  const trimmed = query.trim();
  if (!trimmed) {
    return { nodes: text, matchCount: 0 };
  }

  const lowerText = text.toLowerCase();
  const lowerQuery = trimmed.toLowerCase();
  const parts: ReactNode[] = [];
  let cursor = 0;
  let matchCount = 0;

  while (cursor < text.length) {
    const matchIndex = lowerText.indexOf(lowerQuery, cursor);
    if (matchIndex === -1) {
      parts.push(text.slice(cursor));
      break;
    }

    if (matchIndex > cursor) {
      parts.push(text.slice(cursor, matchIndex));
    }

    const matchedSlice = text.slice(matchIndex, matchIndex + trimmed.length);
    parts.push(
      <mark
        key={`${matchIndex}-${matchCount}`}
        className="rounded bg-amber-400/30 px-0.5 text-amber-100 ring-1 ring-amber-400/50"
      >
        {matchedSlice}
      </mark>,
    );
    matchCount += 1;
    cursor = matchIndex + trimmed.length;
  }

  return { nodes: parts, matchCount };
}

async function copyTextToClipboard(text: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below for restricted environments
    }
  }

  if (typeof document !== "undefined" && typeof document.execCommand === "function") {
    try {
      const textarea = document.createElement("textarea");
      textarea.value = text;
      textarea.setAttribute("readonly", "");
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      textarea.select();
      const copied = document.execCommand("copy");
      document.body.removeChild(textarea);
      return copied;
    } catch {
      return false;
    }
  }

  return false;
}

export function AnalysisView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const selectId = useId();
  const [selectedProjectId, setSelectedProjectId] = useState<string>(DEFAULT_PROJECT_ID);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [copySuccessMessage, setCopySuccessMessage] = useState<string | null>(null);
  const [copyNotice, setCopyNotice] = useState<string | null>(null);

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
  const insight = bundle.contentInsight;
  const segments = bundle.transcriptSegments;

  const trimmedQuery = searchQuery.trim();
  const lowerQuery = trimmedQuery.toLowerCase();

  const filteredSegments = useMemo(() => {
    if (!lowerQuery) {
      return segments.map((segment) => ({
        segment,
        highlighted: segment.text as ReactNode,
        matches: 0,
      }));
    }

    const result: Array<{
      segment: (typeof segments)[number];
      highlighted: ReactNode;
      matches: number;
    }> = [];

    for (const segment of segments) {
      const { nodes, matchCount } = renderHighlightedText(segment.text, trimmedQuery);
      if (matchCount > 0) {
        result.push({
          segment,
          highlighted: nodes,
          matches: matchCount,
        });
      }
    }

    return result;
  }, [segments, lowerQuery, trimmedQuery]);

  const totalMatches = useMemo(
    () => filteredSegments.reduce((sum, item) => sum + item.matches, 0),
    [filteredSegments],
  );

  async function handleCopyTranscript() {
    setCopyNotice(null);
    const formatted = segments
      .map(
        (segment) =>
          `[${formatTimestampMs(segment.startMs)} - ${formatTimestampMs(segment.endMs)}] ${
            segment.speakerId ?? "speaker"
          }: ${segment.text}`,
      )
      .join("\n");

    const copied = await copyTextToClipboard(formatted);
    if (copied) {
      setCopySuccessMessage("Transcript copied to clipboard.");
    } else {
      setCopySuccessMessage(null);
      setCopyNotice("Clipboard copy is unavailable in this browser context.");
    }
  }

  const headerBlock = (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Topic Intelligence
          </p>
          <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-[11px] font-medium text-zinc-300">
            Controlled Dev Fixture
          </span>
        </div>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">
          Content Analysis
        </h1>
        <p className="mt-1 text-sm text-zinc-400">
          Timestamped transcript segments, speaker-context preservation, and topic boundary review.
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
            setCopySuccessMessage(null);
            setCopyNotice(null);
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
          label="Loading transcript segments and topic insights..."
        />
      </div>
    );
  }

  if (previewState === "error") {
    return (
      <div className="space-y-6">
        {headerBlock}
        <ErrorState
          title="Unable to load content analysis"
          message="Simulated Phase 2 error state. Retry to restore controlled fixture transcript and topic data."
          onRetry={resetPreviewState}
          retryLabel="Restore Preview"
        />
      </div>
    );
  }

  if (previewState === "empty" || !insight || segments.length === 0) {
    return (
      <div className="space-y-6">
        {headerBlock}
        <EmptyState
          title={
            previewState === "empty"
              ? "No analysis data in empty preview mode"
              : `No completed analysis yet for ${selectedProject?.title ?? selectedProjectId}`
          }
          description={
            previewState === "empty"
              ? "Switch preview mode back to Populated to review summary insights, topics, and searchable transcripts."
              : "This fixture project is still processing or failed validation. Select a completed project such as proj-1 or inspect its job status."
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
              <ButtonLink
                href={`/projects/${encodeURIComponent(selectedProjectId)}`}
                variant="primary"
              >
                Inspect Project Status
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

      {copySuccessMessage ? (
        <SuccessBanner message={copySuccessMessage} onDismiss={() => setCopySuccessMessage(null)} />
      ) : null}

      {copyNotice ? (
        <Notification variant="info" message={copyNotice} onDismiss={() => setCopyNotice(null)} />
      ) : null}

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle as="h2">Video Summary</CardTitle>
              <CardDescription>
                High-level overview generated from timestamped transcript and scene context.
              </CardDescription>
            </div>
            <ButtonLink
              href={`/clips?project=${encodeURIComponent(selectedProjectId)}`}
              variant="secondary"
              size="sm"
            >
              Review Clip Candidates
            </ButtonLink>
          </div>
        </CardHeader>
        <CardContent>
          <p className="text-sm leading-relaxed text-zinc-200">{insight.summary}</p>
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle as="h2">Main Topics &amp; Subtopics</CardTitle>
            <CardDescription>
              Structured topic segments with aligned start/end timestamps.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {insight.topics.map((topic) => (
                <li
                  key={topic.id}
                  className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-zinc-100">{topic.title}</h3>
                    <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 font-mono text-xs text-sky-300">
                      {formatTimestampMs(topic.startMs)} – {formatTimestampMs(topic.endMs)}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs text-zinc-400">{topic.summary}</p>
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {topic.subtopics.map((subtopic) => (
                      <span
                        key={subtopic}
                        className="rounded-full border border-zinc-700 bg-zinc-900 px-2.5 py-0.5 text-[11px] font-medium text-zinc-300"
                      >
                        {subtopic}
                      </span>
                    ))}
                  </div>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle as="h2">Key Moments</CardTitle>
            <CardDescription>
              High-signal insights, demonstrations, turning points, and takeaways.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {insight.keyMoments.map((moment) => (
                <li
                  key={moment.id}
                  className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 font-mono text-xs text-zinc-200">
                        {formatTimestampMs(moment.timestampMs)}
                      </span>
                      <span
                        className={[
                          "rounded-full border px-2 py-0.5 text-[11px] font-semibold",
                          CATEGORY_BADGE_CLASSES[moment.category],
                        ].join(" ")}
                      >
                        {CATEGORY_LABELS[moment.category]}
                      </span>
                    </div>
                  </div>
                  <h3 className="mt-2 text-sm font-semibold text-zinc-100">{moment.title}</h3>
                  <p className="mt-1 text-xs text-zinc-400">{moment.description}</p>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle as="h2">Potentially Unnecessary or Repetitive Sections</CardTitle>
          <CardDescription>
            Editorial candidates flagged strictly for semantic repetition or off-topic
            tangents—never for pauses, filler words, or phrasing quirks—with explicit
            context-preservation notes.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {insight.unnecessarySections.length > 0 ? (
            <ul className="space-y-3">
              {insight.unnecessarySections.map((section) => (
                <li
                  key={section.id}
                  className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-zinc-100">{section.label}</h3>
                      <span
                        className={[
                          "rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase",
                          section.severity === "medium"
                            ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
                            : "border-zinc-700 bg-zinc-800 text-zinc-300",
                        ].join(" ")}
                      >
                        {section.severity} impact
                      </span>
                    </div>
                    <span className="font-mono text-xs text-zinc-300">
                      {formatTimestampMs(section.startMs)} – {formatTimestampMs(section.endMs)}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs text-zinc-400">{section.reason}</p>
                  <div className="mt-3 rounded-lg border border-amber-500/30 bg-amber-950/25 px-3 py-2 text-xs text-amber-100">
                    <span className="font-semibold">
                      Context-preservation note (what might be lost if removed):{" "}
                    </span>
                    <span>{section.contextPreservationNote}</span>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-zinc-400">
              No repetitive or unnecessary sections flagged in this recording.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle as="h2">Timestamped Transcript</CardTitle>
              <CardDescription>
                Search across segments with literal match highlighting or copy the full transcript.
              </CardDescription>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void handleCopyTranscript()}
            >
              Copy Transcript
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <Input
              label="Search transcript"
              type="search"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Search keywords (e.g., lighting, dBFS, transition)..."
              wrapperClassName="flex-1"
            />
            {trimmedQuery ? (
              <Button type="button" variant="ghost" size="md" onClick={() => setSearchQuery("")}>
                Clear search
              </Button>
            ) : null}
          </div>

          <p className="text-xs text-zinc-400" aria-live="polite">
            {trimmedQuery
              ? `Showing ${filteredSegments.length} of ${segments.length} segments (${totalMatches} ${
                  totalMatches === 1 ? "match" : "matches"
                })`
              : `Showing all ${segments.length} transcript segments`}
          </p>

          {filteredSegments.length > 0 ? (
            <ol className="space-y-2.5">
              {filteredSegments.map(({ segment, highlighted }) => (
                <li
                  key={segment.id}
                  className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-400">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-zinc-900 px-2 py-0.5 font-mono text-sky-300">
                        {formatTimestampMs(segment.startMs)} – {formatTimestampMs(segment.endMs)}
                      </span>
                      {segment.speakerId ? (
                        <span className="font-medium text-zinc-300">{segment.speakerId}</span>
                      ) : null}
                    </div>
                    {segment.confidence !== null ? (
                      <span className="font-mono text-[11px] text-zinc-500">
                        {Math.round(segment.confidence * 100)}% conf
                      </span>
                    ) : null}
                  </div>
                  <p className="mt-2 text-sm leading-relaxed text-zinc-100">{highlighted}</p>
                </li>
              ))}
            </ol>
          ) : (
            <EmptyState
              title="No transcript segments match your search"
              description={`No segments in "${selectedProject?.title ?? selectedProjectId}" contained "${trimmedQuery}".`}
              action={
                <Button type="button" variant="secondary" onClick={() => setSearchQuery("")}>
                  Clear search
                </Button>
              }
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
