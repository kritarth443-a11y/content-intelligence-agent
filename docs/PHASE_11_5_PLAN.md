# Phase 11.5 Plan — Creator Style Blueprints & Editing Coach

**Status:** Approved for execution across Checkpoints 11.5A, 11.5B, and 11.5C  
**Alembic Revision Chain:** `0008_phase10_auth_workspace_quota_tables` -> `0009_phase11_5_style_coach_tables`  
**Honesty & Originality Mandate:** Style Alignment Score (0–100) measures structural fit against user-uploaded reference targets only—never views, retention guarantees, or virality predictions. Reference transcripts remain strictly ephemeral in worker memory (`extracted_metrics` numbers only persisted), raw reference files are auto-cleaned by default (`auto_delete_references_after_extract=True`), and `inspiration_attestation_accepted=True` is mandatory server-side.

---

## 1. FFmpeg & Speech Metric Extraction Spec (`apps/worker/app/style_coach/metrics.py`)

All subprocess builders invoke `ffmpeg` via `apps/worker/app/media/runner.py` (`shell=False`, explicit argv list, `-nostdin`, `-protocol_whitelist file,pipe`, bounded stderr, strict timeouts, `TempWorkspace` `try/finally` cleanup).

1. **Cut Rhythm (`scdet=threshold=10`)**:
   - Extracts scene-cut timestamps from FFmpeg `scdet` stderr/lavfi output -> `cut_count`, `cuts_per_min`, `avg_shot_length_sec`, `first_10s_cuts`, and `static_stretches` (`> 8.0s` without a cut, with `start_ms`/`end_ms`).
2. **Dead Air & Silence (`silencedetect=noise=-35dB:d=0.4`)**:
   - Extracts `silence_start` / `silence_end` / `silence_duration` intervals -> `dead_air_pct`, `silence_gap_count`, `silence_gaps_per_min`, `recoverable_dead_air_sec`, and top gap intervals (`start_ms`/`end_ms`).
3. **Loudness (`ebur128=peak=true`)**:
   - Extracts `integrated_lufs`, `loudness_range_lu`, and `true_peak_db`; cleanly returns `None` + warning when `has_audio=False`.
4. **Speech Cadence (`TranscriptSegment`s, zero heavy deps)**:
   - Computes `wpm`, `time_to_first_word_ms`, `first_5s_words`, `avg_sentence_words`, and speaking-pace variance safely on empty/silent transcripts.
5. **Multi-Reference Aggregator**:
   - Combines 1–5 references into `{min, median, max}` target ranges, dominant aspect ratio (`9:16` | `16:9` | `1:1`), and confidence warning when `< 2` references exist.
6. **Future Visual Seam (`v2` disabled-by-default)**:
   - Connects cleanly to `apps/worker/app/media/visual_hooks.py` (`VisualContextExtractor` / `NoOpVisualContextExtractor`).

---

## 2. Deterministic Gap Analysis & 6-Dimension Alignment Score (`gap_analysis.py`)

Weights sum strictly to `1.00`:
- `hook_speed`: `0.20` (`time_to_first_word_ms`, `first_5s_words`, `first_10s_cuts`)
- `cut_rhythm`: `0.20` (`cuts_per_min`, `avg_shot_length_sec`)
- `dead_air_tightness`: `0.20` (`dead_air_pct`, `silence_gaps_per_min`)
- `speaking_pace`: `0.15` (`wpm`, `avg_sentence_words`)
- `audio_loudness`: `0.15` (`integrated_lufs`, `true_peak_db`)
- `pacing_consistency`: `0.10` (static stretch penalty + pace variance)

Each metric receives `{metric, actual, target_min, target_max, delta, severity ("on_target"|"minor_gap"|"major_gap"), unit, note}` plus `recoverable_dead_air_sec`.

---

## 3. Security, Tenant Isolation, Quotas & Originality

- **RBAC (`Permission`):** Reads (`PROJECT_READ` / `MEDIA_READ`), Mutations (`PROJECT_WRITE`, `UPLOAD_WRITE`, `JOB_TRIGGER`, `TEMPLATE_MANAGE`) enforce `get_current_tenant` and `workspace_id` ownership on every blueprint, reference, coaching report, and generated template.
- **Storage Prefix:** Canonical key `workspaces/{workspace_id}/style-references/{blueprint_id}/{ref_id}{ext}` validated via `validate_storage_key` + `assert_storage_key_belongs_to_workspace`. Max 5 references per blueprint, max 300s duration cap, magic-byte validation, SHA-256 duplicate prevention within a blueprint, and `QuotaService` storage/LLM budget accounting.
- **Prompt & Output Guards (`validator.py`, `prompts.py`):** `<UNTRUSTED_TRANSCRIPT_DATA>` delimiters on both reference & user transcripts; normalized 6-gram anti-copying check against ephemeral reference transcripts and `creator_label`; anti-virality guarantee filter; segment/timestamp grounding check; standard `limitations_disclosure`.
- **Worker/API Separation:** Zero `apps.worker` imports anywhere in `apps/api/`.

---

## 4. Checkpoints & File Tree

- **Checkpoint 11.5A:** `apps/api/` ORM models (`StyleBlueprint`, `StyleReferenceVideo`, `StyleCoachingReport`, `LLMUsageRecord` FK/stage extensions), Alembic `0009`, `apps/worker/app/style_coach/{__init__,schemas,metrics,gap_analysis,validator,presets,heuristic}.py`, `apps/worker/tests/test_style_coach_core.py`.
- **Checkpoint 11.5B:** `apps/worker/app/style_coach/{prompts,engine}.py`, `apps/worker/app/jobs/{extract_style_blueprint,generate_style_coaching}.py`, `apps/worker/app/main.py`, `apps/api/app/{domain/jobs,infrastructure/storage/keys,infrastructure/queue/arq_client,services/style_coach_service,api/v1/style_coach_schemas,api/v1/style_coach,api/deps,api/v1/router}.py`, `apps/worker/tests/test_style_coach_pipeline.py`, `apps/api/tests/test_style_coach_api.py`.
- **Checkpoint 11.5C:** `apps/web/lib/{api-client,navigation}.ts`, `apps/web/components/shell/Sidebar.tsx`, `apps/web/components/project-details/ProjectDetailsView.tsx`, `apps/web/components/style-coach/*`, `apps/web/app/style-coach/page.tsx`, `apps/web/tests/style-coach.test.tsx`, `apps/web/tests/app-shell.test.tsx`, static security audit, and `docs/{IMPLEMENTATION_STATUS,KNOWN_ISSUES,ROADMAP}.md`.
