# Phase 4 Implementation Plan — Media Processing Engine & Audio Pipeline

**Scope:** Phase 4 builds the production-oriented FFmpeg/FFprobe media processing core for `apps/worker/`: hardened subprocess execution, container/stream validation, disk-space preflight checks, 16 kHz mono WAV audio extraction (for Phase 5 `faster-whisper`), temp workspace lifecycle & orphan cleanup, a 7-stage idempotent pipeline orchestrator, and future visual-context extension hooks (`MediaContext`, `VisualSegment`, `VisualContextExtractor`). Phase 4 does **not** run Whisper transcription, LLM inference, OpenCV frame analysis, or vertical 9:16 video rendering.

---

## 1. Architecture & Safety Rules (Section 4.1)

All worker media code lives under `apps/worker/app/media/` and obeys the architecture & security invariants from `AGENTS.md` and `docs/ARCHITECTURE.md`:

- **Safe Subprocess Execution (`runner.py`):**
  - Exclusively uses `asyncio.create_subprocess_exec(*cmd, stdout=PIPE, stderr=PIPE)` (`shell=False` always—never `shell=True`).
  - Hard per-command timeout via `asyncio.wait_for(...)`; on `TimeoutError`, terminates/kills the subprocess (`proc.kill()` + `await proc.wait()`) and raises retryable `MediaProcessingError`.
  - Truncates `stderr` diagnostics safely before attaching to error messages/logs so large FFmpeg outputs never flood JSON logs or expose host details.
- **Typed Error Taxonomy (`errors.py`):**
  - Unified `MediaProcessingError(code, message, retryable=False, stage=None)` plus backward-compatible alias/subclass support for `FFprobeError`.
  - Terminal (non-retryable) codes: `invalid_storage_key`, `missing_source_file`, `corrupt_media`, `missing_video_stream`, `invalid_duration`, `invalid_dimensions`, `unsupported_codec`, `duration_exceeded`, `insufficient_disk_space`.
  - Retryable codes: `ffprobe_exec_failed`, `ffprobe_timeout`, `ffmpeg_exec_failed`, `ffmpeg_timeout`, `storage_io_error`.
- **Source Immutability & Path Confinement:**
  - Every `storage_key` passes traversal validation (rejecting `..`, leading `/`, `\`, null bytes `\x00`, drive letters, disallowed extensions) and `Path.resolve().is_relative_to(storage_root.resolve())`.
  - Source video bytes in storage are copied read-only into an isolated per-job temp directory before processing; original uploaded media is never overwritten or modified.

---

## 2. Media Processing Modules (Sections 4.2 – 4.4)

### A. Error Taxonomy (`apps/worker/app/media/errors.py`)
- `MediaErrorCode` constants / string codes categorizing validation, container, execution, disk, and IO failures.
- `MediaProcessingError(Exception)` carrying `code: str`, `message: str`, `retryable: bool`, `stage: str | None`.

### B. Safe Subprocess Runner & Disk Preflight (`apps/worker/app/media/runner.py`)
- `CommandResult(returncode, stdout, stderr, elapsed_ms)`.
- `ensure_sufficient_disk_space(target_path, min_free_bytes)`: Uses `shutil.disk_usage(...)` preflight guard before staging/transcoding large videos; raises `MediaProcessingError("insufficient_disk_space", ..., retryable=True)` when free disk falls below configurable safety floor.
- `run_media_command(argv, *, timeout_seconds, exec_error_code, timeout_error_code, stage)`: Async subprocess executor with hard timeout kill+wait and `OSError` translation.

### C. Container & Stream Validator (`apps/worker/app/media/validator.py`)
- Builds on existing `apps/worker/app/media/ffprobe.py` (`ExtractedVideoMetadata`, `parse_ffprobe_output`, `run_ffprobe`).
- `MediaValidationPolicy(min_duration_ms=100, max_duration_seconds=7200, require_video_stream=True, require_audio_stream=False, allowed_video_codecs=None)`.
- `validate_extracted_metadata(meta, policy) -> StreamValidationResult`: Validates bounds, codec allowlists (when configured), and emits deterministic warnings (e.g., silent video / missing audio track) without discarding silent recordings unless `require_audio_stream=True`.

### D. Audio Extractor for Phase 5 Transcription (`apps/worker/app/media/audio.py`)
- `AudioExtractionConfig(sample_rate_hz=16000, channels=1, codec="pcm_s16le", timeout_seconds=120.0)`.
- `AudioExtractionResult(produced: bool, local_path: Path | None, storage_key: str | None, file_size_bytes: int, sha256: str | None, duration_ms: int | None, reason: str | None)`.
- `build_audio_extract_command(source_path, output_path, config)`: Generates explicit FFmpeg argv:
  `["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(source_path), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(output_path)]`.
- `extract_audio_track(source_path, output_path, metadata, config)`:
  - Skips cleanly with `AudioExtractionResult(produced=False, reason="no_audio_stream")` if `metadata.has_audio` is `False`.
  - Executes FFmpeg safely, verifies non-empty WAV output, and computes SHA256 digest + byte size for immutable `VideoAsset(asset_kind="audio")` registration.
- `generate_audio_storage_key(project_id, video_id) -> str`: Canonical key `videos/{project_id}/{video_id}/audio.wav`.

### E. Temp Workspace & Orphan Sweeper (`apps/worker/app/media/workspace.py`)
- `TempMediaWorkspace`: Context manager (`with TempMediaWorkspace(...)` / async-safe path allocation) creating a unique per-job directory `cia_media_{video_id}_{short_uuid}` under configurable `temp_root` (default OS temp dir), providing `source_dir` & `artifacts_dir`, and guaranteeing `shutil.rmtree(self.root, ignore_errors=True)` in `close()` / `__exit__` even on exception or cancellation.
- `sweep_stale_workspaces(temp_root, max_age_seconds=3600, prefix="cia_media_") -> int`: Removes abandoned temp directories older than `max_age_seconds` cleanly on worker startup or maintenance runs.

### F. Future Visual Intelligence Extension Hooks (`apps/worker/app/media/visual_hooks.py`)
- Implements the Phase 4 extension seam defined in `docs/ARCHITECTURE.md` Section 4 without importing OpenCV or ML dependencies:
  - `BoundingBox(x, y, width, height)`
  - `VisualSegment(start_ms, end_ms, scene_change=False, speaker_bbox=None, on_screen_text=None, keyframe_key=None)`
  - `MediaContext(media_asset_id, duration_ms, metadata, transcript_segments, visual_segments)`
  - `VisualContextExtractor(Protocol)`: `async def extract(self, source_path: Path, metadata: ExtractedVideoMetadata) -> list[VisualSegment]`
  - `NoOpVisualContextExtractor`: Default Milestone 1 implementation returning `[]`.

### G. 7-Stage Idempotent Media Pipeline Orchestrator (`apps/worker/app/media/pipeline.py`)
Ordered pipeline stages with deterministic progress checkpoints (`StageProgressCallback` / `MediaPipelineEvent`):
1. **`validating_source` (10%)** — Validate `storage_key` confinement, inspect source existence, run `ensure_sufficient_disk_space`.
2. **`staging_media` (20%)** — Stage immutable source video into `TempMediaWorkspace`.
3. **`probing_metadata` (35%)** — Execute `ffprobe` (`timeout=ffprobe_timeout_seconds`) and `validate_extracted_metadata`.
4. **`extracting_audio` (55%)** — Extract mono 16 kHz PCM WAV via `extract_audio_track` when `metadata.has_audio=True`.
5. **`publishing_assets` (75%)** — Atomically publish derived audio artifact (`os.replace` via `.part` file into `videos/{project_id}/{video_id}/audio.wav` under `storage_root`) cleanly overwriting any prior retry artifact.
6. **`visual_hooks` (85%)** — Invoke injected `VisualContextExtractor` (`NoOpVisualContextExtractor` by default).
7. **`completed` (100%)** — Return `MediaPipelineResult(metadata, audio_result, visual_segments, events)` and guarantee workspace cleanup in `finally`.

---

## 3. Incremental Build & Verification Split

### Step 4A — Worker Media Engine Core (Current Implementation Target)
- **Files:**
  - `apps/worker/app/media/__init__.py`
  - `apps/worker/app/media/errors.py`
  - `apps/worker/app/media/runner.py`
  - `apps/worker/app/media/validator.py`
  - `apps/worker/app/media/audio.py`
  - `apps/worker/app/media/workspace.py`
  - `apps/worker/app/media/visual_hooks.py`
  - `apps/worker/app/media/pipeline.py`
  - `apps/worker/tests/test_media_engine.py`
- **Verification (host pure-Python):** Syntax/AST compilation (`py_compile`), mocked-subprocess & `tmp_path` unit tests covering error taxonomy, timeout kill+wait, disk-space preflight rejection, audio extraction (`has_audio=True` & `has_audio=False`), temp workspace `try/finally` cleanup on crash, stale orphan sweeper, atomic asset publishing idempotency on retry, and `NoOpVisualContextExtractor` contract.

### Step 4B — Worker Job & DB Asset Wiring + Live Container Verification (Next)
- **Scope:**
  - Extend `WorkerConfig` (`ffmpeg_timeout_seconds`, `min_free_disk_mb`, `media_temp_root`).
  - Wire `MediaPipelineOrchestrator` into `apps/worker/app/jobs/` and idempotently upsert `video_assets (asset_kind='audio')` + `job_events` in PostgreSQL.
  - Run stale orphan temp sweep in `apps/worker/app/main.py` startup hook.
  - Execute live Docker/Codespaces verification with synthetic `.mp4` / `.webm` media, real `ffmpeg`/`ffprobe` binaries, PostgreSQL persistence, and controlled crash/retry recovery tests (`RUNTIME PENDING` until Docker/Codespaces run).
