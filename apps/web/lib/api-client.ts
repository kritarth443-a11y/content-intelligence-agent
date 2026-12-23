import { getApiBaseUrl } from "@/lib/config";

export type DependencyState = "up" | "down";
export type OverallHealthState = "ok" | "degraded";

export interface DependencyCheck {
  status: DependencyState;
  latency_ms: number | null;
  detail: string | null;
}

export interface ReadinessReport {
  status: OverallHealthState;
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  dependencies: Record<string, DependencyCheck>;
}

export type BackendPipelineJobStatus =
  "uploaded" | "queued" | "processing" | "completed" | "failed" | "cancelled" | "retrying";

export type ApiJobStatus = BackendPipelineJobStatus;

export type BackendVideoStatus =
  "uploaded" | "queued" | "processing" | "completed" | "failed" | "cancelled";

export type BackendVideoAssetKind = "source" | "audio" | "thumbnail" | "export";

export interface ApiProject {
  id: string;
  workspace_id: string;
  title: string;
  description: string;
  video_count: number;
  latest_job_status: BackendPipelineJobStatus | null;
  created_at: string;
  updated_at: string;
}

export interface ApiProjectListResponse {
  items: ApiProject[];
  total: number;
}

export interface ApiProjectCreateRequest {
  title: string;
  description?: string;
}

export interface ApiUploadInitiateRequest {
  filename: string;
  content_type?: string | null;
  file_size_bytes?: number | null;
}

export interface ApiUploadInitiateResponse {
  upload_id: string;
  video_id: string;
  project_id: string;
  extension: string;
  content_type: string;
  status: BackendVideoStatus;
  staging_key: string;
}

export interface ApiUploadStreamResponse {
  upload_id: string;
  video_id: string;
  file_size_bytes: number;
  sha256: string;
  status: BackendVideoStatus;
}

export interface ApiUploadCompleteResponse {
  video_id: string;
  job_id: string;
  arq_job_id: string | null;
  storage_key: string;
  status: BackendPipelineJobStatus;
}

export interface ApiVideoMetadata {
  duration_ms: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  aspect_ratio: string | null;
  video_codec: string | null;
  audio_codec: string | null;
  bitrate_kbps: number | null;
  has_audio: boolean | null;
  audio_channels: number | null;
  audio_sample_rate: number | null;
}

export interface ApiVideoAsset {
  id: string;
  asset_kind: BackendVideoAssetKind;
  storage_key: string;
  mime_type: string;
  file_size_bytes: number;
  sha256: string | null;
  created_at: string;
}

export interface ApiVideo {
  id: string;
  project_id: string;
  original_filename: string;
  content_type: string;
  extension: string;
  file_size_bytes: number;
  sha256: string | null;
  status: BackendVideoStatus;
  storage_key: string | null;
  metadata: ApiVideoMetadata;
  assets: ApiVideoAsset[];
  has_audio_asset?: boolean;
  audio_asset_ready?: boolean;
  missing_audio?: boolean;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiVideoListResponse {
  items: ApiVideo[];
  total: number;
}

export interface ApiJobEvent {
  id: string;
  job_id: string;
  video_id: string;
  status: BackendPipelineJobStatus;
  stage: string;
  message: string;
  detail_json: Record<string, unknown> | null;
  created_at: string;
}

export interface ApiProcessingJob {
  id: string;
  project_id: string;
  video_id: string;
  job_type: string;
  arq_job_id: string | null;
  status: BackendPipelineJobStatus;
  stage: string;
  percent: number;
  attempt: number;
  max_attempts: number;
  error_code: string | null;
  error_detail: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  events: ApiJobEvent[];
}

export type BackendTranscriptStatus =
  "queued" | "processing" | "completed" | "failed" | "cancelled";

export type TranscriptExportFormat = "srt" | "txt" | "json";

export interface ApiTranscriptTriggerRequest {
  language_hint?: string | null;
  vad_filter?: boolean;
}

export interface ApiTranscriptTriggerResponse {
  transcript_id: string;
  video_id: string;
  project_id: string;
  job_id: string;
  arq_job_id: string | null;
  status: BackendTranscriptStatus;
  job_status: BackendPipelineJobStatus;
  already_active: boolean;
}

export interface ApiTranscriptSegment {
  id: string;
  segment_index: number;
  start_ms: number;
  end_ms: number;
  text: string;
  language: string | null;
  avg_logprob: number | null;
  confidence: number | null;
  no_speech_prob: number | null;
  speaker_label: string | null;
}

export interface ApiTranscriptDetailResponse {
  id: string;
  project_id: string;
  video_id: string;
  audio_asset_id: string | null;
  provider: string;
  model_name: string;
  language: string | null;
  language_probability: number | null;
  status: BackendTranscriptStatus;
  duration_ms: number | null;
  segment_count: number;
  word_count: number;
  warnings: string[];
  limitation_note: string | null;
  error_code: string | null;
  error_message: string | null;
  active_job_id: string | null;
  active_job_status: BackendPipelineJobStatus | null;
  created_at: string;
  updated_at: string;
  segments: ApiTranscriptSegment[];
  total_segments: number;
  limit: number;
  offset: number;
}

interface BackendErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
    request_id?: string | null;
    details?: Record<string, unknown>;
  };
}

export class ApiClientError extends Error {
  readonly statusCode: number | null;
  readonly code: string | null;
  readonly details: Record<string, unknown> | null;

  constructor(
    message: string,
    statusCode: number | null = null,
    code: string | null = null,
    details: Record<string, unknown> | null = null,
  ) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = statusCode;
    this.code = code;
    this.details = details;
  }
}

function parseErrorPayload(rawText: string, status: number): ApiClientError {
  if (rawText.trim().length > 0) {
    try {
      const parsed = JSON.parse(rawText) as BackendErrorEnvelope;
      if (parsed.error?.message) {
        return new ApiClientError(
          parsed.error.message,
          status,
          parsed.error.code ?? null,
          parsed.error.details ?? null,
        );
      }
    } catch {
      // Non-JSON error response
    }
  }
  return new ApiClientError(`Request failed with status ${status}.`, status, null, null);
}

export function sanitizeNextRedirect(
  rawNext: string | null | undefined,
  fallback = "/dashboard",
): string {
  if (!rawNext) {
    return fallback;
  }
  const trimmed = rawNext.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.startsWith("/\\")) {
    return fallback;
  }
  if (trimmed.includes("://") || trimmed.includes("\\") || /[\r\n]/.test(trimmed)) {
    return fallback;
  }
  return trimmed;
}

const SAFE_HTTP_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

let inMemoryCsrfToken: string | null = null;
let inMemoryWorkspaceId: string | null = null;

export function setApiCsrfToken(token: string | null): void {
  inMemoryCsrfToken = token && token.trim().length > 0 ? token.trim() : null;
}

export function getApiCsrfToken(): string | null {
  if (typeof document !== "undefined" && document.cookie) {
    const cookies = document.cookie.split(";");
    for (const cookie of cookies) {
      const idx = cookie.indexOf("=");
      if (idx === -1) {
        continue;
      }
      const name = cookie.slice(0, idx).trim();
      if (name === "cia_csrf") {
        const value = decodeURIComponent(cookie.slice(idx + 1).trim());
        if (value.length > 0) {
          return value;
        }
      }
    }
  }
  return inMemoryCsrfToken;
}

export function setApiWorkspaceId(workspaceId: string | null): void {
  inMemoryWorkspaceId = workspaceId && workspaceId.trim().length > 0 ? workspaceId.trim() : null;
}

export function getApiWorkspaceId(): string | null {
  return inMemoryWorkspaceId;
}

function buildAuthHeaders(method: string, extraHeaders?: HeadersInit): Record<string, string> {
  const headers: Record<string, string> = {};
  if (extraHeaders) {
    const normalized = new Headers(extraHeaders);
    normalized.forEach((value, key) => {
      headers[key] = value;
    });
  }
  if (inMemoryWorkspaceId && !headers["X-Workspace-Id"]) {
    headers["X-Workspace-Id"] = inMemoryWorkspaceId;
  }
  if (!SAFE_HTTP_METHODS.has(method.toUpperCase())) {
    const csrf = getApiCsrfToken();
    if (csrf && !headers["X-CSRF-Token"]) {
      headers["X-CSRF-Token"] = csrf;
    }
  }
  return headers;
}

async function apiFetch(pathOrUrl: string, init?: RequestInit): Promise<Response> {
  const url =
    pathOrUrl.startsWith("http://") || pathOrUrl.startsWith("https://")
      ? pathOrUrl
      : `${getApiBaseUrl()}${pathOrUrl}`;
  const method = (init?.method ?? "GET").toUpperCase();
  const headers = buildAuthHeaders(method, init?.headers);
  return fetch(url, {
    ...init,
    method,
    credentials: "include",
    headers,
    cache: "no-store",
  });
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const isJsonBody = typeof init?.body === "string";
  const response = await apiFetch(path, {
    ...init,
    method,
    headers: {
      Accept: "application/json",
      ...(isJsonBody ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }

  return (await response.json()) as T;
}

export async function fetchReadinessReport(signal?: AbortSignal): Promise<ReadinessReport> {
  const url = `${getApiBaseUrl()}/api/v1/health/ready`;
  const response = await fetch(url, {
    method: "GET",
    credentials: "include",
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal,
  });

  if (response.status !== 200 && response.status !== 503) {
    throw new ApiClientError(`Unexpected health status (${response.status}).`, response.status);
  }

  const data = (await response.json()) as ReadinessReport;
  return data;
}

export async function listProjects(
  params?: {
    q?: string;
    status?: BackendPipelineJobStatus;
    limit?: number;
    offset?: number;
  },
  signal?: AbortSignal,
): Promise<ApiProjectListResponse> {
  const query = new URLSearchParams();
  if (params?.q && params.q.trim().length > 0) {
    query.set("q", params.q.trim());
  }
  if (params?.status) {
    query.set("status", params.status);
  }
  if (params?.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params?.offset !== undefined) {
    query.set("offset", String(params.offset));
  }
  const suffix = query.toString();
  return requestJson<ApiProjectListResponse>(`/api/v1/projects${suffix ? `?${suffix}` : ""}`, {
    method: "GET",
    signal,
  });
}

export async function createProject(
  payload: ApiProjectCreateRequest,
  signal?: AbortSignal,
): Promise<ApiProject> {
  return requestJson<ApiProject>("/api/v1/projects", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export async function getProject(projectId: string, signal?: AbortSignal): Promise<ApiProject> {
  return requestJson<ApiProject>(`/api/v1/projects/${encodeURIComponent(projectId)}`, {
    method: "GET",
    signal,
  });
}

export async function deleteProject(projectId: string, signal?: AbortSignal): Promise<void> {
  const response = await apiFetch(`/api/v1/projects/${encodeURIComponent(projectId)}`, {
    method: "DELETE",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
}

export async function initiateUpload(
  projectId: string,
  payload: ApiUploadInitiateRequest,
  signal?: AbortSignal,
): Promise<ApiUploadInitiateResponse> {
  return requestJson<ApiUploadInitiateResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/uploads/initiate`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export function streamUpload(
  uploadId: string,
  file: Blob,
  options?: {
    onProgress?: (percent: number, loadedBytes: number, totalBytes: number) => void;
    signal?: AbortSignal;
  },
): Promise<ApiUploadStreamResponse> {
  return new Promise<ApiUploadStreamResponse>((resolve, reject) => {
    const url = `${getApiBaseUrl()}/api/v1/uploads/${encodeURIComponent(uploadId)}/stream`;
    const xhr = new XMLHttpRequest();
    let settled = false;

    const cleanup = () => {
      options?.signal?.removeEventListener("abort", handleAbort);
    };

    const handleAbort = () => {
      if (settled) {
        return;
      }
      settled = true;
      xhr.abort();
      cleanup();
      const abortErr = new Error("Upload aborted by user.");
      abortErr.name = "AbortError";
      reject(abortErr);
    };

    if (options?.signal?.aborted) {
      handleAbort();
      return;
    }

    options?.signal?.addEventListener("abort", handleAbort, { once: true });

    xhr.open("PUT", url);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");
    const csrf = getApiCsrfToken();
    if (csrf) {
      xhr.setRequestHeader("X-CSRF-Token", csrf);
    }
    if (inMemoryWorkspaceId) {
      xhr.setRequestHeader("X-Workspace-Id", inMemoryWorkspaceId);
    }
    if (file.type) {
      xhr.setRequestHeader("Content-Type", file.type);
    }

    if (xhr.upload && typeof options?.onProgress === "function") {
      xhr.upload.onprogress = (event: ProgressEvent) => {
        const total = event.lengthComputable && event.total > 0 ? event.total : file.size;
        const percent = total > 0 ? Math.min(100, Math.round((event.loaded / total) * 100)) : 0;
        options.onProgress?.(percent, event.loaded, total);
      };
    }

    xhr.onload = () => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as ApiUploadStreamResponse);
        } catch {
          reject(new ApiClientError("Invalid JSON response from upload stream.", xhr.status));
        }
        return;
      }
      reject(parseErrorPayload(xhr.responseText, xhr.status));
    };

    xhr.onerror = () => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      reject(new ApiClientError("Network error during video stream upload.", null));
    };

    xhr.onabort = () => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      const abortErr = new Error("Upload aborted.");
      abortErr.name = "AbortError";
      reject(abortErr);
    };

    xhr.send(file);
  });
}

export async function completeUpload(
  uploadId: string,
  signal?: AbortSignal,
): Promise<ApiUploadCompleteResponse> {
  return requestJson<ApiUploadCompleteResponse>(
    `/api/v1/uploads/${encodeURIComponent(uploadId)}/complete`,
    {
      method: "POST",
      signal,
    },
  );
}

export async function cancelUpload(
  uploadId: string,
  signal?: AbortSignal,
): Promise<{ upload_id: string; status: string }> {
  return requestJson<{ upload_id: string; status: string }>(
    `/api/v1/uploads/${encodeURIComponent(uploadId)}/cancel`,
    {
      method: "POST",
      signal,
    },
  );
}

export async function listProjectVideos(
  projectId: string,
  signal?: AbortSignal,
): Promise<ApiVideoListResponse> {
  return requestJson<ApiVideoListResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/videos`,
    { method: "GET", signal },
  );
}

export async function getVideo(videoId: string, signal?: AbortSignal): Promise<ApiVideo> {
  return requestJson<ApiVideo>(`/api/v1/videos/${encodeURIComponent(videoId)}`, {
    method: "GET",
    signal,
  });
}

export async function getJob(jobId: string, signal?: AbortSignal): Promise<ApiProcessingJob> {
  return requestJson<ApiProcessingJob>(`/api/v1/jobs/${encodeURIComponent(jobId)}`, {
    method: "GET",
    signal,
  });
}

export async function listJobEvents(jobId: string, signal?: AbortSignal): Promise<ApiJobEvent[]> {
  return requestJson<ApiJobEvent[]>(`/api/v1/jobs/${encodeURIComponent(jobId)}/events`, {
    method: "GET",
    signal,
  });
}

export async function retryJob(jobId: string, signal?: AbortSignal): Promise<ApiProcessingJob> {
  return requestJson<ApiProcessingJob>(`/api/v1/jobs/${encodeURIComponent(jobId)}/retry`, {
    method: "POST",
    signal,
  });
}

export async function triggerTranscription(
  videoId: string,
  payload?: ApiTranscriptTriggerRequest,
  signal?: AbortSignal,
): Promise<ApiTranscriptTriggerResponse> {
  return requestJson<ApiTranscriptTriggerResponse>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/transcribe`,
    {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
      signal,
    },
  );
}

export async function getVideoTranscript(
  videoId: string,
  params?: {
    q?: string;
    offset?: number;
    limit?: number;
    start_ms?: number;
    end_ms?: number;
  },
  signal?: AbortSignal,
): Promise<ApiTranscriptDetailResponse> {
  const query = new URLSearchParams();
  if (params?.q && params.q.trim().length > 0) {
    query.set("q", params.q.trim());
  }
  if (params?.offset !== undefined) {
    query.set("offset", String(params.offset));
  }
  if (params?.limit !== undefined) {
    query.set("limit", String(params.limit));
  }
  if (params?.start_ms !== undefined) {
    query.set("start_ms", String(params.start_ms));
  }
  if (params?.end_ms !== undefined) {
    query.set("end_ms", String(params.end_ms));
  }
  const suffix = query.toString();
  return requestJson<ApiTranscriptDetailResponse>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/transcript${suffix ? `?${suffix}` : ""}`,
    { method: "GET", signal },
  );
}

export function buildTranscriptExportUrl(videoId: string, format: TranscriptExportFormat): string {
  return `${getApiBaseUrl()}/api/v1/videos/${encodeURIComponent(videoId)}/transcript/export?format=${encodeURIComponent(format)}`;
}

export async function downloadTranscriptExport(
  videoId: string,
  format: TranscriptExportFormat,
  signal?: AbortSignal,
): Promise<{ content: string; filename: string; contentType: string }> {
  const url = buildTranscriptExportUrl(videoId, format);
  const response = await apiFetch(url, {
    method: "GET",
    signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  const filename = match?.[1] ?? `transcript.${format}`;
  const contentType = response.headers.get("Content-Type") ?? "text/plain; charset=utf-8";
  const content = await response.text();
  return { content, filename, contentType };
}

export type BackendAnalysisStatus =
  "queued" | "processing" | "completed" | "failed" | "cancelled" | "retrying";

export type ReviewDecisionStatus = "pending" | "approved" | "dismissed";

export interface ApiAnalysisTriggerResponse {
  analysis_id: string;
  transcript_id: string;
  video_id: string;
  project_id: string;
  job_id: string;
  arq_job_id: string | null;
  status: BackendAnalysisStatus;
  job_status: BackendPipelineJobStatus;
  already_active: boolean;
}

export interface ApiAnalysisTimestampEvidence {
  start_ms: number;
  end_ms: number;
  segment_ids: string[];
  verbatim_excerpt: string;
}

export interface ApiAnalysisTopic {
  id: string;
  title: string;
  is_main_topic: boolean;
  subtopics: string[];
  is_topic_shift: boolean;
  is_repeated_theme: boolean;
  discussion_summary: string;
  evidence: ApiAnalysisTimestampEvidence;
}

export interface ApiAnalysisKeyMoment {
  id: string;
  category: string;
  title: string;
  why_it_matters: string;
  evidence: ApiAnalysisTimestampEvidence;
  confidence: number;
}

export interface ApiAnalysisRepeatedSection {
  id: string;
  repetition_type: string;
  what_section_contains: string;
  rationale: string;
  related_segment_ids: string[];
  potential_context_loss: string;
  confidence: number;
  evidence: ApiAnalysisTimestampEvidence;
  human_review_required: boolean;
}

export interface ApiAnalysisUnnecessarySection {
  id: string;
  issue_type: string;
  what_section_contains: string;
  rationale: string;
  potential_context_loss: string;
  uncertainty_note: string;
  confidence: number;
  evidence: ApiAnalysisTimestampEvidence;
  human_review_required: boolean;
}

export interface ApiAnalysisImportantTimestamp {
  label: string;
  timestamp_ms: number;
  segment_ids: string[];
  reason: string;
}

export interface ApiFindingReviewEntry {
  decision: ReviewDecisionStatus;
  note: string | null;
  updated_at: string | null;
}

export interface ApiContentAnalysisSummary {
  id: string;
  workspace_id: string;
  project_id: string;
  video_id: string;
  transcript_id: string;
  status: BackendAnalysisStatus;
  provider: string;
  model: string;
  prompt_version: string;
  schema_version: string;
  overall_summary: string;
  overall_confidence: number | null;
  uncertainty_notes: string[];
  validation_warnings: string[];
  topics_count: number;
  key_moments_count: number;
  repeated_sections_count: number;
  unnecessary_sections_count: number;
  important_timestamps_count: number;
  is_complete: boolean;
  error_code: string | null;
  error_message: string | null;
  active_job_id: string | null;
  active_job_status: BackendPipelineJobStatus | null;
  created_at: string;
  updated_at: string;
}

export interface ApiContentAnalysisDetail extends ApiContentAnalysisSummary {
  topics: ApiAnalysisTopic[];
  key_moments: ApiAnalysisKeyMoment[];
  repeated_sections: ApiAnalysisRepeatedSection[];
  unnecessary_sections: ApiAnalysisUnnecessarySection[];
  important_timestamps: ApiAnalysisImportantTimestamp[];
  human_review_state: Record<string, ApiFindingReviewEntry>;
}

export interface ApiFindingReviewResponse {
  analysis_id: string;
  finding_id: string;
  decision: ReviewDecisionStatus;
  note: string | null;
  updated_at: string;
}

export interface ApiLLMUsageRecord {
  id: string;
  stage: string;
  provider: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: string | number;
  latency_ms: number;
  status: string;
  error_code: string | null;
  created_at: string;
}

export interface ApiLLMUsageStageBreakdown {
  stage: string;
  call_count: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: string | number;
}

export interface ApiLLMUsageSummary {
  video_id: string;
  analysis_id: string | null;
  call_count: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_estimated_cost_usd: string | number;
  by_stage: ApiLLMUsageStageBreakdown[];
  records: ApiLLMUsageRecord[];
}

export async function triggerContentAnalysis(
  videoId: string,
  payload?: { force_rerun?: boolean },
  signal?: AbortSignal,
): Promise<ApiAnalysisTriggerResponse> {
  return requestJson<ApiAnalysisTriggerResponse>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/analyze`,
    {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
      signal,
    },
  );
}

export async function getContentAnalysisStatus(
  videoId: string,
  signal?: AbortSignal,
): Promise<ApiContentAnalysisSummary> {
  return requestJson<ApiContentAnalysisSummary>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/analysis/status`,
    { method: "GET", signal },
  );
}

export async function getContentAnalysis(
  videoId: string,
  signal?: AbortSignal,
): Promise<ApiContentAnalysisDetail> {
  return requestJson<ApiContentAnalysisDetail>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/analysis`,
    { method: "GET", signal },
  );
}

export async function reviewAnalysisFinding(
  videoId: string,
  findingId: string,
  payload: { decision: ReviewDecisionStatus; note?: string | null },
  signal?: AbortSignal,
): Promise<ApiFindingReviewResponse> {
  return requestJson<ApiFindingReviewResponse>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/analysis/findings/${encodeURIComponent(findingId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export async function getAnalysisUsage(
  videoId: string,
  signal?: AbortSignal,
): Promise<ApiLLMUsageSummary> {
  return requestJson<ApiLLMUsageSummary>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/analysis/usage`,
    { method: "GET", signal },
  );
}

export type ApiClipRunStatus =
  "queued" | "processing" | "completed" | "failed" | "cancelled" | "retrying";

export type ApiClipSourceType = "analysis_moment" | "topic_segment" | "transcript_fallback";

export type ApiClipReviewStatus = "pending" | "approved" | "rejected";

export interface ApiDiscoverClipsRequest {
  analysis_id?: string | null;
  target_min_duration_ms?: number;
  target_max_duration_ms?: number;
  max_candidates?: number;
}

export interface ApiClipRunTriggerResponse {
  clip_run_id: string;
  transcript_id: string;
  analysis_id: string | null;
  video_id: string;
  project_id: string;
  job_id: string;
  arq_job_id: string | null;
  status: ApiClipRunStatus;
  job_status: ApiJobStatus;
  already_active: boolean;
}

export interface ApiClipRunSummary {
  clip_run_id: string;
  workspace_id: string;
  project_id: string;
  video_id: string;
  transcript_id: string;
  analysis_id: string | null;
  status: ApiClipRunStatus;
  provider: string;
  model: string;
  prompt_version: string;
  schema_version: string;
  source_mode: string;
  target_min_duration_ms: number;
  target_max_duration_ms: number;
  max_candidates: number;
  input_fingerprint: string | null;
  candidate_count: number;
  suppressed_count: number;
  rubric_weights: Record<string, number>;
  warnings: string[];
  error_code: string | null;
  error_message: string | null;
  job_id: string | null;
  job_status: ApiJobStatus | null;
  job_stage: string | null;
  job_percent: number | null;
  created_at: string;
  updated_at: string;
}

export interface ApiClipStructureMarkers {
  opening_start_ms: number;
  opening_end_ms: number;
  context_start_ms: number;
  context_end_ms: number;
  main_point_start_ms: number;
  main_point_end_ms: number;
  ending_start_ms: number;
  ending_end_ms: number;
}

export interface ApiClipRubricSignals {
  hook_strength: number;
  context_completeness: number;
  standalone_value: number;
  information_density: number;
  storytelling_quality: number;
  opening_and_ending_quality: number;
  duration_suitability: number;
  score_reasoning: Record<string, string>;
}

export interface ApiClipCandidate {
  id: string;
  clip_run_id: string;
  video_id: string;
  project_id: string;
  rank_order: number;
  candidate_index: number;
  source_type: ApiClipSourceType;
  start_ms: number;
  end_ms: number;
  original_start_ms: number;
  original_end_ms: number;
  duration_ms: number;
  title_hint: string;
  opening_hook_excerpt: string;
  transcript_excerpt: string;
  segment_ids: string[];
  structure_markers: ApiClipStructureMarkers;
  signals: ApiClipRubricSignals;
  overall_score: number;
  strengths: string[];
  weaknesses: string[];
  boundary_warnings: string[];
  overlap_warnings: string[];
  is_suppressed: boolean;
  suppressed_by_candidate_id: string | null;
  suppression_reason: string | null;
  review_status: ApiClipReviewStatus;
  reviewed_at: string | null;
  boundary_adjusted: boolean;
  created_at: string;
  updated_at: string;
}

export interface ApiClipCandidateListResponse {
  run: ApiClipRunSummary;
  total_active: number;
  total_suppressed: number;
  items: ApiClipCandidate[];
}

export interface ApiClipRunUsageSummary {
  video_id: string;
  clip_run_id: string | null;
  call_count: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_estimated_cost_usd: string | number;
  by_stage: ApiLLMUsageStageBreakdown[];
  records: ApiLLMUsageRecord[];
}

export async function triggerClipDiscovery(
  videoId: string,
  payload?: ApiDiscoverClipsRequest,
  signal?: AbortSignal,
): Promise<ApiClipRunTriggerResponse> {
  return requestJson<ApiClipRunTriggerResponse>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/clips/discover`,
    {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
      signal,
    },
  );
}

export async function getClipRunStatus(
  videoId: string,
  runId?: string,
  signal?: AbortSignal,
): Promise<ApiClipRunSummary> {
  const query = runId ? `?run_id=${encodeURIComponent(runId)}` : "";
  return requestJson<ApiClipRunSummary>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/clips/status${query}`,
    { method: "GET", signal },
  );
}

export async function listClipCandidates(
  videoId: string,
  params?: {
    run_id?: string;
    review_status?: ApiClipReviewStatus;
    include_suppressed?: boolean;
    min_score?: number;
    sort_by?: "rank_order" | "overall_score" | "start_ms";
  },
  signal?: AbortSignal,
): Promise<ApiClipCandidateListResponse> {
  const query = new URLSearchParams();
  if (params?.run_id) {
    query.set("run_id", params.run_id);
  }
  if (params?.review_status) {
    query.set("review_status", params.review_status);
  }
  if (params?.include_suppressed !== undefined) {
    query.set("include_suppressed", String(params.include_suppressed));
  }
  if (params?.min_score !== undefined) {
    query.set("min_score", String(params.min_score));
  }
  if (params?.sort_by) {
    query.set("sort_by", params.sort_by);
  }
  const suffix = query.toString();
  return requestJson<ApiClipCandidateListResponse>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/clips${suffix ? `?${suffix}` : ""}`,
    { method: "GET", signal },
  );
}

export async function updateClipBoundaries(
  videoId: string,
  clipId: string,
  payload: { start_ms: number; end_ms: number; snap_to_segments?: boolean },
  signal?: AbortSignal,
): Promise<ApiClipCandidate> {
  return requestJson<ApiClipCandidate>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/clips/${encodeURIComponent(clipId)}/boundaries`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export async function resetClipBoundaries(
  videoId: string,
  clipId: string,
  signal?: AbortSignal,
): Promise<ApiClipCandidate> {
  return requestJson<ApiClipCandidate>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/clips/${encodeURIComponent(clipId)}/reset-boundaries`,
    {
      method: "POST",
      signal,
    },
  );
}

export async function reviewClipCandidate(
  videoId: string,
  clipId: string,
  payload: { decision: ApiClipReviewStatus },
  signal?: AbortSignal,
): Promise<ApiClipCandidate> {
  return requestJson<ApiClipCandidate>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/clips/${encodeURIComponent(clipId)}/review`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export async function getClipUsageSummary(
  videoId: string,
  runId?: string,
  signal?: AbortSignal,
): Promise<ApiClipRunUsageSummary> {
  const query = runId ? `?run_id=${encodeURIComponent(runId)}` : "";
  return requestJson<ApiClipRunUsageSummary>(
    `/api/v1/videos/${encodeURIComponent(videoId)}/clips/usage${query}`,
    { method: "GET", signal },
  );
}

// =====================================================================
// Phase 8 — AI Publishing Content Studio
// =====================================================================

export type ApiPublishingPlatform =
  "youtube_shorts" | "instagram_reels" | "tiktok" | "linkedin" | "youtube_long" | "x_twitter";

export type ApiPublishingVideoPurpose =
  | "educational"
  | "commentary"
  | "storytelling"
  | "product_demo"
  | "podcast_interview"
  | "tutorial"
  | "news_analysis"
  | "general";

export type ApiPublishingTone = "neutral" | "informative" | "conversational" | "direct";

export type ApiPublishingStatus =
  "queued" | "processing" | "completed" | "failed" | "cancelled" | "retrying";

export type ApiPublishingApprovalStatus = "draft" | "approved" | "needs_revision";

export type ApiPublishingSectionKey =
  "hooks" | "titles" | "captions" | "description" | "hashtags" | "ctas";

export type ApiPublishingExportFormat = "md" | "txt" | "json";

export interface ApiHookOption {
  id: string;
  style: "question" | "contrarian" | "curiosity_gap" | "bold_claim" | "direct_value" | "story_open";
  text: string;
  grounded_segment_ids: string[];
  rationale: string;
}

export interface ApiTitleOption {
  id: string;
  platform: ApiPublishingPlatform;
  audience_focus: string;
  text: string;
  char_count: number;
  platform_limit_status: "within_limit" | "near_limit" | "over_limit";
  grounded_segment_ids: string[];
}

export interface ApiCaptionItem {
  text: string;
  char_count: number;
  grounded_segment_ids: string[];
}

export interface ApiPlatformCaptionItem {
  platform: ApiPublishingPlatform;
  text: string;
  char_count: number;
  platform_limit_status: "within_limit" | "near_limit" | "over_limit";
  grounded_segment_ids: string[];
}

export interface ApiCaptionSet {
  short: ApiCaptionItem;
  long: ApiCaptionItem;
  informative: ApiCaptionItem;
  conversational: ApiCaptionItem;
  platform_specific: Record<string, ApiPlatformCaptionItem>;
}

export interface ApiDescriptionDraft {
  text: string;
  summary_bullets: string[];
  grounded_segment_ids: string[];
  unsupported_claim_flags: string[];
}

export interface ApiHashtagItem {
  tag: string;
  category: "topic" | "niche" | "format" | "broad";
  relevance_reason: string;
}

export interface ApiRejectedHashtagItem {
  tag: string;
  reason: string;
}

export interface ApiHashtagSet {
  tags: ApiHashtagItem[];
  platform_sets: Record<string, string[]>;
  rejected_tags: ApiRejectedHashtagItem[];
}

export interface ApiCTAOption {
  id: string;
  cta_type:
    | "discussion_question"
    | "save_reference"
    | "watch_full_video"
    | "follow_series"
    | "share_with_peer"
    | "apply_step"
    | "comment_takeaway";
  text: string;
  fits_purpose_reason: string;
}

export interface ApiGeneratePublishingRequest {
  video_purpose?: ApiPublishingVideoPurpose;
  target_platforms?: ApiPublishingPlatform[];
  tone?: ApiPublishingTone;
  audience?: string | null;
  instruction_note?: string | null;
  use_heuristic_fallback?: boolean;
}

export interface ApiRegeneratePublishingRequest {
  section: "all" | ApiPublishingSectionKey;
  instruction_note?: string | null;
  overwrite_user_edits?: boolean;
  video_purpose?: ApiPublishingVideoPurpose;
  target_platforms?: ApiPublishingPlatform[];
  tone?: ApiPublishingTone;
  audience?: string | null;
  use_heuristic_fallback?: boolean;
}

export interface ApiUpdatePublishingDraftRequest {
  hooks?: ApiHookOption[];
  titles?: ApiTitleOption[];
  captions?: ApiCaptionSet;
  description?: ApiDescriptionDraft;
  hashtags?: ApiHashtagSet;
  ctas?: ApiCTAOption[];
  note?: string | null;
}

export interface ApiApprovePublishingRequest {
  approval_status: ApiPublishingApprovalStatus;
  note?: string | null;
  acknowledge_warnings?: boolean;
}

export interface ApiRevertPublishingRequest {
  target: "ai_baseline" | "revision";
  revision_id?: string | null;
  section?: ApiPublishingSectionKey | null;
  note?: string | null;
}

export interface ApiPublishingPackageTriggerResponse {
  publishing_package_id: string;
  clip_id: string;
  video_id: string;
  project_id: string;
  job_id: string;
  status: ApiPublishingStatus;
  mode: "full" | "section";
  section_key: ApiPublishingSectionKey | null;
  already_queued: boolean;
}

export interface ApiPublishingPackage {
  id: string;
  workspace_id: string;
  project_id: string;
  video_id: string;
  transcript_id: string;
  clip_id: string;
  clip_title: string;
  analysis_id: string | null;
  status: ApiPublishingStatus;
  approval_status: ApiPublishingApprovalStatus;
  approved_at: string | null;
  warnings_acknowledged: boolean;
  video_purpose: ApiPublishingVideoPurpose;
  target_platforms: string[];
  tone: ApiPublishingTone;
  audience: string | null;
  provider: string;
  model: string;
  prompt_version: string;
  schema_version: string;
  revision_number: number;
  hooks: ApiHookOption[];
  titles: ApiTitleOption[];
  captions: ApiCaptionSet | null;
  description: ApiDescriptionDraft | null;
  hashtags: ApiHashtagSet | null;
  ctas: ApiCTAOption[];
  user_edited_sections: string[];
  validation_warnings: string[];
  unsupported_claim_flags: string[];
  is_edited: boolean;
  ai_baseline_available: boolean;
  error_code: string | null;
  error_message: string | null;
  job_id: string | null;
  job_status: ApiJobStatus | null;
  job_stage: string | null;
  job_percent: number | null;
  created_at: string;
  updated_at: string;
}

export interface ApiPublishingPackageListResponse {
  project_id: string;
  total: number;
  approved_count: number;
  items: ApiPublishingPackage[];
}

export interface ApiPublishingRevision {
  id: string;
  publishing_package_id: string;
  revision_number: number;
  change_type: "ai_generated" | "ai_regenerated_section" | "user_saved" | "approved" | "reverted";
  changed_sections: string[];
  snapshot: Record<string, unknown>;
  note: string | null;
  created_at: string;
}

export interface ApiPublishingRevisionListResponse {
  publishing_package_id: string;
  clip_id: string;
  total: number;
  items: ApiPublishingRevision[];
}

export interface ApiPublishingUsageSummary {
  project_id: string;
  clip_id: string | null;
  publishing_package_id: string | null;
  call_count: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_estimated_cost_usd: string | number;
  by_stage: ApiLLMUsageStageBreakdown[];
  records: ApiLLMUsageRecord[];
}

export interface ApiPublishingExportFile {
  content: string;
  mediaType: string;
  filename: string;
}

function extractDownloadFilename(disposition: string | null, fallback: string): string {
  if (!disposition) {
    return fallback;
  }
  const match = /filename="?([^";\r\n]+)"?/i.exec(disposition);
  return match?.[1]?.trim() || fallback;
}

export async function generateClipPublishing(
  clipId: string,
  payload?: ApiGeneratePublishingRequest,
  signal?: AbortSignal,
): Promise<ApiPublishingPackageTriggerResponse> {
  return requestJson<ApiPublishingPackageTriggerResponse>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/publishing/generate`,
    {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
      signal,
    },
  );
}

export async function regenerateClipPublishing(
  clipId: string,
  payload: ApiRegeneratePublishingRequest,
  signal?: AbortSignal,
): Promise<ApiPublishingPackageTriggerResponse> {
  return requestJson<ApiPublishingPackageTriggerResponse>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/publishing/regenerate`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export async function getClipPublishing(
  clipId: string,
  signal?: AbortSignal,
): Promise<ApiPublishingPackage> {
  return requestJson<ApiPublishingPackage>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/publishing`,
    { method: "GET", signal },
  );
}

export async function listClipPublishingRevisions(
  clipId: string,
  signal?: AbortSignal,
): Promise<ApiPublishingRevisionListResponse> {
  return requestJson<ApiPublishingRevisionListResponse>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/publishing/revisions`,
    { method: "GET", signal },
  );
}

export async function saveClipPublishingDraft(
  clipId: string,
  payload: ApiUpdatePublishingDraftRequest,
  signal?: AbortSignal,
): Promise<ApiPublishingPackage> {
  return requestJson<ApiPublishingPackage>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/publishing`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export async function updateClipPublishingApproval(
  clipId: string,
  payload: ApiApprovePublishingRequest,
  signal?: AbortSignal,
): Promise<ApiPublishingPackage> {
  return requestJson<ApiPublishingPackage>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/publishing/approval`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export async function revertClipPublishing(
  clipId: string,
  payload: ApiRevertPublishingRequest,
  signal?: AbortSignal,
): Promise<ApiPublishingPackage> {
  return requestJson<ApiPublishingPackage>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/publishing/revert`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export async function listProjectPublishingPackages(
  projectId: string,
  params?: {
    video_id?: string;
    approval_status?: ApiPublishingApprovalStatus;
  },
  signal?: AbortSignal,
): Promise<ApiPublishingPackageListResponse> {
  const query = new URLSearchParams();
  if (params?.video_id) {
    query.set("video_id", params.video_id);
  }
  if (params?.approval_status) {
    query.set("approval_status", params.approval_status);
  }
  const suffix = query.toString();
  return requestJson<ApiPublishingPackageListResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/publishing${suffix ? `?${suffix}` : ""}`,
    { method: "GET", signal },
  );
}

export function getClipPublishingExportUrl(
  clipId: string,
  format: ApiPublishingExportFormat,
): string {
  return `${getApiBaseUrl()}/api/v1/clips/${encodeURIComponent(clipId)}/publishing/export?format=${encodeURIComponent(format)}`;
}

export function getProjectPublishingBundleExportUrl(
  projectId: string,
  format: ApiPublishingExportFormat,
): string {
  return `${getApiBaseUrl()}/api/v1/projects/${encodeURIComponent(projectId)}/publishing/export?format=${encodeURIComponent(format)}`;
}

export async function exportClipPublishingText(
  clipId: string,
  format: ApiPublishingExportFormat,
  signal?: AbortSignal,
): Promise<ApiPublishingExportFile> {
  const url = getClipPublishingExportUrl(clipId, format);
  const response = await apiFetch(url, { method: "GET", signal });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
  return {
    content: await response.text(),
    mediaType: response.headers.get("Content-Type") ?? "text/plain; charset=utf-8",
    filename: extractDownloadFilename(
      response.headers.get("Content-Disposition"),
      `publishing-package.${format}`,
    ),
  };
}

export async function exportProjectPublishingBundleText(
  projectId: string,
  format: ApiPublishingExportFormat,
  signal?: AbortSignal,
): Promise<ApiPublishingExportFile> {
  const url = getProjectPublishingBundleExportUrl(projectId, format);
  const response = await apiFetch(url, { method: "GET", signal });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
  return {
    content: await response.text(),
    mediaType: response.headers.get("Content-Type") ?? "text/plain; charset=utf-8",
    filename: extractDownloadFilename(
      response.headers.get("Content-Disposition"),
      `publishing-bundle.${format}`,
    ),
  };
}

export async function getClipPublishingUsage(
  clipId: string,
  signal?: AbortSignal,
): Promise<ApiPublishingUsageSummary> {
  return requestJson<ApiPublishingUsageSummary>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/publishing/usage`,
    { method: "GET", signal },
  );
}

export async function getProjectPublishingUsage(
  projectId: string,
  signal?: AbortSignal,
): Promise<ApiPublishingUsageSummary> {
  return requestJson<ApiPublishingUsageSummary>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/publishing/usage`,
    { method: "GET", signal },
  );
}

// =====================================================================
// Phase 9 — Video Editing, Subtitles, Templates, Branding & Exports
// =====================================================================

export type ApiBrandAssetType = "logo" | "intro" | "outro";
export type ApiExportAspectRatio = "9:16" | "16:9" | "1:1";
export type ApiExportBackgroundStyle = "crop_fill" | "fit_solid" | "fit_blur";
export type ApiExportLogoPlacement =
  "none" | "top_left" | "top_right" | "bottom_left" | "bottom_right";
export type ApiExportResolution = "720p" | "1080p" | "2160p";
export type ApiExportOutputFormat = "mp4" | "webm" | "mov";
export type ApiExportQualityPreset = "draft" | "standard" | "high";
export type ApiExportJobStatus =
  "queued" | "processing" | "verifying" | "completed" | "failed" | "cancelled" | "retrying";

export interface ApiBrandAsset {
  id: string;
  workspace_id: string;
  project_id: string | null;
  asset_type: ApiBrandAssetType;
  name: string;
  mime_type: string;
  file_size_bytes: number;
  sha256: string;
  width: number | null;
  height: number | null;
  duration_ms: number | null;
  has_audio: boolean | null;
  created_at: string;
  updated_at: string;
}

export interface ApiBrandAssetListResponse {
  total: number;
  items: ApiBrandAsset[];
}

export interface ApiCaptionStyle {
  font_family: string;
  font_size: number;
  bold: boolean;
  uppercase: boolean;
  primary_color: string;
  outline_color: string;
  back_color: string;
  outline_width: number;
  shadow: number;
  alignment: "bottom" | "middle" | "top";
  margin_v: number;
  max_chars_per_line: number;
  max_lines: number;
}

export interface ApiExportTemplate {
  id: string;
  workspace_id: string | null;
  is_system: boolean;
  name: string;
  description: string;
  aspect_ratio: ApiExportAspectRatio;
  background_style: ApiExportBackgroundStyle;
  background_color: string;
  caption_style: ApiCaptionStyle;
  logo_asset_id: string | null;
  logo_placement: ApiExportLogoPlacement;
  logo_opacity: number;
  logo_scale_pct: number;
  logo_margin_px: number;
  intro_asset_id: string | null;
  outro_asset_id: string | null;
  audio_normalize: boolean;
  audio_fade_ms: number;
  created_at: string;
  updated_at: string;
}

export interface ApiExportTemplateCreateRequest {
  name: string;
  description?: string;
  aspect_ratio?: ApiExportAspectRatio;
  background_style?: ApiExportBackgroundStyle;
  background_color?: string;
  caption_style?: Partial<ApiCaptionStyle>;
  logo_asset_id?: string | null;
  logo_placement?: ApiExportLogoPlacement;
  logo_opacity?: number;
  logo_scale_pct?: number;
  logo_margin_px?: number;
  intro_asset_id?: string | null;
  outro_asset_id?: string | null;
  audio_normalize?: boolean;
  audio_fade_ms?: number;
}

export interface ApiExportTemplateListResponse {
  total: number;
  items: ApiExportTemplate[];
}

export interface ApiSubtitleCue {
  id: string;
  start_ms: number;
  end_ms: number;
  text: string;
  speaker?: string | null;
}

export interface ApiSubtitleTrack {
  id: string;
  workspace_id: string;
  project_id: string;
  video_id: string;
  clip_id: string;
  clip_duration_ms: number;
  source_transcript_id: string | null;
  cues: ApiSubtitleCue[];
  original_cues_available: boolean;
  is_edited: boolean;
  revision_number: number;
  language: string;
  created_at: string;
  updated_at: string;
}

export interface ApiTrimSegment {
  start_ms: number;
  end_ms: number;
}

export interface ApiTriggerExportRequest {
  template_id?: string | null;
  aspect_ratio?: ApiExportAspectRatio | null;
  resolution?: ApiExportResolution;
  output_format?: ApiExportOutputFormat;
  quality_preset?: ApiExportQualityPreset;
  burn_subtitles?: boolean;
  export_srt_sidecar?: boolean;
  background_style?: ApiExportBackgroundStyle | null;
  background_color?: string | null;
  caption_style?: ApiCaptionStyle | null;
  logo_asset_id?: string | null;
  logo_placement?: ApiExportLogoPlacement | null;
  logo_opacity?: number | null;
  logo_scale_pct?: number | null;
  logo_margin_px?: number | null;
  intro_asset_id?: string | null;
  outro_asset_id?: string | null;
  audio_normalize?: boolean | null;
  audio_fade_ms?: number | null;
  concat_segments?: ApiTrimSegment[] | null;
}

export interface ApiQualityCheck {
  name: string;
  status: "pass" | "warn" | "fail";
  expected: string;
  actual: string;
  message: string;
}

export interface ApiExportQualityReport {
  passed: boolean;
  checks: ApiQualityCheck[];
  warnings: string[];
  failed_reasons: string[];
}

export interface ApiExportJob {
  id: string;
  workspace_id: string;
  project_id: string;
  video_id: string;
  clip_id: string;
  clip_title: string;
  processing_job_id: string | null;
  template_id: string | null;
  subtitle_track_id: string | null;
  status: ApiExportJobStatus;
  current_stage: string;
  progress_pct: number;
  eta_seconds: number | null;
  fps: number | null;
  out_time_ms: number | null;
  source_start_ms: number;
  source_end_ms: number;
  concat_segments: ApiTrimSegment[] | null;
  aspect_ratio: ApiExportAspectRatio;
  resolution: ApiExportResolution;
  output_format: ApiExportOutputFormat;
  quality_preset: ApiExportQualityPreset;
  burn_subtitles: boolean;
  export_srt_sidecar: boolean;
  template_snapshot: Record<string, unknown>;
  output_size_bytes: number | null;
  output_duration_ms: number | null;
  output_width: number | null;
  output_height: number | null;
  output_sha256: string | null;
  output_codec_video: string | null;
  output_codec_audio: string | null;
  quality_report: ApiExportQualityReport | null;
  warnings: string[];
  error_code: string | null;
  error_message: string | null;
  download_ready: boolean;
  srt_ready: boolean;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface ApiExportJobListResponse {
  project_id: string | null;
  clip_id: string | null;
  total: number;
  completed_count: number;
  items: ApiExportJob[];
}

export interface ApiExportJobTriggerResponse {
  export_job_id: string;
  job_id: string;
  clip_id: string;
  status: ApiExportJobStatus;
  message: string;
}

export async function listBrandAssets(
  params?: { asset_type?: ApiBrandAssetType; project_id?: string },
  signal?: AbortSignal,
): Promise<ApiBrandAssetListResponse> {
  const query = new URLSearchParams();
  if (params?.asset_type) {
    query.set("asset_type", params.asset_type);
  }
  if (params?.project_id) {
    query.set("project_id", params.project_id);
  }
  const suffix = query.toString();
  return requestJson<ApiBrandAssetListResponse>(
    `/api/v1/brand-assets${suffix ? `?${suffix}` : ""}`,
    { method: "GET", signal },
  );
}

export async function uploadBrandAsset(
  params: {
    assetType: ApiBrandAssetType;
    name: string;
    file: File;
    projectId?: string | null;
  },
  signal?: AbortSignal,
): Promise<ApiBrandAsset> {
  const form = new FormData();
  form.append("asset_type", params.assetType);
  form.append("name", params.name);
  if (params.projectId) {
    form.append("project_id", params.projectId);
  }
  form.append("file", params.file);

  const response = await apiFetch("/api/v1/brand-assets", {
    method: "POST",
    body: form,
    signal,
  });
  const text = await response.text();
  if (!response.ok) {
    throw parseErrorPayload(text, response.status);
  }
  return JSON.parse(text) as ApiBrandAsset;
}

export async function deleteBrandAsset(assetId: string, signal?: AbortSignal): Promise<void> {
  const response = await apiFetch(`/api/v1/brand-assets/${encodeURIComponent(assetId)}`, {
    method: "DELETE",
    signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
}

export async function listExportTemplates(
  signal?: AbortSignal,
): Promise<ApiExportTemplateListResponse> {
  return requestJson<ApiExportTemplateListResponse>("/api/v1/export-templates", {
    method: "GET",
    signal,
  });
}

export async function createExportTemplate(
  payload: ApiExportTemplateCreateRequest,
  signal?: AbortSignal,
): Promise<ApiExportTemplate> {
  return requestJson<ApiExportTemplate>("/api/v1/export-templates", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export async function deleteExportTemplate(
  templateId: string,
  signal?: AbortSignal,
): Promise<void> {
  const response = await apiFetch(`/api/v1/export-templates/${encodeURIComponent(templateId)}`, {
    method: "DELETE",
    signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
}

export async function getClipSubtitles(
  clipId: string,
  signal?: AbortSignal,
): Promise<ApiSubtitleTrack> {
  return requestJson<ApiSubtitleTrack>(`/api/v1/clips/${encodeURIComponent(clipId)}/subtitles`, {
    method: "GET",
    signal,
  });
}

export async function saveClipSubtitles(
  clipId: string,
  cues: ApiSubtitleCue[],
  language?: string,
  signal?: AbortSignal,
): Promise<ApiSubtitleTrack> {
  return requestJson<ApiSubtitleTrack>(`/api/v1/clips/${encodeURIComponent(clipId)}/subtitles`, {
    method: "PATCH",
    body: JSON.stringify({ cues, ...(language ? { language } : {}) }),
    signal,
  });
}

export async function resetClipSubtitles(
  clipId: string,
  signal?: AbortSignal,
): Promise<ApiSubtitleTrack> {
  return requestJson<ApiSubtitleTrack>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/subtitles/reset`,
    { method: "POST", signal },
  );
}

export function getClipSubtitleSrtUrl(clipId: string): string {
  return `${getApiBaseUrl()}/api/v1/clips/${encodeURIComponent(clipId)}/subtitles/srt`;
}

export async function triggerClipExport(
  clipId: string,
  payload: ApiTriggerExportRequest,
  signal?: AbortSignal,
): Promise<ApiExportJobTriggerResponse> {
  return requestJson<ApiExportJobTriggerResponse>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/exports`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    },
  );
}

export async function listClipExports(
  clipId: string,
  signal?: AbortSignal,
): Promise<ApiExportJobListResponse> {
  return requestJson<ApiExportJobListResponse>(
    `/api/v1/clips/${encodeURIComponent(clipId)}/exports`,
    { method: "GET", signal },
  );
}

export async function listProjectExports(
  projectId: string,
  signal?: AbortSignal,
): Promise<ApiExportJobListResponse> {
  return requestJson<ApiExportJobListResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/exports`,
    { method: "GET", signal },
  );
}

export async function getExportJob(exportId: string, signal?: AbortSignal): Promise<ApiExportJob> {
  return requestJson<ApiExportJob>(`/api/v1/exports/${encodeURIComponent(exportId)}`, {
    method: "GET",
    signal,
  });
}

export async function cancelExportJob(
  exportId: string,
  signal?: AbortSignal,
): Promise<ApiExportJob> {
  return requestJson<ApiExportJob>(`/api/v1/exports/${encodeURIComponent(exportId)}/cancel`, {
    method: "POST",
    signal,
  });
}

export async function retryExportJob(
  exportId: string,
  signal?: AbortSignal,
): Promise<ApiExportJobTriggerResponse> {
  return requestJson<ApiExportJobTriggerResponse>(
    `/api/v1/exports/${encodeURIComponent(exportId)}/retry`,
    { method: "POST", signal },
  );
}

export async function deleteExportJob(exportId: string, signal?: AbortSignal): Promise<void> {
  const response = await apiFetch(`/api/v1/exports/${encodeURIComponent(exportId)}`, {
    method: "DELETE",
    signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
}

export function getExportVideoDownloadUrl(exportId: string, download = false): string {
  const suffix = download ? "?download=true" : "";
  return `${getApiBaseUrl()}/api/v1/exports/${encodeURIComponent(exportId)}/download${suffix}`;
}

export function getExportSrtDownloadUrl(exportId: string): string {
  return `${getApiBaseUrl()}/api/v1/exports/${encodeURIComponent(exportId)}/subtitles.srt`;
}

// ---------------------------------------------------------------------------
// Phase 10: SaaS Authentication, Multi-Tenant Workspaces, Quotas & Billing
// ---------------------------------------------------------------------------

export type WorkspaceRole = "owner" | "admin" | "editor" | "viewer";
export type InvitationStatus = "pending" | "accepted" | "revoked" | "expired";

export interface ApiUserProfile {
  id: string;
  email: string;
  full_name: string;
  avatar_url: string | null;
  timezone: string;
  is_active: boolean;
  is_email_verified: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface ApiWorkspaceSummary {
  id: string;
  name: string;
  slug: string;
  role: WorkspaceRole;
  plan_code: string;
  is_personal: boolean;
  owner_user_id: string;
  created_at: string;
}

export interface ApiAuthMe {
  user: ApiUserProfile;
  active_workspace: ApiWorkspaceSummary | null;
  role: WorkspaceRole | null;
  permissions: string[];
  workspaces: ApiWorkspaceSummary[];
  csrf_token: string | null;
}

export interface ApiAuthSession {
  id: string;
  active_workspace_id: string | null;
  user_agent: string;
  ip_prefix: string;
  is_current: boolean;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
}

export interface ApiAuthSessionList {
  total: number;
  items: ApiAuthSession[];
}

export interface ApiGenericMessage {
  message: string;
}

export interface ApiRegisterRequest {
  email: string;
  password: string;
  full_name: string;
  workspace_name?: string | null;
}

export interface ApiLoginRequest {
  email: string;
  password: string;
}

export interface ApiUpdateProfileRequest {
  full_name?: string | null;
  timezone?: string | null;
  avatar_url?: string | null;
}

export interface ApiChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface ApiDeleteAccountRequest {
  current_password: string;
  confirmation_phrase: string;
}

export interface ApiWorkspaceMember {
  user_id: string;
  email: string;
  full_name: string;
  role: WorkspaceRole;
  joined_at: string;
}

export interface ApiWorkspaceMemberList {
  workspace_id: string;
  total: number;
  items: ApiWorkspaceMember[];
}

export interface ApiWorkspaceInvitation {
  id: string;
  workspace_id: string;
  email: string;
  role: WorkspaceRole;
  status: InvitationStatus;
  invited_by_user_id: string;
  expires_at: string;
  created_at: string;
}

export interface ApiWorkspaceInvitationList {
  workspace_id: string;
  total: number;
  items: ApiWorkspaceInvitation[];
}

export interface ApiPlanDefinition {
  code: string;
  name: string;
  description: string;
  is_public: boolean;
  max_workspaces: number;
  max_members_per_workspace: number;
  max_video_duration_seconds: number;
  max_monthly_videos: number;
  max_storage_bytes: number;
  max_monthly_exports: number;
  max_monthly_llm_cost_usd: string | number;
  display_price_monthly_cents: number | null;
  currency: string | null;
}

export interface ApiPlanList {
  pricing_note: string;
  items: ApiPlanDefinition[];
}

export interface ApiWorkspaceUsage {
  workspace_id: string;
  plan: ApiPlanDefinition;
  subscription_status: string;
  billing_provider: string;
  billing_configured: boolean;
  period_key: string;
  videos_uploaded: number;
  processing_jobs_started: number;
  exports_rendered: number;
  storage_bytes_used: number;
  llm_cost_usd_used: string | number;
  members_count: number;
  owned_workspaces_count: number;
}

export interface ApiSecurityAuditLog {
  id: string;
  workspace_id: string | null;
  actor_user_id: string | null;
  action: string;
  target_type: string;
  target_id: string;
  metadata: Record<string, unknown>;
  ip_prefix: string;
  created_at: string;
}

export interface ApiSecurityAuditLogList {
  workspace_id: string;
  total: number;
  items: ApiSecurityAuditLog[];
}

function syncAuthStateFromMe(me: ApiAuthMe): ApiAuthMe {
  if (me.csrf_token) {
    setApiCsrfToken(me.csrf_token);
  }
  setApiWorkspaceId(me.active_workspace?.id ?? null);
  return me;
}

export async function registerAccount(
  payload: ApiRegisterRequest,
  signal?: AbortSignal,
): Promise<ApiAuthMe> {
  const me = await requestJson<ApiAuthMe>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
  return syncAuthStateFromMe(me);
}

export async function loginAccount(
  payload: ApiLoginRequest,
  signal?: AbortSignal,
): Promise<ApiAuthMe> {
  const me = await requestJson<ApiAuthMe>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
  return syncAuthStateFromMe(me);
}

export async function logoutAccount(signal?: AbortSignal): Promise<ApiGenericMessage> {
  try {
    return await requestJson<ApiGenericMessage>("/api/v1/auth/logout", {
      method: "POST",
      signal,
    });
  } finally {
    setApiCsrfToken(null);
    setApiWorkspaceId(null);
  }
}

export async function logoutAllSessions(signal?: AbortSignal): Promise<ApiGenericMessage> {
  try {
    return await requestJson<ApiGenericMessage>("/api/v1/auth/logout-all", {
      method: "POST",
      signal,
    });
  } finally {
    setApiCsrfToken(null);
    setApiWorkspaceId(null);
  }
}

export async function fetchAuthMe(signal?: AbortSignal): Promise<ApiAuthMe> {
  const me = await requestJson<ApiAuthMe>("/api/v1/auth/me", {
    method: "GET",
    signal,
  });
  return syncAuthStateFromMe(me);
}

export async function listAuthSessions(signal?: AbortSignal): Promise<ApiAuthSessionList> {
  return requestJson<ApiAuthSessionList>("/api/v1/auth/sessions", {
    method: "GET",
    signal,
  });
}

export async function revokeAuthSession(sessionId: string, signal?: AbortSignal): Promise<void> {
  const response = await apiFetch(`/api/v1/auth/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
}

export async function requestEmailVerification(signal?: AbortSignal): Promise<ApiGenericMessage> {
  return requestJson<ApiGenericMessage>("/api/v1/auth/verify-email/request", {
    method: "POST",
    signal,
  });
}

export async function confirmEmailVerification(
  token: string,
  signal?: AbortSignal,
): Promise<ApiGenericMessage> {
  return requestJson<ApiGenericMessage>("/api/v1/auth/verify-email/confirm", {
    method: "POST",
    body: JSON.stringify({ token }),
    signal,
  });
}

export async function forgotPassword(
  email: string,
  signal?: AbortSignal,
): Promise<ApiGenericMessage> {
  return requestJson<ApiGenericMessage>("/api/v1/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify({ email }),
    signal,
  });
}

export async function resetPassword(
  token: string,
  newPassword: string,
  signal?: AbortSignal,
): Promise<ApiGenericMessage> {
  return requestJson<ApiGenericMessage>("/api/v1/auth/reset-password", {
    method: "POST",
    body: JSON.stringify({ token, new_password: newPassword }),
    signal,
  });
}

export async function updateUserProfile(
  payload: ApiUpdateProfileRequest,
  signal?: AbortSignal,
): Promise<ApiUserProfile> {
  return requestJson<ApiUserProfile>("/api/v1/users/me", {
    method: "PATCH",
    body: JSON.stringify(payload),
    signal,
  });
}

export async function changePassword(
  payload: ApiChangePasswordRequest,
  signal?: AbortSignal,
): Promise<ApiGenericMessage> {
  return requestJson<ApiGenericMessage>("/api/v1/users/me/change-password", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export async function deleteMyAccount(
  payload: ApiDeleteAccountRequest,
  signal?: AbortSignal,
): Promise<ApiGenericMessage> {
  const result = await requestJson<ApiGenericMessage>("/api/v1/users/me", {
    method: "DELETE",
    body: JSON.stringify(payload),
    signal,
  });
  setApiCsrfToken(null);
  setApiWorkspaceId(null);
  return result;
}

export async function listWorkspaces(signal?: AbortSignal): Promise<ApiWorkspaceSummary[]> {
  return requestJson<ApiWorkspaceSummary[]>("/api/v1/workspaces", {
    method: "GET",
    signal,
  });
}

export async function createWorkspace(
  name: string,
  signal?: AbortSignal,
): Promise<ApiWorkspaceSummary> {
  return requestJson<ApiWorkspaceSummary>("/api/v1/workspaces", {
    method: "POST",
    body: JSON.stringify({ name }),
    signal,
  });
}

export async function updateWorkspace(
  workspaceId: string,
  name: string,
  signal?: AbortSignal,
): Promise<ApiWorkspaceSummary> {
  return requestJson<ApiWorkspaceSummary>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
    signal,
  });
}

export async function switchWorkspace(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<ApiAuthMe> {
  const me = await requestJson<ApiAuthMe>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/switch`,
    {
      method: "POST",
      signal,
    },
  );
  return syncAuthStateFromMe(me);
}

export async function deleteWorkspace(
  workspaceId: string,
  confirmationName: string,
  signal?: AbortSignal,
): Promise<ApiGenericMessage> {
  return requestJson<ApiGenericMessage>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}`, {
    method: "DELETE",
    body: JSON.stringify({ confirmation_name: confirmationName }),
    signal,
  });
}

export async function listWorkspaceMembers(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<ApiWorkspaceMemberList> {
  return requestJson<ApiWorkspaceMemberList>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/members`,
    { method: "GET", signal },
  );
}

export async function updateWorkspaceMemberRole(
  workspaceId: string,
  userId: string,
  role: WorkspaceRole,
  signal?: AbortSignal,
): Promise<ApiWorkspaceMember> {
  return requestJson<ApiWorkspaceMember>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
    {
      method: "PATCH",
      body: JSON.stringify({ role }),
      signal,
    },
  );
}

export async function removeWorkspaceMember(
  workspaceId: string,
  userId: string,
  signal?: AbortSignal,
): Promise<ApiGenericMessage> {
  return requestJson<ApiGenericMessage>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/members/${encodeURIComponent(userId)}`,
    { method: "DELETE", signal },
  );
}

export async function transferWorkspaceOwnership(
  workspaceId: string,
  newOwnerUserId: string,
  currentPassword: string,
  signal?: AbortSignal,
): Promise<ApiWorkspaceSummary> {
  return requestJson<ApiWorkspaceSummary>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/transfer-ownership`,
    {
      method: "POST",
      body: JSON.stringify({
        new_owner_user_id: newOwnerUserId,
        current_password: currentPassword,
      }),
      signal,
    },
  );
}

export async function listWorkspaceInvitations(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<ApiWorkspaceInvitationList> {
  return requestJson<ApiWorkspaceInvitationList>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/invitations`,
    { method: "GET", signal },
  );
}

export async function createWorkspaceInvitation(
  workspaceId: string,
  email: string,
  role: WorkspaceRole,
  signal?: AbortSignal,
): Promise<ApiWorkspaceInvitation> {
  return requestJson<ApiWorkspaceInvitation>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/invitations`,
    {
      method: "POST",
      body: JSON.stringify({ email, role }),
      signal,
    },
  );
}

export async function revokeWorkspaceInvitation(
  workspaceId: string,
  invitationId: string,
  signal?: AbortSignal,
): Promise<ApiGenericMessage> {
  return requestJson<ApiGenericMessage>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/invitations/${encodeURIComponent(invitationId)}`,
    { method: "DELETE", signal },
  );
}

export async function acceptWorkspaceInvitation(
  token: string,
  signal?: AbortSignal,
): Promise<ApiAuthMe> {
  const me = await requestJson<ApiAuthMe>("/api/v1/invitations/accept", {
    method: "POST",
    body: JSON.stringify({ token }),
    signal,
  });
  return syncAuthStateFromMe(me);
}

export async function listPlans(signal?: AbortSignal): Promise<ApiPlanList> {
  return requestJson<ApiPlanList>("/api/v1/plans", { method: "GET", signal });
}

export async function getWorkspaceUsage(
  workspaceId: string,
  signal?: AbortSignal,
): Promise<ApiWorkspaceUsage> {
  return requestJson<ApiWorkspaceUsage>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/usage`,
    { method: "GET", signal },
  );
}

export async function createBillingCheckoutSession(
  workspaceId: string,
  planCode: string,
  returnUrl?: string | null,
  signal?: AbortSignal,
): Promise<unknown> {
  return requestJson<unknown>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/billing/checkout`,
    {
      method: "POST",
      body: JSON.stringify({ plan_code: planCode, return_url: returnUrl ?? null }),
      signal,
    },
  );
}

export async function createBillingPortalSession(
  workspaceId: string,
  returnUrl?: string | null,
  signal?: AbortSignal,
): Promise<unknown> {
  return requestJson<unknown>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/billing/portal`,
    {
      method: "POST",
      body: JSON.stringify({ return_url: returnUrl ?? null }),
      signal,
    },
  );
}

export async function listWorkspaceAuditLogs(
  workspaceId: string,
  limit = 50,
  signal?: AbortSignal,
): Promise<ApiSecurityAuditLogList> {
  return requestJson<ApiSecurityAuditLogList>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/audit-logs?limit=${encodeURIComponent(String(limit))}`,
    { method: "GET", signal },
  );
}

// ---------------------------------------------------------------------------
// Phase 11.5: Creator Style Blueprints & Editing Coach
// ---------------------------------------------------------------------------

export type StyleBlueprintStatus =
  "draft" | "queued" | "processing" | "ready" | "failed" | "archived";

export type StyleReferenceVideoStatus =
  "uploaded" | "queued" | "extracting" | "completed" | "failed" | "cleaned_up";

export type StyleCoachingStatus =
  "queued" | "processing" | "completed" | "failed" | "cancelled" | "retrying";

export type StyleActionStatus = "open" | "applied" | "dismissed";

export type StyleActionCategory =
  | "hook_delay"
  | "cut_rhythm"
  | "dead_air"
  | "speaking_pace"
  | "loudness"
  | "narrative_structure"
  | "caption_pacing"
  | "cta_placement";

export interface ApiStyleRangeSummary {
  min: number;
  median: number;
  max: number;
}

export interface ApiStyleReferenceVideo {
  id: string;
  workspace_id: string;
  blueprint_id: string;
  original_filename: string;
  storage_key: string | null;
  is_source_deleted: boolean;
  sha256: string;
  file_size_bytes: number;
  duration_ms: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  has_audio: boolean | null;
  status: StyleReferenceVideoStatus;
  extracted_metrics: Record<string, unknown>;
  error_code: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiStyleBlueprint {
  id: string;
  workspace_id: string;
  created_by_user_id: string;
  name: string;
  description: string | null;
  creator_label: string | null;
  status: StyleBlueprintStatus;
  inspiration_attestation_accepted: boolean;
  auto_delete_references_after_extract: boolean;
  reference_count: number;
  quantitative_profile: Record<string, unknown>;
  narrative_profile: Record<string, unknown>;
  generated_export_template_id: string | null;
  provider: string | null;
  model: string | null;
  prompt_version: string | null;
  schema_version: string | null;
  limitations_disclosure: string;
  validation_warnings: string[];
  error_code: string | null;
  references: ApiStyleReferenceVideo[];
  created_at: string;
  updated_at: string;
}

export interface ApiStyleBlueprintList {
  total: number;
  items: ApiStyleBlueprint[];
}

export interface ApiStyleBlueprintCreateRequest {
  name: string;
  description?: string | null;
  creator_label?: string | null;
  inspiration_attestation_accepted: boolean;
  auto_delete_references_after_extract?: boolean;
}

export interface ApiStyleBlueprintUpdateRequest {
  name?: string;
  description?: string | null;
  creator_label?: string | null;
  auto_delete_references_after_extract?: boolean;
  status?: StyleBlueprintStatus;
}

export interface ApiStyleExtractTriggerResponse {
  blueprint_id: string;
  status: StyleBlueprintStatus;
  arq_job_id: string | null;
  already_active: boolean;
}

export interface ApiGenerateTemplateFromBlueprintResponse {
  blueprint_id: string;
  export_template_id: string;
  name: string;
  aspect_ratio: string;
  audio_normalize: boolean;
}

export interface ApiStyleGapMetricItem {
  metric: string;
  label: string;
  actual: number | null;
  target_min: number | null;
  target_max: number | null;
  delta: number | null;
  severity: "on_target" | "minor_gap" | "major_gap";
  unit: string;
  note: string;
}

export interface ApiStyleCoachingAction {
  id: string;
  category: StyleActionCategory;
  priority: "high" | "medium" | "low";
  start_ms: number;
  end_ms: number;
  segment_ids: string[];
  observation: string;
  recommended_edit: string;
  expected_structural_effect: string;
  reference_target_summary: string;
  status: StyleActionStatus;
}

export interface ApiStyleCoachingReport {
  id: string;
  workspace_id: string;
  project_id: string;
  video_id: string;
  transcript_id: string;
  blueprint_id: string;
  created_by_user_id: string;
  status: StyleCoachingStatus;
  user_video_metrics: Record<string, unknown>;
  gap_analysis: ApiStyleGapMetricItem[];
  alignment_score: string | number | null;
  dimension_scores: Record<string, string | number>;
  timestamped_actions: ApiStyleCoachingAction[];
  phase_handoff_presets: Record<string, unknown>;
  generated_export_template_id: string | null;
  provider: string | null;
  model: string | null;
  prompt_version: string | null;
  schema_version: string | null;
  limitations_disclosure: string;
  validation_warnings: string[];
  error_code: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiStyleCoachingReportList {
  total: number;
  items: ApiStyleCoachingReport[];
}

export interface ApiStyleCoachingTriggerRequest {
  video_id: string;
  blueprint_id: string;
  use_heuristic_fallback?: boolean;
}

export interface ApiStyleCoachingTriggerResponse {
  report_id: string;
  job_id: string;
  arq_job_id: string | null;
  status: StyleCoachingStatus;
  already_active: boolean;
}

export interface ApiStyleUsageSummary {
  blueprint_id: string;
  total_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_estimated_cost_usd: string | number;
  records: Array<{
    id: string;
    stage: string;
    provider: string;
    model: string;
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: string | number;
    latency_ms: number;
    status: string;
    error_code: string | null;
    created_at: string;
  }>;
}

export async function listStyleBlueprints(signal?: AbortSignal): Promise<ApiStyleBlueprintList> {
  return requestJson<ApiStyleBlueprintList>("/api/v1/style-blueprints", {
    method: "GET",
    signal,
  });
}

export async function getStyleBlueprint(
  blueprintId: string,
  signal?: AbortSignal,
): Promise<ApiStyleBlueprint> {
  return requestJson<ApiStyleBlueprint>(
    `/api/v1/style-blueprints/${encodeURIComponent(blueprintId)}`,
    { method: "GET", signal },
  );
}

export async function createStyleBlueprint(
  payload: ApiStyleBlueprintCreateRequest,
  signal?: AbortSignal,
): Promise<ApiStyleBlueprint> {
  return requestJson<ApiStyleBlueprint>("/api/v1/style-blueprints", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export async function updateStyleBlueprint(
  blueprintId: string,
  payload: ApiStyleBlueprintUpdateRequest,
  signal?: AbortSignal,
): Promise<ApiStyleBlueprint> {
  return requestJson<ApiStyleBlueprint>(
    `/api/v1/style-blueprints/${encodeURIComponent(blueprintId)}`,
    { method: "PATCH", body: JSON.stringify(payload), signal },
  );
}

export async function deleteStyleBlueprint(
  blueprintId: string,
  signal?: AbortSignal,
): Promise<void> {
  const response = await apiFetch(`/api/v1/style-blueprints/${encodeURIComponent(blueprintId)}`, {
    method: "DELETE",
    signal,
  });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
}

export function uploadStyleReferenceVideo(
  blueprintId: string,
  file: File,
  options?: {
    onProgress?: (percent: number, loadedBytes: number, totalBytes: number) => void;
    signal?: AbortSignal;
  },
): Promise<ApiStyleReferenceVideo> {
  return new Promise<ApiStyleReferenceVideo>((resolve, reject) => {
    const url = `${getApiBaseUrl()}/api/v1/style-blueprints/${encodeURIComponent(blueprintId)}/references`;
    const xhr = new XMLHttpRequest();
    let settled = false;

    const cleanup = () => {
      options?.signal?.removeEventListener("abort", handleAbort);
    };

    const handleAbort = () => {
      if (settled) {
        return;
      }
      settled = true;
      xhr.abort();
      cleanup();
      const abortErr = new Error("Reference upload cancelled.");
      abortErr.name = "AbortError";
      reject(abortErr);
    };

    if (options?.signal?.aborted) {
      handleAbort();
      return;
    }
    options?.signal?.addEventListener("abort", handleAbort, { once: true });

    xhr.open("POST", url);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");
    xhr.setRequestHeader("X-Filename", file.name);
    const csrf = getApiCsrfToken();
    if (csrf) {
      xhr.setRequestHeader("X-CSRF-Token", csrf);
    }
    if (inMemoryWorkspaceId) {
      xhr.setRequestHeader("X-Workspace-Id", inMemoryWorkspaceId);
    }
    if (file.type) {
      xhr.setRequestHeader("Content-Type", file.type);
    }

    if (xhr.upload && typeof options?.onProgress === "function") {
      xhr.upload.onprogress = (event: ProgressEvent) => {
        const total = event.lengthComputable && event.total > 0 ? event.total : file.size;
        const percent = total > 0 ? Math.min(100, Math.round((event.loaded / total) * 100)) : 0;
        options.onProgress?.(percent, event.loaded, total);
      };
    }

    xhr.onload = () => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as ApiStyleReferenceVideo);
        } catch {
          reject(new ApiClientError("Invalid JSON from style reference upload.", xhr.status));
        }
        return;
      }
      reject(parseErrorPayload(xhr.responseText, xhr.status));
    };

    xhr.onerror = () => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      reject(new ApiClientError("Network error while uploading reference video.", null));
    };

    xhr.onabort = () => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      const abortErr = new Error("Reference upload aborted.");
      abortErr.name = "AbortError";
      reject(abortErr);
    };

    xhr.send(file);
  });
}

export async function deleteStyleReferenceVideo(
  blueprintId: string,
  referenceId: string,
  signal?: AbortSignal,
): Promise<void> {
  const response = await apiFetch(
    `/api/v1/style-blueprints/${encodeURIComponent(blueprintId)}/references/${encodeURIComponent(referenceId)}`,
    { method: "DELETE", signal },
  );
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw parseErrorPayload(text, response.status);
  }
}

export async function extractStyleBlueprint(
  blueprintId: string,
  options?: { use_heuristic_fallback?: boolean },
  signal?: AbortSignal,
): Promise<ApiStyleExtractTriggerResponse> {
  return requestJson<ApiStyleExtractTriggerResponse>(
    `/api/v1/style-blueprints/${encodeURIComponent(blueprintId)}/extract`,
    {
      method: "POST",
      body: JSON.stringify({ use_heuristic_fallback: options?.use_heuristic_fallback ?? false }),
      signal,
    },
  );
}

export async function generateTemplateFromBlueprint(
  blueprintId: string,
  signal?: AbortSignal,
): Promise<ApiGenerateTemplateFromBlueprintResponse> {
  return requestJson<ApiGenerateTemplateFromBlueprintResponse>(
    `/api/v1/style-blueprints/${encodeURIComponent(blueprintId)}/generate-export-template`,
    { method: "POST", signal },
  );
}

export async function getStyleBlueprintUsage(
  blueprintId: string,
  signal?: AbortSignal,
): Promise<ApiStyleUsageSummary> {
  return requestJson<ApiStyleUsageSummary>(
    `/api/v1/style-blueprints/${encodeURIComponent(blueprintId)}/usage`,
    { method: "GET", signal },
  );
}

export async function triggerStyleCoaching(
  projectId: string,
  payload: ApiStyleCoachingTriggerRequest,
  signal?: AbortSignal,
): Promise<ApiStyleCoachingTriggerResponse> {
  return requestJson<ApiStyleCoachingTriggerResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/style-coaching`,
    { method: "POST", body: JSON.stringify(payload), signal },
  );
}

export async function listProjectStyleCoaching(
  projectId: string,
  signal?: AbortSignal,
): Promise<ApiStyleCoachingReportList> {
  return requestJson<ApiStyleCoachingReportList>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/style-coaching`,
    { method: "GET", signal },
  );
}

export async function getStyleCoachingReport(
  reportId: string,
  signal?: AbortSignal,
): Promise<ApiStyleCoachingReport> {
  return requestJson<ApiStyleCoachingReport>(
    `/api/v1/style-coaching/${encodeURIComponent(reportId)}`,
    { method: "GET", signal },
  );
}

export async function updateStyleCoachingAction(
  reportId: string,
  actionId: string,
  status: StyleActionStatus,
  signal?: AbortSignal,
): Promise<ApiStyleCoachingReport> {
  return requestJson<ApiStyleCoachingReport>(
    `/api/v1/style-coaching/${encodeURIComponent(reportId)}/actions/${encodeURIComponent(actionId)}`,
    { method: "PATCH", body: JSON.stringify({ status }), signal },
  );
}

// ---------------------------------------------------------------------------
// Phase 12: Cost Control, Dead-Letter Queue, Deep Health & Feedback API
// ---------------------------------------------------------------------------

export interface ApiCostCategoryBreakdownItem {
  category: string;
  event_count: number;
  total_units: string;
  estimated_cost_usd: string;
}

export interface ApiCostPolicy {
  workspace_id: string;
  monthly_soft_cap_usd: string | null;
  monthly_hard_cap_usd: string | null;
  daily_hard_cap_usd: string | null;
  per_job_max_cost_usd: string | null;
  max_concurrent_jobs: number | null;
  enforce_hard_caps: boolean;
  alert_threshold_pct: number;
  updated_at: string | null;
}

export interface ApiCostPolicyUpdateRequest {
  monthly_soft_cap_usd?: string | number | null;
  monthly_hard_cap_usd?: string | number | null;
  daily_hard_cap_usd?: string | number | null;
  per_job_max_cost_usd?: string | number | null;
  max_concurrent_jobs?: number | null;
  enforce_hard_caps: boolean;
  alert_threshold_pct: number;
}

export interface ApiWorkspaceCostSummary {
  workspace_id: string;
  billing_period: string;
  monthly_total_usd: string;
  daily_total_usd: string;
  soft_cap_warning: boolean;
  policy: ApiCostPolicy;
  by_category: ApiCostCategoryBreakdownItem[];
}

export type DeadLetterJobStatus = "pending_review" | "replayed" | "discarded";

export interface ApiDeadLetterJob {
  id: string;
  workspace_id: string | null;
  project_id: string | null;
  processing_job_id: string | null;
  arq_job_id: string | null;
  task_name: string;
  payload_sanitized: Record<string, unknown>;
  error_code: string;
  error_message: string;
  attempts: number;
  max_attempts: number;
  status: DeadLetterJobStatus;
  correlation_id: string | null;
  first_failed_at: string;
  last_failed_at: string;
  replayed_at: string | null;
  discarded_at: string | null;
  resolution_note: string | null;
}

export interface ApiDeadLetterList {
  items: ApiDeadLetterJob[];
  total: number;
}

export type FeedbackCategory =
  "bug" | "feature_request" | "quality_issue" | "billing_question" | "other";
export type FeedbackSeverity = "low" | "medium" | "high" | "critical";
export type FeedbackStatus = "open" | "triaged" | "resolved" | "wont_fix";

export interface ApiFeedbackCreateRequest {
  category: FeedbackCategory;
  severity: FeedbackSeverity;
  title: string;
  description: string;
  project_id?: string | null;
  page_route?: string | null;
  browser_info?: string | null;
}

export interface ApiFeedbackItem {
  id: string;
  workspace_id: string | null;
  user_id: string | null;
  project_id: string | null;
  category: FeedbackCategory;
  severity: FeedbackSeverity;
  title: string;
  description: string;
  page_route: string | null;
  correlation_id: string | null;
  status: FeedbackStatus;
  triage_note: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiFeedbackList {
  items: ApiFeedbackItem[];
  total: number;
}

export interface ApiDeepHealthCheckItem {
  name: string;
  status: string;
  latency_ms: number | null;
  detail: string | null;
}

export interface ApiDeepHealthResponse {
  overall_status: string;
  env: string;
  version: string;
  checks: ApiDeepHealthCheckItem[];
  pending_dead_letter_jobs: number;
  active_worker_heartbeats: number;
}

export async function getWorkspaceCostSummary(
  workspaceId: string,
  billingPeriod?: string,
  signal?: AbortSignal,
): Promise<ApiWorkspaceCostSummary> {
  const qs = billingPeriod ? `?billing_period=${encodeURIComponent(billingPeriod)}` : "";
  return requestJson<ApiWorkspaceCostSummary>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/cost-summary${qs}`,
    { method: "GET", signal },
  );
}

export function getWorkspaceCostCsvExportUrl(workspaceId: string, billingPeriod?: string): string {
  const qs = billingPeriod ? `?billing_period=${encodeURIComponent(billingPeriod)}` : "";
  return `${getApiBaseUrl()}/api/v1/workspaces/${encodeURIComponent(workspaceId)}/cost-summary/export${qs}`;
}

export async function updateWorkspaceCostPolicy(
  workspaceId: string,
  payload: ApiCostPolicyUpdateRequest,
  signal?: AbortSignal,
): Promise<ApiCostPolicy> {
  return requestJson<ApiCostPolicy>(
    `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/cost-policy`,
    { method: "PUT", body: JSON.stringify(payload), signal },
  );
}

export async function getOpsDeepHealth(signal?: AbortSignal): Promise<ApiDeepHealthResponse> {
  return requestJson<ApiDeepHealthResponse>("/api/v1/ops/health/deep", { method: "GET", signal });
}

export async function listDeadLetterJobs(
  status?: DeadLetterJobStatus,
  signal?: AbortSignal,
): Promise<ApiDeadLetterList> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return requestJson<ApiDeadLetterList>(`/api/v1/ops/dead-letter-jobs${qs}`, {
    method: "GET",
    signal,
  });
}

export async function replayDeadLetterJob(
  dlqId: string,
  note?: string,
  signal?: AbortSignal,
): Promise<ApiDeadLetterJob> {
  return requestJson<ApiDeadLetterJob>(
    `/api/v1/ops/dead-letter-jobs/${encodeURIComponent(dlqId)}/replay`,
    { method: "POST", body: JSON.stringify({ note: note ?? null }), signal },
  );
}

export async function discardDeadLetterJob(
  dlqId: string,
  note?: string,
  signal?: AbortSignal,
): Promise<ApiDeadLetterJob> {
  return requestJson<ApiDeadLetterJob>(
    `/api/v1/ops/dead-letter-jobs/${encodeURIComponent(dlqId)}/discard`,
    { method: "POST", body: JSON.stringify({ note: note ?? null }), signal },
  );
}

export async function submitFeedback(
  payload: ApiFeedbackCreateRequest,
  signal?: AbortSignal,
): Promise<ApiFeedbackItem> {
  return requestJson<ApiFeedbackItem>("/api/v1/feedback", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export async function listOpsFeedback(
  status?: FeedbackStatus,
  signal?: AbortSignal,
): Promise<ApiFeedbackList> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return requestJson<ApiFeedbackList>(`/api/v1/ops/feedback${qs}`, { method: "GET", signal });
}

export async function triageFeedback(
  feedbackId: string,
  status: FeedbackStatus,
  triageNote?: string,
  signal?: AbortSignal,
): Promise<ApiFeedbackItem> {
  return requestJson<ApiFeedbackItem>(`/api/v1/ops/feedback/${encodeURIComponent(feedbackId)}`, {
    method: "PATCH",
    body: JSON.stringify({ status, triage_note: triageNote ?? null }),
    signal,
  });
}

export interface ApiPresignDirectUploadResponse {
  upload_id: string;
  video_id: string;
  upload_mode: "direct_r2_presigned";
  presigned_url: string;
  expires_at: string;
  required_headers: Record<string, string>;
}

export async function presignDirectUpload(
  projectId: string,
  payload: { filename: string; content_type?: string | null; file_size_bytes?: number | null },
  signal?: AbortSignal,
): Promise<ApiPresignDirectUploadResponse> {
  return requestJson<ApiPresignDirectUploadResponse>(
    `/api/v1/projects/${encodeURIComponent(projectId)}/uploads/presign-direct`,
    { method: "POST", body: JSON.stringify(payload), signal },
  );
}

export async function completeDirectUpload(
  uploadId: string,
  signal?: AbortSignal,
): Promise<{ upload_id: string; video_id: string; status: string }> {
  return requestJson<{ upload_id: string; video_id: string; status: string }>(
    `/api/v1/uploads/${encodeURIComponent(uploadId)}/complete-direct`,
    { method: "POST", signal },
  );
}
