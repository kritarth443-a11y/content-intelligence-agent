# Phase 3 Implementation Plan — Video Ingestion & Metadata Pipeline

**Scope:** Phase 3 implements end-to-end project creation, validated streaming video ingestion, provider-independent storage, PostgreSQL persistence, and background `ffprobe` metadata extraction—without Whisper transcription, LLM analysis, FFmpeg transcoding/clipping, or Phase 10 multi-user auth.

---

## 1. Database Schema & Migrations (3.1)

All tables live in `apps/api/app/infrastructure/db/models.py` using SQLAlchemy 2.0 `Mapped[...]` async declarations with UUID primary keys, UTC timestamps, explicit foreign-key `ON DELETE` rules, and check constraints.

### Entities & Ownership Hierarchy
1. **`users` (`User`)** — Dev identity placeholder ready for Phase 10 auth (`id`, `email` unique, `display_name`, `is_active`, `created_at`, `updated_at`). Seeded/resolved deterministically via a single local dev identity (`dev@local.workspace`) in Phase 3.
2. **`workspaces` (`Workspace`)** — `owner_id -> users.id` (`CASCADE`), `name`, `slug` (unique), `created_at`, `updated_at`.
3. **`projects` (`Project`)** — `workspace_id -> workspaces.id` (`CASCADE`), `owner_id -> users.id` (`CASCADE`), `title`, `description`, `created_at`, `updated_at`.
4. **`videos` (`Video`)** — `project_id -> projects.id` (`CASCADE`), `original_filename` (display metadata only), `content_type`, `extension`, `file_size_bytes`, `sha256` (64-hex), `status` (`uploaded`, `queued`, `processing`, `completed`, `failed`, `cancelled`), `storage_key` (nullable until finalized or staged), `duration_ms`, `width`, `height`, `fps`, `aspect_ratio`, `video_codec`, `audio_codec`, `bitrate_kbps`, `has_audio`, `audio_channels`, `audio_sample_rate`, `error_message`, `created_at`, `updated_at`.
5. **`video_assets` (`VideoAsset`)** — `video_id -> videos.id` (`CASCADE`), `asset_kind` (`source`, `audio`, `thumbnail`, `export`), `storage_key` (unique), `mime_type`, `file_size_bytes`, `sha256`, `created_at`.
6. **`processing_jobs` (`ProcessingJob`)** — `project_id -> projects.id` (`CASCADE`), `video_id -> videos.id` (`CASCADE`), `job_type` (`probe_metadata`), `arq_job_id`, `status` (`uploaded`, `queued`, `processing`, `completed`, `failed`, `cancelled`, `retrying`), `stage`, `percent` (`0..100`), `attempt` (`>= 1`), `max_attempts`, `error_code`, `error_detail`, `started_at`, `completed_at`, `created_at`, `updated_at`.
7. **`job_events` (`JobEvent`)** — `job_id -> processing_jobs.id` (`CASCADE`), `video_id -> videos.id` (`CASCADE`), `status`, `stage`, `message`, `detail_json`, `created_at`.

### Indexes & Constraints
- `ix_projects_workspace_id`, `ix_projects_owner_id`
- `ix_videos_project_id`, `ix_videos_status`, `uq_videos_project_sha256` (unique `(project_id, sha256)` where `sha256` is non-null, or indexed `(project_id, sha256)` to enforce duplicate rejection inside a project)
- `ix_video_assets_video_id`, `uq_video_assets_storage_key`
- `ix_processing_jobs_project_id`, `ix_processing_jobs_video_id`, `ix_processing_jobs_status`
- `ix_job_events_job_id_created_at`

### Alembic Revision Sequence
- `0001_baseline` (existing empty baseline)
- `0002_phase3_ingestion_tables` — imports `app.infrastructure.db.models` in `apps/api/alembic/env.py` and creates all 7 Phase 3 tables, enums/check constraints, and indexes with full reversible `downgrade()`.

---

## 2. Storage Abstraction (3.3)

Located in `apps/api/app/infrastructure/storage/`:
- **`StorageBackend` (`base.py`):** Protocol/ABC defining:
  - `put_stream(key, chunks, content_type=None) -> StoredObjectMetadata`
  - `open_read(key) -> AsyncIterator[bytes]`
  - `exists(key) -> bool`
  - `get_metadata(key) -> StoredObjectMetadata`
  - `delete(key) -> None`
  - `stage_to_local_file(key, dest_path) -> Path` (for FFprobe/FFmpeg access cleanly regardless of local vs S3 backend)
- **Traversal-Safe Key Generator (`keys.py`):**
  - `validate_storage_key(key)` rejects empty keys, `..`, leading `/`, backslashes `\`, null bytes `\x00`, drive letters (`C:`), and disallowed extensions.
  - `generate_video_storage_key(project_id, video_id, extension)` produces canonical keys `videos/{project_id}/{video_id}/source{ext}`.
- **`LocalStorageBackend` (`local.py`):**
  - Confines every operation to `STORAGE_ROOT` (`Path.resolve().is_relative_to(root)`).
  - Writes streams via temporary `.part` file inside staging dir and atomically replaces destination (`os.replace`), cleaning up `.part` on failure.
- **`S3StorageBackend` (`s3.py`):**
  - Clean S3 / Cloudflare R2 seam driven by `STORAGE_BACKEND=s3`, `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` (never hardcoded). Validates required settings upfront and raises explicit `StorageConfigurationError` if selected without credentials/driver (`boto3`/`aioboto3` deferred until cloud storage activation).

---

## 3. Upload API & Validation Contract (3.2)

Registered under `/api/v1` in `apps/api/app/api/v1/`:
- **Projects (`projects.py`):**
  - `POST /api/v1/projects` — Create project under dev workspace.
  - `GET /api/v1/projects` — List projects (`q`, `status`, `limit`, `offset`).
  - `GET /api/v1/projects/{project_id}` — Project detail with video count & active job summary.
  - `DELETE /api/v1/projects/{project_id}` — Delete project (cleaning up stored media safely).
- **Uploads & Videos (`uploads.py`, `videos.py`, `jobs.py`):**
  - `POST /api/v1/projects/{project_id}/uploads/initiate` — Validates project exists, filename extension (`.mp4`, `.mov`, `.mkv`, `.webm`), declared MIME type, and declared `file_size_bytes <= MAX_UPLOAD_BYTES` (default 2 GB); returns an `upload_id` / `video_id` in `uploaded` stage.
  - `PUT /api/v1/uploads/{upload_id}/stream` (plus single-step `POST /api/v1/projects/{project_id}/videos/upload` streaming multipart support) — Streams body in fixed chunks (e.g., 1 MB) to a staging temp file while counting bytes and computing incremental `SHA256`, verifying **magic bytes** on the first chunk (`ftyp` MP4/MOV, EBML `\x1a\x45\xdf\xa3` MKV/WebM), and aborting immediately (`413` / `422`) with temp cleanup if limits or signatures fail.
  - `POST /api/v1/uploads/{upload_id}/complete` — Checks duplicate `(project_id, sha256)` (`409` duplicate rejection with existing `video_id`), writes finalized stream to `StorageBackend`, creates `VideoAsset(kind="source")` + `ProcessingJob(status="queued")`, appends `JobEvent`, and enqueues `probe_video_metadata` via `JobDispatcher`.
  - `POST /api/v1/uploads/{upload_id}/cancel` — Marks `cancelled` and removes staged/stored artifacts.
  - `GET /api/v1/projects/{project_id}/videos`, `GET /api/v1/videos/{video_id}` — Returns `Video` metadata, assets, and jobs.
  - `GET /api/v1/jobs/{job_id}`, `GET /api/v1/jobs/{job_id}/events`, `POST /api/v1/jobs/{job_id}/retry` — Job status, audit trail, and failed-job recovery.

---

## 4. FFprobe Metadata Pipeline & Worker Lifecycle (3.4–3.5)

- **Worker (`apps/worker/`):**
  - `infra/docker/worker.Dockerfile` installs lean `ffmpeg` (`--no-install-recommends` + `/var/lib/apt/lists/*` cleanup) and shares `storage_data` volume + `DATABASE_URL` with `api` in `docker-compose.yml`.
  - **`ffprobe` Runner (`apps/worker/app/media/ffprobe.py`):** Invokes `ffprobe` exclusively via `asyncio.create_subprocess_exec` (`shell=False`), `-v quiet -print_format json -show_format -show_streams`, enforced by `FFPROBE_TIMEOUT_SECONDS` (default `30s`).
  - **Extracted Metadata:** `duration_ms`, `width`, `height`, `fps` (safe rational parsing e.g. `30000/1001`), `aspect_ratio`, `video_codec`, `audio_codec`, `file_size_bytes`, `bitrate_kbps`, `has_audio`, `audio_channels`, `audio_sample_rate`.
  - **Idempotent Job Lifecycle (`probe_video_metadata`):**
    1. Transitions `ProcessingJob`: `queued -> processing` (logs `JobEvent`).
    2. Stages source media to a unique temp file via `StorageBackend` (or shared `STORAGE_ROOT` path confined check), wrapped in `try/finally` temp cleanup.
    3. Runs `ffprobe`, validates at least one video stream + `duration_ms > 0` (`<= MAX_VIDEO_DURATION_SECONDS`), tolerates missing audio streams cleanly (`has_audio=False`), and persists metadata + `completed` state + `JobEvent`.
    4. On transient failure, logs `JobEvent(status="retrying")` and raises ARQ `Retry`; on permanent corruption/timeout/exhaustion, persists `status="failed"` with sanitized `error_code`/`error_detail` and `JobEvent` without crashing the worker loop.

---

## 5. Frontend Integration Contract (3.6 — Deferred to Step 3C)

- `apps/web/lib/api-client.ts` will add typed endpoints for `createProject`, `listProjects`, `getProject`, `deleteProject`, `uploadVideo` (progress via XHR/stream), `listProjectVideos`, `getVideo`, and `getJobEvents`.
- `ProjectsView`, `UploadView`, and `ProjectDetailsView` switch to live API calls with graceful error/empty states, while `AnalysisView` and `ClipsView` remain explicitly isolated on `dev-fixtures` until Phases 5–7.

---

## 6. Build & Test Split

| Step | Scope | Key Files | Deferred Live Checks |
| --- | --- | --- | --- |
| **3A** | Models, Alembic migration, `StorageBackend` (`LocalStorageBackend` + S3/R2 seam), unit tests | `apps/api/app/infrastructure/db/models.py`, `apps/api/app/infrastructure/storage/*`, `apps/api/alembic/versions/0002_phase3_ingestion_tables.py`, `apps/api/tests/test_models_and_storage.py` | Live Postgres `alembic upgrade/downgrade` |
| **3B** | Project CRUD, Upload streaming/validation, Job recovery, ARQ `probe_video_metadata` + `ffprobe` parser + unit tests | `apps/api/app/api/v1/{projects,uploads,videos,jobs}.py`, `apps/api/app/services/*`, `apps/worker/app/media/ffprobe.py`, `apps/worker/app/jobs/probe_metadata.py`, `infra/docker/worker.Dockerfile` | Live Redis/ARQ + real `ffprobe` binary + Postgres integration |
| **3C** | Frontend integration (`Projects`, `Upload`, `ProjectDetails`) | `apps/web/` (not started in Steps 3A/3B) | Live browser E2E against running `api` + `worker` |
