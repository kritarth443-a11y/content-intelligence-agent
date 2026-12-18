# Content Intelligence Agent

Turns one long-form creator video into timestamped topic intelligence, removal recommendations, explainable short-form clip candidates, publishing copy, and user-approved 9:16 exports.

## Current Phase
**Phase 1 — Engineering Foundation** (API skeleton, ARQ worker, PostgreSQL/Alembic wiring, Next.js health shell, Docker Compose). See [docs/IMPLEMENTATION_STATUS.md](./docs/IMPLEMENTATION_STATUS.md).

## Architecture & Docs
- [AGENTS.md](./AGENTS.md) — Permanent project & engineering rules
- [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) — System architecture & module contracts
- [docs/DECISIONS.md](./docs/DECISIONS.md) — Architecture Decision Records (ADRs)
- [docs/ROADMAP.md](./docs/ROADMAP.md) — Phased delivery roadmap (Phases 0–12)

## Local Development (Docker Compose)
1. Copy `.env.example` to `.env` and adjust local-only placeholders if needed:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Validate and start all services (`postgres`, `redis`, `api`, `worker`, `web`):
   ```powershell
   docker compose config
   docker compose up --build -d
   ```
3. Verify endpoints:
   - API liveness: `http://localhost:8000/api/v1/health/live`
   - API readiness: `http://localhost:8000/api/v1/health/ready`
   - Web shell: `http://localhost:3000`

## Running Tests
- **Backend (`apps/api`):** In a Python 3.12 environment (`pip install -e ".[dev]"`), run `pytest`. (Runtime Dockerfiles install production deps only; mount `apps/api` and install `.[dev]` if running `pytest` in a container.)
- **Worker (`apps/worker`):** In a Python 3.12 environment (`pip install -e ".[dev]"`), run `pytest`.
- **Frontend (`apps/web`):** `npm run typecheck`, `npm run lint`, `npm run test`, `npm run build`.
