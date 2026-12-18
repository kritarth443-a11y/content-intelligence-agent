---
name: frontend-engineering
description: >-
  Next.js App Router, React, TypeScript, typed API client integration, upload/job
  status state management, and frontend testing conventions. Use when building or
  modifying pages, hooks, API clients, or client state in apps/web. Do NOT use for
  visual design tokens/UX layout rules (use ui-ux-design) or backend endpoints.
---

# Frontend Engineering

Governs TypeScript, React, and Next.js App Router engineering in `apps/web`.

## Activation Rules
- **Activate when:** Implementing Next.js routes, React components, typed API fetchers, chunked upload clients, job-progress polling, or frontend tests.
- **Do NOT activate for:** Visual styling systems/accessibility layout (`ui-ux-design`) or Python backend services (`backend-engineering`).

## Standards
1. **Strict TypeScript:** No `any`; share typed DTO interfaces mirroring backend Pydantic schemas (`Project`, `MediaAsset`, `JobStatus`, `TranscriptSegment`, `ClipRecommendation`).
2. **Server vs. Client split:** Default to React Server Components for initial page shells and data loading; isolate `'use client'` to interactive uploaders, media players, timeline scrubbing, and clip-approval controls.
3. **Resilient uploads & polling:** Upload large videos via streamed/chunked requests with abort/retry support and visible progress. Poll or stream job stage/progress cleanly with cleanup on unmount.
4. **Non-destructive review flow:** Clip selections, trim adjustments, and removal approvals must explicitly confirm user state before triggering FFmpeg export jobs.
5. **Testing:** Write Vitest + Testing Library unit/component tests for state transitions, error states, and clip approval flows; add Playwright E2E tests for critical creator journeys.

## Verification
- Run TypeScript typecheck (`tsc --noEmit`), linter, and `vitest` (plus Playwright when E2E applies).
- Confirm loading, empty, and API error states render cleanly without uncaught promise rejections.
