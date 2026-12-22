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
  exportClipPublishingText,
  exportProjectPublishingBundleText,
  generateClipPublishing,
  getClipPublishing,
  getClipPublishingUsage,
  listClipCandidates,
  listClipPublishingRevisions,
  listProjectPublishingPackages,
  listProjectVideos,
  listProjects,
  regenerateClipPublishing,
  revertClipPublishing,
  saveClipPublishingDraft,
  updateClipPublishingApproval,
  type ApiCTAOption,
  type ApiCaptionSet,
  type ApiClipCandidate,
  type ApiDescriptionDraft,
  type ApiHashtagSet,
  type ApiHookOption,
  type ApiProject,
  type ApiPublishingApprovalStatus,
  type ApiPublishingExportFormat,
  type ApiPublishingPackage,
  type ApiPublishingPlatform,
  type ApiPublishingRevision,
  type ApiPublishingSectionKey,
  type ApiPublishingTone,
  type ApiPublishingUsageSummary,
  type ApiPublishingVideoPurpose,
  type ApiTitleOption,
  type ApiVideo,
} from "@/lib/api-client";
import { formatDurationMs, formatTimestampMs, formatUtcTimestamp } from "@/lib/format";
import {
  APPROVAL_BADGE_CLASSES,
  APPROVAL_LABELS,
  CLIENT_SPAM_HASHTAGS,
  PLATFORM_META_BY_ID,
  PUBLISHING_PLATFORMS,
  TONE_OPTIONS,
  VIDEO_PURPOSE_OPTIONS,
  buildFullBundleCopyText,
  computeLiveLimitStatus,
  copyTextToClipboard,
  limitBadgeClass,
  triggerBlobDownload,
} from "./constants";

const ACTIVE_PUBLISHING_STATUSES = new Set<string>(["queued", "processing", "retrying"]);
const POLL_INTERVAL_MS = 2500;

type CaptionTabKey = "short" | "long" | "informative" | "conversational" | "platform_specific";

export interface PublishingViewProps {
  initialClipId?: string;
  initialProjectId?: string;
  initialVideoId?: string;
}

function resolveProjectSelection(
  items: ApiProject[],
  preferredProjectId?: string,
  currentSelectedId?: string,
): string {
  if (currentSelectedId && items.some((item) => item.id === currentSelectedId)) {
    return currentSelectedId;
  }
  if (preferredProjectId && items.some((item) => item.id === preferredProjectId)) {
    return preferredProjectId;
  }
  return items[0]?.id ?? "";
}

function resolveVideoSelection(
  items: ApiVideo[],
  preferredVideoId?: string,
  currentSelectedId?: string,
): string {
  if (currentSelectedId && items.some((item) => item.id === currentSelectedId)) {
    return currentSelectedId;
  }
  if (preferredVideoId && items.some((item) => item.id === preferredVideoId)) {
    return preferredVideoId;
  }
  return items[0]?.id ?? "";
}

export function PublishingView({
  initialClipId,
  initialProjectId,
  initialVideoId,
}: PublishingViewProps) {
  const { previewState, resetPreviewState } = useDevPreview();

  const projectSelectId = useId();
  const videoSelectId = useId();
  const clipSelectId = useId();
  const purposeSelectId = useId();
  const toneSelectId = useId();
  const audienceInputId = useId();
  const tagInputId = useId();

  const [projects, setProjects] = useState<ApiProject[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState(initialProjectId ?? "");
  const [videos, setVideos] = useState<ApiVideo[]>([]);
  const [selectedVideoId, setSelectedVideoId] = useState(initialVideoId ?? "");

  const [allClips, setAllClips] = useState<ApiClipCandidate[]>([]);
  const [selectedClipId, setSelectedClipId] = useState(initialClipId ?? "");

  const [pkg, setPkg] = useState<ApiPublishingPackage | null>(null);
  const [projectApprovedCount, setProjectApprovedCount] = useState(0);
  const [usageSummary, setUsageSummary] = useState<ApiPublishingUsageSummary | null>(null);
  const [revisions, setRevisions] = useState<ApiPublishingRevision[]>([]);

  // Configuration controls
  const [videoPurpose, setVideoPurpose] = useState<ApiPublishingVideoPurpose>("educational");
  const [tone, setTone] = useState<ApiPublishingTone>("informative");
  const [targetPlatforms, setTargetPlatforms] = useState<ApiPublishingPlatform[]>([
    "youtube_shorts",
    "instagram_reels",
    "linkedin",
  ]);
  const [audience, setAudience] = useState("");
  const [instructionNote, setInstructionNote] = useState("");

  // Editable draft sections
  const [draftHooks, setDraftHooks] = useState<ApiHookOption[]>([]);
  const [draftTitles, setDraftTitles] = useState<ApiTitleOption[]>([]);
  const [draftCaptions, setDraftCaptions] = useState<ApiCaptionSet | null>(null);
  const [draftDescription, setDraftDescription] = useState<ApiDescriptionDraft | null>(null);
  const [draftHashtags, setDraftHashtags] = useState<ApiHashtagSet | null>(null);
  const [draftCtas, setDraftCtas] = useState<ApiCTAOption[]>([]);
  const [dirtySections, setDirtySections] = useState<Set<ApiPublishingSectionKey>>(new Set());

  const [activeCaptionTab, setActiveCaptionTab] = useState<CaptionTabKey>("short");
  const [newTagInput, setNewTagInput] = useState("");
  const [tagFeedback, setTagFeedback] = useState<string | null>(null);
  const [acknowledgeWarnings, setAcknowledgeWarnings] = useState(false);

  // Dialogs
  const [pendingRegenTarget, setPendingRegenTarget] = useState<
    "all" | ApiPublishingSectionKey | null
  >(null);
  const [revisionsOpen, setRevisionsOpen] = useState(false);

  // Async flags
  const [isLoadingWorkspace, setIsLoadingWorkspace] = useState(true);
  const [isLoadingPackage, setIsLoadingPackage] = useState(false);
  const [isMutating, setIsMutating] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);

  const approvedClips = useMemo(
    () => allClips.filter((clip) => clip.review_status === "approved"),
    [allClips],
  );

  const selectedClip = useMemo(
    () => approvedClips.find((c) => c.id === selectedClipId) ?? null,
    [approvedClips, selectedClipId],
  );

  const initialRequestedUnapprovedClip = useMemo(() => {
    if (!initialClipId) {
      return null;
    }
    const found = allClips.find((c) => c.id === initialClipId);
    if (found && found.review_status !== "approved") {
      return found;
    }
    return null;
  }, [allClips, initialClipId]);

  const syncDraftFromPackage = useCallback((loaded: ApiPublishingPackage) => {
    setDraftHooks(loaded.hooks);
    setDraftTitles(loaded.titles);
    setDraftCaptions(loaded.captions);
    setDraftDescription(loaded.description);
    setDraftHashtags(loaded.hashtags);
    setDraftCtas(loaded.ctas);
    setDirtySections(new Set());
    setAcknowledgeWarnings(Boolean(loaded.warnings_acknowledged));
    setVideoPurpose(loaded.video_purpose);
    setTone(loaded.tone);
    if (loaded.target_platforms.length > 0) {
      setTargetPlatforms(loaded.target_platforms as ApiPublishingPlatform[]);
    }
    setAudience(loaded.audience ?? "");
  }, []);

  const refreshWorkspace = useCallback(
    async (signal?: AbortSignal) => {
      setIsLoadingWorkspace(true);
      setLoadError(null);
      try {
        const res = await listProjects(undefined, signal);
        setProjects(res.items);
        setSelectedProjectId((prev) => resolveProjectSelection(res.items, initialProjectId, prev));
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setLoadError(err instanceof Error ? err.message : "Unable to load projects.");
      } finally {
        setIsLoadingWorkspace(false);
      }
    },
    [initialProjectId],
  );

  useEffect(() => {
    if (previewState !== "populated") {
      return;
    }
    const controller = new AbortController();
    void refreshWorkspace(controller.signal);
    return () => controller.abort();
  }, [previewState, refreshWorkspace]);

  useEffect(() => {
    if (previewState !== "populated" || !selectedProjectId) {
      setVideos([]);
      setSelectedVideoId("");
      setProjectApprovedCount(0);
      return;
    }
    const controller = new AbortController();
    async function loadVideosAndProjectPackages() {
      try {
        const [vidRes, pkgList] = await Promise.all([
          listProjectVideos(selectedProjectId, controller.signal),
          listProjectPublishingPackages(selectedProjectId, undefined, controller.signal).catch(
            () => ({ project_id: selectedProjectId, total: 0, approved_count: 0, items: [] }),
          ),
        ]);
        setVideos(vidRes.items);
        setProjectApprovedCount(pkgList.approved_count);
        setSelectedVideoId((prev) => resolveVideoSelection(vidRes.items, initialVideoId, prev));
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setLoadError(err instanceof Error ? err.message : "Unable to load project videos.");
      }
    }
    void loadVideosAndProjectPackages();
    return () => controller.abort();
  }, [initialVideoId, previewState, selectedProjectId]);

  useEffect(() => {
    if (previewState !== "populated" || !selectedVideoId) {
      setAllClips([]);
      setSelectedClipId("");
      return;
    }
    const controller = new AbortController();
    async function loadClips() {
      try {
        const res = await listClipCandidates(
          selectedVideoId,
          { sort_by: "rank_order" },
          controller.signal,
        );
        setAllClips(res.items);
        const approved = res.items.filter((c) => c.review_status === "approved");
        setSelectedClipId((prev) => {
          if (prev && approved.some((c) => c.id === prev)) {
            return prev;
          }
          if (initialClipId && approved.some((c) => c.id === initialClipId)) {
            return initialClipId;
          }
          return approved[0]?.id ?? "";
        });
      } catch (err) {
        if (err instanceof ApiClientError && err.statusCode === 404) {
          setAllClips([]);
          setSelectedClipId("");
          return;
        }
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setLoadError(err instanceof Error ? err.message : "Unable to load clip candidates.");
      }
    }
    void loadClips();
    return () => controller.abort();
  }, [initialClipId, previewState, selectedVideoId]);

  const loadPublishingData = useCallback(
    async (clipId: string, signal?: AbortSignal) => {
      setIsLoadingPackage(true);
      setActionError(null);
      try {
        const [loadedPkg, usage, revList] = await Promise.all([
          getClipPublishing(clipId, signal),
          getClipPublishingUsage(clipId, signal).catch(() => null),
          listClipPublishingRevisions(clipId, signal).catch(() => ({
            publishing_package_id: "",
            clip_id: clipId,
            total: 0,
            items: [],
          })),
        ]);
        setPkg(loadedPkg);
        syncDraftFromPackage(loadedPkg);
        setUsageSummary(usage);
        setRevisions(revList.items);
      } catch (err) {
        if (err instanceof ApiClientError && err.statusCode === 404) {
          setPkg(null);
          setUsageSummary(null);
          setRevisions([]);
          setDirtySections(new Set());
          return;
        }
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setActionError(err instanceof Error ? err.message : "Unable to load publishing package.");
      } finally {
        setIsLoadingPackage(false);
      }
    },
    [syncDraftFromPackage],
  );

  useEffect(() => {
    if (previewState !== "populated" || !selectedClipId) {
      setPkg(null);
      setUsageSummary(null);
      setRevisions([]);
      return;
    }
    const controller = new AbortController();
    void loadPublishingData(selectedClipId, controller.signal);
    return () => controller.abort();
  }, [loadPublishingData, previewState, selectedClipId]);

  const isJobActive = pkg !== null && ACTIVE_PUBLISHING_STATUSES.has(pkg.status);

  useEffect(() => {
    if (previewState !== "populated" || !selectedClipId || !isJobActive) {
      return;
    }
    let cancelled = false;
    const timer = window.setInterval(async () => {
      if (cancelled) {
        return;
      }
      try {
        const updated = await getClipPublishing(selectedClipId);
        if (cancelled) {
          return;
        }
        setPkg(updated);
        if (!ACTIVE_PUBLISHING_STATUSES.has(updated.status)) {
          syncDraftFromPackage(updated);
          const [usage, revList] = await Promise.all([
            getClipPublishingUsage(selectedClipId).catch(() => null),
            listClipPublishingRevisions(selectedClipId).catch(() => null),
          ]);
          if (!cancelled) {
            if (usage) {
              setUsageSummary(usage);
            }
            if (revList) {
              setRevisions(revList.items);
            }
          }
        }
      } catch {
        // Keep polling gracefully on transient hiccups
      }
    }, POLL_INTERVAL_MS);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [isJobActive, previewState, selectedClipId, syncDraftFromPackage]);

  function markSectionDirty(section: ApiPublishingSectionKey) {
    setDirtySections((prev) => {
      const next = new Set(prev);
      next.add(section);
      return next;
    });
  }

  function handlePlatformToggle(platform: ApiPublishingPlatform) {
    setTargetPlatforms((prev) => {
      if (prev.includes(platform)) {
        return prev.length > 1 ? prev.filter((p) => p !== platform) : prev;
      }
      return [...prev, platform];
    });
  }

  async function handleGenerateFull() {
    if (!selectedClipId) {
      return;
    }
    setIsMutating(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const triggered = await generateClipPublishing(selectedClipId, {
        video_purpose: videoPurpose,
        target_platforms: targetPlatforms,
        tone,
        audience: audience.trim() || null,
        instruction_note: instructionNote.trim() || null,
      });
      setBannerMessage(
        triggered.already_queued
          ? `Publishing job ${triggered.job_id} is already running.`
          : `Publishing generation job ${triggered.job_id} queued.`,
      );
      await loadPublishingData(selectedClipId);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to start publishing content generation.",
      );
    } finally {
      setIsMutating(false);
    }
  }

  function requestRegenerate(target: "all" | ApiPublishingSectionKey) {
    const edited = new Set([...(pkg?.user_edited_sections ?? []), ...dirtySections]);
    const wouldOverwrite = target === "all" ? edited.size > 0 : edited.has(target);
    if (wouldOverwrite) {
      setPendingRegenTarget(target);
      return;
    }
    void executeRegenerate(target, false);
  }

  async function executeRegenerate(
    target: "all" | ApiPublishingSectionKey,
    overwriteUserEdits: boolean,
  ) {
    if (!selectedClipId) {
      return;
    }
    setPendingRegenTarget(null);
    setIsMutating(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const res = await regenerateClipPublishing(selectedClipId, {
        section: target,
        instruction_note: instructionNote.trim() || null,
        overwrite_user_edits: overwriteUserEdits,
        video_purpose: videoPurpose,
        target_platforms: targetPlatforms,
        tone,
        audience: audience.trim() || null,
      });
      setBannerMessage(
        target === "all"
          ? `Full publishing regeneration queued (job ${res.job_id}).`
          : `Regenerating '${target}' section (job ${res.job_id}).`,
      );
      await loadPublishingData(selectedClipId);
    } catch (err) {
      if (err instanceof ApiClientError && err.code === "user_edits_conflict") {
        setPendingRegenTarget(target);
        return;
      }
      setActionError(
        err instanceof Error ? err.message : "Failed to regenerate publishing section.",
      );
    } finally {
      setIsMutating(false);
    }
  }

  async function handleSaveDraft() {
    if (!selectedClipId || !pkg) {
      return;
    }
    setIsMutating(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const updated = await saveClipPublishingDraft(selectedClipId, {
        hooks: draftHooks,
        titles: draftTitles,
        captions: draftCaptions ?? undefined,
        description: draftDescription ?? undefined,
        hashtags: draftHashtags ?? undefined,
        ctas: draftCtas,
      });
      setPkg(updated);
      syncDraftFromPackage(updated);
      const revList = await listClipPublishingRevisions(selectedClipId).catch(() => null);
      if (revList) {
        setRevisions(revList.items);
      }
      setBannerMessage(
        `Saved draft revision v${updated.revision_number}. Manual edits are protected from silent regeneration.`,
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to save draft.");
    } finally {
      setIsMutating(false);
    }
  }

  async function handleApprovalChange(nextStatus: ApiPublishingApprovalStatus) {
    if (!selectedClipId || !pkg) {
      return;
    }
    setIsMutating(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const updated = await updateClipPublishingApproval(selectedClipId, {
        approval_status: nextStatus,
        acknowledge_warnings: acknowledgeWarnings,
      });
      setPkg(updated);
      syncDraftFromPackage(updated);
      const [revList, pkgList] = await Promise.all([
        listClipPublishingRevisions(selectedClipId).catch(() => null),
        selectedProjectId
          ? listProjectPublishingPackages(selectedProjectId).catch(() => null)
          : Promise.resolve(null),
      ]);
      if (revList) {
        setRevisions(revList.items);
      }
      if (pkgList) {
        setProjectApprovedCount(pkgList.approved_count);
      }
      setBannerMessage(
        nextStatus === "approved"
          ? `Publishing package approved (v${updated.revision_number}). Ready to copy or export copy bundle.`
          : nextStatus === "needs_revision"
            ? "Marked publishing package as Needs Revision."
            : "Returned publishing package to Draft.",
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to update approval status.");
    } finally {
      setIsMutating(false);
    }
  }

  async function handleRevert(
    target: "ai_baseline" | "revision",
    revisionId?: string,
    section?: ApiPublishingSectionKey,
  ) {
    if (!selectedClipId) {
      return;
    }
    setIsMutating(true);
    setActionError(null);
    setBannerMessage(null);
    try {
      const updated = await revertClipPublishing(selectedClipId, {
        target,
        revision_id: revisionId ?? null,
        section: section ?? null,
      });
      setPkg(updated);
      syncDraftFromPackage(updated);
      setRevisionsOpen(false);
      const revList = await listClipPublishingRevisions(selectedClipId).catch(() => null);
      if (revList) {
        setRevisions(revList.items);
      }
      setBannerMessage(
        target === "ai_baseline"
          ? `Reverted publishing copy to AI baseline (revision v${updated.revision_number}).`
          : `Restored snapshot as revision v${updated.revision_number}.`,
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to revert publishing copy.");
    } finally {
      setIsMutating(false);
    }
  }

  async function handleCopyText(label: string, text: string) {
    const ok = await copyTextToClipboard(text);
    if (ok) {
      setBannerMessage(`Copied ${label} to clipboard.`);
    } else {
      setActionError(`Clipboard access unavailable while copying ${label}.`);
    }
  }

  async function handleExportSingle(fmt: ApiPublishingExportFormat) {
    if (!selectedClipId) {
      return;
    }
    setActionError(null);
    try {
      const file = await exportClipPublishingText(selectedClipId, fmt);
      triggerBlobDownload(file.content, file.filename, file.mediaType);
      setBannerMessage(`Exported ${file.filename}.`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to export publishing package.");
    }
  }

  async function handleExportBundle(fmt: ApiPublishingExportFormat) {
    if (!selectedProjectId) {
      return;
    }
    setActionError(null);
    try {
      const file = await exportProjectPublishingBundleText(selectedProjectId, fmt);
      triggerBlobDownload(file.content, file.filename, file.mediaType);
      setBannerMessage(`Exported approved project bundle (${file.filename}).`);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to export approved project bundle.",
      );
    }
  }

  function handleAddHashtag() {
    if (!draftHashtags) {
      return;
    }
    setTagFeedback(null);
    const raw = newTagInput.trim().replace(/\s+/g, "");
    if (!raw) {
      return;
    }
    const normalized = raw.startsWith("#") ? raw : `#${raw}`;
    if (normalized.length < 3) {
      setTagFeedback("Hashtags need at least 2 characters after #.");
      return;
    }
    if (CLIENT_SPAM_HASHTAGS.has(normalized.toLowerCase())) {
      setTagFeedback(`Blocked generic stuffing hashtag '${normalized}'. Use topic-specific tags.`);
      return;
    }
    if (draftHashtags.tags.some((t) => t.tag.toLowerCase() === normalized.toLowerCase())) {
      setTagFeedback(`Tag '${normalized}' is already present.`);
      return;
    }
    setDraftHashtags({
      ...draftHashtags,
      tags: [
        ...draftHashtags.tags,
        {
          tag: normalized,
          category: "topic",
          relevance_reason: "Added manually by creator.",
        },
      ],
    });
    setNewTagInput("");
    markSectionDirty("hashtags");
  }

  function handleRemoveHashtag(tagToRemove: string) {
    if (!draftHashtags) {
      return;
    }
    setDraftHashtags({
      ...draftHashtags,
      tags: draftHashtags.tags.filter((item) => item.tag !== tagToRemove),
      platform_sets: Object.fromEntries(
        Object.entries(draftHashtags.platform_sets).map(([plat, list]) => [
          plat,
          list.filter((tag) => tag !== tagToRemove),
        ]),
      ),
    });
    markSectionDirty("hashtags");
  }

  if (previewState === "loading") {
    return (
      <div className="space-y-6">
        <LoadingState variant="skeleton" rows={4} label="Loading Publishing Studio..." />
      </div>
    );
  }

  if (previewState === "empty") {
    return (
      <div className="space-y-6">
        <EmptyState
          title="No publishing packages in empty preview mode"
          description="Approve a clip candidate in Clips first, then generate grounded hooks, titles, captions, and CTAs here."
          action={
            <ButtonLink href="/clips" variant="primary">
              Review Clip Candidates
            </ButtonLink>
          }
        />
      </div>
    );
  }

  if (previewState === "error") {
    return (
      <div className="space-y-6">
        <ErrorState
          title="Unable to load Publishing Studio"
          message="Simulated error preview state for Phase 8 Publishing Studio."
          onRetry={resetPreviewState}
          retryLabel="Restore Studio"
        />
      </div>
    );
  }

  const claimFlags =
    pkg?.unsupported_claim_flags ?? draftDescription?.unsupported_claim_flags ?? [];
  const hasUnsavedChanges = dirtySections.size > 0;
  const requiresWarningAck =
    claimFlags.length > 0 && !acknowledgeWarnings && pkg?.approval_status !== "approved";

  return (
    <div className="space-y-6">
      {/* Header & Workspace/Clip Picker */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
              AI Publishing Studio
            </p>
            <span className="rounded-md border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 text-[11px] font-medium text-sky-300">
              Phase 8 Live API
            </span>
            {isJobActive ? (
              <span className="rounded-md border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-300">
                Live Polling
              </span>
            ) : null}
          </div>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">
            Publishing Studio
          </h1>
          <p className="mt-1 text-sm text-zinc-400">
            Grounded hooks, platform titles, multi-mode captions, descriptions, hygiene-checked
            hashtags, and purpose-matched CTAs for creator-approved clips.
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
                setPkg(null);
              }}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
            >
              {projects.length === 0 ? (
                <option value="">No projects available</option>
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
              Video
            </label>
            <select
              id={videoSelectId}
              value={selectedVideoId}
              disabled={videos.length === 0}
              onChange={(event) => {
                setSelectedVideoId(event.target.value);
                setSelectedClipId("");
                setPkg(null);
              }}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 disabled:opacity-50"
            >
              {videos.length === 0 ? (
                <option value="">No videos</option>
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
              disabled={approvedClips.length === 0}
              onChange={(event) => {
                setSelectedClipId(event.target.value);
                setBannerMessage(null);
                setActionError(null);
              }}
              className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 disabled:opacity-50"
            >
              {approvedClips.length === 0 ? (
                <option value="">No approved clips</option>
              ) : (
                approvedClips.map((c) => (
                  <option key={c.id} value={c.id}>
                    #{c.rank_order} · {c.title_hint}
                  </option>
                ))
              )}
            </select>
          </div>
        </div>
      </div>

      {/* Truthful Phase 9 Notice & Project Bundle Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-zinc-800 bg-zinc-900/50 px-4 py-3 text-xs text-zinc-300">
        <span>
          Copy-only publishing workspace — rendered MP4 clip trimming and burned-in captions arrive
          in <strong className="text-zinc-100">Phase 9</strong>.
        </span>
        {selectedProjectId ? (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-zinc-400">
              Approved project packages:{" "}
              <strong className="text-zinc-100">{projectApprovedCount}</strong>
            </span>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={projectApprovedCount === 0 || isMutating}
              onClick={() => void handleExportBundle("md")}
            >
              Export Approved Bundle (.md)
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={projectApprovedCount === 0 || isMutating}
              onClick={() => void handleExportBundle("json")}
            >
              JSON
            </Button>
          </div>
        ) : null}
      </div>

      {bannerMessage ? (
        <SuccessBanner message={bannerMessage} onDismiss={() => setBannerMessage(null)} />
      ) : null}

      {actionError ? (
        <Notification
          variant="error"
          title="Publishing action error"
          message={actionError}
          onDismiss={() => setActionError(null)}
        />
      ) : null}

      {loadError ? (
        <ErrorState
          title="Unable to load Publishing Studio workspace"
          message={loadError}
          onRetry={() => void refreshWorkspace()}
          retryLabel="Retry"
        />
      ) : isLoadingWorkspace ? (
        <LoadingState variant="skeleton" rows={3} label="Loading project clips..." />
      ) : initialRequestedUnapprovedClip ? (
        <EmptyState
          title="Clip approval required before publishing"
          description={`Clip "${initialRequestedUnapprovedClip.title_hint}" currently has status '${initialRequestedUnapprovedClip.review_status}'. Approve the clip in Clip Candidates before generating publishing copy.`}
          action={
            <ButtonLink
              href={`/clips?project=${encodeURIComponent(selectedProjectId)}`}
              variant="primary"
            >
              Back to Clips Review
            </ButtonLink>
          }
        />
      ) : approvedClips.length === 0 ? (
        <EmptyState
          title="No approved clip candidates yet"
          description="Approve at least one clip candidate on the Clips page before generating hooks, titles, captions, descriptions, hashtags, and CTAs."
          action={
            <ButtonLink
              href={
                selectedProjectId
                  ? `/clips?project=${encodeURIComponent(selectedProjectId)}`
                  : "/clips"
              }
              variant="primary"
            >
              Review Clip Candidates
            </ButtonLink>
          }
        />
      ) : selectedClip ? (
        <div className="space-y-6">
          {/* Selected Clip Summary + Generation Configuration */}
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <CardTitle>Selected Approved Clip: {selectedClip.title_hint}</CardTitle>
                  <CardDescription>
                    Window {formatTimestampMs(selectedClip.start_ms)} –{" "}
                    {formatTimestampMs(selectedClip.end_ms)} (
                    {formatDurationMs(selectedClip.duration_ms)}) · Overall score{" "}
                    {selectedClip.overall_score.toFixed(1)}/100
                  </CardDescription>
                </div>
                {pkg ? (
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span
                      className={`inline-flex items-center rounded-md border px-2.5 py-0.5 font-medium ${APPROVAL_BADGE_CLASSES[pkg.approval_status]}`}
                    >
                      {APPROVAL_LABELS[pkg.approval_status]}
                    </span>
                    <span className="rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 font-mono text-zinc-300">
                      v{pkg.revision_number}
                    </span>
                    <span className="rounded-md border border-zinc-800 bg-zinc-950 px-2 py-0.5 text-zinc-400">
                      {pkg.provider}/{pkg.model} ({pkg.prompt_version})
                    </span>
                    {usageSummary ? (
                      <span className="rounded-md border border-zinc-800 bg-zinc-950 px-2 py-0.5 font-mono text-zinc-300">
                        ${Number(usageSummary.total_estimated_cost_usd).toFixed(4)} ·{" "}
                        {usageSummary.total_input_tokens + usageSummary.total_output_tokens} tok
                      </span>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-3">
                <div>
                  <label
                    htmlFor={purposeSelectId}
                    className="mb-1.5 block text-xs font-medium text-zinc-300"
                  >
                    Video Purpose
                  </label>
                  <select
                    id={purposeSelectId}
                    value={videoPurpose}
                    onChange={(event) =>
                      setVideoPurpose(event.target.value as ApiPublishingVideoPurpose)
                    }
                    className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                  >
                    {VIDEO_PURPOSE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor={toneSelectId}
                    className="mb-1.5 block text-xs font-medium text-zinc-300"
                  >
                    Tone
                  </label>
                  <select
                    id={toneSelectId}
                    value={tone}
                    onChange={(event) => setTone(event.target.value as ApiPublishingTone)}
                    className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100"
                  >
                    {TONE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <Input
                  id={audienceInputId}
                  label="Target Audience (optional)"
                  value={audience}
                  placeholder="e.g., Indie founders, ML engineers"
                  onChange={(event) => setAudience(event.target.value)}
                />
              </div>

              <div>
                <p className="mb-2 text-xs font-medium text-zinc-300">Target Platforms</p>
                <div className="flex flex-wrap gap-2">
                  {PUBLISHING_PLATFORMS.map((plat) => {
                    const active = targetPlatforms.includes(plat.id);
                    return (
                      <button
                        key={plat.id}
                        type="button"
                        aria-pressed={active}
                        onClick={() => handlePlatformToggle(plat.id)}
                        className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                          active
                            ? "border-sky-500/60 bg-sky-500/20 text-sky-200"
                            : "border-zinc-700 bg-zinc-950 text-zinc-400 hover:border-zinc-600 hover:text-zinc-200"
                        }`}
                      >
                        {plat.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
                <Input
                  label="Style / Focus Note (optional, bounded 240 chars)"
                  value={instructionNote}
                  maxLength={240}
                  placeholder="e.g., Emphasize practical workflow takeaway without hype"
                  onChange={(event) => setInstructionNote(event.target.value)}
                />
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="primary"
                    loading={isMutating || isJobActive}
                    onClick={() => void handleGenerateFull()}
                  >
                    {pkg ? "Generate Fresh Package" : "Generate Publishing Copy"}
                  </Button>
                  {pkg ? (
                    <Button
                      type="button"
                      variant="secondary"
                      disabled={isMutating || isJobActive}
                      onClick={() => requestRegenerate("all")}
                    >
                      Regenerate All
                    </Button>
                  ) : null}
                </div>
              </div>
            </CardContent>
          </Card>

          {isLoadingPackage ? (
            <LoadingState variant="skeleton" rows={4} label="Loading publishing package..." />
          ) : isJobActive && pkg ? (
            <LoadingState
              variant="spinner"
              label={`Generating publishing copy (${pkg.job_stage ?? pkg.status} · ${pkg.job_percent ?? 15}%)...`}
            />
          ) : pkg && pkg.status === "failed" ? (
            <ErrorState
              title="Publishing generation failed"
              message={pkg.error_message ?? pkg.error_code ?? "Worker job failed."}
              onRetry={() => void handleGenerateFull()}
              retryLabel="Retry Generation"
            />
          ) : !pkg ? (
            <EmptyState
              title="No publishing copy generated for this clip yet"
              description="Choose your video purpose, target platforms, and tone above, then click Generate Publishing Copy."
              action={
                <Button type="button" variant="primary" onClick={() => void handleGenerateFull()}>
                  Generate Publishing Copy
                </Button>
              }
            />
          ) : (
            <div className="space-y-6">
              {/* Grounding, Claim & Spam-Tag Warning Banner */}
              {pkg.validation_warnings.length > 0 ||
              claimFlags.length > 0 ||
              (draftHashtags?.rejected_tags.length ?? 0) > 0 ? (
                <Card className="border-amber-500/40 bg-amber-950/15">
                  <CardHeader>
                    <CardTitle className="text-amber-200">
                      Grounding & Editorial Review Checks
                    </CardTitle>
                    <CardDescription className="text-amber-300/80">
                      Verify flagged numbers/claims against the transcript before approving copy.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs text-amber-100">
                    {claimFlags.length > 0 ? (
                      <div className="rounded-lg border border-amber-500/40 bg-zinc-950/60 p-3">
                        <p className="font-semibold text-amber-300">
                          Ungrounded Claim / Numeric Flags ({claimFlags.length})
                        </p>
                        <ul className="mt-1.5 list-disc space-y-1 pl-4">
                          {claimFlags.map((flag) => (
                            <li key={flag}>{flag}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    {pkg.validation_warnings.length > 0 ? (
                      <ul className="list-disc space-y-1 pl-4 text-amber-200">
                        {pkg.validation_warnings.map((warn) => (
                          <li key={warn}>{warn}</li>
                        ))}
                      </ul>
                    ) : null}

                    {draftHashtags && draftHashtags.rejected_tags.length > 0 ? (
                      <details className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3">
                        <summary className="cursor-pointer font-medium text-zinc-200">
                          Filtered Spam / Duplicate Hashtags ({draftHashtags.rejected_tags.length})
                        </summary>
                        <ul className="mt-2 list-disc space-y-1 pl-4 text-zinc-300">
                          {draftHashtags.rejected_tags.map((item, idx) => (
                            <li key={`${item.tag}-${idx}`}>
                              <span className="font-mono">{item.tag}</span> — {item.reason}
                            </li>
                          ))}
                        </ul>
                      </details>
                    ) : null}
                  </CardContent>
                </Card>
              ) : null}

              {/* Sticky Studio Action Bar (Save Draft, Approve, Revisions, Copy All, Export) */}
              <Card>
                <CardContent className="flex flex-wrap items-center justify-between gap-4 pt-5">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      {hasUnsavedChanges ? (
                        <span className="rounded border border-amber-500/50 bg-amber-500/20 px-2 py-0.5 font-medium text-amber-200">
                          Unsaved Changes ({Array.from(dirtySections).join(", ")})
                        </span>
                      ) : pkg.is_edited ? (
                        <span className="rounded border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 font-medium text-sky-200">
                          Edited Sections: {pkg.user_edited_sections.join(", ")}
                        </span>
                      ) : (
                        <span className="text-zinc-400">Clean synced draft</span>
                      )}
                    </div>

                    {claimFlags.length > 0 && pkg.approval_status !== "approved" ? (
                      <label className="flex cursor-pointer items-center gap-2 pt-1 text-xs text-amber-200">
                        <input
                          type="checkbox"
                          checked={acknowledgeWarnings}
                          onChange={(event) => setAcknowledgeWarnings(event.target.checked)}
                          className="h-4 w-4 rounded border-zinc-600 bg-zinc-900"
                        />
                        I verified flagged numeric/claim warnings against the transcript
                      </label>
                    ) : null}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      variant={hasUnsavedChanges ? "primary" : "secondary"}
                      size="sm"
                      disabled={isMutating || !hasUnsavedChanges}
                      onClick={() => void handleSaveDraft()}
                    >
                      Save Draft
                    </Button>
                    <Button
                      type="button"
                      variant={pkg.approval_status === "approved" ? "primary" : "secondary"}
                      size="sm"
                      disabled={isMutating || hasUnsavedChanges || requiresWarningAck}
                      title={
                        hasUnsavedChanges
                          ? "Save draft changes before approving"
                          : requiresWarningAck
                            ? "Acknowledge claim warnings above first"
                            : undefined
                      }
                      onClick={() => void handleApprovalChange("approved")}
                    >
                      Approve Copy
                    </Button>
                    {pkg.approval_status === "approved" ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={isMutating}
                        onClick={() => void handleApprovalChange("draft")}
                      >
                        Revert to Draft
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={isMutating}
                        onClick={() => void handleApprovalChange("needs_revision")}
                      >
                        Needs Revision
                      </Button>
                    )}
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        void handleCopyText(
                          "full copy bundle",
                          buildFullBundleCopyText({
                            clipTitle: pkg.clip_title || selectedClip.title_hint,
                            hooks: draftHooks,
                            titles: draftTitles,
                            captions: draftCaptions,
                            description: draftDescription,
                            hashtags: draftHashtags,
                            ctas: draftCtas,
                          }),
                        )
                      }
                    >
                      Copy All
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setRevisionsOpen(true)}
                    >
                      History ({revisions.length})
                    </Button>
                    {pkg.ai_baseline_available ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={isMutating}
                        onClick={() => void handleRevert("ai_baseline")}
                      >
                        Revert to AI
                      </Button>
                    ) : null}
                    <div className="flex items-center gap-1 border-l border-zinc-800 pl-2">
                      {(["md", "txt", "json"] as const).map((fmt) => (
                        <Button
                          key={fmt}
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleExportSingle(fmt)}
                        >
                          Export .{fmt}
                        </Button>
                      ))}
                      {selectedClip.review_status === "approved" ? (
                        <ButtonLink
                          href={`/exports?project=${encodeURIComponent(selectedProjectId)}&video=${encodeURIComponent(selectedVideoId)}&clip=${encodeURIComponent(selectedClipId)}`}
                          variant="primary"
                          size="sm"
                        >
                          Export Video
                        </ButtonLink>
                      ) : (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled
                          title="Approve the clip candidate in Clips before exporting video"
                        >
                          Export Video
                        </Button>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>

              {/* 8.1 Multiple Hooks */}
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle>1. Hooks ({draftHooks.length})</CardTitle>
                      <CardDescription>
                        Opening hook variations grounded directly in clip transcript segments.
                      </CardDescription>
                    </div>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={isMutating}
                      onClick={() => requestRegenerate("hooks")}
                    >
                      Regenerate Hooks
                    </Button>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  {draftHooks.map((hook, idx) => (
                    <div
                      key={hook.id}
                      className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex items-center gap-2">
                          <span className="rounded border border-sky-500/40 bg-sky-500/15 px-2 py-0.5 font-medium text-sky-300">
                            {hook.style.replace("_", " ")}
                          </span>
                          <span className="text-zinc-400">{hook.rationale}</span>
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleCopyText(`hook ${idx + 1}`, hook.text)}
                        >
                          Copy
                        </Button>
                      </div>
                      <input
                        type="text"
                        aria-label={`Hook ${idx + 1} (${hook.style})`}
                        value={hook.text}
                        onChange={(event) => {
                          const value = event.target.value;
                          setDraftHooks((prev) =>
                            prev.map((item, i) => (i === idx ? { ...item, text: value } : item)),
                          );
                          markSectionDirty("hooks");
                        }}
                        className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-sm text-zinc-100"
                      />
                    </div>
                  ))}
                </CardContent>
              </Card>

              {/* 8.2 Platform Titles */}
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle>2. Platform Titles ({draftTitles.length})</CardTitle>
                      <CardDescription>
                        Soft character-limit guides help keep titles concise per platform.
                      </CardDescription>
                    </div>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={isMutating}
                      onClick={() => requestRegenerate("titles")}
                    >
                      Regenerate Titles
                    </Button>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  {draftTitles.map((title, idx) => {
                    const meta = PLATFORM_META_BY_ID[title.platform];
                    const softLimit = meta?.softTitleLimit ?? 120;
                    const live = computeLiveLimitStatus(title.text, softLimit);
                    return (
                      <div
                        key={title.id}
                        className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 space-y-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-semibold text-zinc-100">
                              {meta?.label ?? title.platform}
                            </span>
                            <span className="text-zinc-400">· {title.audience_focus}</span>
                            <span
                              className={`rounded border px-2 py-0.5 font-mono ${limitBadgeClass(live.status)}`}
                            >
                              {live.charCount}/{softLimit} ({live.status.replace("_", " ")})
                            </span>
                          </div>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() =>
                              void handleCopyText(
                                `${meta?.label ?? title.platform} title`,
                                title.text,
                              )
                            }
                          >
                            Copy
                          </Button>
                        </div>
                        <input
                          type="text"
                          aria-label={`${meta?.label ?? title.platform} title`}
                          value={title.text}
                          onChange={(event) => {
                            const value = event.target.value;
                            const nextLive = computeLiveLimitStatus(value, softLimit);
                            setDraftTitles((prev) =>
                              prev.map((item, i) =>
                                i === idx
                                  ? {
                                      ...item,
                                      text: value,
                                      char_count: nextLive.charCount,
                                      platform_limit_status: nextLive.status,
                                    }
                                  : item,
                              ),
                            );
                            markSectionDirty("titles");
                          }}
                          className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-sm text-zinc-100"
                        />
                      </div>
                    );
                  })}
                </CardContent>
              </Card>

              {/* 8.3 Captions (All 5 modes) */}
              {draftCaptions ? (
                <Card>
                  <CardHeader>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <CardTitle>3. Captions</CardTitle>
                        <CardDescription>
                          Switch between Short, Long, Informative, Conversational, and
                          Platform-Specific variations.
                        </CardDescription>
                      </div>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={isMutating}
                        onClick={() => requestRegenerate("captions")}
                      >
                        Regenerate Captions
                      </Button>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <div role="tablist" aria-label="Caption Modes" className="flex flex-wrap gap-2">
                      {(
                        [
                          { id: "short", label: "Short" },
                          { id: "long", label: "Long" },
                          { id: "informative", label: "Informative" },
                          { id: "conversational", label: "Conversational" },
                          { id: "platform_specific", label: "Platform-Specific" },
                        ] as const
                      ).map((tab) => (
                        <button
                          key={tab.id}
                          type="button"
                          role="tab"
                          aria-selected={activeCaptionTab === tab.id}
                          onClick={() => setActiveCaptionTab(tab.id)}
                          className={`rounded-lg border px-3 py-1.5 text-xs font-medium ${
                            activeCaptionTab === tab.id
                              ? "border-sky-500/60 bg-sky-500/20 text-sky-200"
                              : "border-zinc-700 bg-zinc-950 text-zinc-400 hover:text-zinc-200"
                          }`}
                        >
                          {tab.label}
                        </button>
                      ))}
                    </div>

                    {activeCaptionTab !== "platform_specific" ? (
                      <div className="space-y-2 rounded-lg border border-zinc-800 bg-zinc-950/70 p-3">
                        <div className="flex items-center justify-between text-xs text-zinc-400">
                          <span className="font-mono">
                            {draftCaptions[activeCaptionTab].text.trim().length} chars
                          </span>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() =>
                              void handleCopyText(
                                `${activeCaptionTab} caption`,
                                draftCaptions[activeCaptionTab].text,
                              )
                            }
                          >
                            Copy
                          </Button>
                        </div>
                        <textarea
                          rows={activeCaptionTab === "long" ? 5 : 3}
                          aria-label={`${activeCaptionTab} caption`}
                          value={draftCaptions[activeCaptionTab].text}
                          onChange={(event) => {
                            const val = event.target.value;
                            setDraftCaptions((prev) =>
                              prev
                                ? {
                                    ...prev,
                                    [activeCaptionTab]: {
                                      ...prev[activeCaptionTab],
                                      text: val,
                                      char_count: val.trim().length,
                                    },
                                  }
                                : prev,
                            );
                            markSectionDirty("captions");
                          }}
                          className="w-full rounded-lg border border-zinc-700 bg-zinc-900 p-3 text-sm text-zinc-100"
                        />
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {Object.entries(draftCaptions.platform_specific).map(([platKey, item]) => {
                          const meta = PLATFORM_META_BY_ID[platKey];
                          const limit = meta?.softCaptionLimit ?? 2200;
                          const live = computeLiveLimitStatus(item.text, limit);
                          return (
                            <div
                              key={platKey}
                              className="space-y-2 rounded-lg border border-zinc-800 bg-zinc-950/70 p-3"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                <div className="flex items-center gap-2">
                                  <span className="font-semibold text-zinc-100">
                                    {meta?.label ?? platKey}
                                  </span>
                                  <span
                                    className={`rounded border px-2 py-0.5 font-mono ${limitBadgeClass(live.status)}`}
                                  >
                                    {live.charCount}/{limit} ({live.status.replace("_", " ")})
                                  </span>
                                </div>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="sm"
                                  onClick={() =>
                                    void handleCopyText(
                                      `${meta?.label ?? platKey} caption`,
                                      item.text,
                                    )
                                  }
                                >
                                  Copy
                                </Button>
                              </div>
                              <textarea
                                rows={3}
                                aria-label={`${meta?.label ?? platKey} platform caption`}
                                value={item.text}
                                onChange={(event) => {
                                  const val = event.target.value;
                                  const nextLive = computeLiveLimitStatus(val, limit);
                                  setDraftCaptions((prev) =>
                                    prev
                                      ? {
                                          ...prev,
                                          platform_specific: {
                                            ...prev.platform_specific,
                                            [platKey]: {
                                              ...item,
                                              text: val,
                                              char_count: nextLive.charCount,
                                              platform_limit_status: nextLive.status,
                                            },
                                          },
                                        }
                                      : prev,
                                  );
                                  markSectionDirty("captions");
                                }}
                                className="w-full rounded-lg border border-zinc-700 bg-zinc-900 p-3 text-sm text-zinc-100"
                              />
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </CardContent>
                </Card>
              ) : null}

              {/* 8.4 Grounded Description */}
              {draftDescription ? (
                <Card>
                  <CardHeader>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <CardTitle>4. Grounded Description</CardTitle>
                        <CardDescription>
                          Summary grounded in cited transcript segments without fabricated facts.
                        </CardDescription>
                      </div>
                      <div className="flex gap-2">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleCopyText("description", draftDescription.text)}
                        >
                          Copy
                        </Button>
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={isMutating}
                          onClick={() => requestRegenerate("description")}
                        >
                          Regenerate Description
                        </Button>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <textarea
                      rows={5}
                      aria-label="Grounded video description"
                      value={draftDescription.text}
                      onChange={(event) => {
                        const val = event.target.value;
                        setDraftDescription((prev) => (prev ? { ...prev, text: val } : prev));
                        markSectionDirty("description");
                      }}
                      className="w-full rounded-lg border border-zinc-700 bg-zinc-900 p-3 text-sm text-zinc-100"
                    />
                    {draftDescription.summary_bullets.length > 0 ? (
                      <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3">
                        <p className="text-xs font-semibold uppercase tracking-wide text-zinc-400">
                          Key Takeaways
                        </p>
                        <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-zinc-300">
                          {draftDescription.summary_bullets.map((bullet, idx) => (
                            <li key={`${idx}-${bullet}`}>{bullet}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                    {draftDescription.grounded_segment_ids.length > 0 ? (
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="text-zinc-400">Cited segments:</span>
                        {draftDescription.grounded_segment_ids.map((sid) => (
                          <ButtonLink
                            key={sid}
                            href={`/analysis?project=${encodeURIComponent(selectedProjectId)}&video=${encodeURIComponent(selectedVideoId)}&segment=${encodeURIComponent(sid)}`}
                            variant="ghost"
                            size="sm"
                            className="h-6 border border-zinc-700 px-2 font-mono text-[11px]"
                          >
                            {sid}
                          </ButtonLink>
                        ))}
                      </div>
                    ) : null}
                  </CardContent>
                </Card>
              ) : null}

              {/* 8.5 Normalized Hashtags */}
              {draftHashtags ? (
                <Card>
                  <CardHeader>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <CardTitle>5. Hashtags ({draftHashtags.tags.length})</CardTitle>
                        <CardDescription>
                          Topic-focused normalized tags; generic stuffing tags are stripped.
                        </CardDescription>
                      </div>
                      <div className="flex gap-2">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() =>
                            void handleCopyText(
                              "hashtags",
                              draftHashtags.tags.map((t) => t.tag).join(" "),
                            )
                          }
                        >
                          Copy All Tags
                        </Button>
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={isMutating}
                          onClick={() => requestRegenerate("hashtags")}
                        >
                          Regenerate Hashtags
                        </Button>
                      </div>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <div className="flex flex-wrap gap-2">
                      {draftHashtags.tags.map((item) => (
                        <span
                          key={item.tag}
                          className="inline-flex items-center gap-1.5 rounded-full border border-zinc-700 bg-zinc-900 px-3 py-1 text-xs text-zinc-100"
                          title={item.relevance_reason}
                        >
                          <span>{item.tag}</span>
                          <button
                            type="button"
                            aria-label={`Remove ${item.tag}`}
                            onClick={() => handleRemoveHashtag(item.tag)}
                            className="text-zinc-400 hover:text-rose-300"
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>

                    <div className="flex flex-wrap items-end gap-2">
                      <div className="min-w-[14rem] flex-1">
                        <Input
                          id={tagInputId}
                          label="Add hashtag"
                          value={newTagInput}
                          placeholder="#TopicTag"
                          error={tagFeedback ?? undefined}
                          onChange={(event) => setNewTagInput(event.target.value)}
                          onKeyDown={(event) => {
                            if (event.key === "Enter") {
                              event.preventDefault();
                              handleAddHashtag();
                            }
                          }}
                        />
                      </div>
                      <Button
                        type="button"
                        variant="secondary"
                        size="md"
                        onClick={handleAddHashtag}
                      >
                        Add Tag
                      </Button>
                    </div>

                    {Object.keys(draftHashtags.platform_sets).length > 0 ? (
                      <div className="grid gap-2 sm:grid-cols-2">
                        {Object.entries(draftHashtags.platform_sets).map(([plat, subset]) => (
                          <div
                            key={plat}
                            className="rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2 text-xs"
                          >
                            <span className="font-semibold text-zinc-200">
                              {PLATFORM_META_BY_ID[plat]?.shortLabel ?? plat}:{" "}
                            </span>
                            <span className="text-zinc-300">{subset.join(" ") || "None"}</span>
                          </div>
                        ))}
                      </div>
                    ) : null}
                  </CardContent>
                </Card>
              ) : null}

              {/* 8.6 Calls to Action */}
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle>6. Calls to Action ({draftCtas.length})</CardTitle>
                      <CardDescription>
                        Tailored to &ldquo;{videoPurpose.replace("_", " ")}&rdquo; creator intent.
                      </CardDescription>
                    </div>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={isMutating}
                      onClick={() => requestRegenerate("ctas")}
                    >
                      Regenerate CTAs
                    </Button>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  {draftCtas.map((cta, idx) => (
                    <div
                      key={cta.id}
                      className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex items-center gap-2">
                          <span className="rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 font-medium text-emerald-300">
                            {cta.cta_type.replace("_", " ")}
                          </span>
                          <span className="text-zinc-400">{cta.fits_purpose_reason}</span>
                        </div>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleCopyText(`CTA ${idx + 1}`, cta.text)}
                        >
                          Copy
                        </Button>
                      </div>
                      <input
                        type="text"
                        aria-label={`CTA ${idx + 1} (${cta.cta_type})`}
                        value={cta.text}
                        onChange={(event) => {
                          const value = event.target.value;
                          setDraftCtas((prev) =>
                            prev.map((item, i) => (i === idx ? { ...item, text: value } : item)),
                          );
                          markSectionDirty("ctas");
                        }}
                        className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-900 px-3 text-sm text-zinc-100"
                      />
                    </div>
                  ))}
                </CardContent>
              </Card>
            </div>
          )}
        </div>
      ) : null}

      {/* Overwrite Protection Dialog */}
      <Dialog
        open={pendingRegenTarget !== null}
        onClose={() => setPendingRegenTarget(null)}
        title="Overwrite Edited Sections?"
        description={
          pendingRegenTarget === "all"
            ? "You have manually edited or unsaved sections. Regenerating the full package will replace manual copy unless you cancel."
            : `You have manually edited '${pendingRegenTarget}'. Regenerating this section will overwrite your manual changes (still recoverable via Revision History).`
        }
      >
        <div className="mt-4 flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={() => setPendingRegenTarget(null)}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="danger"
            onClick={() => {
              if (pendingRegenTarget) {
                void executeRegenerate(pendingRegenTarget, true);
              }
            }}
          >
            Overwrite &amp; Regenerate
          </Button>
        </div>
      </Dialog>

      {/* Revision History Dialog */}
      <Dialog
        open={revisionsOpen}
        onClose={() => setRevisionsOpen(false)}
        title="Publishing Revision History"
        description="Reversible snapshot log of AI generations, manual draft saves, approvals, and reverts."
      >
        <div className="mt-4 max-h-96 space-y-3 overflow-y-auto pr-1">
          {revisions.length === 0 ? (
            <p className="text-xs text-zinc-400">No revision snapshots recorded yet.</p>
          ) : (
            revisions.map((rev) => (
              <div
                key={rev.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-zinc-800 bg-zinc-950 p-3 text-xs"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-semibold text-zinc-100">
                      v{rev.revision_number}
                    </span>
                    <span className="rounded border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-zinc-300">
                      {rev.change_type}
                    </span>
                    <span className="text-zinc-500">{formatUtcTimestamp(rev.created_at)}</span>
                  </div>
                  {rev.note ? <p className="text-zinc-300">{rev.note}</p> : null}
                  {rev.changed_sections.length > 0 ? (
                    <p className="text-zinc-400">Sections: {rev.changed_sections.join(", ")}</p>
                  ) : null}
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={isMutating}
                  onClick={() => void handleRevert("revision", rev.id)}
                >
                  Restore v{rev.revision_number}
                </Button>
              </div>
            ))
          )}
        </div>
      </Dialog>
    </div>
  );
}
