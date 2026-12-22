# Known Issues & Environmental Limitations

**Last updated:** 2026-12-22 — verified in the Linux cloud Docker environment.

## Active Verification Findings

1. **Repository formatting**
   - `npm run format:check` exits nonzero and reports 14 files that were not modified by this task. Modified frontend files were formatted; no mass formatting rewrite was applied.

2. **External services not configured**
   - No paid Gemini/OpenAI API key, real Faster-Whisper model, SMTP server, OAuth application, payment gateway, or production cloud storage was configured. Phase 5–8 and 11.5 checks used deterministic fake/heuristic providers; no live paid API result is claimed.

3. **Future phases absent**
   - Phase 11 analytics/integrations/calendar/share-link features and Phase 12 ops/backup/production-readiness features are **NOT IMPLEMENTED YET** on HEAD.
   - `/analytics`, `/calendar`, and `/integrations` correctly return 404 because their phase is not implemented. No backup-drill script is present.

## Verified Cloud Environment

- Linux cloud environment with Docker Compose v1.29.2; API, worker, web, PostgreSQL, and Redis ran in the Compose stack.
- PostgreSQL and Redis use named volumes and remained available after restart. API and worker also restarted with the database records intact.
- Python AST/compile checks passed for all 202 `.py` files under `apps/api/` and `apps/worker/`.
- API pytest: **109 passed, 1 skipped** after clearing Compose-specific provider environment overrides; API unittest: **69 passed**.
- Worker pytest: **100 passed**; worker unittest: **84 passed**.
- Web TypeScript check passed, lint passed with no warnings, all 107 Vitest tests passed, and production build passed after isolating it from the running Next.js dev server.
- Live phases 1 and 3–10 plus 11.5 checks and exact evidence are recorded in [CLOUD_E2E_VERIFICATION_REPORT.md](CLOUD_E2E_VERIFICATION_REPORT.md).

## Security and Integrity Notes

- Root `main.py` remains unchanged with the required SHA256.
- `.env` is ignored and untracked; test media was generated under `/tmp`.
- API application code has no imports from `apps.worker`; no `shell=True` or `dangerouslySetInnerHTML` usage was found in application code.
- API/worker logs were scanned for DSN credentials, bearer tokens, cookies, passwords, and CSRF/access tokens; no matching patterns were found.
