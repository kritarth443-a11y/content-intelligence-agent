---
name: testing-quality
description: >-
  Unit, integration, and failure-case testing standards across backend (pytest,
  httpx) and frontend (Vitest, Testing Library, Playwright). Use when writing
  tests, test fixtures, or setting phase testing gates. Do NOT use for final
  independent phase audits (use verification-audit).
---

# Testing & Quality

Enforces mandatory unit, integration, and failure-case testing gates across every module.

## Activation Rules
- **Activate when:** Designing test suites, creating synthetic media/DB/LLM fixtures, writing unit/integration/E2E tests, or debugging flaky tests.
- **Do NOT activate for:** Independent end-of-phase sign-off audits (`verification-audit`).

## Mandatory Testing Gates per Module
Every module MUST include all three test layers before passing its phase:
1. **Unit tests:** Pure domain logic, Pydantic schema invariants, 7-signal score calculation, chunking, and state transitions.
2. **Integration tests:** FastAPI endpoints (`httpx` `AsyncClient`), PostgreSQL persistence/migrations, ARQ job enqueue/execution, and tiny synthetic FFmpeg media fixtures.
3. **Failure-case tests:**
   - Corrupt file / magic-byte mismatch / unsupported codec.
   - Oversized upload or exceeded duration cap.
   - FFmpeg subprocess timeout or non-zero exit + verification that temp files were deleted.
   - Malformed LLM JSON, provider timeout, and retry exhaustion.
   - Startup rejection when `ENV=production` configures any `Mock*Provider`.

## Fixture Rules
- Use `MockLLMProvider` and `MockTranscriptionProvider` ONLY via explicit test settings; never call live paid APIs in automated test suites.
- Keep synthetic video fixtures tiny (e.g., 1–3 seconds generated via FFmpeg in test setup) so suites remain fast and deterministic.

## Verification
- Run the exact targeted and full test commands and record actual pass/fail counts with zero skipped critical assertions.
