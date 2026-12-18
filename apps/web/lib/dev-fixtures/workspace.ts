import type {
  ActivityEvent,
  ClipCandidate,
  ClipSignalKey,
  ContentInsight,
  JobEvent,
  MediaAsset,
  ProcessingJob,
  Project,
  TranscriptSegment,
  WorkspaceProfile,
  WorkspaceSettings,
} from "@/lib/types/domain";

export type DevFixtureSource = "dev-fixture";

export interface DevFixtureBanner {
  readonly source: DevFixtureSource;
  readonly label: string;
  readonly notice: string;
}

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_BANNER: DevFixtureBanner = {
  source: "dev-fixture",
  label: "Controlled Dev Fixture",
  notice:
    "Static local development fixture for UI verification only. Not live backend or AI output.",
};

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_WORKSPACE_PROFILE: WorkspaceProfile & {
  readonly source: DevFixtureSource;
} = {
  source: "dev-fixture",
  displayName: "Local Developer",
  roleLabel: "Creator Workspace",
  workspaceLabel: "Local Dev Workspace",
  isLocalDev: true,
};

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const CLIP_SIGNAL_METADATA: Record<
  ClipSignalKey,
  { readonly label: string; readonly description: string }
> = {
  hook_strength: {
    label: "Hook strength",
    description:
      "How clearly the opening lines establish stakes, curiosity, or a concrete takeaway.",
  },
  context_completeness: {
    label: "Context completeness",
    description:
      "Whether setup, qualifiers, and conclusions remain intact without mid-thought cuts.",
  },
  standalone_value: {
    label: "Standalone value",
    description: "Whether a viewer unfamiliar with the full recording can follow the core point.",
  },
  information_density: {
    label: "Information density",
    description: "Concentration of substantive examples, steps, or reasoning per second.",
  },
  storytelling_quality: {
    label: "Storytelling quality",
    description: "Cohesion of the narrative arc from premise through resolution.",
  },
  opening_and_ending_quality: {
    label: "Opening and ending quality",
    description: "Cleanliness of sentence boundaries at clip entry and exit timestamps.",
  },
  duration_suitability: {
    label: "Duration suitability",
    description: "Fit within target short-form pacing bounds without rushing or padding.",
  },
};

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_PROJECTS: ReadonlyArray<Project & { readonly source: DevFixtureSource }> =
  [
    {
      source: "dev-fixture",
      id: "proj-1",
      title: "Creator Workflow Walkthrough (Fixture)",
      description:
        "Controlled development fixture representing a long-form studio recording awaiting clip review.",
      createdAt: "2026-12-15T10:00:00.000Z",
      updatedAt: "2026-12-15T10:25:00.000Z",
      assetCount: 1,
      activeJobStatus: "COMPLETED",
    },
    {
      source: "dev-fixture",
      id: "proj-2",
      title: "Q4 Product Architecture Deep Dive (Fixture)",
      description:
        "Engineering walkthrough covering queue durability, local media probing, and deterministic scoring.",
      createdAt: "2026-12-14T15:10:00.000Z",
      updatedAt: "2026-12-14T16:02:00.000Z",
      assetCount: 1,
      activeJobStatus: "COMPLETED",
    },
    {
      source: "dev-fixture",
      id: "proj-3",
      title: "Podcast Episode 42: Creator Economics (Fixture)",
      description:
        "Multi-speaker studio interview currently undergoing transcription and topic segmentation.",
      createdAt: "2026-12-16T03:40:00.000Z",
      updatedAt: "2026-12-16T04:15:00.000Z",
      assetCount: 1,
      activeJobStatus: "PROCESSING",
    },
    {
      source: "dev-fixture",
      id: "proj-4",
      title: "Field Camera Raw Capture 09 (Fixture)",
      description:
        "Corrupted container upload fixture demonstrating failed validation and retry preview UX.",
      createdAt: "2026-12-15T18:20:00.000Z",
      updatedAt: "2026-12-15T18:23:00.000Z",
      assetCount: 1,
      activeJobStatus: "FAILED",
    },
  ];

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_MEDIA_ASSETS: ReadonlyArray<
  MediaAsset & { readonly source: DevFixtureSource }
> = [
  {
    source: "dev-fixture",
    id: "asset-proj-1",
    projectId: "proj-1",
    storageKey: "media/proj-1/studio-session-fixture.mp4",
    originalFilename: "studio-session-fixture.mp4",
    mimeType: "video/mp4",
    status: "ready",
    metadata: {
      width: 1920,
      height: 1080,
      fps: 30,
      aspectRatio: "16:9",
      audioChannels: 2,
      codec: "h264",
      audioCodec: "aac",
      bitrateKbps: 4800,
      durationMs: 420000,
      fileSizeBytes: 157286400,
    },
    createdAt: "2026-12-15T10:02:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "asset-proj-2",
    projectId: "proj-2",
    storageKey: "media/proj-2/architecture-deep-dive.mov",
    originalFilename: "architecture-deep-dive.mov",
    mimeType: "video/quicktime",
    status: "ready",
    metadata: {
      width: 2560,
      height: 1440,
      fps: 60,
      aspectRatio: "16:9",
      audioChannels: 2,
      codec: "hevc",
      audioCodec: "aac",
      bitrateKbps: 7200,
      durationMs: 540000,
      fileSizeBytes: 314572800,
    },
    createdAt: "2026-12-14T15:12:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "asset-proj-3",
    projectId: "proj-3",
    storageKey: "media/proj-3/podcast-ep42-master.mkv",
    originalFilename: "podcast-ep42-master.mkv",
    mimeType: "video/x-matroska",
    status: "validating",
    metadata: {
      width: 1920,
      height: 1080,
      fps: 24,
      aspectRatio: "16:9",
      audioChannels: 2,
      codec: "h264",
      audioCodec: "opus",
      bitrateKbps: 3600,
      durationMs: 960000,
      fileSizeBytes: 432013312,
    },
    createdAt: "2026-12-16T03:42:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "asset-proj-4",
    projectId: "proj-4",
    storageKey: "media/proj-4/field-capture-09.mp4",
    originalFilename: "field-capture-09.mp4",
    mimeType: "video/mp4",
    status: "failed",
    metadata: null,
    createdAt: "2026-12-15T18:21:00.000Z",
  },
];

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_VIDEOS = DEV_FIXTURE_MEDIA_ASSETS;

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_JOBS: ReadonlyArray<
  ProcessingJob & { readonly source: DevFixtureSource }
> = [
  {
    source: "dev-fixture",
    id: "job-proj-1",
    projectId: "proj-1",
    mediaAssetId: "asset-proj-1",
    status: "COMPLETED",
    stage: "score_clips",
    percent: 100,
    message: "Fixture pipeline stages complete",
    errorDetail: null,
    updatedAt: "2026-12-15T10:25:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "job-proj-2",
    projectId: "proj-2",
    mediaAssetId: "asset-proj-2",
    status: "COMPLETED",
    stage: "score_clips",
    percent: 100,
    message: "Analysis and 7-signal scoring complete",
    errorDetail: null,
    updatedAt: "2026-12-14T16:02:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "job-proj-3",
    projectId: "proj-3",
    mediaAssetId: "asset-proj-3",
    status: "PROCESSING",
    stage: "transcribe",
    percent: 62,
    message: "Generating timestamped transcript segments",
    errorDetail: null,
    updatedAt: "2026-12-16T04:15:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "job-proj-4",
    projectId: "proj-4",
    mediaAssetId: "asset-proj-4",
    status: "FAILED",
    stage: "probe",
    percent: 15,
    message: "Media container validation failed",
    errorDetail: "ffprobe error: moov atom not found in uploaded MP4 stream.",
    updatedAt: "2026-12-15T18:23:00.000Z",
  },
];

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_JOB_EVENTS: ReadonlyArray<
  JobEvent & { readonly source: DevFixtureSource }
> = [
  {
    source: "dev-fixture",
    id: "evt-101",
    jobId: "job-proj-1",
    projectId: "proj-1",
    stage: "uploaded",
    label: "Source Uploaded",
    detail: "Registered studio-session-fixture.mp4 (150.0 MB) in local object storage.",
    timestamp: "2026-12-15T10:02:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-102",
    jobId: "job-proj-1",
    projectId: "proj-1",
    stage: "queued",
    label: "Queued for Worker",
    detail: "Validated MP4 container headers and enqueued media pipeline job.",
    timestamp: "2026-12-15T10:03:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-103",
    jobId: "job-proj-1",
    projectId: "proj-1",
    stage: "processing",
    label: "Transcribed & Analyzed",
    detail: "Extracted audio track, generated transcript segments, and scored 3 clip candidates.",
    timestamp: "2026-12-15T10:18:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-104",
    jobId: "job-proj-1",
    projectId: "proj-1",
    stage: "completed",
    label: "Pipeline Completed",
    detail: "All 7 explainable clip signals persisted and ready for creator review.",
    timestamp: "2026-12-15T10:25:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-201",
    jobId: "job-proj-2",
    projectId: "proj-2",
    stage: "uploaded",
    label: "Source Uploaded",
    detail: "Registered architecture-deep-dive.mov (300.0 MB) in local object storage.",
    timestamp: "2026-12-14T15:12:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-202",
    jobId: "job-proj-2",
    projectId: "proj-2",
    stage: "queued",
    label: "Queued for Worker",
    detail: "Probed HEVC 1440p60 stream and dispatched transcription task.",
    timestamp: "2026-12-14T15:14:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-203",
    jobId: "job-proj-2",
    projectId: "proj-2",
    stage: "processing",
    label: "Analysis Complete",
    detail: "Identified 2 architectural topics, 3 key moments, and 2 clip candidates.",
    timestamp: "2026-12-14T15:52:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-204",
    jobId: "job-proj-2",
    projectId: "proj-2",
    stage: "completed",
    label: "Pipeline Completed",
    detail: "Analysis insights and clip candidates ready.",
    timestamp: "2026-12-14T16:02:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-301",
    jobId: "job-proj-3",
    projectId: "proj-3",
    stage: "uploaded",
    label: "Source Uploaded",
    detail: "Registered podcast-ep42-master.mkv (412.0 MB).",
    timestamp: "2026-12-16T03:42:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-302",
    jobId: "job-proj-3",
    projectId: "proj-3",
    stage: "queued",
    label: "Queued for Worker",
    detail: "Probed MKV stream (1080p24, Opus stereo) and queued transcription.",
    timestamp: "2026-12-16T03:45:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-303",
    jobId: "job-proj-3",
    projectId: "proj-3",
    stage: "processing",
    label: "Transcribing Audio",
    detail: "Transcription worker at 62% across 16-minute recording.",
    timestamp: "2026-12-16T04:15:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-401",
    jobId: "job-proj-4",
    projectId: "proj-4",
    stage: "uploaded",
    label: "Source Uploaded",
    detail: "Received field-capture-09.mp4 upload chunk manifest.",
    timestamp: "2026-12-15T18:21:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-402",
    jobId: "job-proj-4",
    projectId: "proj-4",
    stage: "queued",
    label: "Queued for Validation",
    detail: "Dispatched magic-byte and ffprobe inspection.",
    timestamp: "2026-12-15T18:22:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "evt-403",
    jobId: "job-proj-4",
    projectId: "proj-4",
    stage: "failed",
    label: "Probe Validation Failed",
    detail: "ffprobe error: moov atom not found in uploaded MP4 stream.",
    timestamp: "2026-12-15T18:23:00.000Z",
  },
];

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_ACTIVITY_EVENTS: ReadonlyArray<
  ActivityEvent & { readonly source: DevFixtureSource }
> = [
  {
    source: "dev-fixture",
    id: "act-1",
    projectId: "proj-3",
    projectTitle: "Podcast Episode 42: Creator Economics (Fixture)",
    type: "processing",
    message: "Transcription reached 62% on podcast-ep42-master.mkv.",
    timestamp: "2026-12-16T04:15:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "act-2",
    projectId: "proj-4",
    projectTitle: "Field Camera Raw Capture 09 (Fixture)",
    type: "error",
    message: "Validation failed: moov atom not found in field-capture-09.mp4.",
    timestamp: "2026-12-15T18:23:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "act-3",
    projectId: "proj-1",
    projectTitle: "Creator Workflow Walkthrough (Fixture)",
    type: "clip_review",
    message: "Scored 3 short-form clip candidates across 7 explainable dimensions.",
    timestamp: "2026-12-15T10:25:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "act-4",
    projectId: "proj-1",
    projectTitle: "Creator Workflow Walkthrough (Fixture)",
    type: "analysis",
    message: "Generated topic breakdown and 5 timestamped transcript segments.",
    timestamp: "2026-12-15T10:18:00.000Z",
  },
  {
    source: "dev-fixture",
    id: "act-5",
    projectId: "proj-2",
    projectTitle: "Q4 Product Architecture Deep Dive (Fixture)",
    type: "analysis",
    message: "Completed architectural summary and scored 2 clip candidates.",
    timestamp: "2026-12-14T16:02:00.000Z",
  },
];

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_TRANSCRIPT_SEGMENTS: ReadonlyArray<
  TranscriptSegment & { readonly source: DevFixtureSource }
> = [
  {
    source: "dev-fixture",
    id: "seg-001",
    startMs: 12000,
    endMs: 24500,
    text: "Most creators cut away right before explaining why the lighting setup actually matters.",
    speakerId: "speaker_1",
    confidence: 0.96,
  },
  {
    source: "dev-fixture",
    id: "seg-002",
    startMs: 24500,
    endMs: 46000,
    text: "When you place the key light at forty-five degrees, you separate the subject cleanly without flattening depth.",
    speakerId: "speaker_1",
    confidence: 0.94,
  },
  {
    source: "dev-fixture",
    id: "seg-003",
    startMs: 78000,
    endMs: 102000,
    text: "Next, lock your audio gain before touching exposure so your room tone stays predictable across takes.",
    speakerId: "speaker_1",
    confidence: 0.95,
  },
  {
    source: "dev-fixture",
    id: "seg-004",
    startMs: 102000,
    endMs: 124000,
    text: "A consistent minus-twelve dBFS voice floor prevents clipping when you lean in to emphasize a key takeaway.",
    speakerId: "speaker_1",
    confidence: 0.93,
  },
  {
    source: "dev-fixture",
    id: "seg-005",
    startMs: 185000,
    endMs: 221000,
    text: "Before exporting clips, review the transition sentence manually so viewers never lose the context behind your recommendation.",
    speakerId: "speaker_1",
    confidence: 0.97,
  },
];

const DEV_FIXTURE_PROJ2_TRANSCRIPT_SEGMENTS: ReadonlyArray<
  TranscriptSegment & { readonly source: DevFixtureSource }
> = [
  {
    source: "dev-fixture",
    id: "seg-201",
    startMs: 15000,
    endMs: 42000,
    text: "Every media job writes an immutable status checkpoint in Postgres before dispatching the worker payload.",
    speakerId: "speaker_1",
    confidence: 0.95,
  },
  {
    source: "dev-fixture",
    id: "seg-202",
    startMs: 42000,
    endMs: 74000,
    text: "That way, if a worker restarts mid-transcription, the UI immediately surfaces accurate recovery steps.",
    speakerId: "speaker_1",
    confidence: 0.94,
  },
  {
    source: "dev-fixture",
    id: "seg-203",
    startMs: 140000,
    endMs: 179000,
    text: "Instead of hiding clip scores behind a black box, we emit seven independent dimensions with exact timestamp evidence.",
    speakerId: "speaker_1",
    confidence: 0.96,
  },
];

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_TRANSCRIPTS_BY_PROJECT: Record<
  string,
  ReadonlyArray<TranscriptSegment & { readonly source: DevFixtureSource }>
> = {
  "proj-1": DEV_FIXTURE_TRANSCRIPT_SEGMENTS,
  "proj-2": DEV_FIXTURE_PROJ2_TRANSCRIPT_SEGMENTS,
};

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_CONTENT_INSIGHTS: ReadonlyArray<
  ContentInsight & { readonly source: DevFixtureSource }
> = [
  {
    source: "dev-fixture",
    id: "insight-proj-1",
    projectId: "proj-1",
    mediaAssetId: "asset-proj-1",
    summary:
      "A practical studio production walkthrough demonstrating three repeatable habits: 45-degree key lighting for depth, disciplined -12 dBFS audio staging before camera exposure tweaks, and context-preserving edit boundary review.",
    topics: [
      {
        id: "topic-1",
        title: "45-Degree Key Lighting Geometry",
        summary:
          "Explains why placing the primary key light off-axis creates facial dimension and prevents flat studio footage.",
        startMs: 12000,
        endMs: 46000,
        subtopics: ["Key light angle", "Subject separation", "Shadow contrast"],
      },
      {
        id: "topic-2",
        title: "Pre-Take Audio Gain Staging",
        summary:
          "Covers locking microphone gain at -12 dBFS before adjusting camera exposure so vocal peaks never distort.",
        startMs: 78000,
        endMs: 124000,
        subtopics: ["Room tone", "Headroom", "Clip prevention"],
      },
      {
        id: "topic-3",
        title: "Context-Safe Clip Boundary Review",
        summary:
          "Demonstrates checking entry and exit sentences manually before publishing short-form cuts.",
        startMs: 185000,
        endMs: 221000,
        subtopics: ["Sentence boundaries", "Viewer context", "Manual review"],
      },
    ],
    keyMoments: [
      {
        id: "km-1",
        title: "Why creators lose depth with flat front lighting",
        description: "Opens the lighting demonstration by contrasting common mistakes.",
        timestampMs: 12000,
        category: "insight",
      },
      {
        id: "km-2",
        title: "45-degree key light placement rule",
        description: "Concrete setup adjustment that separates subject from background.",
        timestampMs: 24500,
        category: "demonstration",
      },
      {
        id: "km-3",
        title: "Target -12 dBFS vocal headroom benchmark",
        description: "Practical threshold for clean studio speech during animated takes.",
        timestampMs: 102000,
        category: "takeaway",
      },
      {
        id: "km-4",
        title: "Transition sentence preservation check",
        description: "Turning point emphasizing manual verification of clip endings.",
        timestampMs: 185000,
        category: "turning_point",
      },
    ],
    unnecessarySections: [
      {
        id: "unnec-1",
        label: "Repeated tripod height recap",
        startMs: 52000,
        endMs: 71000,
        reason:
          "Restates the tripod adjustment steps already covered during the initial desk setup.",
        contextPreservationNote:
          "Removing this span may drop the brief mention of lens-to-chair distance (1.2 meters), so verify whether viewers need that measurement for framing.",
        severity: "low",
      },
      {
        id: "unnec-2",
        label: "Extended SD card formatting tangent",
        startMs: 136000,
        endMs: 168000,
        reason:
          "Side anecdote about an older camera body menu that diverges from the audio-staging workflow.",
        contextPreservationNote:
          "Contains the caveat about matching 48 kHz audio sample rates across dual recorders; preserve that reminder if exporting a full technical checklist.",
        severity: "medium",
      },
    ],
  },
  {
    source: "dev-fixture",
    id: "insight-proj-2",
    projectId: "proj-2",
    mediaAssetId: "asset-proj-2",
    summary:
      "Architecture review detailing idempotent job state persistence in Postgres and transparent 7-signal clip evaluation for creator trust.",
    topics: [
      {
        id: "topic-201",
        title: "Durable Job State Checkpoints",
        summary: "Shows how persisting stage transitions in Postgres enables safe worker restarts.",
        startMs: 15000,
        endMs: 74000,
        subtopics: ["Idempotency", "Postgres checkpoints", "Worker recovery"],
      },
      {
        id: "topic-202",
        title: "Explainable 7-Dimension Clip Scoring",
        summary:
          "Breaks down why transparent signal scores and evidence timestamps replace black-box virality claims.",
        startMs: 140000,
        endMs: 179000,
        subtopics: ["Signal transparency", "Timestamp evidence", "Creator control"],
      },
    ],
    keyMoments: [
      {
        id: "km-201",
        title: "Checkpointing before worker dispatch",
        description: "Core reliability pattern preventing orphaned processing jobs.",
        timestampMs: 15000,
        category: "insight",
      },
      {
        id: "km-202",
        title: "Seven independent clip scoring signals",
        description: "Explains rationale and evidence timestamp requirements.",
        timestampMs: 140000,
        category: "takeaway",
      },
    ],
    unnecessarySections: [
      {
        id: "unnec-201",
        label: "Local port-forwarding troubleshooting aside",
        startMs: 88000,
        endMs: 118000,
        reason:
          "Walks through a developer-specific terminal port conflict unrelated to pipeline architecture.",
        contextPreservationNote:
          "Mentions the default Redis port assumption (6379); keep a brief caption note if sharing with onboarding engineers.",
        severity: "low",
      },
    ],
  },
];

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_CLIP_CANDIDATES: ReadonlyArray<
  ClipCandidate & { readonly source: DevFixtureSource }
> = [
  {
    source: "dev-fixture",
    id: "clip-proj-1-01",
    projectId: "proj-1",
    mediaAssetId: "asset-proj-1",
    title: "Lock Audio Gain Before Touching Camera Exposure",
    startMs: 78000,
    endMs: 124000,
    compositeScore: 88,
    transcriptExcerpt:
      "Next, lock your audio gain before touching exposure so your room tone stays predictable across takes. A consistent minus-twelve dBFS voice floor prevents clipping when you lean in to emphasize a key takeaway.",
    rationale:
      "Combines an immediately actionable sequence rule with a concrete -12 dBFS target and clear cause-and-effect payoff.",
    potentialWeaknesses: [
      "Assumes the viewer already has a dedicated audio meter visible on their recorder.",
      "Transitions from the word 'Next,' which works best with a brief on-screen title card.",
    ],
    approvalStatus: "approved",
    signals: {
      hook_strength: {
        signal: "hook_strength",
        score: 89,
        rationale:
          "Presents a clear order-of-operations rule that challenges how many solo creators set up gear.",
        evidenceTimestampsMs: [78000, 84500],
      },
      context_completeness: {
        signal: "context_completeness",
        score: 90,
        rationale:
          "Covers both the setup action and the technical reason (-12 dBFS headroom) in one unbroken segment.",
        evidenceTimestampsMs: [78000, 102000, 121000],
      },
      standalone_value: {
        signal: "standalone_value",
        score: 91,
        rationale:
          "Provides a specific numeric gain target creators can apply immediately in any studio.",
        evidenceTimestampsMs: [102000, 118000],
      },
      information_density: {
        signal: "information_density",
        score: 87,
        rationale:
          "Delivers two concrete audio engineering principles in 46 seconds with zero filler.",
        evidenceTimestampsMs: [82000, 105000],
      },
      storytelling_quality: {
        signal: "storytelling_quality",
        score: 85,
        rationale: "Builds cleanly from workflow habit to preventing mid-take distortion.",
        evidenceTimestampsMs: [78000, 112000],
      },
      opening_and_ending_quality: {
        signal: "opening_and_ending_quality",
        score: 86,
        rationale: "Ends on a decisive takeaway phrase; minor opening 'Next' connective word.",
        evidenceTimestampsMs: [78000, 124000],
      },
      duration_suitability: {
        signal: "duration_suitability",
        score: 88,
        rationale: "46-second runtime fits standard 30–60s instructional short-form pacing.",
        evidenceTimestampsMs: [78000, 124000],
      },
    },
  },
  {
    source: "dev-fixture",
    id: "clip-proj-1-02",
    projectId: "proj-1",
    mediaAssetId: "asset-proj-1",
    title: "Why 45-Degree Key Lighting Preserves Depth",
    startMs: 12000,
    endMs: 46000,
    compositeScore: 84,
    transcriptExcerpt:
      "Most creators cut away right before explaining why the lighting setup actually matters. When you place the key light at forty-five degrees, you separate the subject cleanly without flattening depth.",
    rationale:
      "Opens cleanly on a relatable framing mistake and resolves with a memorable geometric rule.",
    potentialWeaknesses: ["Does not specify diffusion distance for small-room setups."],
    approvalStatus: "pending",
    signals: {
      hook_strength: {
        signal: "hook_strength",
        score: 86,
        rationale:
          "Opens with a direct creator-relatable observation challenging a common editing habit.",
        evidenceTimestampsMs: [12000, 15200],
      },
      context_completeness: {
        signal: "context_completeness",
        score: 88,
        rationale:
          "Preserves both the setup premise and the concrete 45-degree placement explanation without mid-thought truncation.",
        evidenceTimestampsMs: [12000, 24500, 44800],
      },
      standalone_value: {
        signal: "standalone_value",
        score: 85,
        rationale:
          "Delivers an actionable lighting principle understandable without watching earlier segments.",
        evidenceTimestampsMs: [24500, 38000],
      },
      information_density: {
        signal: "information_density",
        score: 82,
        rationale:
          "Maintains clear instructional pacing with minimal repetition across the 34-second window.",
        evidenceTimestampsMs: [18400, 31200],
      },
      storytelling_quality: {
        signal: "storytelling_quality",
        score: 80,
        rationale:
          "Follows a concise problem-to-solution arc from common mistake to visual outcome.",
        evidenceTimestampsMs: [12000, 26000, 45000],
      },
      opening_and_ending_quality: {
        signal: "opening_and_ending_quality",
        score: 84,
        rationale:
          "Starts cleanly on a sentence boundary and resolves on a complete concluding statement.",
        evidenceTimestampsMs: [12000, 46000],
      },
      duration_suitability: {
        signal: "duration_suitability",
        score: 83,
        rationale:
          "34-second duration fits standard short-form vertical pacing without rushing the explanation.",
        evidenceTimestampsMs: [12000, 46000],
      },
    },
  },
  {
    source: "dev-fixture",
    id: "clip-proj-1-03",
    projectId: "proj-1",
    mediaAssetId: "asset-proj-1",
    title: "Manual Transition Sentence Check Before Export",
    startMs: 185000,
    endMs: 221000,
    compositeScore: 76,
    transcriptExcerpt:
      "Before exporting clips, review the transition sentence manually so viewers never lose the context behind your recommendation.",
    rationale:
      "Strong editorial reminder about context preservation, though slightly less specific than the lighting and audio clips.",
    potentialWeaknesses: [
      "Relies on the creator showing a timeline review example for full visual impact.",
      "Lower hook tension compared to the top two candidates.",
    ],
    approvalStatus: "pending",
    signals: {
      hook_strength: {
        signal: "hook_strength",
        score: 72,
        rationale: "Direct checklist reminder, though understated as an opening hook.",
        evidenceTimestampsMs: [185000, 190000],
      },
      context_completeness: {
        signal: "context_completeness",
        score: 80,
        rationale:
          "Explains both the manual check action and why it protects viewer comprehension.",
        evidenceTimestampsMs: [185000, 206000],
      },
      standalone_value: {
        signal: "standalone_value",
        score: 78,
        rationale: "Helpful reminder for editors reviewing automated clip boundaries.",
        evidenceTimestampsMs: [192000, 215000],
      },
      information_density: {
        signal: "information_density",
        score: 74,
        rationale: "Single core point stretched across 36 seconds with reflective pacing.",
        evidenceTimestampsMs: [198000, 210000],
      },
      storytelling_quality: {
        signal: "storytelling_quality",
        score: 75,
        rationale: "Clean advice-and-reason structure without external narrative examples.",
        evidenceTimestampsMs: [185000, 218000],
      },
      opening_and_ending_quality: {
        signal: "opening_and_ending_quality",
        score: 77,
        rationale: "Clean opening clause and natural vocal cadence at the ending boundary.",
        evidenceTimestampsMs: [185000, 221000],
      },
      duration_suitability: {
        signal: "duration_suitability",
        score: 76,
        rationale: "36 seconds is viable, though tightening the final pause could raise pacing.",
        evidenceTimestampsMs: [185000, 221000],
      },
    },
  },
  {
    source: "dev-fixture",
    id: "clip-proj-2-01",
    projectId: "proj-2",
    mediaAssetId: "asset-proj-2",
    title: "Why Explainable Clip Signals Beat Black-Box Scores",
    startMs: 140000,
    endMs: 179000,
    compositeScore: 82,
    transcriptExcerpt:
      "Instead of hiding clip scores behind a black box, we emit seven independent dimensions with exact timestamp evidence.",
    rationale:
      "Articulates the core product philosophy clearly with concrete timestamp-evidence framing.",
    potentialWeaknesses: ["Audience is primarily technical builders and product-minded creators."],
    approvalStatus: "pending",
    signals: {
      hook_strength: {
        signal: "hook_strength",
        score: 84,
        rationale: "Contrasts black-box scoring directly against transparent timestamp evidence.",
        evidenceTimestampsMs: [140000, 146000],
      },
      context_completeness: {
        signal: "context_completeness",
        score: 83,
        rationale: "Completes the architectural motivation and product benefit cleanly.",
        evidenceTimestampsMs: [140000, 165000],
      },
      standalone_value: {
        signal: "standalone_value",
        score: 80,
        rationale: "Clear thesis even without watching the earlier Postgres checkpoint section.",
        evidenceTimestampsMs: [148000, 174000],
      },
      information_density: {
        signal: "information_density",
        score: 81,
        rationale: "Packs design rationale and user trust criteria into 39 seconds.",
        evidenceTimestampsMs: [152000, 170000],
      },
      storytelling_quality: {
        signal: "storytelling_quality",
        score: 82,
        rationale: "Strong contrast arc between opaque heuristics and inspectable signals.",
        evidenceTimestampsMs: [140000, 176000],
      },
      opening_and_ending_quality: {
        signal: "opening_and_ending_quality",
        score: 83,
        rationale:
          "Starts on a clear contrast clause and finishes cleanly on 'timestamp evidence'.",
        evidenceTimestampsMs: [140000, 179000],
      },
      duration_suitability: {
        signal: "duration_suitability",
        score: 81,
        rationale: "39-second duration aligns well with technical explainer clips.",
        evidenceTimestampsMs: [140000, 179000],
      },
    },
  },
  {
    source: "dev-fixture",
    id: "clip-proj-2-02",
    projectId: "proj-2",
    mediaAssetId: "asset-proj-2",
    title: "Idempotent Postgres Checkpoints for Media Workers",
    startMs: 15000,
    endMs: 74000,
    compositeScore: 74,
    transcriptExcerpt:
      "Every media job writes an immutable status checkpoint in Postgres before dispatching the worker payload. That way, if a worker restarts mid-transcription, the UI immediately surfaces accurate recovery steps.",
    rationale: "Solid engineering reliability explanation covering job recovery semantics.",
    potentialWeaknesses: [
      "59-second length approaches the upper bound for casual short-form feeds.",
      "Includes internal architecture terminology ('Postgres', 'worker payload').",
    ],
    approvalStatus: "pending",
    signals: {
      hook_strength: {
        signal: "hook_strength",
        score: 73,
        rationale: "Clear technical statement, though less punchy than a contrasting hook.",
        evidenceTimestampsMs: [15000, 22000],
      },
      context_completeness: {
        signal: "context_completeness",
        score: 79,
        rationale: "Explains both the write-ahead checkpoint and the UI recovery benefit.",
        evidenceTimestampsMs: [15000, 42000, 70000],
      },
      standalone_value: {
        signal: "standalone_value",
        score: 75,
        rationale: "Self-contained backend resilience takeaway for engineering viewers.",
        evidenceTimestampsMs: [35000, 62000],
      },
      information_density: {
        signal: "information_density",
        score: 74,
        rationale: "Steady technical pacing across 59 seconds.",
        evidenceTimestampsMs: [28000, 54000],
      },
      storytelling_quality: {
        signal: "storytelling_quality",
        score: 73,
        rationale: "Cause-and-recovery narrative is logical and easy to follow.",
        evidenceTimestampsMs: [15000, 48000],
      },
      opening_and_ending_quality: {
        signal: "opening_and_ending_quality",
        score: 76,
        rationale: "Clean start and finish aligned with transcript segment boundaries.",
        evidenceTimestampsMs: [15000, 74000],
      },
      duration_suitability: {
        signal: "duration_suitability",
        score: 68,
        rationale: "At 59 seconds, trimming the middle pause could sharpen delivery.",
        evidenceTimestampsMs: [15000, 74000],
      },
    },
  },
];

/**
 * @internal DEV FIXTURE ONLY — never disguise as live API data.
 */
export const DEV_FIXTURE_DEFAULT_SETTINGS: WorkspaceSettings & {
  readonly source: DevFixtureSource;
} = {
  source: "dev-fixture",
  defaultAspectRatio: "9:16",
  targetClipMinSec: 25,
  targetClipMaxSec: 60,
  subtitleStyle: "clean_sans",
  subtitlePosition: "bottom",
  includeSpeakerLabels: true,
};
