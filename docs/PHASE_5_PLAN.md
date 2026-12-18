# Phase 5 Implementation Plan — Speech Transcription & Timestamped Transcripts

**Scope:** Phase 5 introduces provider-independent speech-to-text transcription wired to the Phase 4 derived 16 kHz mono WAV audio asset, persistent `Transcript` and `TranscriptSegment` PostgreSQL tables, `SRT`/`TXT`/`JSON` export formatting, FastAPI + ARQ endpoints, and wiring the transcript viewer inside `AnalysisView.tsx` while keeping Phase 6 AI insights and Phase 7 clip scoring isolated on clearly labeled `dev-fixtures`.

---

## 1. Transcription Provider Abstraction (`apps/worker/app/transcription/`, Section 5.1)

Designed around strict modularity and testability (`AGENTS.md` mock isolation rule):
- **Contracts & Dataclasses (`base.py`):**
  - `TranscriptionRequest`: `project_id`, `video_id`, `audio_asset_id`, `audio_path` (confined local staged path), `language_hint: str | None`, `vad_filter: bool = True`, `beam_size: int = 5`, `word_timestamps: bool = False`, `timeout_seconds: float = 600.0`.
  - `TranscriptSegmentData`: `segment_index: int`, `start_ms: int`, `end_ms: int`, `text: str`, `language: str | None`, `avg_logprob: float | None`, `confidence: float | None`, `no_speech_prob: float | None`, `speaker_label: str | None = None`.
  - `TranscriptionResult`: `provider: str`, `model_name: str`, `language: str`, `language_probability: float | None`, `duration_ms: int`, `segments: tuple[TranscriptSegmentData, ...]`, `warnings: tuple[str, ...]`, `limitation_notes: str | None`.
  - `TranscriptionBackend` (ABC/Protocol): `async def transcribe(self, request: TranscriptionRequest) -> TranscriptionResult`.
- **Typed Error Hierarchy (`exceptions.py`):**
  - Base `TranscriptionError(code, message, retryable=False)`.
  - Permanent failures (`retryable=False`): `MissingDependencyError` (driver missing), `AudioInputError` (missing/unsafe/unreadable WAV), `EmptySpeechError` (silence / zero recognized speech segments when strict).
  - Retryable failures (`retryable=True`): `TranscriptionTimeoutError`, `TransientTranscriptionError` (temporary IO / OOM / runtime stall).
- **Provider Registry & Test Double (`factory.py` / `fake.py`):**
  - Pluggable registry (`create_transcription_backend(provider_name, ...)`).
  - `FakeTranscriptionBackend`: deterministic segment generator for `ENV=test` / explicit `ENV=development`; production startup (`ENV=production`) fails fast if `fake` / `mock` backend is configured.

---

## 2. `faster-whisper` Integration Design (Section 5.2)

Implemented in `apps/worker/app/transcription/faster_whisper_adapter.py`:
- **Strict Lazy Import:** `from faster_whisper import WhisperModel` runs ONLY inside model-load/execution (`importlib` / local import inside method) so both `apps/api` and `apps/worker` import and run health checks cleanly without PyTorch, CUDA, or CTranslate2 installed locally.
- **Dependency Hygiene:** `faster-whisper` is declared exclusively under an optional `[project.optional-dependencies]` `transcription` group in `apps/worker/pyproject.toml` (no PyTorch or CUDA bloat; CPU `int8` CTranslate2 execution).
- **Configuration:**
  - `model_size`: `"tiny" | "base" | "small" | "medium"` (default `"base"` for balanced CPU throughput).
  - `device`: `"cpu"` default (configurable `"cuda"` / `"auto"` in cloud GPU deployments).
  - `compute_type`: `"int8"` default on CPU.
  - `cpu_threads`: configurable thread count (`0` = runtime auto).
  - `download_root`: external/ephemeral volume path configured via env (never stored inside the Git workspace).
  - `vad_filter`: enabled by default to trim silent stretches cleanly.
- **Handoff & Normalization:**
  - Reads the Phase 4 derived `videos/{project_id}/{video_id}/audio.wav` (16 kHz mono PCM WAV) via storage path confinement.
  - Infers automatic language + `language_probability` (or honors `language_hint`).
  - Normalizes raw float timestamps (`start`, `end` seconds) into monotonic integer milliseconds (`end_ms >= start_ms`, `segment_index` sequential).
  - Maps `avg_logprob` to bounded `[0.0, 1.0]` confidence (`round(min(1.0, max(0.0, math.exp(avg_logprob))), 4)` when finite).
  - Handles zero-segment silent recordings gracefully with explicit limitation notes (`warnings=("no_speech_detected",)` or `EmptySpeechError` when configured).

---

## 3. Database Schema, Alembic & Export Serializers (Section 5.3)

### Database Models (`apps/api/app/infrastructure/db/models.py`)
1. **`Transcript` (`transcripts`):**
   - `id` (UUID PK)
   - `project_id` (`projects.id` CASCADE, indexed)
   - `video_id` (`videos.id` CASCADE, indexed)
   - `audio_asset_id` (`video_assets.id` SET NULL, nullable)
   - `provider` (`String(64)`), `model_name` (`String(64)`)
   - `language` (`String(16)`, nullable), `language_probability` (`Float`, nullable)
   - `status` (`queued | processing | completed | failed | cancelled`, CheckConstraint, indexed)
   - `duration_ms` (`Integer`, nullable, `>= 0`), `segment_count` (`Integer`, default `0`, `>= 0`), `word_count` (`Integer`, default `0`, `>= 0`)
   - `warnings_json` (`JSON`, nullable), `limitation_note` (`Text`, nullable)
   - `error_code` (`String(64)`, nullable), `error_message` (`Text`, nullable)
   - `created_at`, `updated_at` (UTC `DateTime(timezone=True)`)
2. **`TranscriptSegment` (`transcript_segments`):**
   - `id` (UUID PK)
   - `transcript_id` (`transcripts.id` CASCADE, indexed)
   - `segment_index` (`Integer`, `>= 0`), unique constraint `(transcript_id, segment_index)`
   - `start_ms` (`Integer`, `>= 0`), `end_ms` (`Integer`, `>= start_ms`)
   - `text` (`Text`, non-null)
   - `language` (`String(16)`, nullable), `avg_logprob` (`Float`, nullable), `confidence` (`Float`, nullable, `0.0 <= confidence <= 1.0`), `no_speech_prob` (`Float`, nullable)
   - `speaker_label` (`String(64)`, nullable placeholder ready for future diarization)
   - `created_at` (UTC `DateTime(timezone=True)`)

### Alembic & Export Serializers
- Revision `0003_phase5_transcription_tables` chains strictly onto `0002_phase3_ingestion_tables` with full `downgrade()`.
- Pure serializers (`apps/worker/app/transcription/exporters.py` & shared helper format):
  - **`export_transcript_srt`:** `1\n00:00:01,250 --> 00:00:04,800\n<text>\n` handling multi-hour timestamps (`>= 1 hour`).
  - **`export_transcript_txt`:** Plain readable timestamped/clean paragraphs with optional speaker tags.
  - **`export_transcript_json`:** Structured UTF-8 JSON preserving metadata, limitation notes, and segment timestamps.

---

## 4. API, ARQ Task & Frontend Wiring Contract (Section 5.4)

### Backend Routes (`apps/api/app/api/v1/`)
- `POST /api/v1/videos/{video_id}/transcribe`: Verifies video is processed and `has_audio` is `True` (rejects missing-audio / unprocessed videos clearly with `409`/`422`), creates `ProcessingJob(job_type="transcribe_audio")` + `Transcript(status="queued")`, dispatches ARQ `transcribe_video_audio`.
- `GET /api/v1/videos/{video_id}/transcript`: Returns transcript header (provider, model, language, status, limitation note) + paginated/searchable segments (`q`, `limit`, `offset`).
- `GET /api/v1/videos/{video_id}/transcript/export?format=srt|txt|json`: Exports transcript with proper `Content-Disposition` filename.

### Worker ARQ Task (`apps/worker/app/jobs/`)
- Registers `transcribe_video_audio` in `WorkerSettings.functions`.
- Loads staged copy of `videos/{project_id}/{video_id}/audio.wav`, invokes `TranscriptionBackend`, persists `Transcript` + `TranscriptSegment` rows atomically inside `async with session.begin():` (replacing any stale prior retry segments cleanly), and emits structured `JobEvent` audit entries.

### Frontend (`apps/web/components/analysis/AnalysisView.tsx`)
- Preserves existing Phase 6/7 `dev-fixtures` cards (`VideoSummary`, `Topics`, `KeyMoments`, `UnnecessarySections`) clearly marked as fixture previews.
- Wires **only** the **Timestamped Transcript** panel to real `api-client.ts` Phase 5 methods (`triggerTranscription`, `getVideoTranscript`, `exportVideoTranscript`) supporting:
  - Live transcript status / limitation notice banner (e.g., missing audio vs CPU `base` accuracy note)
  - Search input + literal `<mark>` highlight matching (`q`)
  - Copy transcript + Download `SRT` / `TXT` / `JSON` export buttons
  - Timestamp badge click hook (`onSeekTimestamp(startMs)`) prepared for downstream video player integration.

---

## 5. Accuracy Evaluation Matrix (Section 5.5 — Cloud/Docker Execution)

| Scenario | Test Focus | Pass Criteria |
| --- | --- | --- |
| Clean studio narration | Baseline accuracy & punctuation | Monotonic timestamps, expected keywords present, `confidence > 0.7` |
| Background noise / hum | VAD noise suppression | No hallucinated phantom segments during pauses |
| Multi-speaker dialogue | Speaker transitions | Captures overlapping turns without dropping clauses; limitation note indicates single-track mode |
| Regional accents | Acoustic generalization | Readable key terminology preserved |
| Non-English / code-switched | Auto language detection | Correct `language` code & UTF-8 Unicode output |
| Long recording (30+ min) | Memory & streaming | Bounded RAM growth, chunked segment flush cleanly |
| Pure silence track | Silent edge case | Zero crash; emits explicit `no_speech` warning or `EmptySpeechError` |
| Music-heavy intro | VAD music filtering | Skips non-vocal music intro cleanly without hallucinated lyrics |

---

## 6. Incremental Build & Verification Split

### Step 5A (Immediate Next Target)
- **DB & Migration:** `Transcript` & `TranscriptSegment` models (`apps/api/app/infrastructure/db/models.py`), `apps/api/alembic/versions/0003_phase5_transcription_tables.py`.
- **Transcription Core:** `apps/worker/app/transcription/` (`__init__.py`, `exceptions.py`, `base.py`, `factory.py`, `fake.py`, `faster_whisper_adapter.py`, `exporters.py`), optional `transcription` extra in `apps/worker/pyproject.toml`.
- **Tests:** Pure-Python mocked `WhisperModel` unit tests, registry/mock-guard checks, exporter (`SRT`/`TXT`/`JSON` Unicode & multi-hour) tests, and AST/SQLAlchemy model metadata verification.

### Step 5B
- ARQ `transcribe_video_audio` job wiring (`apps/worker/app/jobs/` + `main.py`), `apps/api/` endpoints (`POST /videos/{id}/transcribe`, `GET /videos/{id}/transcript`, `GET /videos/{id}/transcript/export`), `ProcessingJob` + `JobEvent` integration tests.

### Step 5C
- Wire `AnalysisView.tsx` Timestamped Transcript section to real Phase 5 endpoints via `api-client.ts`, add HTTP-mocked Vitest tests, run static security & architecture audit, and execute cloud/Docker accuracy matrix tests.
