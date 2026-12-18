export type JobStatus =
  "PENDING" | "VALIDATING" | "PROCESSING" | "COMPLETED" | "FAILED" | "CANCELLED";

export type ProcessingStage =
  | "ingest"
  | "probe"
  | "audio"
  | "thumbnails"
  | "transcribe"
  | "analyze"
  | "filter"
  | "score_clips"
  | "captions"
  | "export";

export type MediaAssetStatus = "pending" | "validating" | "ready" | "failed";

export type PreviewState = "populated" | "loading" | "empty" | "error";

export interface Project {
  id: string;
  title: string;
  description: string;
  createdAt: string;
  updatedAt: string;
  assetCount: number;
  activeJobStatus?: JobStatus;
}

export interface VideoMetadata {
  width: number;
  height: number;
  fps: number;
  aspectRatio: string;
  audioChannels: number;
  codec: string;
  audioCodec: string;
  bitrateKbps: number;
  durationMs: number;
  fileSizeBytes: number;
}

export interface MediaAsset {
  id: string;
  projectId: string;
  storageKey: string;
  originalFilename: string;
  mimeType: string;
  status: MediaAssetStatus;
  metadata: VideoMetadata | null;
  createdAt: string;
}

export type VideoItem = MediaAsset;

export interface ProcessingJob {
  id: string;
  projectId: string;
  mediaAssetId: string;
  status: JobStatus;
  stage: ProcessingStage;
  percent: number;
  message: string | null;
  errorDetail: string | null;
  updatedAt: string;
}

export interface TranscriptSegment {
  id: string;
  startMs: number;
  endMs: number;
  text: string;
  speakerId: string | null;
  confidence: number | null;
}

export interface VisualSegment {
  startMs: number;
  endMs: number;
  sceneChange: boolean;
  speakerBbox?: [number, number, number, number] | null;
  onScreenText?: string | null;
  keyframeKey?: string | null;
}

export interface MediaContext {
  mediaAssetId: string;
  durationMs: number;
  metadata: VideoMetadata;
  transcriptSegments: TranscriptSegment[];
  visualSegments: VisualSegment[];
}

export interface TopicItem {
  id: string;
  title: string;
  summary: string;
  startMs: number;
  endMs: number;
  subtopics: string[];
}

export type KeyMomentCategory = "insight" | "turning_point" | "demonstration" | "takeaway";

export interface KeyMoment {
  id: string;
  title: string;
  description: string;
  timestampMs: number;
  category: KeyMomentCategory;
}

export interface UnnecessarySection {
  id: string;
  label: string;
  startMs: number;
  endMs: number;
  reason: string;
  contextPreservationNote: string;
  severity: "low" | "medium";
}

export interface ContentInsight {
  id: string;
  projectId: string;
  mediaAssetId: string;
  summary: string;
  topics: TopicItem[];
  keyMoments: KeyMoment[];
  unnecessarySections: UnnecessarySection[];
}

export type ClipSignalKey =
  | "hook_strength"
  | "context_completeness"
  | "standalone_value"
  | "information_density"
  | "storytelling_quality"
  | "opening_and_ending_quality"
  | "duration_suitability";

export const CLIP_SIGNAL_KEYS: readonly ClipSignalKey[] = [
  "hook_strength",
  "context_completeness",
  "standalone_value",
  "information_density",
  "storytelling_quality",
  "opening_and_ending_quality",
  "duration_suitability",
] as const;

export interface ClipSignalBreakdown {
  signal: ClipSignalKey;
  score: number;
  rationale: string;
  evidenceTimestampsMs: number[];
}

export type ClipApprovalStatus = "pending" | "approved" | "rejected";

export interface ClipCandidate {
  id: string;
  projectId: string;
  mediaAssetId: string;
  title: string;
  startMs: number;
  endMs: number;
  compositeScore: number;
  transcriptExcerpt: string;
  rationale: string;
  potentialWeaknesses: string[];
  signals: Record<ClipSignalKey, ClipSignalBreakdown>;
  approvalStatus: ClipApprovalStatus;
}

export type PipelineStepStage = "uploaded" | "queued" | "processing" | "completed" | "failed";

export interface JobEvent {
  id: string;
  jobId: string;
  projectId: string;
  stage: PipelineStepStage;
  label: string;
  detail: string;
  timestamp: string;
}

export type ActivityEventType = "upload" | "processing" | "analysis" | "clip_review" | "error";

export interface ActivityEvent {
  id: string;
  projectId: string;
  projectTitle: string;
  type: ActivityEventType;
  message: string;
  timestamp: string;
}

export type AspectRatioOption = "9:16" | "16:9" | "1:1";
export type SubtitleStylePreset = "clean_sans" | "bold_creator" | "minimal_caption";
export type SubtitlePosition = "bottom" | "middle";

export interface WorkspaceSettings {
  defaultAspectRatio: AspectRatioOption;
  targetClipMinSec: number;
  targetClipMaxSec: number;
  subtitleStyle: SubtitleStylePreset;
  subtitlePosition: SubtitlePosition;
  includeSpeakerLabels: boolean;
}

export interface WorkspaceProfile {
  displayName: string;
  roleLabel: string;
  workspaceLabel: string;
  isLocalDev: boolean;
}
