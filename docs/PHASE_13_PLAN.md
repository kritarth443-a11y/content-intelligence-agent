# Phase 13 Plan — India-First v1.1 Differentiation

**Date:** 2026-12-24  
**Scope:** Checkpoints 13A, 13B, 13C — Indic/Hinglish ASR adapters & Subtitle Studio, Education Creator Mode, Low-Bandwidth Direct-to-R2 Resumable Uploads, Transparent INR/Credit Display, and UI wiring.  
**Honesty Rule:** All live external provider calls (Sarvam STT, Gemini Audio/LLM, Cloudflare R2 presigned PUT, FFmpeg Indic HarfBuzz rendering, and JS CI on `apps/web/`) are tracked as `IMPLEMENTED / LIVE API & FONT RUNTIME PENDING` until executed in cloud staging.

---

## 1. Alembic Migration `0011_phase13_india_differentiation.py`
- Revises `0010_phase12_cost_dlq_feedback_and_perf_indexes` (single linear head `0001 -> 0011`, full `upgrade()` + `downgrade()`).
- Backward-compatible nullable/defaulted columns:
  - `projects.creator_mode` (`String(32)`, default `"general"`, check constraint `general|education|podcast|local_business`, indexed `ix_projects_creator_mode`).
  - `transcripts.language_mode` (`String(32)`, default `"auto"`, check constraint `auto|english|hindi|hinglish|tamil|telugu|bengali|marathi|kannada|malayalam|gujarati`).
  - `transcripts.script_style` (`String(24)`, default `"native"`, check constraint `native|romanized|bilingual`).
  - `subtitle_tracks.script_style` (`String(24)`, default `"native"`).
  - `subtitle_tracks.romanized_cues` (nullable `JSON`/`JSONB`).
  - `videos.upload_mode` (`String(32)`, default `"api_stream"`, check constraint `api_stream|direct_r2_presigned`).
  - `videos.upload_part_etags` (nullable `JSON`/`JSONB`).
  - `workspace_cost_policies.display_currency` (`String(8)`, default `"INR"`, check constraint `USD|INR`).
  - `workspace_cost_policies.fx_rate_inr_per_usd` (`Numeric(10,4)`, default `"84.0000"`, check `> 0`, configurable display estimate only — never live forex).

## 2. Checkpoint 13A — Indic/Hinglish ASR & Indic Subtitle Studio
- `apps/worker/app/transcription/exceptions.py`: add `MissingConfigurationError` (`missing_configuration`).
- `apps/worker/app/transcription/india_stt.py`:
  - `SarvamSTTBackend` (stdlib `urllib.request`, env `SARVAM_API_KEY`, language map `hi-IN`, `ta-IN`, `te-IN`, `bn-IN`, `mr-IN`, `kn-IN`, `ml-IN`, `gu-IN`, `en-IN`, `unknown`, strict timeout + secret redaction).
  - `GeminiTranscribeBackend` (stdlib `urllib.request`, env `GEMINI_API_KEY`, `GEMINI_TRANSCRIBE_MODEL`, timestamped segment JSON parsing, strict timeout + secret redaction).
- `apps/worker/app/transcription/factory.py`: register `sarvam` and `gemini`.
- `apps/worker/app/transcription/hinglish.py`: pure Hinglish spacing/punctuation normalizer + optional `LLMProvider`-backed transliteration preserving 1-to-1 `segment_id` and timestamps (`<UNTRUSTED_TRANSCRIPT_DATA>` delimiters).
- `apps/worker/app/editing/schemas.py`, `templates.py`, `subtitles.py`:
  - Allowlist Noto Indic fonts (`Noto Sans Devanagari`, `Noto Sans Tamil`, `Noto Sans Telugu`, `Noto Sans Bengali`, `Noto Sans Gujarati`, `Noto Sans Kannada`, `Noto Sans Malayalam`).
  - Add system presets `Hinglish Bold Reels (9:16)` and `EdTech Clean Explainer (16:9)`.
  - NFC normalization + automatic Indic font fallback on script codepoint detection while preserving strict ASS override escaping.
- `infra/docker/worker.Dockerfile` & `worker.prod.Dockerfile`: add `fonts-noto-core fonts-dejavu-core` (`--no-install-recommends` + apt cleanup).
- Tests: `apps/worker/tests/test_phase13_india_language.py`.

## 3. Checkpoint 13B — Education Mode, Direct-to-R2 Resumable Uploads & INR API
- `apps/worker/app/clips/boundaries.py` & `prompts.py` (+ `intelligence/prompts.py`, `publishing/prompts.py`): Education Mode derivation/concept boundary guard (English + Hinglish cues) & prompt blocks; `"general"` mode unchanged.
- `apps/api/app/api/v1/uploads.py` & `upload_service.py`: `presign-direct` (`501` + `fallback_mode: "api_stream"` on local storage), `complete-direct`, optional `X-Upload-Offset` / `Content-Range` resumable metadata on `stream`.
- `apps/api/app/api/v1/projects.py`, `transcripts.py`, `exports.py`, `cost.py` (+ matching services/schemas): `creator_mode`, `language_mode`, `script_style`, `romanized_cues`, `.srt?script=native|romanized`, and dual-currency USD/INR display estimates (`owner`-only policy update).
- Tests: `apps/worker/tests/test_phase13_education_mode.py`, `apps/api/tests/test_phase13_india_api.py`.

## 4. Checkpoint 13C — Minimal UI Wiring, Audit & Docs
- `apps/web/lib/api-client.ts`, `NewProjectDialog.tsx`, `UploadView.tsx`, `AnalysisView.tsx`, `ExportStudioView.tsx`, `CostManagementPanel.tsx` (NO `src/` directory).
- `apps/web/tests/phase13-india-features.test.tsx` (HTTP-mocked Vitest using `fireEvent`).
- Update `IMPLEMENTATION_STATUS.md`, `KNOWN_ISSUES.md`, `ROADMAP.md`, `PROJECT_HISTORY.md`.
