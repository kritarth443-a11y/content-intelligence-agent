# Phase 8 Implementation Plan — AI-Generated Publishing Content (Sections 8.1–8.7)

**Status:** PLANNED  
**Last updated:** 2026-12-22  
**Target Branch:** `main` (`origin/main`)  
**Migration Chain:** `0005_phase7_clip_intelligence_tables` -> `0006_phase8_publishing_tables`

---

## 1. Scope & Non-Goals

Phase 8 delivers grounded, editable, reviewable, and exportable publishing copy for **approved** short-form/long-form clip candidates (`ClipCandidate.review_status == "approved"`):
- **8.1 Multiple Hooks** (`question`, `contrarian`, `curiosity_gap`, `bold_claim`, `direct_value`, `story_open`)
- **8.2 Platform Titles** (`youtube_shorts`, `instagram_reels`, `tiktok`, `linkedin`, `youtube_long`, `x_twitter`) with server-recomputed `char_count` and soft limit indicators
- **8.3 Multi-Style Captions** (`short`, `long`, `informative`, `conversational`, `platform_specific`)
- **8.4 Grounded Video Description** (`text`, `summary_bullets`, `grounded_segment_ids`, `unsupported_claim_flags`)
- **8.5 Normalized Anti-Stuffing Hashtags** (`tags`, `platform_sets`, `rejected_tags` audit log)
- **8.6 Purpose-Aligned Calls to Action (CTAs)** matched to `video_purpose`
- **8.7 Publishing Studio UI & Controls** (save draft, full/partial regeneration with user-edit protection, reversible approval with warning acknowledgement, revision history + revert to AI baseline, copy to clipboard, UTF-8 `md`/`txt`/`json` single & project-bundle export)

### Explicit Non-Goals (Deferred to Phases 9–11)
- No FFmpeg video trimming, rendering, or burned-in subtitles (Phase 9)
- No fake downloadable MP4 exports
- No authentication/RBAC/billing (Phase 10)
- No live social-platform publishing APIs or engagement score guarantees (Phase 11)

---

## 2. Supported Platforms & Soft Reference Character Guides

These platform character thresholds are documented as **soft UX reference guides**, not rigid external platform API guarantees:

| Platform Key | Soft Limit (Title / Post) | Notes |
| --- | --- | --- |
| `youtube_shorts` | `100` | Shorts title limit reference |
| `youtube_long` | `100` | Standard YouTube title reference |
| `instagram_reels` | `2200` | Caption/copy reference (title/hook kept concise) |
| `tiktok` | `2200` | Caption/copy reference |
| `linkedin` | `3000` | Post copy reference |
| `x_twitter` | `280` | Standard X post reference |

Platform limit status rules (recomputed deterministically server-side):
- `within_limit`: `char_count <= int(limit * 0.85)`
- `near_limit`: `int(limit * 0.85) < char_count <= limit`
- `over_limit`: `char_count > limit`

---

## 3. Database Schema & Migration (`apps/api/`)

### 3.1 `publishing_packages` (`PublishingPackage`)
- Ownership & provenance FKs: `workspace_id`, `project_id`, `video_id`, `transcript_id`, `clip_id` (FK `clip_candidates.id` ON DELETE CASCADE), nullable `analysis_id` (FK `content_analyses.id` ON DELETE SET NULL)
- Workflow & review state:
  - `status` (`queued`, `processing`, `completed`, `failed`, `cancelled`, `retrying`)
  - `approval_status` (`draft`, `approved`, `needs_revision`)
  - `approved_at`, `warnings_acknowledged` (bool)
- Generation controls:
  - `video_purpose` (`educational`, `commentary`, `storytelling`, `product_demo`, `podcast_interview`, `tutorial`, `news_analysis`, `general`)
  - `target_platforms` (JSON/JSONB list)
  - `tone` (`neutral`, `informative`, `conversational`, `direct`)
  - `audience` (nullable string)
- Model metadata & versioning: `provider`, `model`, `prompt_version`, `schema_version`, `revision_number`
- Content payloads (JSON/JSONB): `hooks`, `titles`, `captions`, `description`, `hashtags`, `ctas`
- Safety, history & edit tracking:
  - `ai_baseline_snapshot` (JSON/JSONB immutable snapshot of latest AI generation/section output)
  - `user_edited_sections` (JSON/JSONB list of manually modified section keys: `hooks`, `titles`, `captions`, `description`, `hashtags`, `ctas`)
  - `validation_warnings` (JSON/JSONB list of warning strings)
  - `is_edited` (bool)
  - `error_code` (nullable string), `error_message` (nullable text)
  - `created_at`, `updated_at`

### 3.2 `publishing_revisions` (`PublishingRevision`)
- `publishing_package_id` (FK `publishing_packages.id` ON DELETE CASCADE)
- `workspace_id` (FK `workspaces.id` ON DELETE CASCADE)
- `revision_number` (int >= 1)
- `change_type` (`ai_generated`, `ai_regenerated_section`, `user_saved`, `approved`, `reverted`)
- `changed_sections` (JSON/JSONB list)
- `snapshot` (JSON/JSONB full content snapshot + metadata)
- `note` (nullable string)
- `created_at`

### 3.3 `llm_usage_records` Extension
- Add nullable `publishing_package_id` FK referencing `publishing_packages.id` (`ON DELETE CASCADE`) + index `ix_llm_usage_records_publishing_package_id`
- Expand `llm_usage_stage_valid` CHECK constraint to include `'publishing_full'`, `'publishing_section'`, `'publishing_repair'` while preserving all Phase 6 & Phase 7 values (`'map'`, `'reduce'`, `'repair'`, `'single_pass'`, `'clip_scoring'`, `'clip_repair'`).

---

## 4. Architecture & Process Boundaries

- **Strict separation (`apps/api/` <-> `apps/worker/`):** `apps/api/` MUST NEVER import `apps/worker/`. API-side export formatting, deterministic char-count recomputation, hashtag normalization, and numeric claim checks live cleanly inside `apps/api/app/domain/publishing_rules.py` and `apps/api/app/services/publishing_export.py`.
- **Worker publishing package (`apps/worker/app/publishing/`):**
  - `schemas.py`: Strict Pydantic v2 publishing schemas (Sections 8.1–8.6) & platform limit constants
  - `validator.py`: Grounding, unsupported numeric/claim guard, hashtag hygiene + denylist spam filter, virality-guarantee guard, server-side `char_count` + `platform_limit_status` recomputation
  - `heuristic.py`: Deterministic zero-key fallback grounded in clip excerpt + transcript + optional analysis
  - `exporters.py`: UTF-8 `JSON`/`Markdown`/`TXT` serializers + safe filename helper
  - `prompts.py`: `p8-v1` delimiter-isolated prompt builders reusing `<UNTRUSTED_TRANSCRIPT_DATA>` escaping
  - `engine.py`: `PublishingEngine` supporting `full` & `section` modes, bounded JSON repair, telemetry logging, and hard call/USD budget caps
- **Worker ARQ Task (`apps/worker/app/jobs/generate_publishing.py`):**
  - Registered as `generate_clip_publishing` in `WorkerSettings.functions`
  - Enforces `ClipCandidate.review_status == "approved"` before generating
  - Idempotently persists `PublishingPackage`, `ai_baseline_snapshot`, `PublishingRevision`, `LLMUsageRecord`, `ProcessingJob`, and `JobEvent`

---

## 5. Checkpoint Split

### Checkpoint 8A — DB Models, Migration, Schemas, Validator, Heuristic & Exporters
- `docs/PHASE_8_PLAN.md`
- `apps/api/app/domain/ingestion.py`
- `apps/api/app/infrastructure/db/models.py`
- `apps/api/alembic/versions/0006_phase8_publishing_tables.py`
- `apps/api/tests/test_phase8_publishing_models.py` (plus update `test_phase6_intelligence_models.py` / `test_phase7_clip_models.py` if needed)
- `apps/worker/app/publishing/{__init__.py,schemas.py,validator.py,heuristic.py,exporters.py}`
- `apps/worker/tests/test_publishing_core.py`

### Checkpoint 8B — Prompts, Engine, ARQ Job, Budget Telemetry & FastAPI Routes
- `apps/worker/app/intelligence/providers.py` (extend stage literals + default fake stage response)
- `apps/worker/app/publishing/{prompts.py,engine.py}`
- `apps/worker/app/jobs/generate_publishing.py`
- `apps/worker/app/{config.py,main.py}`
- `apps/worker/tests/test_publishing_pipeline.py`
- `apps/api/app/domain/{jobs.py,publishing_rules.py}`
- `apps/api/app/infrastructure/queue/arq_client.py`
- `apps/api/app/api/v1/{schemas.py,publishing.py,router.py}`
- `apps/api/app/api/deps.py`
- `apps/api/app/services/{publishing_export.py,publishing_service.py}`
- `apps/api/tests/test_publishing_api.py`

### Checkpoint 8C — Publishing Studio UI (8.7), ClipsView Handoff, Static Audit & Docs
- `apps/web/lib/{api-client.ts,navigation.ts}`
- `apps/web/components/shell/Sidebar.tsx`
- `apps/web/components/clips/ClipsView.tsx`
- `apps/web/components/publishing/{PublishingView.tsx,index.ts}`
- `apps/web/app/publishing/page.tsx`
- `apps/web/app/clips/[clipId]/publishing/page.tsx`
- `apps/web/tests/{app-shell.test.tsx,routes.test.tsx,step-3d-pages.test.tsx,publishing.test.tsx}`
- `docs/{IMPLEMENTATION_STATUS.md,KNOWN_ISSUES.md}`
