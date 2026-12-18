# Content Intelligence Agent — System Architecture

## 1. High-Level Topology
```text
[Next.js Web App (apps/web)]
        │ HTTPS (REST / chunked upload / status polling)
        ▼
[FastAPI Backend (apps/api)] ────► [PostgreSQL (SQLAlchemy 2.0 async + Alembic)]
        │                                       ▲
        ├──► [StorageBackend: LocalStorage/S3]  │
        │                                       │
        └──► [Redis + ARQ Queue] ──► [ARQ Worker (apps/worker)]
                                         ├── FFmpeg / ffprobe (subprocesses)
                                         ├── TranscriptionProvider (faster-whisper)
                                         ├── LLMProvider (vendor-neutral adapters)
                                         └── Future: VisualContextExtractor (OpenCV)
```

---

## 2. Layer & Module Boundaries
Backend dependencies point strictly inward:
1. **`api/routes`**: HTTP request/response mapping, Pydantic v2 validation, auth checks, upload streaming. Never contains domain logic or direct FFmpeg/LLM calls.
2. **`services/pipeline`**: Orchestrates multi-stage jobs (ingest → probe/audio/thumbs → transcribe → analyze → filter → score clips → generate captions → export).
3. **`modules/*`**: Self-contained domain modules:
   - `ingestion`, `media`, `transcription`, `content_intelligence`, `content_filtering`, `clip_intelligence`, `caption_generation`, `editing`, `accounts`.
   - Communicate via typed Pydantic schemas/contracts only; no cross-module internal ORM imports.
4. **`adapters/*`**: Concrete implementations for storage, Redis/ARQ dispatch, FFmpeg runner, Whisper transcription, LLM providers, and future visual extractors.

---

## 3. Core Architectural Contracts

### A. `StorageBackend`
- Operations: `put_stream(key, async_byte_iter)`, `open_read(key)`, `get_local_path(key)` (or staged temp copy for object storage), `delete(key)`, `exists(key)`.
- Keys are **UUID-based** (`media/{project_uuid}/{asset_uuid}.ext`); original filenames are stored as metadata only, never used in filesystem paths.
- `LocalStorage` resolves paths strictly under `STORAGE_ROOT` (`Path.resolve().is_relative_to(STORAGE_ROOT)`).

### B. Background Job Architecture (`Redis + ARQ`)
- **Single queue system:** Redis + ARQ (`ADR-003`).
- **Job state machine:** `PENDING` → `VALIDATING` → `PROCESSING` → `COMPLETED` | `FAILED` | `CANCELLED`.
- **Progress tracking:** Each job updates `(stage, percent, message, updated_at)` in PostgreSQL (and optional Redis fast-read cache).
- **Reliability:**
  - Idempotent stage execution (re-running a retried stage cleans/replaces partial stage artifacts cleanly).
  - Bounded retries with backoff for transient failures (`max_tries` per job class).
  - Failed-job recovery endpoint/command to inspect failure reason and re-enqueue failed jobs cleanly.

### C. Video Processing & Upload Pipeline
1. **Streaming / chunked upload:** API streams upload chunks directly to `StorageBackend` in bounded buffers (never loads multi-GB videos into RAM).
2. **Validation gate:** Before enqueueing heavy processing:
   - Allowlist extension + MIME check.
   - Header **magic-byte verification**.
   - `ffprobe` container/codec/stream inspection.
   - Enforce configurable `MAX_UPLOAD_BYTES` and `MAX_VIDEO_DURATION_SECONDS`.
3. **FFmpeg execution:**
   - Invoked exclusively via argument lists (`asyncio.create_subprocess_exec`, never `shell=True`).
   - Explicit timeouts per operation (`ffprobe`, audio extract, thumbnail, trim/render).
   - `try/finally` workspace cleanup around every job + periodic orphan-temp sweeper.

### D. `TranscriptionProvider` & `LLMProvider`
- **`TranscriptionProvider`:** Returns normalized `list[TranscriptSegment]` (`start_ms`, `end_ms`, `text`, `speaker_id?`, `confidence?`). Targets local `faster-whisper` in Phase 5.
- **`LLMProvider`:** Vendor-neutral interface requiring:
  - Pydantic schema-validated structured outputs.
  - Explicit request timeout and bounded retries on transient/malformed responses.
  - Mandatory telemetry record per call: `provider`, `model_id`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, `latency_ms`.
  - No vendor lock-in: providers are evaluated in Phase 6 behind `LLMProvider`.
- **Mock Guard:** `MockLLMProvider` and `MockTranscriptionProvider` are restricted to `ENV=test` / explicit `ENV=development` opt-in. Startup in `ENV=production` raises a fatal configuration error if any mock provider is active.

---

## 4. `MediaContext` & Future Visual Intelligence Extension
Milestone 1 is **transcript-first**, while keeping visual analysis cleanly pluggable via `MediaContext`:
```text
MediaContext
├── media_asset_id: UUID
├── duration_ms: int
├── metadata: VideoMetadata (width, height, fps, aspect_ratio, audio_channels)
├── transcript_segments: list[TranscriptSegment]
└── visual_segments: list[VisualSegment]  # Optional in Milestone 1 (empty list)
```
When OpenCV / scene detection (`VisualContextExtractor`) is added post-Milestone 1:
- Runs as an optional media stage emitting `VisualSegment` records (`start_ms`, `end_ms`, `scene_change`, `speaker_bbox?`, `on_screen_text?`, `keyframe_key?`).
- Enriches `content_intelligence` (e.g., slide transitions), `clip_intelligence`, and `editing` (speaker-centered 9:16 smart crop) **without** altering ingestion, transcription, core DB schemas, or API boundaries.

---

## 5. Explainable Clip Intelligence Design
`clip_intelligence` evaluates candidate windows across **7 independent signals** (`0–100` integer scale each + rationale + `evidence_timestamps`):
1. `hook_strength`
2. `context_completeness`
3. `standalone_value`
4. `information_density`
5. `storytelling_quality`
6. `opening_and_ending_quality`
7. `duration_suitability`

The composite rank is a deterministic weighted summary of these 7 signals, exposed with full per-signal breakdowns so creators understand *why* a clip was recommended and can adjust start/end boundaries before export.
