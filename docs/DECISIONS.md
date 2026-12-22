# Architecture Decision Records (DECISIONS.md)

## ADR-001: Core Application Stack (Next.js + FastAPI + PostgreSQL)
- **Status:** Accepted
- **Context:** We need a modular SaaS supporting large media uploads, timeline/clip review UX, strict API contracts, and relational timestamped data.
- **Decision:** Use **Next.js (App Router, React, TypeScript, Tailwind CSS)** for `apps/web`, **FastAPI + Pydantic v2** for `apps/api`, and **PostgreSQL + SQLAlchemy 2.0 (async) + Alembic** for persistence.
- **Trade-offs:** Higher initial setup than Streamlit, but eliminates a full UI rewrite when building interactive clip review, approval workflows, and multi-tenant SaaS auth.
- **Consequences:** Requires Node.js LTS and PostgreSQL (provided via Docker Compose in Phase 1).

## ADR-002: Python 3.12 + Containerized Linux Runtime for Phase 1+
- **Status:** Accepted
- **Context:** Host inspection showed Python `3.14.4` on Windows, with no `node`, `ffmpeg`, `docker`, or `psql` in `PATH`. Python 3.14 currently lacks prebuilt wheels for several audio/video/ML libraries (`faster-whisper`/CTranslate2, PyTorch, OpenCV), and media/Redis tooling targets Linux natively.
- **Decision:** Standardize Phase 1+ backend/worker runtime on **Python 3.12 inside Linux Docker Compose containers** (`api`, `worker`, `postgres`, `redis`).
- **Trade-offs:** Developers must install Docker Desktop (and Node.js for local frontend work), but avoids Windows binary wheel incompatibilities and dev/prod OS drift.

## ADR-003: Single Background Queue — Redis + ARQ (Over Celery)
- **Status:** Accepted
- **Context:** Long-running FFmpeg and Whisper jobs cannot execute inside HTTP request handlers. We evaluated **Redis + ARQ** vs. **Celery (with Redis)** and decided against building premature multi-queue abstractions.
- **Evaluation:**
  - **Redis + ARQ:** Native `asyncio`, shares FastAPI's async event-loop model, async SQLAlchemy sessions, and Pydantic serialization cleanly; low operational footprint; `asyncio.create_subprocess_exec` handles FFmpeg non-blockingly, and CPU-heavy `faster-whisper` runs in a bounded worker subprocess/executor.
  - **Celery:** Mature prefork pools and multi-queue routing, but brings heavier configuration, sync/async bridging friction with async SQLAlchemy/httpx, and extra operational overhead for an early-stage startup.
- **Decision:** Select **Redis + ARQ** as the **single initial queue system**.
- **Consequences:** Jobs must be idempotent, track `stage`/`percent` in DB, bound retries, and never block the ARQ event loop with synchronous CPU/FFmpeg calls. Revisit Celery only if multi-queue worker isolation outgrows ARQ in later phases.

## ADR-004: Replaceable `TranscriptionProvider` & Vendor-Neutral `LLMProvider`
- **Status:** Accepted
- **Context:** Speech-to-text and LLM capabilities/pricing evolve rapidly, and Phases 0–4 must incur zero paid API spend.
- **Decision:**
  - Define a `TranscriptionProvider` protocol targeting local `faster-whisper` in Phase 5, plus `MockTranscriptionProvider` for tests.
  - Define a vendor-neutral `LLMProvider` protocol enforcing Pydantic structured outputs, timeouts, bounded retries, and mandatory token/cost accounting. Evaluate real LLM adapters (e.g., Gemini, OpenAI, Anthropic) objectively in Phase 6 rather than locking a vendor in Phase 0.
  - Enforce a startup guard: `ENV=production` MUST fail fast if any `Mock*Provider` is configured.
- **Consequences:** Adapters are isolated under `adapters/`; switching providers requires zero changes to domain logic.

## ADR-005: `StorageBackend` Abstraction (Local First, Object Storage Later)
- **Status:** Accepted
- **Context:** Multi-GB video uploads require streaming I/O and clean migration from local dev storage to cloud object storage (S3/R2).
- **Decision:** Route all media reads/writes through `StorageBackend` with UUID keys (`LocalStorage` in Phases 1–9, S3/R2 adapter in Phase 12). Enforce path confinement under `STORAGE_ROOT`.

## ADR-006: Transcript-First MVP with `MediaContext` Hook for Future Visual Intelligence
- **Status:** Accepted
- **Context:** Milestone 1 needs fast, reliable topic/filter/clip intelligence without premature OpenCV complexity, while future versions will add scene detection and speaker-framed 9:16 cropping.
- **Decision:** Defer OpenCV implementation until post-Milestone 1, and define `MediaContext` (`transcript_segments` + optional `visual_segments`) in `ARCHITECTURE.md` so a future `VisualContextExtractor` plugs in without rewriting core modules.

## ADR-007: Declare FastAPI Multipart Parser Runtime Dependency
- **Status:** Accepted
- **Context:** Phase 9 brand-asset upload routes declare FastAPI `File` and `Form` parameters. FastAPI requires `python-multipart` at application import time to register those routes.
- **Decision:** Declare `python-multipart` as an API runtime dependency, with a minimum version of `0.0.37` and a major-version upper bound.
- **Consequences:** API container startup includes the multipart parser required by the existing upload contract; the dependency remains isolated to the API service.

## ADR-008: Widen Alembic Version Storage for Long Revision IDs
- **Status:** Accepted
- **Context:** PostgreSQL's default Alembic version table stores revision IDs in `VARCHAR(32)`, while the Phase 6 revision ID exceeds that limit and prevented upgrades beyond Phase 5.
- **Decision:** Widen `alembic_version.version_num` to `VARCHAR(128)` in the Phase 6 migration before its revision is recorded.
- **Consequences:** Existing databases at or before Phase 5 and fresh installations can advance through the repository's descriptive revision IDs without rewriting migration history.

## ADR-009: Preserve UTC-Aware Seed Timestamps in Phase 10
- **Status:** Accepted
- **Context:** The Phase 10 plan catalog migration seeds UTC-aware datetimes into a bulk-insert table definition that incorrectly declared timezone-naive columns, causing PostgreSQL migration failure.
- **Decision:** Match the seed table's `created_at` and `updated_at` SQLAlchemy column types to the timezone-aware columns created by the migration.
- **Consequences:** Seed data is inserted as UTC-aware timestamps consistent with the ORM schema and database column definitions.
