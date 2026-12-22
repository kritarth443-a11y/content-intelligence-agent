# Content Intelligence Agent — Workspace Rules

## 1. Mission & Product Guardrails
- **Product:** Content Intelligence Agent — turns long-form creator video into timestamped topic intelligence, removal recommendations, explainable short-form clip candidates, publishing copy, and approved 9:16 exports.
- **Target audience (Milestone 1):** Instagram and YouTube creators repurposing long-form videos into short-form clips.
- **Core integrity rules:**
  - Preserve speaker context; never mark statements as unnecessary solely for pauses, filler words, or non-standard phrasing.
  - Never present clip scores as guaranteed viral predictions. Every clip score must break down the 7 independent explainable signals with rationale and timestamps.
  - Never modify or overwrite source user media; exports are non-destructive and user-approved.

## 2. Architecture Snapshot
- **Frontend (`apps/web`, Phase 1+):** Next.js App Router, React, TypeScript, Tailwind CSS.
- **Backend (`apps/api`, Phase 1+):** FastAPI, Pydantic v2, Python 3.12 (containerized Linux runtime for Phase 1+).
- **Database:** PostgreSQL + SQLAlchemy 2.0 (async) + Alembic.
- **Queue:** **Redis + ARQ** (single queue system; no multi-broker abstractions).
- **Storage:** `StorageBackend` interface (`LocalStorage` initially; S3/R2 later).
- **Media:** FFmpeg + `ffprobe` via safe argument-list subprocesses. OpenCV/visual intelligence is deferred behind the `MediaContext` contract.
- **AI & Transcription:** Replaceable `TranscriptionProvider` (`faster-whisper` target in Phase 5) and vendor-neutral `LLMProvider` (provider evaluated in Phase 6).
- **Sources of truth:** See [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md), [docs/DECISIONS.md](./docs/DECISIONS.md), [docs/IMPLEMENTATION_STATUS.md](./docs/IMPLEMENTATION_STATUS.md), and [docs/PROJECT_HISTORY.md](./docs/PROJECT_HISTORY.md).

## 3. Permanent Development Rules
1. Never generate the entire application in one operation; follow [docs/ROADMAP.md](./docs/ROADMAP.md) strictly one approved phase at a time.
2. Never silently alter architecture or add dependencies without recording an ADR in [docs/DECISIONS.md](./docs/DECISIONS.md).
3. Never overwrite working code without inspecting it first.
4. Never duplicate components, utilities, schemas, or services.
5. Never hardcode API keys, tokens, passwords, or secrets; use environment configuration only.
6. Never use mock data or mock providers to pretend a production feature works; clearly label mocks.
7. **Mock-provider fail-fast guard:** `MockLLMProvider` and `MockTranscriptionProvider` are allowed only in `ENV=test` or explicit `ENV=development` with explicit opt-in. Production startup (`ENV=production`) MUST fail immediately if any mock provider is configured.
8. Every significant feature/module requires automated tests: **unit**, **integration** (where applicable), and **failure-case** tests before a phase can pass.
9. Every phase requires explicit acceptance criteria and independent verification.
10. Keep functions/modules focused, strongly typed, and cleanly separated (routes vs. orchestration vs. domain modules vs. adapters).
11. Handle exceptions explicitly with structured logging; never swallow errors silently.
12. Do not implement future-phase features prematurely.
13. Do not delete user files or run destructive commands without explicit user approval.

## 4. Security, Media & Reliability Rules
- **Streaming uploads:** Stream/chunk large video uploads to disk/object storage; never buffer whole videos in API RAM.
- **Strict validation:** Validate uploads with extension/MIME allowlists, header **magic bytes**, `ffprobe` container/stream inspection, and configurable **max file size** and **max duration** limits.
- **Path & command safety:** Use UUID-generated storage keys (never user filenames in filesystem paths), enforce root-directory path confinement (`Path.resolve()`), and invoke FFmpeg/`ffprobe` with argument lists only—never `shell=True`.
- **Timeouts & cleanup:** Enforce explicit timeouts on every FFmpeg/`ffprobe` subprocess and external provider call. Clean up temporary working files in `try/finally` blocks plus periodic orphan cleanup.
- **Idempotent jobs:** Persist job states (`PENDING`, `VALIDATING`, `PROCESSING`, `COMPLETED`, `FAILED`, `CANCELLED`), stage-level progress (`stage`, `percent`), bounded retries with backoff, and failed-job recovery.

## 5. Financial & Token Efficiency Rules
- **Zero paid AI API calls** in Phases 0–4 and in automated CI tests.
- Always enforce structured JSON output validation, request timeouts, bounded retries, and mandatory token/cost accounting (`input_tokens`, `output_tokens`, `estimated_cost_usd`, `model_id`, `latency_ms`) in `LLMProvider`.
- Cache deterministic results (hashes, transcripts, metadata) and send scoped transcript segments rather than repeating full transcripts unnecessarily.
- Read only relevant files; keep `IMPLEMENTATION_STATUS.md` and `PROJECT_HISTORY.md` updated at every feature, fix, or phase boundary so new sessions do not re-scan the whole repo.

## 6. Skills & Phase Completion Protocol
- Load only the relevant skill(s) under `.agents/skills/` for the task at hand.
- **Automatic History Ledger Rule (Mandatory):** For ANY future feature, bugfix, schema migration, endpoint, UI change, or phase completion, automatically append a compact dated summary entry to [docs/PROJECT_HISTORY.md](./docs/PROJECT_HISTORY.md) (and update its snapshot counts if tables/routes/jobs change) before committing or finishing — either directly or via `python scripts/update_project_history.py --append "..."` / `--from-git`.
- At the end of every phase, report: (1) implemented items, (2) files created/modified, (3) skills used/created, (4) tests actually run, (5) actual test results, (6) known limitations, (7) blockers, (8) acceptance criteria (`PASS`/`FAIL`/`BLOCKED`), (9) updated `IMPLEMENTATION_STATUS.md` & `PROJECT_HISTORY.md`, and (10) recommended next phase—then **wait for user approval** before advancing.
