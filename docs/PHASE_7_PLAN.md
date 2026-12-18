# Phase 7 Implementation Plan — Short-Form Clip Intelligence

**Status:** Approved to execute (`7A -> 7B -> 7C`)  
**Phase Goal:** Discover, refine boundaries, explainably score (7-dimension rubric), deduplicate/rank, and present short-form clip candidates with creator review & boundary adjustment (`Phase 7` only — no Phase 8 caption/hashtag/CTA copy generation and no Phase 9 video cutting/rendering).

---

## 1. Architecture & Boundary Decisions

1. **Strict Process Boundary:** `apps/api/` NEVER imports `apps/worker/`. Mathematical scoring / duration suitability helpers needed synchronously when a creator edits clip boundaries (`PATCH /clips/{clip_id}/boundaries`) live independently in `apps/api/app/domain/clip_scoring.py`, matching the exact deterministic formulas used in `apps/worker/app/clips/scoring.py`.
2. **Telemetry Reuse:** Extend existing `llm_usage_records` in-place via nullable `clip_run_id` FK (`ondelete="CASCADE"`) and expanded `stage` constraint (`'map'`, `'reduce'`, `'repair'`, `'single_pass'`, `'clip_scoring'`, `'clip_repair'`) so Phase 6 cost queries keep working untouched while Phase 7 cost reporting uses the same Decimal telemetry ledger.
3. **Explainable 7-Dimension Scoring Rubric (Exact Weights summing to `1.00`):**
   - `hook_strength`: `0.20`
   - `context_completeness`: `0.20`
   - `standalone_value`: `0.15`
   - `information_density`: `0.15`
   - `storytelling_quality`: `0.10`
   - `opening_and_ending_quality`: `0.10`
   - `duration_suitability`: `0.10` (deterministic mathematical trapezoid around creator target `[target_min_duration_ms, target_max_duration_ms]`)
   - **Rule:** Never frame scores as "guaranteed virality." Weaknesses & boundary warnings must always accompany recommendations.
4. **Candidate Generation & Deduplication:**
   - **Primary Source:** Phase 6 `ContentAnalysis` (`topics`, `key_moments`, `important_timestamps`, avoiding `unnecessary_sections` overlap).
   - **Fallback Source:** Transcript-only sliding thought-unit window clustering when no completed `ContentAnalysis` exists yet (explicit `source_type="transcript_fallback"`).
   - **Overlap Suppression Thresholds:** Suppress lower-scoring candidates when `IoU >= 0.45` OR `containment >= 0.65`, recording `is_suppressed = True`, `suppressed_by_candidate_id`, `suppression_reason`, and `overlap_warnings` cleanly without deleting audit history.

---

## 2. Database Schema & Alembic Chain (`0005_phase7_clip_intelligence_tables`)

- **`down_revision`:** `"0004_phase6_content_intelligence_tables"`
- **Table `clip_runs`:**
  - `id` (UUID PK), `workspace_id`, `project_id`, `video_id`, `transcript_id`, `analysis_id` (nullable FK `content_analyses.id` ondelete `SET NULL`), `status` (`queued|processing|completed|failed|cancelled|retrying`), `provider`, `model`, `prompt_version`, `schema_version`, `source_mode` (`analysis_plus_transcript|transcript_fallback`), `target_min_duration_ms`, `target_max_duration_ms`, `max_candidates`, `input_fingerprint`, `candidate_count`, `suppressed_count`, `rubric_weights_json`, `warnings_json`, `error_code`, `error_message`, `created_at`, `updated_at`.
- **Table `clip_candidates`:**
  - `id` (UUID PK), `clip_run_id` (FK `clip_runs.id` ondelete `CASCADE`), `workspace_id`, `project_id`, `video_id`, `rank_order`, `candidate_index`, `source_type` (`analysis_moment|topic_segment|transcript_fallback`), `start_ms`, `end_ms`, `original_start_ms`, `original_end_ms`, `duration_ms`, `title_hint` (internal concise semantic label — NOT social copy), `opening_hook_excerpt`, `transcript_excerpt`, `segment_ids`, `structure_markers`, `scores_json` (all 7 signals `{0..100}` + `score_reasoning`), `overall_score` (`Float 0..100`), `strengths`, `weaknesses`, `boundary_warnings`, `overlap_warnings`, `is_suppressed`, `suppressed_by_candidate_id` (nullable self-FK `SET NULL`), `suppression_reason`, `review_status` (`pending|approved|rejected`), `reviewed_at`, `boundary_adjusted`, `created_at`, `updated_at`.
- **Alter `llm_usage_records`:**
  - Add nullable `clip_run_id` FK `clip_runs.id` (`ondelete="CASCADE"`) + index `ix_llm_usage_records_clip_run_id`.
  - Update `llm_usage_stage_valid` CHECK constraint to include `'clip_scoring'`, `'clip_repair'`.

---

## 3. Checkpoint Breakdown & Verification

- **Checkpoint 7A (`apps/api/` + `apps/worker/app/clips/`):**
  - `apps/api/app/domain/ingestion.py` (`ClipRunStatus`, `ClipReviewStatus`, `ClipSourceType`)
  - `apps/api/app/infrastructure/db/models.py` (`ClipRun`, `ClipCandidate`, `LLMUsageRecord` update)
  - `apps/api/alembic/versions/0005_phase7_clip_intelligence_tables.py`
  - `apps/api/tests/test_phase7_clip_models.py`
  - `apps/worker/app/clips/` (`__init__.py`, `schemas.py`, `candidates.py`, `boundaries.py`, `scoring.py`, `validator.py`, `ranking.py`)
  - `apps/worker/tests/test_clips_core.py`
- **Checkpoint 7B (`apps/worker/` + `apps/api/`):**
  - `apps/worker/app/clips/prompts.py`, `apps/worker/app/clips/engine.py`, `apps/worker/app/jobs/discover_clips.py`, `apps/worker/app/config.py`, `apps/worker/app/main.py`
  - `apps/api/app/domain/jobs.py`, `apps/api/app/infrastructure/queue/arq_client.py`, `apps/api/app/domain/clip_scoring.py`, `apps/api/app/api/v1/schemas.py`, `apps/api/app/services/clip_service.py`, `apps/api/app/api/v1/clips.py`, `apps/api/app/api/deps.py`, `apps/api/app/api/v1/router.py`
  - `apps/worker/tests/test_clips_pipeline.py`, `apps/api/tests/test_clips_api.py`
- **Checkpoint 7C (`apps/web/` + Audit + Docs):**
  - `apps/web/lib/api-client.ts`, `apps/web/components/clips/ClipsView.tsx`, `apps/web/tests/step-3d-pages.test.tsx`, `apps/web/tests/routes.test.tsx`
  - Static Audit, `docs/IMPLEMENTATION_STATUS.md`, `docs/KNOWN_ISSUES.md`
  - **Runtime Scope:** Live PostgreSQL migrations, Redis/ARQ job dispatch, real LLM HTTP scoring, and Vitest/Next.js builds (`node_modules` absent on host) remain `IMPLEMENTED / LIVE DB, REDIS, LLM & E2E RUNTIME PENDING`.
