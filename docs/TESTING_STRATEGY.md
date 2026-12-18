# Testing Strategy

## 1. Core Principles
- Every module must have **unit tests**, **integration tests** (where applicable), and **failure-case tests** before its phase can pass.
- Automated test suites MUST NEVER call live paid LLM or Whisper APIs.
- **Mock Isolation Guard:** `MockLLMProvider` and `MockTranscriptionProvider` are registered only under `ENV=test` or explicit `ENV=development` opt-in. Startup in `ENV=production` MUST fail clearly if a mock provider is configured.

---

## 2. Test Stack
| Layer | Tooling | Scope |
| --- | --- | --- |
| **Backend Unit & API** | `pytest`, `pytest-asyncio`, `httpx` (`AsyncClient`) | Domain rules, Pydantic v2 validation, 7-signal scoring math, ARQ enqueueing, error mapping |
| **Database** | `pytest` + PostgreSQL test DB + `alembic` | Migration `upgrade`/`downgrade`, constraints, cascades, transaction rollbacks |
| **Media Pipeline** | `pytest` + tiny synthetic FFmpeg fixtures (1–3s) | Probing, 16 kHz audio extraction, thumbnails, trims, timeouts, temp cleanup |
| **Frontend Unit/Component** | `vitest` + React Testing Library | Uploader states, transcript/clip review UI, approval flows, error/loading states |
| **End-to-End** | Playwright + `/browser` visual audit | Full creator workflows from upload/job status to clip review and export |

---

## 3. Mandatory Failure-Case Coverage
Every phase with media, queue, DB, or AI boundaries must test:
1. **Upload & Validation:** Magic-byte spoofing (e.g., `.txt` renamed `.mp4`), corrupt headers, unsupported codec, oversized file rejection (`413`), over-duration rejection (`422`), and path-traversal attempts.
2. **FFmpeg & Temp Cleanup:** Non-zero `ffmpeg`/`ffprobe` exit, command timeout termination, and verified deletion of temporary working directories in `finally` blocks.
3. **ARQ Jobs:** Duplicate enqueue idempotency, transient retry with backoff, max-retry exhaustion transitioning to `FAILED` with diagnostic reason, and failed-job recovery.
4. **AI Providers:** Malformed JSON output triggering validation/retry failure, provider timeout, token-accounting persistence, and production startup failure when a mock provider is configured.

---

## 4. Phase Gate Rule
A phase reports `PASS` only when all targeted + regression tests are actually executed after the final edit and pass without skipped critical assertions.
