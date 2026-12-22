# Content Intelligence Agent — Development Roadmap

Phases execute strictly in order. No phase may begin until the prior phase passes `verification-audit` and receives user approval.

| Phase | Name | Primary Deliverables | Exit Gate |
| --- | --- | --- | --- |
| **0** | Project Intelligence & Foundation | `AGENTS.md`, `.gitignore`, 12 `.agents/skills/*/SKILL.md`, 9 `docs/*.md`, Git init | All 23 Phase 0 files verified; valid YAML skills; zero Phase 1 code |
| **1** | Engineering Foundation | `docker-compose.yml` (Python 3.12, Postgres, Redis), FastAPI skeleton, `pydantic-settings` + mock-in-prod guard, SQLAlchemy 2.0 + Alembic initial migration, ARQ worker + health endpoints, Next.js + Tailwind shell, baseline tests | Services boot cleanly; health & DB/Redis checks pass; unit + integration + failure tests pass |
| **2** | Product UI | Design tokens, creator dashboard, project workspace, navigation, responsive layouts, skeleton/empty/error states | Typecheck, Vitest component tests, Playwright/browser responsive & accessibility checks pass |
| **3** | Video Ingestion | Chunked/streamed upload API & UI, magic-byte + `ffprobe` validation, size/duration caps, UUID `LocalStorage`, project media listing | Upload happy path + corrupt/spoofed/oversized/path-traversal failure tests pass |
| **4** | Media Processing | FFmpeg/ffprobe wrapper (timeouts, `shell=False`, temp cleanup), metadata + 16 kHz audio + thumbnails, ARQ job state machine & progress polling, failed-job recovery | Synthetic video tests + timeout/crash temp-cleanup & retry tests pass |
| **5** | Transcription | `TranscriptionProvider`, `faster-whisper` adapter + `MockTranscriptionProvider`, timestamped transcript storage, interactive transcript viewer (**Milestone 1 Base**) | Transcript accuracy/timestamp alignment + malformed/failed job tests pass |
| **6** | Content Intelligence | `LLMProvider` (structured JSON, retries, timeouts, token/cost logging), vendor benchmark, topic segmentation, summaries, context-preserving unnecessary-section detection | Schema validation, retry/timeout failure tests, cost-tracking & context-preservation tests pass |
| **7** | Clip Intelligence | Candidate clip segmentation, context validation, 7-signal explainable rubric & ranking, creator review report UI (**Milestone 1 Complete**) | 7-signal explainability assertions, ranking determinism, full Milestone 1 E2E flow pass |
| **8** | Caption Generation | Multi-hook, IG caption, YT Shorts title, description, hashtags, CTA generator with style controls | Structured output, tone-variant, and token-budget tests pass |
| **9** | Editing & Exporting | User-approved clip trims, SRT/ASS subtitle generation, 9:16 FFmpeg rendering (preparing future `VisualSegment` crop hook), export manager | Non-destructive source preservation, render timeout/cleanup, playable output tests pass |
| **10** | SaaS Infrastructure | Authentication, user accounts, workspaces, RBAC/IDOR protection, usage quotas & rate limits | Auth/IDOR negative security tests & quota enforcement tests pass |
| **11** | Performance Analytics — **NOT IMPLEMENTED YET** | Performance tracking models, creator analytics dashboard, optional platform data imports | Aggregation query & authorization tests pass |
| **11.5** | Creator Style Blueprints & Editing Coach | Reference pacing/cut/dead-air/loudness/WPM blueprints, 6-dim Style Alignment Score (non-virality), timestamped editing checklist, Phase 7–9 preset handoffs | Attestation, originality, FFmpeg/WPM, cross-tenant IDOR & auto-cleanup checks pass |
| **12** | Production Readiness — **NOT IMPLEMENTED YET** | Full security audit, load/performance testing, `S3/R2` `StorageBackend`, CI/CD, monitoring & runbooks | Independent security/perf audit `PASS` |

## Cloud Verification Snapshot (2026-12-22)

On the current HEAD, Phases 0–10 and 11.5 are present; Phases 11 and 12 are not. The Linux Docker stack (FastAPI, ARQ worker, Next.js, PostgreSQL, Redis, FFmpeg/ffprobe) built and ran. The live Alembic head is `0009_phase11_5_style_coach_tables` with one linear revision chain. Phase-by-phase evidence and suite outputs are in [CLOUD_E2E_VERIFICATION_REPORT.md](CLOUD_E2E_VERIFICATION_REPORT.md).

The result is **PARTIAL**, not a blanket roadmap completion: API pytest passed 109 tests with 1 skipped; API unittest passed 69; worker pytest passed 100; worker unittest passed 84; all 107 web Vitest tests passed. Web typecheck, lint, and production build passed. The formatting check still reports 14 untouched files. Phases 5–8 used deterministic providers, Phase 11.5 used heuristic coaching, and no paid third-party provider pass is claimed. Phase 11 and 12 remain unimplemented.
