---
name: database-engineering
description: >-
  PostgreSQL schema design, SQLAlchemy 2.0 async models, Alembic migrations,
  relationships, indexing, and transaction integrity. Use when designing tables,
  writing migrations, or optimizing relational queries. Do NOT use for FastAPI
  HTTP schemas or Redis/ARQ job payloads.
---

# Database Engineering

Governs PostgreSQL, SQLAlchemy 2.0 async ORM models, and Alembic migrations for Content Intelligence Agent.

## Activation Rules
- **Activate when:** Defining or modifying tables, foreign keys, indexes, Alembic revisions, repository queries, or transaction boundaries.
- **Do NOT activate for:** Pydantic API DTOs (`backend-engineering`) or Redis cache/ARQ queueing (`performance-optimization`).

## Standards
1. **Schema discipline:** Use explicit primary keys (UUIDs), `created_at`/`updated_at` UTC timestamps, foreign-key constraints with deliberate `ON DELETE` rules, and check constraints for enums/ranges (e.g., `end_ms > start_ms`, `0 <= percent <= 100`).
2. **Async SQLAlchemy 2.0:** Use typed `Mapped[...]` declarations, `async_sessionmaker`, and explicit transaction scopes (`async with session.begin():`). Never share sessions across concurrent tasks.
3. **Alembic-only changes:** Every schema change requires a reversible Alembic migration (`upgrade()` and `downgrade()`). Never use `Base.metadata.create_all()` in production code.
4. **Indexing & pagination:** Index foreign keys (`project_id`, `media_id`, `job_id`, `user_id`), status columns, and timestamp range queries. Use keyset/limit-offset pagination on list endpoints.
5. **Module isolation:** Modules expose repositories or service methods—never cross-import another module's internal ORM queries directly inside route handlers.

## Verification
- Run `alembic upgrade head` and `alembic downgrade -1` cleanly against PostgreSQL in tests, plus integration tests verifying constraints, cascades, and transaction rollbacks.
