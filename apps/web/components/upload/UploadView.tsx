"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { ChangeEvent, DragEvent } from "react";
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
import { DEV_FIXTURE_PROJECTS, formatFileSizeBytes } from "@/lib/dev-fixtures";
import type { Project } from "@/lib/types/domain";

const MAX_FILE_SIZE_BYTES = 2 * 1024 * 1024 * 1024; // 2 GB
const ALLOWED_EXTENSIONS = new Set([".mp4", ".mov", ".mkv", ".webm"]);
const ALLOWED_MIME_TYPES = new Set([
  "video/mp4",
  "video/quicktime",
  "video/x-matroska",
  "video/webm",
]);

function getFileExtension(filename: string): string {
  const dotIndex = filename.lastIndexOf(".");
  if (dotIndex < 0) {
    return "";
  }
  return filename.slice(dotIndex).toLowerCase();
}

function validateVideoFile(file: File): string | null {
  const extension = getFileExtension(file.name);
  if (!ALLOWED_EXTENSIONS.has(extension)) {
    return `Unsupported file format "${extension || "unknown"}". Allowed formats: .mp4, .mov, .mkv, .webm.`;
  }

  const normalizedMime = file.type.trim().toLowerCase();
  if (normalizedMime.length > 0 && !ALLOWED_MIME_TYPES.has(normalizedMime)) {
    return `Unsupported MIME type "${file.type}". Expected MP4, QuickTime (.mov), Matroska (.mkv), or WebM video.`;
  }

  if (file.size <= 0) {
    return "Selected file is empty (0 bytes). Choose a non-empty video recording.";
  }

  if (file.size > MAX_FILE_SIZE_BYTES) {
    return `File exceeds the 2 GB preview upload limit (${formatFileSizeBytes(file.size)} selected).`;
  }

  return null;
}

export function UploadView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const projectSelectId = useId();
  const fileInputId = useId();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const uploadIntervalRef = useRef<number | null>(null);

  const [projects, setProjects] = useState<ReadonlyArray<Project>>(() => [...DEV_FIXTURE_PROJECTS]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>(
    () => DEV_FIXTURE_PROJECTS[0]?.id ?? "",
  );

  const [showInlineCreate, setShowInlineCreate] = useState(false);
  const [newProjectTitle, setNewProjectTitle] = useState("");
  const [newProjectDescription, setNewProjectDescription] = useState("");
  const [newProjectError, setNewProjectError] = useState<string | undefined>(undefined);

  const [isDragging, setIsDragging] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);

  const [uploadStatus, setUploadStatus] = useState<
    "idle" | "uploading" | "cancelled" | "completed"
  >("idle");
  const [uploadProgress, setUploadProgress] = useState(0);

  function clearUploadInterval() {
    if (uploadIntervalRef.current !== null) {
      window.clearInterval(uploadIntervalRef.current);
      uploadIntervalRef.current = null;
    }
  }

  useEffect(() => {
    return () => {
      clearUploadInterval();
    };
  }, []);

  const selectedProject = useMemo(
    () => projects.find((project) => project.id === selectedProjectId),
    [projects, selectedProjectId],
  );

  function handleSelectFile(file: File | undefined) {
    if (!file) {
      return;
    }
    clearUploadInterval();
    setUploadStatus("idle");
    setUploadProgress(0);

    const error = validateVideoFile(file);
    if (error) {
      setSelectedFile(null);
      setValidationError(error);
      return;
    }

    setValidationError(null);
    setSelectedFile(file);
  }

  function handleFileInputChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    handleSelectFile(file);
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!isDragging) {
      setIsDragging(true);
    }
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files[0];
    handleSelectFile(file);
  }

  function handleCreateInlineProject() {
    const trimmedTitle = newProjectTitle.trim();
    if (trimmedTitle.length === 0) {
      setNewProjectError("Project title is required.");
      return;
    }

    const nowIso = new Date().toISOString();
    const createdId = `proj-local-${projects.length + 1}`;
    const createdProject: Project = {
      id: createdId,
      title: trimmedTitle,
      description:
        newProjectDescription.trim() ||
        "Created inline during Phase 2 upload preview (local browser state only).",
      createdAt: nowIso,
      updatedAt: nowIso,
      assetCount: 0,
      activeJobStatus: undefined,
    };

    setProjects((prev) => [createdProject, ...prev]);
    setSelectedProjectId(createdId);
    setNewProjectTitle("");
    setNewProjectDescription("");
    setNewProjectError(undefined);
    setShowInlineCreate(false);
  }

  function handleStartSimulatedUpload() {
    if (!selectedFile || !selectedProjectId) {
      return;
    }
    clearUploadInterval();
    setValidationError(null);
    setUploadStatus("uploading");
    setUploadProgress(15);

    uploadIntervalRef.current = window.setInterval(() => {
      setUploadProgress((prev) => {
        const next = Math.min(100, prev + 25);
        if (next >= 100) {
          clearUploadInterval();
          setUploadStatus("completed");
        }
        return next;
      });
    }, 150);
  }

  function handleCancelUpload() {
    clearUploadInterval();
    setUploadStatus("cancelled");
  }

  function handleReset() {
    clearUploadInterval();
    setSelectedFile(null);
    setValidationError(null);
    setUploadStatus("idle");
    setUploadProgress(0);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Video Ingestion
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">Upload Video</h1>
          <p className="mt-1 text-sm text-zinc-400">
            Validate long-form creator recordings locally and stage them into a workspace project.
          </p>
        </div>
        <ButtonLink href="/projects" variant="secondary" size="sm">
          View Projects Workspace
        </ButtonLink>
      </div>

      {previewState === "loading" ? (
        <LoadingState
          variant="skeleton"
          rows={5}
          label="Loading upload workspace and project selector..."
        />
      ) : null}

      {previewState === "error" ? (
        <ErrorState
          title="Unable to initialize upload workspace"
          message="Simulated preview error while fetching project targets. Retry to restore the upload staging form."
          onRetry={resetPreviewState}
          retryLabel="Restore Upload Form"
        />
      ) : null}

      {previewState === "empty" ? (
        <EmptyState
          title="No target projects available"
          description="Create a project first or restore populated preview fixtures to stage a video upload."
          action={
            <>
              <Button variant="primary" size="md" onClick={resetPreviewState}>
                Restore Preview Projects
              </Button>
              <ButtonLink href="/projects" variant="secondary" size="md">
                Open Projects
              </ButtonLink>
            </>
          }
        />
      ) : null}

      {previewState === "populated" ? (
        <div className="space-y-6">
          <Notification
            variant="info"
            title="Phase 2 UI Preview — Backend ingestion connects in Phase 3"
            message="Format, MIME, and size checks run locally in your browser; progress below simulates chunked staging without transferring media to a backend server."
          />

          {uploadStatus === "completed" && selectedFile ? (
            <SuccessBanner
              title="Simulated upload complete"
              message={`Staged "${selectedFile.name}" (${formatFileSizeBytes(selectedFile.size)}) for "${selectedProject?.title ?? selectedProjectId}".`}
              action={
                <ButtonLink href={`/projects/${selectedProjectId}`} variant="secondary" size="sm">
                  Open Project
                </ButtonLink>
              }
              onDismiss={handleReset}
            />
          ) : null}

          <Card>
            <CardHeader>
              <CardTitle as="h2">1. Select Target Project</CardTitle>
              <CardDescription>
                Choose an existing project or create a new draft project inline.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                <div className="flex-1 space-y-1.5">
                  <label
                    htmlFor={projectSelectId}
                    className="block text-sm font-medium text-zinc-200"
                  >
                    Target Project
                  </label>
                  <select
                    id={projectSelectId}
                    value={selectedProjectId}
                    onChange={(event) => setSelectedProjectId(event.target.value)}
                    className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950"
                  >
                    {projects.map((project) => (
                      <option key={project.id} value={project.id}>
                        {project.title}
                      </option>
                    ))}
                  </select>
                </div>

                <Button
                  variant="secondary"
                  size="md"
                  onClick={() => {
                    setShowInlineCreate((prev) => !prev);
                    setNewProjectError(undefined);
                  }}
                >
                  {showInlineCreate ? "Close New Project" : "Create new project"}
                </Button>
              </div>

              {showInlineCreate ? (
                <div className="space-y-3 rounded-lg border border-zinc-800 bg-zinc-950/70 p-4">
                  <p className="text-sm font-semibold text-zinc-100">Create Inline Draft Project</p>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Input
                      label="New Project Title"
                      required
                      value={newProjectTitle}
                      onChange={(event) => {
                        setNewProjectTitle(event.target.value);
                        if (newProjectError) {
                          setNewProjectError(undefined);
                        }
                      }}
                      error={newProjectError}
                      placeholder="e.g., Studio Episode 14"
                    />
                    <Input
                      label="Project Description (optional)"
                      value={newProjectDescription}
                      onChange={(event) => setNewProjectDescription(event.target.value)}
                      placeholder="Short note about this recording"
                    />
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="primary" size="sm" onClick={handleCreateInlineProject}>
                      Add Project to Selector
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        setShowInlineCreate(false);
                        setNewProjectError(undefined);
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle as="h2">2. Select Video File</CardTitle>
              <CardDescription>
                Accepted containers: .mp4, .mov, .mkv, .webm (non-empty, up to 2 GB).
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                onDrop={handleDrop}
                className={[
                  "flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors",
                  isDragging
                    ? "border-sky-400 bg-sky-500/10"
                    : "border-zinc-700 bg-zinc-950/60 hover:border-zinc-600",
                ].join(" ")}
              >
                <svg
                  aria-hidden="true"
                  className="mb-3 h-10 w-10 text-sky-400"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M3 16.5v2.25A2.25 2.25 0 005.25 21h13.5A2.25 2.25 0 0021 18.75V16.5m-13.5-9L12 3m0 0l4.5 4.5M12 3v13.5"
                  />
                </svg>
                <p className="text-sm font-medium text-zinc-100">
                  Drag and drop a video recording here
                </p>
                <p className="mt-1 text-xs text-zinc-400">
                  Supported formats: .mp4, .mov, .mkv, .webm · Maximum size 2 GB
                </p>

                <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
                  <label
                    htmlFor={fileInputId}
                    className="inline-flex h-9 cursor-pointer items-center justify-center rounded-lg border border-zinc-700 bg-zinc-900 px-4 text-sm font-medium text-zinc-100 transition-colors hover:bg-zinc-800 focus-within:ring-2 focus-within:ring-sky-400"
                  >
                    Choose Video File
                    <input
                      ref={fileInputRef}
                      id={fileInputId}
                      type="file"
                      accept=".mp4,.mov,.mkv,.webm,video/mp4,video/quicktime,video/x-matroska,video/webm"
                      onChange={handleFileInputChange}
                      className="sr-only"
                    />
                  </label>
                </div>
              </div>

              {validationError ? (
                <div
                  role="alert"
                  className="rounded-lg border border-rose-500/40 bg-rose-950/35 px-4 py-3 text-sm text-rose-200"
                >
                  {validationError}
                </div>
              ) : null}

              {selectedFile ? (
                <div className="space-y-4 rounded-xl border border-zinc-800 bg-zinc-950/70 p-4">
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <p className="truncate font-mono text-sm font-medium text-zinc-100">
                        {selectedFile.name}
                      </p>
                      <p className="mt-0.5 text-xs text-zinc-400">
                        {formatFileSizeBytes(selectedFile.size)} ·{" "}
                        {selectedFile.type || "container detected by extension"} · Target:{" "}
                        {selectedProject?.title ?? selectedProjectId}
                      </p>
                    </div>
                    <span className="inline-flex self-start rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-sky-300">
                      Phase 2 UI Preview
                    </span>
                  </div>

                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-xs text-zinc-300">
                      <span>Simulated Transfer Progress</span>
                      <span className="font-mono">{uploadProgress}%</span>
                    </div>
                    <div
                      role="progressbar"
                      aria-label="Simulated upload progress"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={uploadProgress}
                      className="h-2.5 w-full overflow-hidden rounded-full bg-zinc-800"
                    >
                      <div
                        className="h-full rounded-full bg-sky-400 transition-all duration-150"
                        style={{ width: `${uploadProgress}%` }}
                      />
                    </div>
                    <p className="text-xs text-zinc-400">
                      Phase 2 UI Preview — Backend ingestion connects in Phase 3
                    </p>
                  </div>

                  {uploadStatus === "cancelled" ? (
                    <p role="status" className="text-xs font-medium text-amber-300">
                      Simulated upload cancelled at {uploadProgress}%. Start again or reset.
                    </p>
                  ) : null}

                  <div className="flex flex-wrap items-center gap-2.5">
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={uploadStatus === "uploading" || uploadStatus === "completed"}
                      onClick={handleStartSimulatedUpload}
                    >
                      {uploadStatus === "uploading"
                        ? "Uploading Preview..."
                        : "Start Upload Preview"}
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      disabled={uploadStatus !== "uploading"}
                      onClick={handleCancelUpload}
                    >
                      Cancel
                    </Button>
                    <Button variant="secondary" size="sm" onClick={handleReset}>
                      Reset
                    </Button>
                  </div>
                </div>
              ) : null}
            </CardContent>
          </Card>
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle as="h2">Planned Ingestion Safeguards</CardTitle>
          <CardDescription>
            Non-destructive validation pipeline enforced before background job dispatch.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="grid gap-3 text-sm text-zinc-300 sm:grid-cols-3">
            <li className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5">
              <p className="font-medium text-zinc-100">Streaming Chunk Transfer</p>
              <p className="mt-1 text-xs text-zinc-400">
                Writes incoming media directly to UUID-keyed storage without buffering whole files
                in API memory.
              </p>
            </li>
            <li className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5">
              <p className="font-medium text-zinc-100">Magic-Byte &amp; ffprobe Check</p>
              <p className="mt-1 text-xs text-zinc-400">
                Verifies container headers, video/audio streams, aspect ratio, FPS, and duration
                limits.
              </p>
            </li>
            <li className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-3.5">
              <p className="font-medium text-zinc-100">Source Media Immutability</p>
              <p className="mt-1 text-xs text-zinc-400">
                Original creator files are never modified; downstream clips and exports remain
                non-destructive.
              </p>
            </li>
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}
