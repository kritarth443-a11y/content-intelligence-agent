# Content Intelligence Agent — Complete Feature, Architecture & Usage Guide

**Last Updated:** 2026-12-24  
**Repository:** `kritarth443-a11y/content-intelligence-agent`  
**Branch / Latest Implemented Phase:** `main` — Phases 0–10, 11.5, 12, and 13 implemented (**Phase 11 Performance Analytics is NOT implemented**)  
**Preserved Pre-Project Artifacts:** Root `main.py` (`SHA256: 676344AC81093A3FD0F4448EAF8ABBB3699BAF6331DAFF5DA3DFC3E8D5B865CB`) and `venv/` (Python `3.14.4`).

> **Core Product Promise:** *"Turn one long-form video into intelligently analysed, short-form-ready content."*  
> **Honesty Rules Baked Into Code:**
> - Never presents clip scores as guaranteed viral predictions.
> - Preserves context (never removes segments solely for pauses or filler words).
> - Strictly distinguishes `IMPLEMENTED`, `LIVE VERIFIED`, `LIVE/MOCKED PROVIDER`, `RUNTIME PENDING`, and `NOT IMPLEMENTED`.

---

## Table of Contents
1. [System Architecture & Core Invariants](#1-system-architecture--core-invariants)
2. [End-to-End User Workflow](#2-end-to-end-user-workflow)
3. [Complete Feature-by-Feature Manual (Phases 0–13)](#3-complete-feature-by-feature-manual-phases-013)
4. [Frontend Route & Page Map (`apps/web/app/` — 18 Routes)](#4-frontend-route--page-map-appswebapp--18-routes)
5. [Backend API v1 Router Reference (`apps/api/app/api/v1/`)](#5-backend-api-v1-router-reference-appsapiappapiv1)
6. [Background Worker Jobs (`apps/worker/app/jobs/` — 10 ARQ Tasks)](#6-background-worker-jobs-appsworkerappjobs--10-arq-tasks)
7. [Database Schema & Migrations (`0001` → `0011`, 35 Tables + Phase 13 Columns)](#7-database-schema--migrations-0001--0011-35-tables--phase-13-columns)
8. [How to Run, Configure & Deploy (Local, Codespaces & Staging)](#8-how-to-run-configure--deploy-local-codespaces--staging)
9. [Agent Skills & Engineering Rules (`.agents/`)](#9-agent-skills--engineering-rules-agents)
10. [Honest Verification Matrix & What Remains Pending](#10-honest-verification-matrix--what-remains-pending)
11. [Companion Docs Index](#11-companion-docs-index)

---

## 1. System Architecture & Core Invariants

| Layer | Technology & Location | Core Responsibilities | Hard Invariants |
| --- | --- | --- | --- |
| **API** | FastAPI, Pydantic v2, SQLAlchemy 2.0 async (`apps/api/`) | Auth, RBAC, tenant isolation, uploads, CRUD, exports, quotas, cost circuit-breakers, ops/DLQ/feedback APIs | Zero imports from `apps/worker`; fail-closed production validator; structured JSON logs with secret redaction |
| **Worker** | Python 3.12, Redis + ARQ (`apps/worker/`) | FFmpeg/`ffprobe` media processing, STT transcription, LLM intelligence/clips/publishing, 9:16 export rendering, Style Coach extraction | `shell=False` argv-only subprocesses; `try/finally` temp workspace cleanup; configurable `ARQ_POLL_DELAY_SECONDS`; non-root container user |
| **Database** | PostgreSQL 16+ + Alembic (`apps/api/alembic/versions/`) | Single linear chain `0001_baseline` → `0011_phase13_india_differentiation` | `workspace_id` tenant scoping; composite hot-path indexes; `pool_recycle=1800`; `statement_timeout` |
| **Web UI** | Next.js 15 App Router, React 19, TypeScript strict, Tailwind CSS 4 (`apps/web/`) | 18 routes covering creator studio, auth, Style Coach, ops/cost settings | **No `apps/web/src/` directory**; HttpOnly cookie + CSRF; RBAC-gated actions; zero `dangerouslySetInnerHTML` |
| **Storage** | `StorageBackend` ABC (`apps/api/app/infrastructure/storage/`) | `LocalStorageBackend` (dev) and `S3StorageBackend` (Cloudflare R2 / S3 SigV4 `≤ 900s` presigned URLs) | `workspaces/{workspace_id}/...` UUID prefix isolation; traversal guards; optional ClamAV scan hook |
| **Infra / CI** | Docker dev & prod, `docker-compose.prod.yml`, Caddy, R2 CORS/lifecycle, GitHub Actions | `api`, `worker-io`, `worker-media` (with persistent `whisper_cache`), `web`, optional `caddy` | `worker.prod.Dockerfile` installs `.[transcription]` (`faster-whisper`) + `fonts-noto-core` without baking model weights |

---

## 2. End-to-End User Workflow

1. **Sign up / Sign in** (`/register`, `/login`) → creates workspace, assigns `owner` role, sets HttpOnly session cookie + CSRF token.
2. **Create a Project** (`/projects`) → choose name, description, and (Phase 13) `Creator Mode` (`general`, `education`, `podcast`, `local_business`).
3. **Upload a Long-Form Video** (`/upload`) → validates extension (`.mp4`, `.mov`, `.mkv`, `.webm`), MIME, magic bytes, file size, SHA-256 duplicate check, and workspace quota. Supports streaming API upload or (Phase 13) direct-to-R2 presigned PUT with resumable offset validation.
4. **Automatic Media Processing** (Phase 4 worker) → runs `ffprobe` metadata probe + extracts 16 kHz mono WAV audio asset.
5. **Transcribe** (`/analysis`, Phase 5 + 13) → runs `faster-whisper`, `sarvam` (Indic/Hinglish), `gemini` (multimodal audio), or `fake` (test/dev) to produce monotonic timestamped segments with optional `language_mode` and `script_style`.
6. **Generate Content Intelligence** (`/analysis`, Phase 6) → hierarchical map-reduce LLM analysis yields summary, topics, key moments, and unnecessary sections (context-preserving; never cuts solely for pauses/filler).
7. **Discover & Review Short-Form Clips** (`/clips`, Phase 7 + 13) → proposes sentence-safe clip candidates (Education Mode protects derivation/formula spans), scores across **7 explainable dimensions** (weights sum to `1.00`), lets creator adjust/reset boundaries and approve/reject.
8. **Generate Publishing Copy** (`/clips/[clipId]/publishing`, Phase 8) → generates hooks, titles, 5 platform caption modes, descriptions, anti-spam hashtags, and CTAs strictly for **approved** clips (`409` gate before approval), with revision history and `md`/`txt`/`json` export.
9. **Customize Subtitles & Export Video** (`/exports`, Phase 9 + 13) → edit cues, toggle Native vs Romanized Hinglish subtitles, pick Noto Indic fonts & presets (`Hinglish Bold Reels 9:16`, `EdTech Clean Explainer 16:9`), render 9:16 / 16:9 / 1:1 MP4/WebM/MOV via real FFmpeg, run 6-check QA verification, and stream/download via HTTP `206` Range requests or `.srt` sidecar.
10. **Analyze Style & Coach Pacing** (`/style-coach`, Phase 11.5) → upload reference clip (mandatory `inspiration_attestation_accepted=true`), extract `scdet` cuts + `silencedetect` gaps + `ebur128` loudness + WPM cadence, **physically auto-delete** reference source, score alignment (6 dimensions), get timestamped coaching actions, and persist a reusable Phase 9 `ExportTemplate`.
11. **Monitor Costs, Quotas, DLQ & Feedback** (`/settings`, Phases 10, 12, 13) → view token/compute cost ledger (`CostLedgerEvent`), toggle INR/USD display estimates, configure soft/hard spending caps (`owner` only), inspect active workers & dead-letter jobs, replay/discard failed jobs, and submit product feedback.

---

## 3. Complete Feature-by-Feature Manual (Phases 0–13)

### Phase 0 — Governance, Docs & Domain Skills (`IMPLEMENTED / PASS`)
- Established `AGENTS.md`, `.gitignore`, 12 focused engineering skills in `.agents/skills/*/SKILL.md`, and core architecture/security/roadmap/cost docs.
- Locked architectural choices: Redis + ARQ single queue, replaceable `LLMProvider` / `TranscriptionBackend` / `StorageBackend` interfaces, non-virality scoring, and context preservation.

### Phases 1 & 1.1 — Engineering Foundation (`IMPLEMENTED / LIVE DOCKER VERIFIED`)
- FastAPI lifespan, structured JSON logging, centralized error handlers, health endpoints (`/api/v1/health/live`, `/api/v1/health/ready`).
- ARQ `WorkerSettings` (`apps/worker/app/main.py`) with configurable `ARQ_POLL_DELAY_SECONDS` (`1.0s` default, bounded `[0.2, 30.0]`).
- Next.js 15 App Router shell with live `BackendHealthIndicator`, Docker dev stack (`docker-compose.yml`), `.dockerignore`, and Codespaces config (`.devcontainer/devcontainer.json`).

### Phase 2 — Product UI Shell & Design System (`IMPLEMENTED`)
- Tailwind CSS 4 `@theme` design tokens and accessible UI primitives (`Button`, `Card`, `Input`, `Dialog`, `Dropdown`, `Notification`, `LoadingState`, `EmptyState`, `ErrorState`, `SuccessBanner`).
- Collapsible sidebar, top bar with health indicator and quick upload CTA, mobile-responsive layout.
- Isolated `apps/web/lib/dev-fixtures/` preview states (`populated`, `loading`, `empty`, `error`) strictly separated from `apps/web/lib/api-client.ts`.

### Phase 3 — Video Ingestion & Storage (`IMPLEMENTED / LIVE DOCKER VERIFIED`)
- Async ORM models (`User`, `Workspace`, `Project`, `Video`, `VideoAsset`, `ProcessingJob`, `JobEvent`).
- Traversal-safe UUID storage keys under `workspaces/{workspace_id}/...`.
- Streaming upload flow: `initiate` → `stream` → `complete` (plus `cancel`), extension/MIME/magic-byte validation, SHA-256 deduplication per project, and automatic job dispatch.

### Phase 4 — Media Processing Engine (`IMPLEMENTED / LIVE FFMPEG VERIFIED`)
- 7-stage `MediaPipelineOrchestrator` in `apps/worker/app/media/`:
  - Hardened `shell=False` `ffprobe`/`ffmpeg` execution with configurable timeouts.
  - Confined temp workspace with `try/finally` cleanup and startup stale-workspace sweeper.
  - Extracts duration, resolution, FPS, aspect ratio, codecs, bitrate, audio channels/sample rate, and `has_audio` flag.
  - Extracts normalized **16 kHz mono WAV** `VideoAsset` for downstream transcription.
  - Separates permanent failures (`CorruptMediaError`, `UnsupportedCodecError`, `DurationLimitError`, `MissingAudioStreamError`) from retryable transient/timeout errors.

### Phase 5 — Speech Transcription (`IMPLEMENTED / LIVE WITH FAKE BACKEND; REAL WHISPER PENDING`)
- Pluggable `TranscriptionBackend` ABC (`apps/worker/app/transcription/base.py`) + registry (`factory.py`).
- Built-in providers: `faster_whisper` (lazy CTranslate2 CPU `int8`, `base` default, `vad_filter=True`, `WHISPER_CACHE_DIR=/var/cache/whisper`), `sarvam` (Phase 13), `gemini` (Phase 13), and `fake`/`mock` (blocked in `staging`/`production`).
- Idempotent ARQ job `transcribe_video_audio` replaces segments atomically per retry.
- API supports trigger, status, search, and UTF-8 `.srt`, `.txt`, `.json` exports.
- *Current limitation:* `speaker_label=None` (diarization not yet implemented).

### Phase 6 — Content Intelligence Engine (`IMPLEMENTED / LIVE WITH FAKE LLM; REAL GEMINI PENDING`)
- Vendor-neutral `LLMProvider` (`apps/worker/app/intelligence/providers.py`) with stdlib HTTP `GeminiHTTPProvider` (`LLM_MODEL_ID` primary → `LLM_MODEL` fallback → `"gemini-2.5-flash"`), OpenAI-compatible adapter, and `FakeLLMProvider`.
- Hierarchical map-reduce chunking for long transcripts, delimiter isolation (`<UNTRUSTED_TRANSCRIPT_DATA>`), JSON repair loop, segment grounding checks, token/USD budget caps, and `LLMUsageRecord` telemetry.
- Produces summary, topics, key moments, unnecessary sections (context-preserving), and human review state (`Approve` / `Dismiss`).

### Phase 7 — Short-Form Clip Intelligence (`IMPLEMENTED / LIVE WITH MOCKED LLM`)
- Sentence-safe boundary snapping (`apps/worker/app/clips/boundaries.py`) + IoU/containment deduplication (`ranking.py`).
- **7-dimension explainable weighted rubric** (weights sum to `1.00`, zero virality guarantees):
  1. `hook_strength`
  2. `context_completeness`
  3. `standalone_value`
  4. `information_density`
  5. `storytelling_quality`
  6. `opening_and_ending_quality`
  7. `duration_suitability` (deterministic trapezoid score computed server-side)
- Creator can adjust boundaries, **reset to original bounds**, approve/reject clips, and see honest weaknesses per candidate.
- Publishing & Export enforce **`409` approval gates** until a clip is approved.

### Phase 8 — AI Publishing Content Studio (`IMPLEMENTED / LIVE WITH MOCKED LLM`)
- Generates grounded hooks, titles, **5 platform caption modes** (`youtube_shorts`, `instagram_reels`, `tiktok`, `linkedin`, `x`), descriptions, anti-spam hashtags, and CTAs.
- Scrubs virality guarantees, flags unsupported numeric claims, clamps platform character limits server-side, and guards single-section edits with **`409` overwrite protection**.
- Saves creator edits as `PublishingRevision` history and exports UTF-8 `.md`, `.txt`, and `.json` attachments.

### Phase 9 — Video Editing & Export Studio (`IMPLEMENTED / LIVE REAL FFMPEG VERIFIED`)
- Hardened `shell=False` FFmpeg filtergraph builder (`apps/worker/app/editing/ffmpeg_builder.py`):
  - Aspect ratios: `9:16`, `16:9`, `1:1` (`720p`, `1080p`, `2160p`).
  - Background styles: `crop_fill`, `fit_solid`, `fit_blur`.
  - Brand logo overlay (placement, opacity, scale, margin), intro/outro concat, audio `loudnorm` + `afade`.
  - Output formats: `mp4` (H.264/AAC), `mov`, `webm` (VP9/Opus) across `draft`/`standard`/`high` presets.
- Subtitle engine (`subtitles.py`): clip-relative rebasing, word wrapping, strict ASS override-tag escaping (`{`, `}`), SRT sidecar + burned-in ASS subtitles.
- **6-check export quality verifier** (`verify.py`): `file_integrity`, `timestamps_and_duration`, `av_sync`, `subtitle_timing`, `aspect_ratio_and_dimensions`, `encoding_quality`.
- Live HTTP `200`/`206`/`416` Range downloads with `Accept-Ranges: bytes` and `X-Content-Type-Options: nosniff`.
- Built-in system presets (`templates.py`): `Clean Vertical Minimal (9:16)`, `High-Contrast Shorts (9:16)`, `Landscape Explainer (16:9)`, `Square Social Card (1:1)`, plus Phase 13 Indian presets.

### Phase 10 — SaaS Authentication, RBAC & Multi-Tenancy (`IMPLEMENTED / LIVE WITH MOCKED EMAIL/BILLING`)
- Stdlib `$scrypt$` password hashing, opaque HttpOnly cookie sessions, double-submit CSRF tokens, enumeration-safe forgot-password (`202`).
- Fail-closed RBAC guards (`owner`, `admin`, `editor`, `viewer`), last-owner protection, workspace switcher, invitations, security audit log (`SecurityAuditLog`).
- Cross-tenant `404` isolation across Phases 3–9 + storage prefix confinement (`workspaces/{workspace_id}/...`) + `cleanup_deleted_workspace_storage` ARQ task.
- Atomic SQL quotas (`QuotaService`: `FREE`, `PRO`, `TEAM` preview plans with currency-agnostic `display_price_monthly_cents`/`currency` seam).
- `BillingProvider` Protocol with webhook HMAC replay protection (`NoOpBillingProvider` returns honest `501 BILLING_PROVIDER_NOT_CONFIGURED` until Razorpay/Stripe is wired).
- Hard-blocks `AUTH_MODE=dev_bypass` when `ENV=production`.

### Phase 11 — Performance Analytics (`NOT IMPLEMENTED`)
- Intentionally excluded until real social OAuth apps and creator retention data exist. Zero fabricated virality/view predictions.

### Phase 11.5 — Creator Style Blueprints & Editing Coach (`IMPLEMENTED / LIVE REAL FFMPEG VERIFIED`)
- Mandatory `inspiration_attestation_accepted=true` check (`422` if false).
- Extracts real FFmpeg metrics: `scdet` scene cuts (`lavfi.scd.time`, FFmpeg 7 compatible), `silencedetect` gaps, `ebur128` integrated loudness & true peak, plus WPM speech cadence.
- **Physically auto-deletes** raw reference videos after extraction (`is_source_deleted=true`, `storage_key=null`), releasing quota.
- Computes deterministic 6-dimension **Style Alignment Score** (never promises views/virality), enforces 6-gram originality anti-copying guard, emits timestamped coaching actions, and persists a reusable Phase 9 `ExportTemplate`.

### Phase 12 — Production Readiness & Launch Hardening (`IMPLEMENTED / PARTIAL LIVE`)
- Fail-closed API & worker `prod_validator` (blocks weak secrets, `DEBUG=true`, `AUTH_MODE=dev_bypass`, `STORAGE_BACKEND=local`, wildcard `*` CORS in prod).
- Security headers, `X-Request-ID` correlation, tiered rate limiter, recursive secret redaction.
- Optional stdlib `ClamAVInstreamScanner` upload malware hook (`MALWARE_SCANNER_MODE=clamav|noop`).
- Prometheus `/api/v1/ops/metrics` (bearer-gated by `OPS_METRICS_TOKEN`), deep health check, worker heartbeat reporter, persistent `DeadLetterJob` queue (replay/discard), `FeedbackSubmission` triage.
- `CostCircuitBreakerService` + `CostLedgerEvent` + `WorkspaceCostPolicy` (per-job, daily, monthly, and concurrency caps) + formula-safe CSV export.
- Stdlib AWS SigV4 `S3StorageBackend` presigned URLs (`≤ 900s`) for Cloudflare R2/S3.
- Production Dockerfiles (`api.prod.Dockerfile`, `worker.prod.Dockerfile` with `whisper_cache` volume, `web.prod.Dockerfile`), `docker-compose.prod.yml`, Caddy/R2 configs, Bash DR backup/restore scripts, GitHub Actions CI, runbooks & `LAUNCH_CHECKLIST.md`.

### Phase 13 — India-First v1.1 Differentiation (`IMPLEMENTED / LIVE API, R2, INDIC FONT RENDER & JS CI PENDING`)
- **Alembic `0011_phase13_india_differentiation`:** backward-compatible columns for `projects.creator_mode`, `transcripts.language_mode` / `script_style`, `subtitle_tracks.script_style` / `romanized_cues`, `videos.upload_mode` / `upload_part_etags`, `workspace_cost_policies.display_currency` / `fx_rate_inr_per_usd`.
- **India ASR Adapters (`apps/worker/app/transcription/india_stt.py`):**
  - `SarvamSTTBackend`: stdlib HTTP adapter (`SARVAM_API_KEY`, `SARVAM_STT_MODEL=saaras:v2.5`), maps `hindi`/`hinglish`→`hi-IN`, `tamil`→`ta-IN`, `telugu`→`te-IN`, `bengali`→`bn-IN`, `marathi`→`mr-IN`, `kannada`→`kn-IN`, `malayalam`→`ml-IN`, `gujarati`→`gu-IN`, `english`→`en-IN`, `auto`→`unknown`, strict timeout & secret redaction.
  - `GeminiTranscribeBackend`: stdlib multimodal audio adapter (`GEMINI_API_KEY`, `GEMINI_TRANSCRIBE_MODEL`), JSON segment timestamp parsing, strict timeout & redaction.
- **Hinglish & Script Normalizer (`apps/worker/app/transcription/hinglish.py`):** NFC Unicode normalization, Indic/Latin boundary spacing, punctuation cleanup, plus optional LLM transliteration helper enforcing 1-to-1 `segment_id` and timestamp preservation.
- **Indian Subtitle Studio (`apps/worker/app/editing/` + Dockerfiles):**
  - Allowlisted 7 Noto Indic fonts (`Noto Sans Devanagari`, `Tamil`, `Telugu`, `Bengali`, `Gujarati`, `Kannada`, `Malayalam`).
  - Automatic Indic Unicode script detection (`detect_indic_font_family`) + NFC normalization inside `serialize_cues_to_ass` with strict ASS brace escaping preserved.
  - Two new system presets: **`Hinglish Bold Reels (9:16)`** and **`EdTech Clean Explainer (16:9)`**.
  - Added `fonts-noto-core fonts-dejavu-core` to both `worker.Dockerfile` and `worker.prod.Dockerfile`.
- **Education Creator Mode (`apps/worker/app/clips/boundaries.py`, `prompts.py`):** detects derivation/formula/Hinglish concept cues (`step 1`, `therefore`, `hence proved`, `formula`, `for example`, `matlab`, `toh basically`, `isliye`, `solve karte hain`) and extends clip bounds or flags warnings; `"general"` mode stays 100% unchanged.
- **Low-Bandwidth Direct-to-R2 Uploads (`apps/api/app/api/v1/uploads.py`, `domain/india.py`):**
  - `POST /projects/{project_id}/uploads/presign-direct` (`501 PRESIGNED_URLS_REQUIRE_OBJECT_STORAGE` with `fallback_mode: "api_stream"` on local storage).
  - `POST /uploads/{upload_id}/complete-direct`.
  - Optional `X-Upload-Offset` / `Content-Range` resumable header validation on `PUT /uploads/{upload_id}/stream`.
- **Transparent INR Cost Display & Script SRT Export:** exact `Decimal` `convert_usd_to_inr` helper + `?script=native|romanized` on `GET /clips/{clip_id}/subtitles/srt` (with `nosniff` header).
- **Reusable Phase 13 Frontend Controls:** `apps/web/lib/phase13-india.ts`, `apps/web/components/shared/Phase13Controls.tsx`, `presignDirectUpload`/`completeDirectUpload` in `api-client.ts`, and `apps/web/tests/phase13-india-features.test.tsx`. *(Not yet mounted inside existing `NewProjectDialog`/`UploadView`/`AnalysisView`/`ExportStudioView`/`CostManagementPanel` until `apps/web/node_modules/` runs in CI/Codespaces.)*

---

## 4. Frontend Route & Page Map (`apps/web/app/` — 18 Routes)

| Route | Purpose | Key Features |
| --- | --- | --- |
| `/` | Entry / redirect / landing | Health check & routing |
| `/login`, `/register` | Auth | Email/password login, workspace signup, CSRF cookie flow |
| `/forgot-password`, `/reset-password`, `/verify-email`, `/accept-invite` | Auth lifecycle | Enumeration-safe reset, token verification, team invite accept |
| `/dashboard` | Workspace overview | Metric cards, recent projects, quick upload CTA, failed-job alerts |
| `/projects` | Project library | Search, status filters, New Project modal |
| `/projects/[projectId]` | Project pipeline hub | Video metadata, asset readiness, job stepper, event log, retry controls |
| `/upload` | Video ingestion | Drag/drop validation, progress bar, cancel/retry, duplicate SHA-256 display |
| `/analysis` | Transcript & Intelligence | Timestamped transcript search, summary, topics, key moments, unnecessary sections review |
| `/clips` | Clip Discovery Studio | 7-dim explainable scores, boundary adjust/reset, approve/reject gate |
| `/publishing`, `/clips/[clipId]/publishing` | Publishing Copy Studio | 5 caption modes, hooks, titles, hashtags, CTAs, revisions, `.md`/`.txt`/`.json` export |
| `/exports` | Export Studio | Aspect/template picker, subtitle cue editor, FFmpeg render status, Range preview, `.srt`/`.mp4` download |
| `/style-coach` | Style Blueprints & Coach | Reference upload (attestation gate), extracted metrics, alignment score, coaching checklist, template save |
| `/settings` | Workspace Settings | Profile, members/RBAC, billing preview, **Cost & Caps**, **Operations & DLQ**, Feedback |

---

## 5. Backend API v1 Router Reference (`apps/api/app/api/v1/`)

| Module | Domain | Representative Endpoints |
| --- | --- | --- |
| `health.py` | Probes | `GET /health/live`, `GET /health/ready` |
| `auth.py`, `users.py` | Auth | Register, login, logout, `/me`, forgot/reset/verify email |
| `workspaces.py`, `billing.py` | Tenancy & Plans | Workspaces, members, invites, RBAC roles, plans, checkout/webhooks (`501` until gateway wired) |
| `projects.py`, `videos.py` | Projects & Media | Project CRUD, video metadata, derived media assets |
| `uploads.py` | Uploads | `initiate`, `stream` (resumable offset headers), `complete`, `cancel`, `presign-direct`, `complete-direct` |
| `jobs.py` | Pipeline Jobs | Job status, event trail, typed retry with per-attempt ARQ ID |
| `transcripts.py` | Transcription | Trigger transcribe, get transcript/segments, search, export (`srt`/`txt`/`json`) |
| `intelligence.py` | Content Analysis | Trigger analysis, get insights, approve/dismiss sections |
| `clips.py` | Clip Discovery | Run discovery, list candidates, adjust/reset boundaries, approve/reject |
| `publishing.py` | Publishing Copy | Generate package, edit section (`409` guard), revisions, export (`md`/`txt`/`json`) |
| `exports.py` | Editing & Export | Brand assets, templates, subtitle GET/PATCH/reset, `.srt?script=native|romanized`, export job, Range download |
| `style_coach.py` | Style Coach | Upload reference (attestation), extract blueprint, run coaching, materialize Phase 9 template |
| `ops_cost_feedback.py` | Ops, Cost & Feedback | Deep health, bearer `/ops/metrics`, DLQ list/replay/discard, `cost-summary` (+ CSV export), `cost-policy`, feedback CRUD |

---

## 6. Background Worker Jobs (`apps/worker/app/jobs/` — 10 ARQ Tasks)

| Job File | Task Purpose | Profile |
| --- | --- | --- |
| `health_ping.py` | Smoke ping verifying Redis/ARQ execution | `all`, `io` |
| `probe_metadata.py` | Phase 4 `ffprobe` + 16 kHz mono WAV extraction | `all`, `media` |
| `transcribe_audio.py` | Phase 5/13 idempotent STT (`faster_whisper` / `sarvam` / `gemini` / `fake`) | `all`, `media` |
| `analyze_content.py` | Phase 6 map-reduce Content Intelligence | `all`, `io` |
| `discover_clips.py` | Phase 7/13 clip candidates, boundaries & 7-dim scoring | `all`, `io` |
| `generate_publishing.py` | Phase 8 hooks/titles/captions/hashtags/CTAs | `all`, `io` |
| `render_export.py` | Phase 9/13 FFmpeg render, ASS/SRT subtitles & 6-check QA | `all`, `media` |
| `extract_style_blueprint.py` | Phase 11.5 `scdet`/`silencedetect`/`ebur128` + auto-delete reference | `all`, `media` |
| `generate_style_coaching.py` | Phase 11.5 deterministic alignment & coaching actions | `all`, `io` |
| `cleanup_workspace_storage.py` | Phase 10 deleted-workspace storage purge | `all`, `io` |

---

## 7. Database Schema & Migrations (`0001` → `0011`, 35 Tables + Phase 13 Columns)

- **`0001_baseline`**: Widened `alembic_version.version_num` to `128` chars.
- **`0002_phase3_ingestion_tables`**: `users`, `workspaces`, `projects`, `videos`, `video_assets`, `processing_jobs`, `job_events`.
- **`0003_phase5_transcription_tables`**: `transcripts`, `transcript_segments`.
- **`0004_phase6_content_intelligence_tables`**: `content_analyses`, `llm_usage_records`.
- **`0005_phase7_clip_intelligence_tables`**: `clip_runs`, `clip_candidates`.
- **`0006_phase8_publishing_tables`**: `publishing_packages`, `publishing_revisions`.
- **`0007_phase9_video_editing_export_tables`**: `brand_assets`, `export_templates`, `subtitle_tracks`, `export_jobs`.
- **`0008_phase10_auth_workspace_quota_tables`**: `auth_sessions`, `auth_tokens`, `workspace_members`, `workspace_invitations`, `plan_definitions`, `workspace_subscriptions`, `usage_counters`, `billing_webhook_events`, `security_audit_logs`.
- **`0009_phase11_5_style_coach_tables`**: `style_blueprints`, `style_reference_videos`, `style_coaching_reports`.
- **`0010_phase12_cost_dlq_feedback_and_perf_indexes`**: `cost_ledger_events`, `workspace_cost_policies`, `dead_letter_jobs`, `feedback_submissions` + composite hot-path indexes.
- **`0011_phase13_india_differentiation`**: Adds `projects.creator_mode`, `transcripts.language_mode`, `transcripts.script_style`, `subtitle_tracks.script_style`, `subtitle_tracks.romanized_cues`, `videos.upload_mode`, `videos.upload_part_etags`, `workspace_cost_policies.display_currency`, `workspace_cost_policies.fx_rate_inr_per_usd`.

---

## 8. How to Run, Configure & Deploy (Local, Codespaces & Staging)

### A. Quick Offline Checks on Windows Host (No Docker / No `npm install`)
```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONPATH = "apps/worker"
python -B -m unittest apps/worker/tests/test_phase13_india_language.py apps/worker/tests/test_phase13_education_mode.py apps/worker/tests/test_editing_core.py apps/worker/tests/test_clips_core.py

$env:PYTHONPATH = "apps/api"
python -B -m unittest apps/api/tests/test_phase13_india_api.py apps/api/tests/test_prod_security_and_cost.py apps/api/tests/test_phase12_ops_and_cost_api.py apps/api/tests/test_auth_security_core.py
```

### B. Full-Stack Dev in GitHub Codespaces / Docker
```bash
cp -n .env.example .env
docker compose build api worker web
docker compose up -d
docker compose exec api alembic upgrade head
docker compose exec api pytest -v
docker compose exec worker pytest -v
docker compose exec web sh -c "npx tsc --noEmit && npm run lint && npx vitest run && npm run build"
```

### C. Managed Cloud Staging (`docs/STAGING_QUICKSTART.md`)
- **Database:** Neon PostgreSQL (`DATABASE_URL=postgresql+asyncpg://...?sslmode=require`).
- **Queue:** Redis Cloud (`REDIS_URL=rediss://...`, `ARQ_POLL_DELAY_SECONDS=1.0` or `2.0`).
- **Storage:** Cloudflare R2 — **use `STORAGE_BACKEND=s3`** with `S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com` + CORS from `infra/deploy/r2-cors-and-lifecycle.json`.
- **AI & Speech:** `LLM_PROVIDER=gemini`, `LLM_MODEL_ID=gemini-2.5-flash`, `GEMINI_API_KEY=...`, `TRANSCRIPTION_PROVIDER=faster_whisper`, `TRANSCRIPTION_MODEL_SIZE=base` (weights persist in `whisper_cache:/var/cache/whisper`). Optional: `SARVAM_API_KEY` for `sarvam` STT.
- **Deploy:** `docker-compose.prod.yml` (`api`, `worker-io`, `worker-media`, optional `caddy` proxy) + `apps/web` on Vercel Hobby.

---

## 9. Agent Skills & Engineering Rules (`.agents/`)
- **Root rules:** `AGENTS.md` + `.agents/rules/ponytail.md` (smallest complete change, zero bloat, never cut validation/security/RBAC).
- **12 Project Domain Skills:** `ai-content-intelligence`, `architecture-engineering`, `backend-engineering`, `database-engineering`, `frontend-engineering`, `performance-optimization`, `phase-execution`, `security-engineering`, `testing-quality`, `ui-ux-design`, `verification-audit`, `video-pipeline`.
- **7 Ponytail Skills:** `ponytail`, `ponytail-audit`, `ponytail-debt`, `ponytail-gain`, `ponytail-help`, `ponytail-review`, `ponytail-task-to-pr`.

---

## 10. Honest Verification Matrix & What Remains Pending

| Capability | Code | Automated Tests | Live Runtime |
| --- | --- | --- | --- |
| Media Ingestion & FFprobe/WAV (Phases 3–4) | Implemented | Pass | **LIVE VERIFIED** (Docker, 20s MP4) |
| Real FFmpeg 9:16 Export + Burned Subs + Range 206 (Phase 9) | Implemented | Pass | **LIVE VERIFIED** (720×1280, 6/6 QA checks) |
| Style Coach FFmpeg Extraction + Auto-Delete (Phase 11.5) | Implemented | Pass | **LIVE VERIFIED** (`scdet`/`silencedetect`/`ebur128`, `98.20` score) |
| Auth, RBAC, Tenant Isolation & Typed Retry (Phase 10/12) | Implemented | Pass | **LIVE VERIFIED** (Docker + PG dump/restore) |
| Transcription, Intelligence, Clips, Publishing (Phases 5–8) | Implemented | Pass | **LIVE WITH FAKE/MOCKED PROVIDERS** — real `faster-whisper` & Gemini smoke test pending |
| Phase 13 (Sarvam/Gemini STT, Indic fonts, Education Mode, R2 presign, INR) | Implemented | Offline Python `unittest` + AST + Alembic `0001→0011` Pass | **PENDING** — live Sarvam/Gemini/R2 calls, FFmpeg Indic HarfBuzz visual check, & `apps/web` JS CI |
| Phase 11 (Performance Analytics & Social OAuth) | **NOT IMPLEMENTED** | — | — |
| Live Payments (Razorpay/UPI or Stripe), SMTP, ClamAV, Sentry, Load Test, Pentest | Seams implemented (`501` / config-gated) | Unit tested | **PENDING** external credentials & cloud hosting |
| Mounting `Phase13Controls.tsx` into existing views (`NewProjectDialog`, `UploadView`, `AnalysisView`, `ExportStudioView`, `CostManagementPanel`) + wiring route handlers (`projects`/`transcripts`/`cost-policy`) | Standalone controls & API domain ready | `phase13-india-features.test.tsx` written | **PENDING** JS CI/Codespaces verification |

---

## 11. Companion Docs Index
- [PROJECT_HISTORY.md](./PROJECT_HISTORY.md) — chronological changelog & living auto-appended ledger
- [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md) — phase-by-phase status table
- [CLOUD_E2E_VERIFICATION_REPORT.md](./CLOUD_E2E_VERIFICATION_REPORT.md) — exact 2026-12-22 Docker E2E evidence
- [STAGING_QUICKSTART.md](./STAGING_QUICKSTART.md) — copy-paste Neon + Redis Cloud + R2 + Gemini + Whisper guide
- [INDIA_FIRST_PRODUCT_STRATEGY.md](./INDIA_FIRST_PRODUCT_STRATEGY.md) — capability audit, 10 differentiators & P0–P3 backlog
- [COMPETITIVE_ANALYSIS.md](./COMPETITIVE_ANALYSIS.md) — OpusClip, Riverside, Captions, Dubverse, Vizard & Sarvam comparison
- [INDIAN_LANGUAGE_EVALUATION.md](./INDIAN_LANGUAGE_EVALUATION.md) — 12-clip consent-based evaluation protocol & rubric
- [PHASE_13_PLAN.md](./PHASE_13_PLAN.md) — Phase 13 technical design
- [LAUNCH_CHECKLIST.md](./LAUNCH_CHECKLIST.md), [DEPLOYMENT_RUNBOOK.md](./DEPLOYMENT_RUNBOOK.md), [DISASTER_RECOVERY_RUNBOOK.md](./DISASTER_RECOVERY_RUNBOOK.md) — production ops guides
