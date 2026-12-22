"use client";

import { useCallback, useEffect, useId, useMemo, useState } from "react";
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
  ApiClientError,
  cancelExportJob,
  createExportTemplate,
  deleteBrandAsset,
  deleteExportJob,
  deleteExportTemplate,
  getClipSubtitles,
  getClipSubtitleSrtUrl,
  getExportSrtDownloadUrl,
  getExportVideoDownloadUrl,
  listBrandAssets,
  listClipCandidates,
  listClipExports,
  listExportTemplates,
  listProjectVideos,
  listProjects,
  resetClipSubtitles,
  retryExportJob,
  saveClipSubtitles,
  triggerClipExport,
  uploadBrandAsset,
  type ApiBrandAsset,
  type ApiBrandAssetType,
  type ApiCaptionStyle,
  type ApiClipCandidate,
  type ApiExportAspectRatio,
  type ApiExportBackgroundStyle,
  type ApiExportJob,
  type ApiExportLogoPlacement,
  type ApiExportOutputFormat,
  type ApiExportQualityPreset,
  type ApiExportResolution,
  type ApiExportTemplate,
  type ApiProject,
  type ApiSubtitleCue,
  type ApiSubtitleTrack,
  type ApiVideo,
} from "@/lib/api-client";
import { formatDurationMs, formatFileSizeBytes, formatTimestampMs } from "@/lib/format";
import {
  ACTIVE_EXPORT_STATUSES,
  ALLOWLISTED_FONTS,
  ASPECT_RATIO_OPTIONS,
  BACKGROUND_STYLE_OPTIONS,
  DEFAULT_CAPTION_STYLE,
  EXPORT_POLL_INTERVAL_MS,
  EXPORT_STATUS_CLASSES,
  LOGO_PLACEMENT_OPTIONS,
  OUTPUT_FORMAT_OPTIONS,
  QUALITY_CHECK_LABELS,
  QUALITY_PRESET_OPTIONS,
  RESOLUTION_OPTIONS,
  SUBTITLE_ALIGNMENT_OPTIONS,
} from "./constants";

export interface ExportStudioViewProps {
  initialProjectId?: string;
  initialVideoId?: string;
  initialClipId?: string;
}

function validateSubtitleCueList(cues: ApiSubtitleCue[], clipDurationMs: number): string | null {
  let prevEnd = 0;
  for (let i = 0; i < cues.length; i += 1) {
    const cue = cues[i];
    if (!cue) {
      continue;
    }
    if (!cue.text.trim()) {
      return `Cue #${i + 1} cannot have empty text.`;
    }
    if (cue.start_ms < 0) {
      return `Cue #${i + 1} cannot start before 0ms.`;
    }
    if (cue.end_ms <= cue.start_ms) {
      return `Cue #${i + 1} end (${cue.end_ms}ms) must exceed start (${cue.start_ms}ms).`;
    }
    if (cue.start_ms < prevEnd) {
      return `Cue #${i + 1} (${cue.start_ms}ms) overlaps previous cue ending at ${prevEnd}ms.`;
    }
    if (clipDurationMs > 0 && cue.end_ms > clipDurationMs) {
      return `Cue #${i + 1} end (${cue.end_ms}ms) exceeds clip duration (${clipDurationMs}ms).`;
    }
    prevEnd = cue.end_ms;
  }
  return null;
}

function previewAspectClass(ratio: ApiExportAspectRatio): string {
  switch (ratio) {
    case "16:9":
      return "aspect-video w-full max-w-md";
    case "1:1":
      return "aspect-square w-64";
    case "9:16":
    default:
      return "aspect-[9/16] w-52";
  }
}

export function ExportStudioView({
  initialProjectId = "",
  initialVideoId = "",
  initialClipId = "",
}: ExportStudioViewProps) {
  const { previewState, resetPreviewState } = useDevPreview();

  const projectSelectId = useId();
  const videoSelectId = useId();
  const clipSelectId = useId();
  const templateSelectId = useId();
  const formatSelectId = useId();
  const resolutionSelectId = useId();
  const qualitySelectId = useId();
  const bgStyleSelectId = useId();
  const bgColorInputId = useId();
  const fontSelectId = useId();
  const alignmentSelectId = useId();
  const logoAssetSelectId = useId();
  const logoPlacementSelectId = useId();
  const introAssetSelectId = useId();
  const outroAssetSelectId = useId();
  const assetTypeSelectId = useId();
  const assetNameInputId = useId();
  const templateNameInputId = useId();

  // Selection state
  const [projects, setProjects] = useState<ApiProject[]>([]);
  const [videos, setVideos] = useState<ApiVideo[]>([]);
  const [approvedClips, setApprovedClips] = useState<ApiClipCandidate[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState(initialProjectId);
  const [selectedVideoId, setSelectedVideoId] = useState(initialVideoId);
  const [selectedClipId, setSelectedClipId] = useState(initialClipId);

  const [isLoadingWorkspace, setIsLoadingWorkspace] = useState(true);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  // Studio catalog (templates & brand assets)
  const [templates, setTemplates] = useState<ApiExportTemplate[]>([]);
  const [brandAssets, setBrandAssets] = useState<ApiBrandAsset[]>([]);
  const [selectedTemplateId, setSelectedTemplateId] = useState<string>("");

  // Format & Layout Settings
  const [aspectRatio, setAspectRatio] = useState<ApiExportAspectRatio>("9:16");
  const [resolution, setResolution] = useState<ApiExportResolution>("1080p");
  const [outputFormat, setOutputFormat] = useState<ApiExportOutputFormat>("mp4");
  const [qualityPreset, setQualityPreset] = useState<ApiExportQualityPreset>("standard");
  const [backgroundStyle, setBackgroundStyle] = useState<ApiExportBackgroundStyle>("crop_fill");
  const [backgroundColor, setBackgroundColor] = useState("#09090B");
  const [burnSubtitles, setBurnSubtitles] = useState(true);
  const [exportSrtSidecar, setExportSrtSidecar] = useState(true);
  const [audioNormalize, setAudioNormalize] = useState(true);
  const [audioFadeMs, setAudioFadeMs] = useState(150);

  // Caption style
  const [captionStyle, setCaptionStyle] = useState<ApiCaptionStyle>(DEFAULT_CAPTION_STYLE);

  // Branding selection
  const [logoAssetId, setLogoAssetId] = useState<string>("");
  const [logoPlacement, setLogoPlacement] = useState<ApiExportLogoPlacement>("none");
  const [logoOpacity, setLogoOpacity] = useState(0.85);
  const [logoScalePct, setLogoScalePct] = useState(14);
  const [introAssetId, setIntroAssetId] = useState<string>("");
  const [outroAssetId, setOutroAssetId] = useState<string>("");

  // Brand Asset upload form
  const [uploadAssetType, setUploadAssetType] = useState<ApiBrandAssetType>("logo");
  const [uploadAssetName, setUploadAssetName] = useState("");
  const [uploadAssetFile, setUploadAssetFile] = useState<File | null>(null);
  const [isUploadingAsset, setIsUploadingAsset] = useState(false);

  // Save custom template form
  const [newTemplateName, setNewTemplateName] = useState("");
  const [isSavingTemplate, setIsSavingTemplate] = useState(false);

  // Subtitles state
  const [subtitleTrack, setSubtitleTrack] = useState<ApiSubtitleTrack | null>(null);
  const [draftCues, setDraftCues] = useState<ApiSubtitleCue[]>([]);
  const [subtitlesDirty, setSubtitlesDirty] = useState(false);
  const [isSavingSubtitles, setIsSavingSubtitles] = useState(false);

  // Export jobs state
  const [exportJobs, setExportJobs] = useState<ApiExportJob[]>([]);
  const [isLoadingClipData, setIsLoadingClipData] = useState(false);
  const [isTriggeringExport, setIsTriggeringExport] = useState(false);
  const [mutatingJobId, setMutatingJobId] = useState<string | null>(null);

  // Feedback state
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Read URL query hints once on mount if no initial props were provided
  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const sp = new URLSearchParams(window.location.search);
    const qProj = sp.get("project") ?? "";
    const qVid = sp.get("video") ?? "";
    const qClip = sp.get("clip") ?? "";
    if (!initialProjectId && qProj) {
      setSelectedProjectId(qProj);
    }
    if (!initialVideoId && qVid) {
      setSelectedVideoId(qVid);
    }
    if (!initialClipId && qClip) {
      setSelectedClipId(qClip);
    }
  }, [initialClipId, initialProjectId, initialVideoId]);

  const applyTemplateConfig = useCallback((tpl: ApiExportTemplate) => {
    setSelectedTemplateId(tpl.id);
    setAspectRatio(tpl.aspect_ratio);
    setBackgroundStyle(tpl.background_style);
    setBackgroundColor(tpl.background_color);
    setCaptionStyle({ ...DEFAULT_CAPTION_STYLE, ...tpl.caption_style });
    setLogoAssetId(tpl.logo_asset_id ?? "");
    setLogoPlacement(tpl.logo_placement);
    setLogoOpacity(tpl.logo_opacity);
    setLogoScalePct(tpl.logo_scale_pct);
    setIntroAssetId(tpl.intro_asset_id ?? "");
    setOutroAssetId(tpl.outro_asset_id ?? "");
    setAudioNormalize(tpl.audio_normalize);
    setAudioFadeMs(tpl.audio_fade_ms);
  }, []);

  // Load workspace projects + templates + brand assets
  useEffect(() => {
    if (previewState !== "populated") {
      setIsLoadingWorkspace(false);
      return;
    }

    const controller = new AbortController();
    setIsLoadingWorkspace(true);
    setWorkspaceError(null);

    Promise.all([
      listProjects(undefined, controller.signal),
      listExportTemplates(controller.signal).catch(() => ({ total: 0, items: [] })),
      listBrandAssets(undefined, controller.signal).catch(() => ({ total: 0, items: [] })),
    ])
      .then(([projRes, tplRes, assetRes]) => {
        if (controller.signal.aborted) {
          return;
        }
        setProjects(projRes.items);
        setTemplates(tplRes.items);
        setBrandAssets(assetRes.items);
        const firstTemplate = tplRes.items[0];
        if (firstTemplate && !selectedTemplateId) {
          applyTemplateConfig(firstTemplate);
        }
        setSelectedProjectId((curr) => {
          if (curr && projRes.items.some((p) => p.id === curr)) {
            return curr;
          }
          return projRes.items[0]?.id ?? "";
        });
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        setWorkspaceError(
          err instanceof Error ? err.message : "Failed to load workspace projects.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoadingWorkspace(false);
        }
      });

    return () => controller.abort();
  }, [applyTemplateConfig, previewState, reloadNonce, selectedTemplateId]);

  // Load videos when project changes
  useEffect(() => {
    if (previewState !== "populated" || !selectedProjectId) {
      setVideos([]);
      return;
    }
    const controller = new AbortController();
    listProjectVideos(selectedProjectId, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        setVideos(res.items);
        setSelectedVideoId((curr) => {
          if (curr && res.items.some((v) => v.id === curr)) {
            return curr;
          }
          return res.items[0]?.id ?? "";
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setVideos([]);
        }
      });
    return () => controller.abort();
  }, [previewState, selectedProjectId]);

  // Load approved clips for selected video
  useEffect(() => {
    if (previewState !== "populated" || !selectedVideoId) {
      setApprovedClips([]);
      return;
    }
    const controller = new AbortController();
    listClipCandidates(selectedVideoId, { review_status: "approved" }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        setApprovedClips(res.items);
        setSelectedClipId((curr) => {
          if (curr && res.items.some((c) => c.id === curr)) {
            return curr;
          }
          return res.items[0]?.id ?? "";
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setApprovedClips([]);
        }
      });
    return () => controller.abort();
  }, [previewState, selectedVideoId]);

  const loadClipExportState = useCallback(async (clipId: string, signal?: AbortSignal) => {
    setIsLoadingClipData(true);
    try {
      const [subRes, expRes] = await Promise.all([
        getClipSubtitles(clipId, signal),
        listClipExports(clipId, signal),
      ]);
      if (signal?.aborted) {
        return;
      }
      setSubtitleTrack(subRes);
      setDraftCues(subRes.cues);
      setSubtitlesDirty(false);
      setExportJobs(expRes.items);
    } catch (err) {
      if (signal?.aborted) {
        return;
      }
      setActionError(
        err instanceof Error ? err.message : "Failed to load subtitles and exports for clip.",
      );
    } finally {
      if (!signal?.aborted) {
        setIsLoadingClipData(false);
      }
    }
  }, []);

  useEffect(() => {
    if (previewState !== "populated" || !selectedClipId) {
      setSubtitleTrack(null);
      setDraftCues([]);
      setExportJobs([]);
      return;
    }
    const controller = new AbortController();
    void loadClipExportState(selectedClipId, controller.signal);
    return () => controller.abort();
  }, [loadClipExportState, previewState, selectedClipId]);

  const hasActiveExport = useMemo(
    () => exportJobs.some((job) => ACTIVE_EXPORT_STATUSES.has(job.status)),
    [exportJobs],
  );

  // Poll active export jobs while queued/processing/verifying/retrying
  useEffect(() => {
    if (previewState !== "populated" || !selectedClipId || !hasActiveExport) {
      return;
    }
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const res = await listClipExports(selectedClipId);
        if (!cancelled) {
          setExportJobs(res.items);
        }
      } catch {
        // Keep polling quietly on transient network hiccup
      }
    }, EXPORT_POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [hasActiveExport, previewState, selectedClipId]);

  const selectedClip = useMemo(
    () => approvedClips.find((c) => c.id === selectedClipId) ?? null,
    [approvedClips, selectedClipId],
  );

  const completedExport = useMemo(
    () => exportJobs.find((j) => j.status === "completed" && j.download_ready) ?? null,
    [exportJobs],
  );

  const logoAssets = useMemo(
    () => brandAssets.filter((a) => a.asset_type === "logo"),
    [brandAssets],
  );
  const introAssets = useMemo(
    () => brandAssets.filter((a) => a.asset_type === "intro"),
    [brandAssets],
  );
  const outroAssets = useMemo(
    () => brandAssets.filter((a) => a.asset_type === "outro"),
    [brandAssets],
  );

  const selectedTemplate = useMemo(
    () => templates.find((t) => t.id === selectedTemplateId) ?? null,
    [selectedTemplateId, templates],
  );

  async function handleUploadBrandAsset(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!uploadAssetFile || !uploadAssetName.trim()) {
      setActionError(
        "Provide an asset name and select a valid PNG/JPG/WebP logo or MP4/MOV/WebM bumper.",
      );
      return;
    }
    setIsUploadingAsset(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const created = await uploadBrandAsset({
        assetType: uploadAssetType,
        name: uploadAssetName.trim(),
        file: uploadAssetFile,
        projectId: selectedProjectId || null,
      });
      setBrandAssets((prev) => [created, ...prev]);
      setUploadAssetName("");
      setUploadAssetFile(null);
      if (created.asset_type === "logo") {
        setLogoAssetId(created.id);
        if (logoPlacement === "none") {
          setLogoPlacement("top_right");
        }
      } else if (created.asset_type === "intro") {
        setIntroAssetId(created.id);
      } else if (created.asset_type === "outro") {
        setOutroAssetId(created.id);
      }
      setBannerMessage(`Uploaded ${created.asset_type} asset "${created.name}".`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to upload brand asset.");
    } finally {
      setIsUploadingAsset(false);
    }
  }

  async function handleDeleteBrandAsset(assetId: string) {
    setActionError(null);
    try {
      await deleteBrandAsset(assetId);
      setBrandAssets((prev) => prev.filter((a) => a.id !== assetId));
      if (logoAssetId === assetId) {
        setLogoAssetId("");
      }
      if (introAssetId === assetId) {
        setIntroAssetId("");
      }
      if (outroAssetId === assetId) {
        setOutroAssetId("");
      }
      setBannerMessage("Brand asset removed.");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Unable to delete brand asset.");
    }
  }

  async function handleSaveCustomTemplate() {
    if (!newTemplateName.trim()) {
      setActionError("Enter a custom template name first.");
      return;
    }
    setIsSavingTemplate(true);
    setActionError(null);
    try {
      const created = await createExportTemplate({
        name: newTemplateName.trim(),
        description: `${aspectRatio} ${backgroundStyle.replace("_", " ")} preset`,
        aspect_ratio: aspectRatio,
        background_style: backgroundStyle,
        background_color: backgroundColor,
        caption_style: captionStyle,
        logo_asset_id: logoAssetId || null,
        logo_placement: logoPlacement,
        logo_opacity: logoOpacity,
        logo_scale_pct: logoScalePct,
        intro_asset_id: introAssetId || null,
        outro_asset_id: outroAssetId || null,
        audio_normalize: audioNormalize,
        audio_fade_ms: audioFadeMs,
      });
      setTemplates((prev) => [...prev, created]);
      setSelectedTemplateId(created.id);
      setNewTemplateName("");
      setBannerMessage(`Saved custom template "${created.name}".`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to save custom template.");
    } finally {
      setIsSavingTemplate(false);
    }
  }

  async function handleDeleteTemplate() {
    if (!selectedTemplate || selectedTemplate.is_system) {
      return;
    }
    setActionError(null);
    try {
      await deleteExportTemplate(selectedTemplate.id);
      const remaining = templates.filter((t) => t.id !== selectedTemplate.id);
      setTemplates(remaining);
      if (remaining[0]) {
        applyTemplateConfig(remaining[0]);
      } else {
        setSelectedTemplateId("");
      }
      setBannerMessage(`Deleted custom template "${selectedTemplate.name}".`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to delete template.");
    }
  }

  function handleCueFieldChange(index: number, patch: Partial<ApiSubtitleCue>) {
    setDraftCues((prev) => prev.map((cue, idx) => (idx === index ? { ...cue, ...patch } : cue)));
    setSubtitlesDirty(true);
  }

  function handleAddCue() {
    const clipDuration = subtitleTrack?.clip_duration_ms ?? selectedClip?.duration_ms ?? 15000;
    const lastCue = draftCues[draftCues.length - 1];
    const lastEnd = lastCue ? lastCue.end_ms : 0;
    const startMs = Math.min(lastEnd, Math.max(0, clipDuration - 1000));
    const endMs = Math.min(clipDuration, startMs + 2000);
    if (endMs <= startMs) {
      setActionError("No remaining clip timeline window available to append a cue.");
      return;
    }
    setDraftCues((prev) => [
      ...prev,
      {
        id: `cue-${prev.length + 1}`,
        start_ms: startMs,
        end_ms: endMs,
        text: "New caption line",
      },
    ]);
    setSubtitlesDirty(true);
  }

  function handleRemoveCue(index: number) {
    setDraftCues((prev) => prev.filter((_, idx) => idx !== index));
    setSubtitlesDirty(true);
  }

  async function handleSaveSubtitles() {
    if (!selectedClipId) {
      return;
    }
    const clipDuration = subtitleTrack?.clip_duration_ms ?? selectedClip?.duration_ms ?? 0;
    const validationErr = validateSubtitleCueList(draftCues, clipDuration);
    if (validationErr) {
      setActionError(validationErr);
      return;
    }
    setIsSavingSubtitles(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const updated = await saveClipSubtitles(selectedClipId, draftCues, subtitleTrack?.language);
      setSubtitleTrack(updated);
      setDraftCues(updated.cues);
      setSubtitlesDirty(false);
      setBannerMessage(`Saved subtitle track (revision v${updated.revision_number}).`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to save subtitle edits.");
    } finally {
      setIsSavingSubtitles(false);
    }
  }

  async function handleResetSubtitles() {
    if (!selectedClipId) {
      return;
    }
    setIsSavingSubtitles(true);
    setActionError(null);
    try {
      const restored = await resetClipSubtitles(selectedClipId);
      setSubtitleTrack(restored);
      setDraftCues(restored.cues);
      setSubtitlesDirty(false);
      setBannerMessage("Restored subtitle cues from Phase 5 transcript baseline.");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to reset subtitles.");
    } finally {
      setIsSavingSubtitles(false);
    }
  }

  async function handleTriggerExport() {
    if (!selectedClipId) {
      return;
    }
    if (subtitlesDirty) {
      setActionError("Save or reset your modified subtitle cues before triggering export.");
      return;
    }
    setIsTriggeringExport(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const res = await triggerClipExport(selectedClipId, {
        template_id: selectedTemplateId || null,
        aspect_ratio: aspectRatio,
        resolution,
        output_format: outputFormat,
        quality_preset: qualityPreset,
        burn_subtitles: burnSubtitles,
        export_srt_sidecar: exportSrtSidecar,
        background_style: backgroundStyle,
        background_color: backgroundColor,
        caption_style: captionStyle,
        logo_asset_id: logoAssetId || null,
        logo_placement: logoPlacement,
        logo_opacity: logoOpacity,
        logo_scale_pct: logoScalePct,
        intro_asset_id: introAssetId || null,
        outro_asset_id: outroAssetId || null,
        audio_normalize: audioNormalize,
        audio_fade_ms: audioFadeMs,
      });
      setBannerMessage(
        `Export job ${res.export_job_id.slice(0, 8)} queued (${aspectRatio}, ${resolution}, ${outputFormat.toUpperCase()}).`,
      );
      const listRes = await listClipExports(selectedClipId);
      setExportJobs(listRes.items);
    } catch (err) {
      if (err instanceof ApiClientError && err.statusCode === 409) {
        setActionError(err.message);
      } else {
        setActionError(err instanceof Error ? err.message : "Failed to trigger video export.");
      }
    } finally {
      setIsTriggeringExport(false);
    }
  }

  async function handleCancelExport(exportId: string) {
    setMutatingJobId(exportId);
    setActionError(null);
    try {
      const updated = await cancelExportJob(exportId);
      setExportJobs((prev) => prev.map((j) => (j.id === exportId ? updated : j)));
      setBannerMessage("Export job cancelled.");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to cancel export job.");
    } finally {
      setMutatingJobId(null);
    }
  }

  async function handleRetryExport(exportId: string) {
    if (!selectedClipId) {
      return;
    }
    setMutatingJobId(exportId);
    setActionError(null);
    try {
      const res = await retryExportJob(exportId);
      setBannerMessage(`Retry export job ${res.export_job_id.slice(0, 8)} queued.`);
      const refreshed = await listClipExports(selectedClipId);
      setExportJobs(refreshed.items);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to retry export job.");
    } finally {
      setMutatingJobId(null);
    }
  }

  async function handleDeleteExport(exportId: string) {
    setMutatingJobId(exportId);
    setActionError(null);
    try {
      await deleteExportJob(exportId);
      setExportJobs((prev) => prev.filter((j) => j.id !== exportId));
      setBannerMessage("Export artifact deleted.");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to delete export.");
    } finally {
      setMutatingJobId(null);
    }
  }

  // Dev preview & loading/empty/error states
  if (previewState === "loading") {
    return (
      <LoadingState
        variant="skeleton"
        rows={6}
        label="Loading Export Studio templates, subtitle tracks, and render queue..."
      />
    );
  }

  if (previewState === "error") {
    return (
      <ErrorState
        title="Unable to load Export Studio"
        message="Simulated error state for Export Studio verification. Retry to restore view."
        onRetry={resetPreviewState}
        retryLabel="Restore Studio"
      />
    );
  }

  if (previewState === "empty") {
    return (
      <EmptyState
        title="Export Studio preview empty"
        description="Switch preview state back to Populated to configure layouts, edit subtitles, and queue video renders."
        action={
          <Button type="button" variant="secondary" onClick={resetPreviewState}>
            Restore Studio
          </Button>
        }
      />
    );
  }

  if (isLoadingWorkspace) {
    return (
      <LoadingState
        variant="skeleton"
        rows={5}
        label="Loading workspace projects, templates, and creator brand assets..."
      />
    );
  }

  if (workspaceError) {
    return (
      <ErrorState
        title="Unable to connect to Export Studio backend"
        message={workspaceError}
        onRetry={() => setReloadNonce((n) => n + 1)}
        retryLabel="Retry"
      />
    );
  }

  return (
    <div className="space-y-6">
      {/* Header & Workspace/Approved-Clip Selectors */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs font-semibold uppercase tracking-widest text-indigo-400">
              Non-Destructive Editing Engine
            </p>
            <span className="rounded-md border border-indigo-500/40 bg-indigo-500/15 px-2 py-0.5 text-[11px] font-medium text-indigo-300">
              Phase 9 Export Studio
            </span>
            {hasActiveExport ? (
              <span className="rounded-md border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-200">
                Rendering & Verifying
              </span>
            ) : null}
          </div>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">
            Video Export Studio
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Trim approved clips cleanly, customize aspect framing, edit clip-relative captions, add
            brand assets, and download verified MP4, WebM, MOV, and SRT exports.
          </p>
        </div>

        <div className="grid w-full gap-3 sm:grid-cols-3 lg:w-[44rem]">
          <div>
            <label
              htmlFor={projectSelectId}
              className="mb-1.5 block text-xs font-medium text-zinc-300"
            >
              Project
            </label>
            <select
              id={projectSelectId}
              value={selectedProjectId}
              onChange={(event) => {
                setSelectedProjectId(event.target.value);
                setSelectedVideoId("");
                setSelectedClipId("");
              }}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
            >
              {projects.length === 0 ? (
                <option value="">No projects found</option>
              ) : (
                projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label
              htmlFor={videoSelectId}
              className="mb-1.5 block text-xs font-medium text-zinc-300"
            >
              Source Video
            </label>
            <select
              id={videoSelectId}
              value={selectedVideoId}
              onChange={(event) => {
                setSelectedVideoId(event.target.value);
                setSelectedClipId("");
              }}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
            >
              {videos.length === 0 ? (
                <option value="">No videos uploaded</option>
              ) : (
                videos.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.original_filename}
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label
              htmlFor={clipSelectId}
              className="mb-1.5 block text-xs font-medium text-zinc-300"
            >
              Approved Clip
            </label>
            <select
              id={clipSelectId}
              value={selectedClipId}
              onChange={(event) => setSelectedClipId(event.target.value)}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
            >
              {approvedClips.length === 0 ? (
                <option value="">No approved clips</option>
              ) : (
                approvedClips.map((c) => (
                  <option key={c.id} value={c.id}>
                    #{c.rank_order} — {c.title_hint || "Clip"} ({formatDurationMs(c.duration_ms)})
                  </option>
                ))
              )}
            </select>
          </div>
        </div>
      </div>

      {bannerMessage ? (
        <SuccessBanner
          title="Export Studio Updated"
          message={bannerMessage}
          onDismiss={() => setBannerMessage(null)}
        />
      ) : null}

      {actionError ? (
        <Notification
          variant="error"
          title="Export action could not be completed"
          message={actionError}
          onDismiss={() => setActionError(null)}
        />
      ) : null}

      {projects.length === 0 || !selectedVideoId || !selectedClip ? (
        <EmptyState
          title={
            approvedClips.length === 0 && selectedVideoId
              ? "Approve a clip candidate before exporting video"
              : "Select a project and approved clip to begin"
          }
          description="Only creator-approved clips from Clips can enter non-destructive FFmpeg rendering and export."
          action={
            <ButtonLink href="/clips" variant="primary">
              Review Clip Candidates
            </ButtonLink>
          }
        />
      ) : isLoadingClipData && !subtitleTrack ? (
        <LoadingState
          variant="spinner"
          label="Loading clip subtitles, template defaults, and export history..."
        />
      ) : (
        <div className="grid gap-6 xl:grid-cols-12">
          {/* Left Column: Layout Preview / Real Video Player + Render CTA + Export History */}
          <div className="space-y-6 xl:col-span-5">
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle>
                      {completedExport ? "Rendered Export Preview" : "Layout Preview"}
                    </CardTitle>
                    <CardDescription>
                      {selectedClip.title_hint || "Approved clip"} ·{" "}
                      {formatTimestampMs(selectedClip.start_ms)} –{" "}
                      {formatTimestampMs(selectedClip.end_ms)} (
                      {formatDurationMs(selectedClip.duration_ms)})
                    </CardDescription>
                  </div>
                  <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-xs font-mono text-zinc-300">
                    {aspectRatio} · {resolution}
                  </span>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {completedExport ? (
                  <div className="space-y-3">
                    <video
                      controls
                      preload="metadata"
                      src={getExportVideoDownloadUrl(completedExport.id)}
                      className="max-h-[28rem] w-full rounded-lg border border-zinc-700 bg-black"
                    />
                    <p className="text-xs text-emerald-300">
                      Live Range-capable stream from verified{" "}
                      {completedExport.output_format.toUpperCase()} render (
                      {completedExport.output_width}x{completedExport.output_height}).
                    </p>
                  </div>
                ) : (
                  <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-zinc-700 bg-zinc-950/80 p-6">
                    <span className="mb-3 rounded-full border border-amber-500/40 bg-amber-500/10 px-3 py-1 text-[11px] font-medium text-amber-200">
                      Layout Preview (FFmpeg render pending)
                    </span>
                    <div
                      style={{ backgroundColor }}
                      className={`relative flex items-center justify-center overflow-hidden rounded-lg border border-zinc-700 shadow-inner ${previewAspectClass(
                        aspectRatio,
                      )}`}
                    >
                      <div className="text-center px-4">
                        <p className="text-xs font-medium text-zinc-300">
                          {backgroundStyle.replace("_", " ").toUpperCase()}
                        </p>
                        <p className="mt-1 text-[11px] text-zinc-400">
                          {outputFormat.toUpperCase()} · {qualityPreset}
                        </p>
                      </div>
                      {logoAssetId && logoPlacement !== "none" ? (
                        <span className="absolute right-2 top-2 rounded bg-zinc-900/90 px-2 py-0.5 text-[10px] font-semibold text-indigo-300 border border-indigo-500/40">
                          Logo ({logoPlacement.replace("_", " ")})
                        </span>
                      ) : null}
                      {burnSubtitles && draftCues.length > 0 ? (
                        <div
                          style={{
                            color: captionStyle.primary_color,
                            fontFamily: captionStyle.font_family,
                          }}
                          className={`absolute inset-x-3 text-center text-xs font-bold drop-shadow ${
                            captionStyle.alignment === "top"
                              ? "top-4"
                              : captionStyle.alignment === "middle"
                                ? "top-1/2 -translate-y-1/2"
                                : "bottom-4"
                          }`}
                        >
                          <span className="rounded bg-black/70 px-2 py-1">
                            {captionStyle.uppercase
                              ? (draftCues[0]?.text ?? "").toUpperCase()
                              : (draftCues[0]?.text ?? "")}
                          </span>
                        </div>
                      ) : null}
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800 pt-4">
                  <div className="text-xs text-zinc-400">
                    {introAssetId || outroAssetId
                      ? "Intro/outro bumpers included in timeline."
                      : "Non-destructive clip trim & encode."}
                  </div>
                  <Button
                    type="button"
                    variant="primary"
                    disabled={isTriggeringExport || hasActiveExport || subtitlesDirty}
                    onClick={() => void handleTriggerExport()}
                  >
                    {isTriggeringExport
                      ? "Queueing Export..."
                      : hasActiveExport
                        ? "Render Running..."
                        : "Render Export"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            {/* Export History, Active Progress & 6-Check Verification */}
            <Card>
              <CardHeader>
                <CardTitle>Export Jobs & Verification ({exportJobs.length})</CardTitle>
                <CardDescription>
                  Live worker progress, automated 6-check quality gates, and downloads.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {exportJobs.length === 0 ? (
                  <p className="text-xs text-zinc-400">
                    No video renders triggered yet for this approved clip.
                  </p>
                ) : (
                  exportJobs.map((job) => {
                    const isActive = ACTIVE_EXPORT_STATUSES.has(job.status);
                    const isBusy = mutatingJobId === job.id;
                    return (
                      <div
                        key={job.id}
                        className="space-y-3 rounded-lg border border-zinc-800 bg-zinc-950/70 p-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2 text-xs">
                            <span
                              className={`rounded-md border px-2 py-0.5 font-medium ${EXPORT_STATUS_CLASSES[job.status]}`}
                            >
                              {job.status}
                            </span>
                            <span className="font-mono text-zinc-200">
                              {job.aspect_ratio} · {job.resolution} ·{" "}
                              {job.output_format.toUpperCase()}
                            </span>
                            <span className="text-zinc-400">({job.quality_preset})</span>
                          </div>
                          <span className="font-mono text-[11px] text-zinc-500">
                            {job.id.slice(0, 8)}
                          </span>
                        </div>

                        {isActive ? (
                          <div className="space-y-1.5">
                            <div className="flex items-center justify-between text-xs text-zinc-300">
                              <span>Stage: {job.current_stage.replace("_", " ")}</span>
                              <span className="font-mono">
                                {job.progress_pct}%{job.fps ? ` · ${job.fps.toFixed(1)} fps` : ""}
                                {job.eta_seconds !== null ? ` · ETA ${job.eta_seconds}s` : ""}
                              </span>
                            </div>
                            <div className="h-2 w-full overflow-hidden rounded-full bg-zinc-800">
                              <div
                                className="h-full bg-indigo-500 transition-all"
                                style={{
                                  width: `${Math.min(100, Math.max(0, job.progress_pct))}%`,
                                }}
                              />
                            </div>
                          </div>
                        ) : null}

                        {job.error_message ? (
                          <div className="rounded border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">
                            <span className="font-mono font-semibold">
                              [{job.error_code ?? "export_error"}]
                            </span>{" "}
                            {job.error_message}
                          </div>
                        ) : null}

                        {job.warnings.length > 0 ? (
                          <ul className="list-disc space-y-1 pl-4 text-xs text-amber-300">
                            {job.warnings.map((w, idx) => (
                              <li key={`${job.id}-w-${idx}`}>{w}</li>
                            ))}
                          </ul>
                        ) : null}

                        {job.status === "completed" ? (
                          <div className="space-y-3 border-t border-zinc-800 pt-3">
                            <div className="flex flex-wrap items-center gap-3 text-xs text-zinc-300">
                              {job.output_size_bytes ? (
                                <span>{formatFileSizeBytes(job.output_size_bytes)}</span>
                              ) : null}
                              {job.output_duration_ms ? (
                                <span>{formatDurationMs(job.output_duration_ms)}</span>
                              ) : null}
                              {job.output_codec_video ? (
                                <span className="font-mono">
                                  {job.output_codec_video}
                                  {job.output_codec_audio ? ` / ${job.output_codec_audio}` : ""}
                                </span>
                              ) : null}
                            </div>

                            {job.quality_report ? (
                              <details className="rounded border border-zinc-800 bg-zinc-900/60 p-2.5 text-xs">
                                <summary className="cursor-pointer font-medium text-emerald-300">
                                  6-Check Quality Verification:{" "}
                                  {job.quality_report.passed ? "PASSED" : "FAILED"} (
                                  {job.quality_report.checks.length} checks)
                                </summary>
                                <div className="mt-2 space-y-1.5">
                                  {job.quality_report.checks.map((chk) => (
                                    <div
                                      key={chk.name}
                                      className="flex flex-wrap items-center justify-between gap-2 rounded bg-zinc-950/70 px-2 py-1"
                                    >
                                      <span className="text-zinc-200">
                                        {QUALITY_CHECK_LABELS[chk.name] ?? chk.name}
                                      </span>
                                      <span
                                        className={`font-mono uppercase ${
                                          chk.status === "pass"
                                            ? "text-emerald-400"
                                            : chk.status === "warn"
                                              ? "text-amber-300"
                                              : "text-rose-400"
                                        }`}
                                      >
                                        {chk.status} ({chk.actual})
                                      </span>
                                    </div>
                                  ))}
                                </div>
                              </details>
                            ) : null}

                            <div className="flex flex-wrap items-center gap-2">
                              {job.download_ready ? (
                                <a
                                  href={getExportVideoDownloadUrl(job.id, true)}
                                  className="inline-flex h-8 items-center rounded-lg bg-indigo-600 px-3 text-xs font-medium text-white hover:bg-indigo-500"
                                >
                                  Download {job.output_format.toUpperCase()}
                                </a>
                              ) : null}
                              {job.srt_ready ? (
                                <a
                                  href={getExportSrtDownloadUrl(job.id)}
                                  className="inline-flex h-8 items-center rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
                                >
                                  Download .SRT
                                </a>
                              ) : null}
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                disabled={isBusy}
                                onClick={() => void handleDeleteExport(job.id)}
                              >
                                Delete
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            {isActive ? (
                              <Button
                                type="button"
                                variant="danger"
                                size="sm"
                                disabled={isBusy}
                                onClick={() => void handleCancelExport(job.id)}
                              >
                                Cancel Export
                              </Button>
                            ) : (
                              <>
                                <Button
                                  type="button"
                                  variant="secondary"
                                  size="sm"
                                  disabled={isBusy}
                                  onClick={() => void handleRetryExport(job.id)}
                                >
                                  Retry Export
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  disabled={isBusy}
                                  onClick={() => void handleDeleteExport(job.id)}
                                >
                                  Delete
                                </Button>
                              </>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })
                )}
              </CardContent>
            </Card>
          </div>

          {/* Right Column: Templates, Subtitle Editor & Creator Branding */}
          <div className="space-y-6 xl:col-span-7">
            {/* Template & Export Configuration */}
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle>Template & Format Settings</CardTitle>
                    <CardDescription>
                      Choose a system preset or customize layout, codec tier, captions, and audio.
                    </CardDescription>
                  </div>
                  {selectedTemplate && !selectedTemplate.is_system ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => void handleDeleteTemplate()}
                    >
                      Delete Custom Template
                    </Button>
                  ) : null}
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor={templateSelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Export Template Preset
                    </label>
                    <select
                      id={templateSelectId}
                      value={selectedTemplateId}
                      onChange={(event) => {
                        const found = templates.find((t) => t.id === event.target.value);
                        if (found) {
                          applyTemplateConfig(found);
                        } else {
                          setSelectedTemplateId("");
                        }
                      }}
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      <option value="">Custom Configuration</option>
                      {templates.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.is_system ? `[System] ${t.name}` : t.name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor={bgStyleSelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Aspect Framing Mode
                    </label>
                    <select
                      id={bgStyleSelectId}
                      value={backgroundStyle}
                      onChange={(event) =>
                        setBackgroundStyle(event.target.value as ApiExportBackgroundStyle)
                      }
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      {BACKGROUND_STYLE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="grid gap-3 sm:grid-cols-3">
                  {ASPECT_RATIO_OPTIONS.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setAspectRatio(opt.value)}
                      className={`rounded-lg border px-3 py-2 text-left transition ${
                        aspectRatio === opt.value
                          ? "border-indigo-500 bg-indigo-500/15 text-zinc-50"
                          : "border-zinc-800 bg-zinc-950/60 text-zinc-300 hover:border-zinc-700"
                      }`}
                    >
                      <div className="text-xs font-semibold">{opt.label}</div>
                      <div className="text-[11px] text-zinc-400">{opt.hint}</div>
                    </button>
                  ))}
                </div>

                <div className="grid gap-4 sm:grid-cols-4">
                  <div>
                    <label
                      htmlFor={resolutionSelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Resolution
                    </label>
                    <select
                      id={resolutionSelectId}
                      value={resolution}
                      onChange={(event) => setResolution(event.target.value as ApiExportResolution)}
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      {RESOLUTION_OPTIONS.map((r) => (
                        <option key={r.value} value={r.value}>
                          {r.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor={formatSelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Container
                    </label>
                    <select
                      id={formatSelectId}
                      value={outputFormat}
                      onChange={(event) =>
                        setOutputFormat(event.target.value as ApiExportOutputFormat)
                      }
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      {OUTPUT_FORMAT_OPTIONS.map((f) => (
                        <option key={f.value} value={f.value}>
                          {f.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor={qualitySelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Quality Tier
                    </label>
                    <select
                      id={qualitySelectId}
                      value={qualityPreset}
                      onChange={(event) =>
                        setQualityPreset(event.target.value as ApiExportQualityPreset)
                      }
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      {QUALITY_PRESET_OPTIONS.map((q) => (
                        <option key={q.value} value={q.value}>
                          {q.label} — {q.hint}
                        </option>
                      ))}
                    </select>
                  </div>

                  <Input
                    id={bgColorInputId}
                    label="Canvas Hex"
                    value={backgroundColor}
                    onChange={(event) => setBackgroundColor(event.target.value)}
                    placeholder="#09090B"
                  />
                </div>

                {/* Caption Styling Controls */}
                <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
                      Caption Styling & Subtitles
                    </span>
                    <div className="flex flex-wrap items-center gap-4 text-xs text-zinc-200">
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={burnSubtitles}
                          onChange={(e) => setBurnSubtitles(e.target.checked)}
                          className="h-4 w-4 rounded border-zinc-600 bg-zinc-900"
                        />
                        Burn subtitles into video
                      </label>
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={exportSrtSidecar}
                          onChange={(e) => setExportSrtSidecar(e.target.checked)}
                          className="h-4 w-4 rounded border-zinc-600 bg-zinc-900"
                        />
                        Export .SRT sidecar
                      </label>
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={audioNormalize}
                          onChange={(e) => setAudioNormalize(e.target.checked)}
                          className="h-4 w-4 rounded border-zinc-600 bg-zinc-900"
                        />
                        Normalize Audio
                      </label>
                    </div>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-4">
                    <div>
                      <label
                        htmlFor={fontSelectId}
                        className="mb-1 block text-xs font-medium text-zinc-300"
                      >
                        Font Family
                      </label>
                      <select
                        id={fontSelectId}
                        value={captionStyle.font_family}
                        onChange={(e) =>
                          setCaptionStyle((prev) => ({ ...prev, font_family: e.target.value }))
                        }
                        className="h-9 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 text-xs text-zinc-100"
                      >
                        {ALLOWLISTED_FONTS.map((font) => (
                          <option key={font} value={font}>
                            {font}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label
                        htmlFor={alignmentSelectId}
                        className="mb-1 block text-xs font-medium text-zinc-300"
                      >
                        Placement
                      </label>
                      <select
                        id={alignmentSelectId}
                        value={captionStyle.alignment}
                        onChange={(e) =>
                          setCaptionStyle((prev) => ({
                            ...prev,
                            alignment: e.target.value as ApiCaptionStyle["alignment"],
                          }))
                        }
                        className="h-9 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 text-xs text-zinc-100"
                      >
                        {SUBTITLE_ALIGNMENT_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label className="mb-1 block text-xs font-medium text-zinc-300">
                        Font Size ({captionStyle.font_size}px)
                      </label>
                      <input
                        type="range"
                        min={20}
                        max={96}
                        value={captionStyle.font_size}
                        onChange={(e) =>
                          setCaptionStyle((prev) => ({
                            ...prev,
                            font_size: Number(e.target.value),
                          }))
                        }
                        className="w-full"
                      />
                    </div>

                    <div className="flex items-end gap-3 pb-1 text-xs text-zinc-200">
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={captionStyle.uppercase}
                          onChange={(e) =>
                            setCaptionStyle((prev) => ({ ...prev, uppercase: e.target.checked }))
                          }
                          className="h-4 w-4 rounded border-zinc-600 bg-zinc-900"
                        />
                        Uppercase
                      </label>
                      <label className="flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={captionStyle.bold}
                          onChange={(e) =>
                            setCaptionStyle((prev) => ({ ...prev, bold: e.target.checked }))
                          }
                          className="h-4 w-4 rounded border-zinc-600 bg-zinc-900"
                        />
                        Bold
                      </label>
                    </div>
                  </div>
                </div>

                {/* Save Custom Template */}
                <div className="flex flex-wrap items-end gap-2 border-t border-zinc-800 pt-3">
                  <div className="min-w-[14rem] flex-1">
                    <Input
                      id={templateNameInputId}
                      label="Save current styling as custom template"
                      value={newTemplateName}
                      onChange={(e) => setNewTemplateName(e.target.value)}
                      placeholder="e.g., Podcast Brand 9:16"
                    />
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="md"
                    disabled={isSavingTemplate}
                    onClick={() => void handleSaveCustomTemplate()}
                  >
                    {isSavingTemplate ? "Saving..." : "Save Custom Template"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            {/* Clip-Relative Subtitle Cue Editor */}
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle>
                      Clip Subtitle Cues ({draftCues.length})
                      {subtitleTrack?.is_edited ? " · Edited" : ""}
                    </CardTitle>
                    <CardDescription>
                      Clip-relative timestamps [0ms –{" "}
                      {subtitleTrack?.clip_duration_ms ?? selectedClip.duration_ms}ms]. Monotonic
                      non-overlapping bounds enforced before save and burn-in.
                    </CardDescription>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button type="button" variant="secondary" size="sm" onClick={handleAddCue}>
                      Add Cue
                    </Button>
                    {subtitleTrack?.original_cues_available ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={isSavingSubtitles}
                        onClick={() => void handleResetSubtitles()}
                      >
                        Reset to Baseline
                      </Button>
                    ) : null}
                    <a
                      href={getClipSubtitleSrtUrl(selectedClip.id)}
                      className="inline-flex h-8 items-center rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
                    >
                      Download .SRT
                    </a>
                    <Button
                      type="button"
                      variant={subtitlesDirty ? "primary" : "secondary"}
                      size="sm"
                      disabled={isSavingSubtitles}
                      onClick={() => void handleSaveSubtitles()}
                    >
                      {isSavingSubtitles ? "Saving..." : "Save Subtitles"}
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                {draftCues.length === 0 ? (
                  <p className="text-xs text-zinc-400">
                    No transcript cues fell inside this clip window. Click &ldquo;Add Cue&rdquo; to
                    author captions manually or disable burned captions.
                  </p>
                ) : (
                  <div className="max-h-80 space-y-2.5 overflow-y-auto pr-1">
                    {draftCues.map((cue, idx) => (
                      <div
                        key={cue.id}
                        className="grid gap-2 rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 sm:grid-cols-12"
                      >
                        <div className="sm:col-span-2">
                          <label className="mb-1 block text-[11px] text-zinc-400">Start (ms)</label>
                          <input
                            type="number"
                            min={0}
                            value={cue.start_ms}
                            onChange={(e) =>
                              handleCueFieldChange(idx, { start_ms: Number(e.target.value) })
                            }
                            className="h-9 w-full rounded border border-zinc-700 bg-zinc-900 px-2 font-mono text-xs text-zinc-100"
                          />
                        </div>
                        <div className="sm:col-span-2">
                          <label className="mb-1 block text-[11px] text-zinc-400">End (ms)</label>
                          <input
                            type="number"
                            min={1}
                            value={cue.end_ms}
                            onChange={(e) =>
                              handleCueFieldChange(idx, { end_ms: Number(e.target.value) })
                            }
                            className="h-9 w-full rounded border border-zinc-700 bg-zinc-900 px-2 font-mono text-xs text-zinc-100"
                          />
                        </div>
                        <div className="sm:col-span-7">
                          <label className="mb-1 block text-[11px] text-zinc-400">
                            Caption Text
                          </label>
                          <input
                            type="text"
                            value={cue.text}
                            onChange={(e) => handleCueFieldChange(idx, { text: e.target.value })}
                            className="h-9 w-full rounded border border-zinc-700 bg-zinc-900 px-2.5 text-xs text-zinc-100"
                          />
                        </div>
                        <div className="flex items-end justify-end sm:col-span-1">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            aria-label={`Remove cue ${idx + 1}`}
                            onClick={() => handleRemoveCue(idx)}
                          >
                            ×
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Creator Brand Assets (Logo, Intro, Outro) */}
            <Card>
              <CardHeader>
                <CardTitle>Creator Brand Assets ({brandAssets.length})</CardTitle>
                <CardDescription>
                  Attach a transparent PNG/WebP logo watermark or MP4/MOV/WebM intro & outro clips.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor={logoAssetSelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Logo Watermark
                    </label>
                    <select
                      id={logoAssetSelectId}
                      value={logoAssetId}
                      onChange={(e) => setLogoAssetId(e.target.value)}
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      <option value="">None</option>
                      {logoAssets.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.name} ({formatFileSizeBytes(a.file_size_bytes)})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor={logoPlacementSelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Logo Corner Placement
                    </label>
                    <select
                      id={logoPlacementSelectId}
                      value={logoPlacement}
                      onChange={(e) => setLogoPlacement(e.target.value as ApiExportLogoPlacement)}
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      {LOGO_PLACEMENT_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor={introAssetSelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Intro Bumper Clip
                    </label>
                    <select
                      id={introAssetSelectId}
                      value={introAssetId}
                      onChange={(e) => setIntroAssetId(e.target.value)}
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      <option value="">None</option>
                      {introAssets.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.name} ({formatFileSizeBytes(a.file_size_bytes)})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor={outroAssetSelectId}
                      className="mb-1.5 block text-xs font-medium text-zinc-300"
                    >
                      Outro Bumper Clip
                    </label>
                    <select
                      id={outroAssetSelectId}
                      value={outroAssetId}
                      onChange={(e) => setOutroAssetId(e.target.value)}
                      className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                    >
                      <option value="">None</option>
                      {outroAssets.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.name} ({formatFileSizeBytes(a.file_size_bytes)})
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <form
                  onSubmit={(e) => void handleUploadBrandAsset(e)}
                  className="grid gap-3 rounded-lg border border-zinc-800 bg-zinc-950/60 p-3 sm:grid-cols-12"
                >
                  <div className="sm:col-span-3">
                    <label
                      htmlFor={assetTypeSelectId}
                      className="mb-1 block text-xs font-medium text-zinc-300"
                    >
                      Asset Type
                    </label>
                    <select
                      id={assetTypeSelectId}
                      value={uploadAssetType}
                      onChange={(e) => setUploadAssetType(e.target.value as ApiBrandAssetType)}
                      className="h-9 w-full rounded border border-zinc-700 bg-zinc-900 px-2 text-xs text-zinc-100"
                    >
                      <option value="logo">Logo (PNG/JPG/WebP)</option>
                      <option value="intro">Intro (MP4/MOV/WebM)</option>
                      <option value="outro">Outro (MP4/MOV/WebM)</option>
                    </select>
                  </div>
                  <div className="sm:col-span-4">
                    <Input
                      id={assetNameInputId}
                      label="Asset Name"
                      value={uploadAssetName}
                      onChange={(e) => setUploadAssetName(e.target.value)}
                      placeholder="Studio Bug White"
                    />
                  </div>
                  <div className="sm:col-span-3">
                    <label className="mb-1 block text-xs font-medium text-zinc-300">File</label>
                    <input
                      type="file"
                      accept=".png,.jpg,.jpeg,.webp,.mp4,.mov,.webm"
                      onChange={(e) => setUploadAssetFile(e.target.files?.[0] ?? null)}
                      className="block w-full text-xs text-zinc-300 file:mr-2 file:rounded file:border-0 file:bg-zinc-800 file:px-2.5 file:py-1.5 file:text-xs file:text-zinc-100"
                    />
                  </div>
                  <div className="flex items-end sm:col-span-2">
                    <Button
                      type="submit"
                      variant="secondary"
                      size="sm"
                      disabled={isUploadingAsset}
                      className="w-full"
                    >
                      {isUploadingAsset ? "Uploading..." : "Upload"}
                    </Button>
                  </div>
                </form>

                {brandAssets.length > 0 ? (
                  <div className="flex flex-wrap gap-2">
                    {brandAssets.map((asset) => (
                      <div
                        key={asset.id}
                        className="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-1.5 text-xs text-zinc-200"
                      >
                        <span className="uppercase text-[10px] font-semibold text-indigo-300">
                          {asset.asset_type}
                        </span>
                        <span>{asset.name}</span>
                        <button
                          type="button"
                          onClick={() => void handleDeleteBrandAsset(asset.id)}
                          className="text-zinc-400 hover:text-rose-300"
                          aria-label={`Delete ${asset.name}`}
                        >
                          ×
                        </button>
                      </div>
                    ))}
                  </div>
                ) : null}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
