"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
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
  SuccessBanner,
} from "@/components/ui";
import {
  ApiClientError,
  cancelUpload,
  completeUpload,
  createProject,
  initiateUpload,
  listProjects,
  streamUpload,
  type ApiProject,
  type ApiUploadCompleteResponse,
} from "@/lib/api-client";
import { formatFileSizeBytes } from "@/lib/format";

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
    return `File exceeds the 2 GB upload limit (${formatFileSizeBytes(file.size)} selected).`;
  }

  return null;
}

type UploadPhase =
  | "idle"
  | "initiating"
  | "uploading"
  | "completing"
  | "cancelled"
  | "completed"
  | "error";

interface UploadErrorState {
  readonly title: string;
  readonly message: string;
}

function describeUploadFailure(error: unknown): UploadErrorState {
  if (error instanceof ApiClientError) {
    if (error.statusCode === 409 || error.code === "duplicate_video") {
      return {
        title: "Duplicate video already exists (SHA256 match)",
        message: error.message,
      };
    }
    if (error.statusCode === 413) {
      return {
        title: "File exceeds server upload size limit",
        message: error.message,
      };
    }
    if (error.statusCode === 422 || error.statusCode === 400) {
      return {
        title: "Server rejected video upload",
        message: error.message,
      };
    }
    return {
      title: `Upload failed (${error.statusCode ?? "network"})`,
      message: error.message,
    };
  }

  return {
    title: "Upload failed",
    message: error instanceof Error ? error.message : "Unexpected error while transferring video.",
  };
}

export function UploadView() {
  const { previewState, resetPreviewState } = useDevPreview();
  const projectSelectId = useId();
  const fileInputId = useId();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const activeUploadIdRef = useRef<string | null>(null);

  const [projects, setProjects] = useState<ReadonlyArray<ApiProject>>([]);
  const [projectsLoadStatus, setProjectsLoadStatus] = useState<"loading" | "ready" | "error">(
    "loading",
  );
  const [projectsLoadError, setProjectsLoadError] = useState<string | null>(null);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");

  const [showInlineCreate, setShowInlineCreate] = useState(false);
  const [newProjectTitle, setNewProjectTitle] = useState("");
  const [newProjectDescription, setNewProjectDescription] = useState("");
  const [newProjectError, setNewProjectError] = useState<string | undefined>(undefined);
  const [isCreatingProject, setIsCreatingProject] = useState(false);

  const [isDragging, setIsDragging] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);

  const [uploadStatus, setUploadStatus] = useState<UploadPhase>("idle");
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadError, setUploadError] = useState<UploadErrorState | null>(null);
  const [completedResult, setCompletedResult] = useState<ApiUploadCompleteResponse | null>(null);

  const loadProjects = useCallback(async (signal?: AbortSignal) => {
    setProjectsLoadStatus("loading");
    setProjectsLoadError(null);
    try {
      const response = await listProjects(undefined, signal);
      setProjects(response.items);
      setSelectedProjectId((prev) => {
        if (prev && response.items.some((item) => item.id === prev)) {
          return prev;
        }
        return response.items[0]?.id ?? "";
      });
      setProjectsLoadStatus("ready");
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") {
        return;
      }
      setProjectsLoadError(
        err instanceof Error ? err.message : "Unable to load workspace projects from backend API.",
      );
      setProjectsLoadStatus("error");
    }
  }, []);

  useEffect(() => {
    if (previewState !== "populated") {
      return;
    }
    const controller = new AbortController();
    void loadProjects(controller.signal);
    return () => {
      controller.abort();
    };
  }, [loadProjects, previewState]);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const selectedProject = useMemo(
    () => projects.find((project) => project.id === selectedProjectId),
    [projects, selectedProjectId],
  );

  const isBusy =
    uploadStatus === "initiating" ||
    uploadStatus === "uploading" ||
    uploadStatus === "completing";

  function handleSelectFile(file: File | undefined) {
    if (!file) {
      return;
    }
    abortControllerRef.current?.abort();
    activeUploadIdRef.current = null;
    setUploadStatus("idle");
    setUploadProgress(0);
    setUploadError(null);
    setCompletedResult(null);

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

  async function handleCreateInlineProject() {
    const trimmedTitle = newProjectTitle.trim();
    if (trimmedTitle.length === 0) {
      setNewProjectError("Project title is required.");
      return;
    }

    setIsCreatingProject(true);
    setNewProjectError(undefined);
    try {
      const created = await createProject({
        title: trimmedTitle,
        description: newProjectDescription.trim(),
      });
      setProjects((prev) => [created, ...prev]);
      setSelectedProjectId(created.id);
      setNewProjectTitle("");
      setNewProjectDescription("");
      setShowInlineCreate(false);
    } catch (err) {
      setNewProjectError(
        err instanceof Error ? err.message : "Unable to create project via backend API.",
      );
    } finally {
      setIsCreatingProject(false);
    }
  }

  async function handleStartUpload() {
    if (!selectedFile || !selectedProjectId || isBusy) {
      return;
    }

    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;
    activeUploadIdRef.current = null;

    setValidationError(null);
    setUploadError(null);
    setCompletedResult(null);
    setUploadProgress(0);
    setUploadStatus("initiating");

    try {
      const initResponse = await initiateUpload(
        selectedProjectId,
        {
          filename: selectedFile.name,
          content_type: selectedFile.type || null,
          file_size_bytes: selectedFile.size,
        },
        controller.signal,
      );
      activeUploadIdRef.current = initResponse.upload_id;
      setUploadStatus("uploading");

      await streamUpload(initResponse.upload_id, selectedFile, {
        signal: controller.signal,
        onProgress: (percent) => {
          setUploadProgress(percent);
        },
      });

      setUploadStatus("completing");
      setUploadProgress(100);
      const completeResponse = await completeUpload(initResponse.upload_id, controller.signal);
      activeUploadIdRef.current = null;
      setCompletedResult(completeResponse);
      setUploadStatus("completed");
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") {
        setUploadStatus("cancelled");
        return;
      }
      setUploadError(describeUploadFailure(err));
      setUploadStatus("error");
    }
  }

  function handleCancelUpload() {
    const uploadId = activeUploadIdRef.current;
    abortControllerRef.current?.abort();
    activeUploadIdRef.current = null;
    setUploadStatus("cancelled");
    if (uploadId) {
      void cancelUpload(uploadId).catch(() => undefined);
    }
  }

  function handleReset() {
    const uploadId = activeUploadIdRef.current;
    abortControllerRef.current?.abort();
    activeUploadIdRef.current = null;
    if (uploadId) {
      void cancelUpload(uploadId).catch(() => undefined);
    }
    setSelectedFile(null);
    setValidationError(null);
    setUploadError(null);
    setCompletedResult(null);
    setUploadStatus("idle");
    setUploadProgress(0);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

  const transferStageLabel =
    uploadStatus === "initiating"
      ? "Initiating Upload Session..."
      : uploadStatus === "uploading"
        ? "Streaming Video to Backend Storage..."
        : uploadStatus === "completing"
          ? "Finalizing SHA256 & Dispatching ffprobe Job..."
          : uploadStatus === "completed"
            ? "Upload Finalized & Job Queued"
            : uploadStatus === "cancelled"
              ? "Upload Cancelled"
              : uploadStatus === "error"
                ? "Upload Interrupted"
                : "Ready to Upload";

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-sky-400">
            Video Ingestion
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-zinc-50">Upload Video</h1>
          <p className="mt-1 text-sm text-zinc-400">
            Validate long-form creator recordings, stream media to backend storage, and dispatch
            ffprobe inspection.
          </p>
        </div>
        <ButtonLink href="/projects" variant="secondary" size="sm">
          View Projects Workspace
        </ButtonLink>
      </div>

      {previewState === "loading" ||
      (previewState === "populated" && projectsLoadStatus === "loading") ? (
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

      {previewState === "populated" && projectsLoadStatus === "error" ? (
        <ErrorState
          title="Unable to load target projects"
          message={
            projectsLoadError ?? "Failed to reach the backend projects API. Check server readiness."
          }
          onRetry={() => void loadProjects()}
          retryLabel="Retry"
        />
      ) : null}

      {previewState === "empty" ? (
        <EmptyState
          title="No target projects available"
          description="Create a project first or restore populated view to stage a video upload."
          action={
            <>
              <Button variant="primary" size="md" onClick={resetPreviewState}>
                Restore Upload Workspace
              </Button>
              <ButtonLink href="/projects" variant="secondary" size="md">
                Open Projects
              </ButtonLink>
            </>
          }
        />
      ) : null}

      {previewState === "populated" &&
      projectsLoadStatus === "ready" &&
      projects.length === 0 &&
      !showInlineCreate ? (
        <EmptyState
          title="No projects in workspace yet"
          description="Create a project before streaming a video recording so uploaded media and pipeline jobs stay organized."
          action={
            <>
              <Button variant="primary" size="md" onClick={() => setShowInlineCreate(true)}>
                Create New Project
              </Button>
              <ButtonLink href="/projects" variant="secondary" size="md">
                Open Projects
              </ButtonLink>
            </>
          }
        />
      ) : null}

      {previewState === "populated" &&
      projectsLoadStatus === "ready" &&
      (projects.length > 0 || showInlineCreate) ? (
        <div className="space-y-6">
          {uploadStatus === "completed" && selectedFile && completedResult ? (
            <SuccessBanner
              title="Upload complete & pipeline queued"
              message={`Uploaded "${selectedFile.name}" (${formatFileSizeBytes(selectedFile.size)}) to "${selectedProject?.title ?? selectedProjectId}". Job ${completedResult.job_id} is ${completedResult.status}.`}
              action={
                <ButtonLink
                  href={`/projects/${encodeURIComponent(selectedProjectId)}?job=${encodeURIComponent(completedResult.job_id)}`}
                  variant="secondary"
                  size="sm"
                >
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
                Choose an existing project or create a new project directly via the API.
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
                    disabled={isBusy || projects.length === 0}
                    onChange={(event) => setSelectedProjectId(event.target.value)}
                    className="h-10 w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 text-sm text-zinc-100 transition-colors hover:border-zinc-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {projects.length === 0 ? (
                      <option value="">No projects yet — create one inline</option>
                    ) : (
                      projects.map((project) => (
                        <option key={project.id} value={project.id}>
                          {project.title}
                        </option>
                      ))
                    )}
                  </select>
                </div>

                <Button
                  variant="secondary"
                  size="md"
                  disabled={isBusy}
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
                  <p className="text-sm font-semibold text-zinc-100">Create Project</p>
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
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={isCreatingProject}
                      onClick={() => void handleCreateInlineProject()}
                    >
                      {isCreatingProject ? "Creating Project..." : "Create and Select Project"}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={isCreatingProject}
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
                      disabled={isBusy}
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
                        {selectedProject?.title ?? (selectedProjectId || "Select a project")}
                      </p>
                    </div>
                    <span className="inline-flex self-start rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
                      Phase 3 Live Ingestion
                    </span>
                  </div>

                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-xs text-zinc-300">
                      <span>{transferStageLabel}</span>
                      <span className="font-mono">{uploadProgress}%</span>
                    </div>
                    <div
                      role="progressbar"
                      aria-label="Video upload progress"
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
                  </div>

                  {uploadStatus === "cancelled" ? (
                    <p role="status" className="text-xs font-medium text-amber-300">
                      Upload cancelled at {uploadProgress}%. Retry upload or reset to pick another
                      file.
                    </p>
                  ) : null}

                  {uploadError ? (
                    <div
                      role="alert"
                      className="space-y-1 rounded-lg border border-rose-500/40 bg-rose-950/35 px-4 py-3 text-sm text-rose-200"
                    >
                      <p className="font-semibold text-rose-100">{uploadError.title}</p>
                      <p className="text-xs text-rose-200">{uploadError.message}</p>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap items-center gap-2.5">
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={isBusy || uploadStatus === "completed" || !selectedProjectId}
                      onClick={() => void handleStartUpload()}
                    >
                      {isBusy
                        ? uploadStatus === "completing"
                          ? "Finalizing..."
                          : "Uploading..."
                        : uploadStatus === "error" || uploadStatus === "cancelled"
                          ? "Retry Upload"
                          : "Start Upload"}
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      disabled={!isBusy}
                      onClick={handleCancelUpload}
                    >
                      Cancel
                    </Button>
                    <Button variant="secondary" size="sm" disabled={isBusy} onClick={handleReset}>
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
          <CardTitle as="h2">Ingestion Safeguards</CardTitle>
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
