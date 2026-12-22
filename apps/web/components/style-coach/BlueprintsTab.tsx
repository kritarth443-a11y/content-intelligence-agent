"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { useOptionalAuth } from "@/components/auth";
import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Dialog,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  Notification,
  SuccessBanner,
} from "@/components/ui";
import {
  ApiClientError,
  createStyleBlueprint,
  deleteStyleBlueprint,
  deleteStyleReferenceVideo,
  extractStyleBlueprint,
  generateTemplateFromBlueprint,
  getStyleBlueprint,
  getStyleBlueprintUsage,
  listStyleBlueprints,
  uploadStyleReferenceVideo,
  type ApiGenerateTemplateFromBlueprintResponse,
  type ApiStyleBlueprint,
  type ApiStyleUsageSummary,
} from "@/lib/api-client";
import { formatDurationMs, formatFileSizeBytes } from "@/lib/format";

const ALLOWED_VIDEO_EXTENSIONS = [".mp4", ".mov", ".mkv", ".webm"];
const MAX_REF_BYTES = 500 * 1024 * 1024;
const POLL_INTERVAL_MS = 2500;

interface RangeJson {
  min?: number;
  median?: number;
  max?: number;
}

function formatRange(raw: unknown, unit: string): string {
  if (!raw || typeof raw !== "object") {
    return "—";
  }
  const r = raw as RangeJson;
  if (typeof r.min !== "number" || typeof r.max !== "number") {
    return "—";
  }
  const med = typeof r.median === "number" ? ` (median ${r.median})` : "";
  return `${r.min}–${r.max} ${unit}${med}`;
}

export interface BlueprintsTabProps {
  onBlueprintsChanged?: (items: ApiStyleBlueprint[]) => void;
}

export function BlueprintsTab({ onBlueprintsChanged }: BlueprintsTabProps) {
  const authCtx = useOptionalAuth();
  const auth = authCtx?.auth ?? null;
  const canWrite = !auth || authCtx?.hasPermission("project.write");
  const canUpload = !auth || authCtx?.hasPermission("upload.write");
  const canTrigger = !auth || authCtx?.hasPermission("job.trigger");
  const canManageTemplate = !auth || authCtx?.hasPermission("template.manage");

  const [blueprints, setBlueprints] = useState<ApiStyleBlueprint[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [nameInput, setNameInput] = useState("");
  const [descInput, setDescInput] = useState("");
  const [creatorLabelInput, setCreatorLabelInput] = useState("");
  const [autoDelete, setAutoDelete] = useState(true);
  const [attestationAccepted, setAttestationAccepted] = useState(false);
  const [creating, setCreating] = useState(false);

  const [uploadPercent, setUploadPercent] = useState<number | null>(null);
  const [uploading, setUploading] = useState(false);
  const uploadAbortRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [usage, setUsage] = useState<ApiStyleUsageSummary | null>(null);
  const [templateResult, setTemplateResult] = useState<ApiGenerateTemplateFromBlueprintResponse | null>(
    null,
  );
  const [actionError, setActionError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [workingAction, setWorkingAction] = useState(false);

  const loadBlueprints = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const res = await listStyleBlueprints();
      setBlueprints(res.items);
      onBlueprintsChanged?.(res.items);
      setSelectedId((prev) => {
        if (prev && res.items.some((b) => b.id === prev)) {
          return prev;
        }
        return res.items[0]?.id ?? "";
      });
    } catch (err) {
      setLoadError(
        err instanceof ApiClientError ? err.message : "Could not load style blueprints.",
      );
    } finally {
      setLoading(false);
    }
  }, [onBlueprintsChanged]);

  useEffect(() => {
    void loadBlueprints();
  }, [loadBlueprints]);

  const selectedBlueprint = blueprints.find((b) => b.id === selectedId) ?? null;

  useEffect(() => {
    setTemplateResult(null);
    if (!selectedBlueprint || selectedBlueprint.status !== "ready") {
      setUsage(null);
      return;
    }
    let active = true;
    void getStyleBlueprintUsage(selectedBlueprint.id)
      .then((res) => {
        if (active) {
          setUsage(res);
        }
      })
      .catch(() => {
        if (active) {
          setUsage(null);
        }
      });
    return () => {
      active = false;
    };
  }, [selectedBlueprint?.id, selectedBlueprint?.status]);

  // Poll while extraction is queued or processing with clean unmount teardown
  useEffect(() => {
    if (
      !selectedBlueprint ||
      (selectedBlueprint.status !== "queued" && selectedBlueprint.status !== "processing")
    ) {
      return;
    }
    const timer = setInterval(() => {
      void getStyleBlueprint(selectedBlueprint.id)
        .then((fresh) => {
          setBlueprints((prev) => {
            const next = prev.map((b) => (b.id === fresh.id ? fresh : b));
            onBlueprintsChanged?.(next);
            return next;
          });
        })
        .catch(() => {
          // Transient poll failure ignored; next tick retries
        });
    }, POLL_INTERVAL_MS);

    return () => {
      clearInterval(timer);
    };
  }, [selectedBlueprint?.id, selectedBlueprint?.status, onBlueprintsChanged]);

  async function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setActionError(null);
    setSuccessMsg(null);
    if (!attestationAccepted) {
      setActionError("Accept the structural inspiration attestation before creating a blueprint.");
      return;
    }
    if (nameInput.trim().length < 2) {
      setActionError("Blueprint name must be at least 2 characters.");
      return;
    }

    setCreating(true);
    try {
      const created = await createStyleBlueprint({
        name: nameInput.trim(),
        description: descInput.trim() || null,
        creator_label: creatorLabelInput.trim() || null,
        inspiration_attestation_accepted: true,
        auto_delete_references_after_extract: autoDelete,
      });
      setBlueprints((prev) => {
        const next = [created, ...prev];
        onBlueprintsChanged?.(next);
        return next;
      });
      setSelectedId(created.id);
      setCreateOpen(false);
      setNameInput("");
      setDescInput("");
      setCreatorLabelInput("");
      setAttestationAccepted(false);
      setSuccessMsg(`Created style blueprint "${created.name}". Upload 1-5 reference clips next.`);
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not create style blueprint.",
      );
    } finally {
      setCreating(false);
    }
  }

  async function handleReferenceFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || !selectedBlueprint) {
      return;
    }
    setActionError(null);
    setSuccessMsg(null);

    if (selectedBlueprint.references.length >= 5) {
      setActionError("Maximum of 5 reference videos reached for this blueprint.");
      return;
    }
    const lower = file.name.toLowerCase();
    if (!ALLOWED_VIDEO_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
      setActionError("Unsupported file format. Upload .mp4, .mov, .mkv, or .webm.");
      return;
    }
    if (file.size <= 0 || file.size > MAX_REF_BYTES) {
      setActionError("Reference file must be non-empty and at most 500 MB.");
      return;
    }

    const controller = new AbortController();
    uploadAbortRef.current = controller;
    setUploading(true);
    setUploadPercent(0);
    try {
      await uploadStyleReferenceVideo(selectedBlueprint.id, file, {
        onProgress: (pct) => setUploadPercent(pct),
        signal: controller.signal,
      });
      const refreshed = await getStyleBlueprint(selectedBlueprint.id);
      setBlueprints((prev) => {
        const next = prev.map((b) => (b.id === refreshed.id ? refreshed : b));
        onBlueprintsChanged?.(next);
        return next;
      });
      setSuccessMsg(`Uploaded reference clip "${file.name}".`);
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") {
        setActionError("Reference upload cancelled.");
      } else {
        setActionError(
          err instanceof ApiClientError ? err.message : "Reference video upload failed.",
        );
      }
    } finally {
      uploadAbortRef.current = null;
      setUploading(false);
      setUploadPercent(null);
    }
  }

  async function handleDeleteReference(refId: string) {
    if (!selectedBlueprint) {
      return;
    }
    setActionError(null);
    setWorkingAction(true);
    try {
      await deleteStyleReferenceVideo(selectedBlueprint.id, refId);
      const refreshed = await getStyleBlueprint(selectedBlueprint.id);
      setBlueprints((prev) => {
        const next = prev.map((b) => (b.id === refreshed.id ? refreshed : b));
        onBlueprintsChanged?.(next);
        return next;
      });
      setSuccessMsg("Reference video removed and storage quota released.");
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not remove reference video.",
      );
    } finally {
      setWorkingAction(false);
    }
  }

  async function handleExtractBlueprint() {
    if (!selectedBlueprint) {
      return;
    }
    setActionError(null);
    setSuccessMsg(null);
    setWorkingAction(true);
    try {
      await extractStyleBlueprint(selectedBlueprint.id);
      const refreshed = await getStyleBlueprint(selectedBlueprint.id);
      setBlueprints((prev) => {
        const next = prev.map((b) => (b.id === refreshed.id ? refreshed : b));
        onBlueprintsChanged?.(next);
        return next;
      });
      setSuccessMsg("Style blueprint extraction queued.");
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not start blueprint extraction.",
      );
    } finally {
      setWorkingAction(false);
    }
  }

  async function handleGenerateTemplate() {
    if (!selectedBlueprint) {
      return;
    }
    setActionError(null);
    setWorkingAction(true);
    try {
      const created = await generateTemplateFromBlueprint(selectedBlueprint.id);
      setTemplateResult(created);
      const refreshed = await getStyleBlueprint(selectedBlueprint.id);
      setBlueprints((prev) => {
        const next = prev.map((b) => (b.id === refreshed.id ? refreshed : b));
        onBlueprintsChanged?.(next);
        return next;
      });
      setSuccessMsg(`Saved Phase 9 Export Template "${created.name}".`);
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not generate Export Template.",
      );
    } finally {
      setWorkingAction(false);
    }
  }

  async function handleDeleteBlueprint() {
    if (!selectedBlueprint) {
      return;
    }
    setActionError(null);
    setWorkingAction(true);
    try {
      await deleteStyleBlueprint(selectedBlueprint.id);
      setBlueprints((prev) => {
        const next = prev.filter((b) => b.id !== selectedBlueprint.id);
        onBlueprintsChanged?.(next);
        setSelectedId(next[0]?.id ?? "");
        return next;
      });
      setSuccessMsg("Style blueprint deleted.");
    } catch (err) {
      setActionError(
        err instanceof ApiClientError ? err.message : "Could not delete style blueprint.",
      );
    } finally {
      setWorkingAction(false);
    }
  }

  if (loading) {
    return <LoadingState variant="skeleton" rows={4} label="Loading style blueprints..." />;
  }

  if (loadError) {
    return (
      <ErrorState
        title="Unable to load style blueprints"
        message={loadError}
        onRetry={() => void loadBlueprints()}
        retryLabel="Retry"
      />
    );
  }

  const activeRefsCount =
    selectedBlueprint?.references.filter((r) => !r.is_source_deleted && r.storage_key).length ?? 0;

  return (
    <div className="space-y-6">
      {!canWrite ? (
        <Notification
          variant="info"
          title="Read-only role"
          description="Your workspace role has read access. Editors, admins, or owners can create blueprints and upload references."
        />
      ) : null}

      {successMsg ? (
        <SuccessBanner message={successMsg} onDismiss={() => setSuccessMsg(null)} />
      ) : null}
      {actionError ? (
        <Notification variant="error" title="Style Blueprint Error" description={actionError} />
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {blueprints.map((bp) => {
            const active = bp.id === selectedId;
            return (
              <button
                key={bp.id}
                type="button"
                onClick={() => setSelectedId(bp.id)}
                className={[
                  "rounded-lg border px-3 py-2 text-left text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400",
                  active
                    ? "border-sky-500/50 bg-sky-500/15 text-sky-200"
                    : "border-zinc-800 bg-zinc-900 text-zinc-300 hover:bg-zinc-800",
                ].join(" ")}
              >
                <span>{bp.name}</span>
                <span className="ml-2 rounded bg-zinc-950/80 px-1.5 py-0.5 font-mono text-[10px] uppercase">
                  {bp.status}
                </span>
              </button>
            );
          })}
        </div>

        {canWrite ? (
          <Button
            type="button"
            variant="primary"
            onClick={() => {
              setActionError(null);
              setCreateOpen(true);
            }}
          >
            New Style Blueprint
          </Button>
        ) : null}
      </div>

      {!selectedBlueprint ? (
        <EmptyState
          title="No Creator Style Blueprints yet"
          description="Create a blueprint from 1-5 reference clips to extract structural pacing targets (cuts/min, dead air %, loudness LUFS, speaking WPM, and hook timing)."
          action={
            canWrite ? (
              <Button type="button" variant="primary" onClick={() => setCreateOpen(true)}>
                New Style Blueprint
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="space-y-6">
          <Card>
            <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <CardTitle as="h2">{selectedBlueprint.name}</CardTitle>
                  <span className="rounded-full border border-zinc-700 bg-zinc-950 px-2 py-0.5 font-mono text-[11px] uppercase text-zinc-200">
                    {selectedBlueprint.status}
                  </span>
                </div>
                <CardDescription>
                  {selectedBlueprint.description || "Structural pacing & narrative reference blueprint"}
                  {selectedBlueprint.creator_label
                    ? ` · Label: ${selectedBlueprint.creator_label}`
                    : ""}
                </CardDescription>
              </div>

              <div className="flex flex-wrap gap-2">
                {canTrigger ? (
                  <Button
                    type="button"
                    variant="primary"
                    loading={workingAction || selectedBlueprint.status === "processing"}
                    disabled={
                      activeRefsCount === 0 ||
                      selectedBlueprint.status === "queued" ||
                      selectedBlueprint.status === "processing"
                    }
                    onClick={() => void handleExtractBlueprint()}
                  >
                    Extract Style Blueprint
                  </Button>
                ) : null}
                {canWrite ? (
                  <Button
                    type="button"
                    variant="danger"
                    size="sm"
                    disabled={workingAction}
                    onClick={() => void handleDeleteBlueprint()}
                  >
                    Delete Blueprint
                  </Button>
                ) : null}
              </div>
            </CardHeader>

            <CardContent className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5">
                <div>
                  <p className="text-xs font-semibold text-zinc-100">
                    Reference Videos ({selectedBlueprint.references.length} / 5)
                  </p>
                  <p className="mt-0.5 text-xs text-zinc-400">
                    {selectedBlueprint.auto_delete_references_after_extract
                      ? "Auto-cleanup enabled: raw files are deleted after extracting structural metrics."
                      : "Raw reference files retained in workspace storage until deleted."}
                  </p>
                </div>

                {canUpload ? (
                  <div className="flex items-center gap-2">
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept=".mp4,.mov,.mkv,.webm,video/*"
                      aria-label="Upload reference video"
                      className="sr-only"
                      onChange={handleReferenceFileChange}
                      disabled={uploading || selectedBlueprint.references.length >= 5}
                    />
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={uploading || selectedBlueprint.references.length >= 5}
                      onClick={() => fileInputRef.current?.click()}
                    >
                      Upload Reference Clip
                    </Button>
                    {uploading ? (
                      <Button
                        type="button"
                        variant="danger"
                        size="sm"
                        onClick={() => uploadAbortRef.current?.abort()}
                      >
                        Cancel Upload
                      </Button>
                    ) : null}
                  </div>
                ) : null}
              </div>

              {uploadPercent !== null ? (
                <div className="space-y-1">
                  <div className="flex justify-between text-xs text-zinc-300">
                    <span>Uploading reference clip...</span>
                    <span className="font-mono">{uploadPercent}%</span>
                  </div>
                  <div
                    role="progressbar"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={uploadPercent}
                    className="h-2 w-full overflow-hidden rounded-full bg-zinc-800"
                  >
                    <div
                      className="h-full bg-sky-500 transition-all"
                      style={{ width: `${uploadPercent}%` }}
                    />
                  </div>
                </div>
              ) : null}

              {selectedBlueprint.references.length === 0 ? (
                <p className="text-xs text-zinc-400">
                  No reference videos attached yet. Upload 1-5 clips (.mp4, .mov, .mkv, .webm).
                </p>
              ) : (
                <ul className="divide-y divide-zinc-800 text-xs">
                  {selectedBlueprint.references.map((ref) => (
                    <li
                      key={ref.id}
                      className="flex flex-wrap items-center justify-between gap-2 py-2.5"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-medium text-zinc-100">{ref.original_filename}</p>
                        <p className="mt-0.5 font-mono text-zinc-400">
                          {formatFileSizeBytes(ref.file_size_bytes)}
                          {ref.duration_ms !== null
                            ? ` · ${formatDurationMs(ref.duration_ms)}`
                            : ""}
                          {" · "}
                          {ref.status}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        {ref.is_source_deleted ? (
                          <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
                            Source deleted to save storage
                          </span>
                        ) : null}
                        {canUpload ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled={workingAction}
                            onClick={() => void handleDeleteReference(ref.id)}
                          >
                            Remove
                          </Button>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>

          {selectedBlueprint.status === "ready" ? (
            <Card>
              <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
                <div>
                  <CardTitle as="h2">Blueprint Pattern Card</CardTitle>
                  <CardDescription>
                    Structural editing target ranges measured across {selectedBlueprint.reference_count}{" "}
                    reference clip(s)
                    {selectedBlueprint.model ? ` · Model: ${selectedBlueprint.model}` : ""}
                    {usage
                      ? ` · Tokens: ${usage.total_input_tokens + usage.total_output_tokens} ($${Number(usage.total_estimated_cost_usd).toFixed(4)})`
                      : ""}
                  </CardDescription>
                </div>

                {canManageTemplate ? (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    loading={workingAction}
                    onClick={() => void handleGenerateTemplate()}
                  >
                    Save as Export Template
                  </Button>
                ) : null}
              </CardHeader>

              <CardContent className="space-y-4">
                {selectedBlueprint.reference_count < 2 ? (
                  <Notification
                    variant="warning"
                    title="Low sample size (1 reference clip)"
                    description="Add 2-5 references for broader min/median/max target bands."
                  />
                ) : null}

                {templateResult ? (
                  <Notification
                    variant="info"
                    title={`Export Template "${templateResult.name}" created`}
                    description={`Aspect ratio ${templateResult.aspect_ratio}, audio normalization ${templateResult.audio_normalize ? "enabled" : "disabled"}.`}
                    action={
                      <Link
                        href="/exports"
                        className="text-xs font-semibold text-sky-400 hover:text-sky-300"
                      >
                        Open Export Studio
                      </Link>
                    }
                  />
                ) : null}

                <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3">
                    <dt className="text-xs text-zinc-400">Cut Rhythm</dt>
                    <dd className="mt-1 font-mono text-sm font-semibold text-zinc-100">
                      {formatRange(selectedBlueprint.quantitative_profile.cuts_per_min, "cuts/min")}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3">
                    <dt className="text-xs text-zinc-400">Average Shot Length</dt>
                    <dd className="mt-1 font-mono text-sm font-semibold text-zinc-100">
                      {formatRange(
                        selectedBlueprint.quantitative_profile.avg_shot_length_sec,
                        "sec",
                      )}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3">
                    <dt className="text-xs text-zinc-400">Dead Air Share</dt>
                    <dd className="mt-1 font-mono text-sm font-semibold text-zinc-100">
                      {formatRange(selectedBlueprint.quantitative_profile.dead_air_pct, "%")}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3">
                    <dt className="text-xs text-zinc-400">Speaking Pace</dt>
                    <dd className="mt-1 font-mono text-sm font-semibold text-zinc-100">
                      {formatRange(selectedBlueprint.quantitative_profile.wpm, "WPM")}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3">
                    <dt className="text-xs text-zinc-400">Integrated Loudness</dt>
                    <dd className="mt-1 font-mono text-sm font-semibold text-zinc-100">
                      {formatRange(
                        selectedBlueprint.quantitative_profile.integrated_lufs,
                        "LUFS",
                      )}
                    </dd>
                  </div>
                  <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3">
                    <dt className="text-xs text-zinc-400">First 10s Cuts</dt>
                    <dd className="mt-1 font-mono text-sm font-semibold text-zinc-100">
                      {formatRange(
                        selectedBlueprint.quantitative_profile.first_10s_cuts,
                        "cuts",
                      )}
                    </dd>
                  </div>
                </dl>

                {selectedBlueprint.narrative_profile.editing_signature_summary ? (
                  <p className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5 text-sm text-zinc-200">
                    {String(selectedBlueprint.narrative_profile.editing_signature_summary)}
                  </p>
                ) : null}

                <Notification
                  variant="info"
                  title="Style Coach Scope & Originality Notice"
                  description={selectedBlueprint.limitations_disclosure}
                />
              </CardContent>
            </Card>
          ) : null}
        </div>
      )}

      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New Creator Style Blueprint"
        description="Analyze 1-5 reference clips for structural pacing, loudness, and narrative cadence targets."
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4">
          <Input
            label="Blueprint name"
            type="text"
            placeholder="e.g. Fast-Cut Tech Explainer"
            value={nameInput}
            onChange={(event) => setNameInput(event.target.value)}
            required
          />
          <Input
            label="Description (optional)"
            type="text"
            placeholder="Target short-form pacing benchmark"
            value={descInput}
            onChange={(event) => setDescInput(event.target.value)}
          />
          <Input
            label="Creator label (optional neutral tag)"
            type="text"
            placeholder="e.g. Benchmark Style A"
            value={creatorLabelInput}
            onChange={(event) => setCreatorLabelInput(event.target.value)}
          />

          <label className="flex items-start gap-2.5 text-xs text-zinc-200">
            <input
              type="checkbox"
              checked={autoDelete}
              onChange={(event) => setAutoDelete(event.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-zinc-600 bg-zinc-950 text-sky-500"
            />
            <span>
              Auto-delete reference videos after extracting pattern (saves workspace storage)
            </span>
          </label>

          <label className="flex items-start gap-2.5 rounded-lg border border-zinc-700 bg-zinc-950/60 p-3 text-xs text-zinc-100">
            <input
              type="checkbox"
              checked={attestationAccepted}
              onChange={(event) => setAttestationAccepted(event.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-zinc-600 bg-zinc-950 text-sky-500"
            />
            <span>
              Reference videos are used for structural pacing &amp; editing inspiration only (no
              script copying or creator impersonation).
            </span>
          </label>

          <CardFooter className="px-0 pb-0 pt-2 justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              disabled={!attestationAccepted || creating}
              loading={creating}
            >
              Create Blueprint
            </Button>
          </CardFooter>
        </form>
      </Dialog>
    </div>
  );
}
