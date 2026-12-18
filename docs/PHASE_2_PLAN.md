# Phase 2 Implementation Plan — Product UI Foundation (`apps/web/`)

**Date:** 2026-12-16
**Scope:** Phase 2 Foundation — Plan (`docs/PHASE_2_PLAN.md`), Section 2.1 Design System & Accessible UI/UX Primitives, and Section 2.2–2.3 Application Shell, Responsive Navigation & 7 Core Route Scaffolds
**Integrity Mode:** `development`
**Status:** Active Blueprint for Steps 1–2, Step 3A, and Step 3B

---

## 1. Baseline Audit of `apps/web/`

### Stack & Toolchain Inventory
Observed from `apps/web/package.json`, `apps/web/tsconfig.json`, `apps/web/vitest.config.ts`, `apps/web/eslint.config.mjs`, and `apps/web/.prettierrc`:

- **Framework:** Next.js `^15.1.0` (App Router, `reactStrictMode: true` in `next.config.ts`)
- **UI Runtime:** React `^19.0.0` & React DOM `^19.0.0`
- **Language:** TypeScript `^5.7.2` with `"strict": true` and `"noUncheckedIndexedAccess": true` (array/record indexing resolves to `T | undefined`; no `any` or unguarded `!` assertions), path alias `@/*` -> `./*`
- **Styling:** Tailwind CSS `^4.0.0` via `@tailwindcss/postcss` (`postcss.config.mjs`) and `@import "tailwindcss";` in `app/globals.css`
- **Testing:** Vitest `^2.1.8` (`jsdom ^25.0.1`), `@testing-library/react ^16.1.0`, `@testing-library/jest-dom ^6.6.3`, configured in `vitest.config.ts` with `tests/setup.ts` and `@` alias
- **Linting & Formatting:** ESLint `^9.16.0` (`eslint-config-next ^15.1.0` via `FlatCompat`) and Prettier `^3.4.2` (`semi: true`, `singleQuote: false`, `trailingComma: "all"`, `printWidth: 100`)
- **No Extra UI Libraries:** Zero third-party component/icon dependencies (no Radix, Headless UI, Lucide, or Shadcn CLI). Components use native semantic HTML, ARIA attributes, and inline `<svg aria-hidden="true">` icons.

### Existing Module Inventory & Preserved Contracts
| File | Role | Preservation Contract |
| --- | --- | --- |
| `apps/web/app/layout.tsx` | Root HTML shell (`<html lang="en">`, dark body, `metadata`) | Wrapped with `<AppShell>` in Step 3B while preserving metadata and `globals.css` import |
| `apps/web/app/page.tsx` | Phase 1 landing page displaying `<HealthStatusCard />` | Replaced with `redirect("/dashboard")` in Step 3B; `<HealthStatusCard />` moves into `/dashboard` and `/settings` |
| `apps/web/app/globals.css` | Tailwind v4 base (`@import "tailwindcss";`, `color-scheme: dark`, `#09090b`/`#f4f4f5`) | Extended in Step 3A with `@theme` design tokens without breaking base defaults |
| `apps/web/lib/config.ts` | `getApiBaseUrl(): string` (reads `NEXT_PUBLIC_API_BASE_URL`, defaults to `http://localhost:8000`) | Preserved unchanged |
| `apps/web/lib/api-client.ts` | `DependencyState`, `OverallHealthState`, `DependencyCheck`, `ReadinessReport`, `ApiClientError`, `fetchReadinessReport(signal?)` | Preserved unchanged; strictly isolated from `lib/dev-fixtures/` |
| `apps/web/components/HealthStatusCard.tsx` | Live `/api/v1/health/ready` status card (`"Backend Readiness"`, `"Refresh"`, `role="status"`, `role="alert"`) | Preserved unchanged so all existing tests pass |
| `apps/web/tests/health-status-card.test.tsx` | 3 Vitest tests covering 200 OK, 503 Degraded, and network failure alert | Preserved unchanged and kept green |

### Baseline Lint & Format Resolution (`eslint.config.mjs` & `.prettierignore`)
- **Observed Baseline Defect:** `npm run lint` (`eslint .`) previously failed across thousands of generated artifacts because `apps/web/eslint.config.mjs` (ESLint 9 flat config) lacked an `ignores` entry for `.next/**` and `next-env.d.ts` (which contains Next.js 15's auto-generated triple-slash reference). Similarly, `npm run format:check` (`prettier --check .`) lacked `.prettierignore`.
- **Milestone 1 Resolution:**
  - `apps/web/eslint.config.mjs`: Add flat-config ignore object `{ ignores: [".next/**", "out/**", "build/**", "node_modules/**", "next-env.d.ts"] }` alongside `compat.extends("next/core-web-vitals", "next/typescript")`.
  - `apps/web/.prettierignore`: Ignore `.next`, `out`, `build`, `node_modules`, `next-env.d.ts`, and `tsconfig.tsbuildinfo`.

---

## 2. Phase 1 / 1.1 Gate Disposition

- **Recorded Repository State (`docs/IMPLEMENTATION_STATUS.md` & `docs/ROADMAP.md`):**
  - **Phase 0:** `PASS`
  - **Phase 1:** `CODE COMPLETE / RUNTIME BLOCKED` due to missing Docker Desktop / WSL2 and Python 3.12 on the Windows host (preventing live `docker compose`, FastAPI/PostgreSQL/Redis boot, and `pytest` verification).
  - **Phase 2:** `NOT STARTED` pending Phase 1 runtime verification.
- **Observed Host Tooling Reality:**
  - `Node.js v26.15.0` and `npm 11.21.3` are installed at `C:\Program Files\nodejs\` (prepended to `PATH` in shell commands), and `apps/web/node_modules` is present, allowing full local frontend verification (`tsc --noEmit`, `eslint`, `vitest run`, `next build`, `prettier --check`).
- **Gate Decision & Sequential Execution Strategy:**
  1. **Do not falsify Phase 1 backend status:** `docs/IMPLEMENTATION_STATUS.md` continues to reflect `CODE COMPLETE / RUNTIME BLOCKED` for containerized backend services until Docker Desktop/WSL2 and Python 3.12 are available; Phase 1 API contracts (`/api/v1/health/ready`, `HealthStatusCard`, `api-client.ts`) are preserved untouched.
  2. **Execute Phase 2 frontend foundation sequentially in three disjoint milestones:**
     - **Milestone 1 (Steps 1–2):** Baseline lint/format fix (`eslint.config.mjs`, `.prettierignore`) and architectural blueprint (`docs/PHASE_2_PLAN.md`).
     - **Milestone 2 (Step 3A):** Section 2.1 Tailwind v4 `@theme` design tokens, strict domain contracts (`lib/types/domain.ts`), controlled dev fixtures (`lib/dev-fixtures/`), 10 accessible UI/UX primitives (`components/ui/`), and Vitest unit/accessibility tests.
     - **Milestone 3 (Step 3B):** Section 2.2–2.3 `AppShell`, responsive sidebar + conditionally mounted mobile drawer, top bar with live `/api/v1/health/ready` indicator and `Local Dev Workspace` profile menu, `/` -> `/dashboard` redirect, 7 core route scaffolds, and Vitest shell/route tests.

---

## 3. Design System Architecture (Section 2.1)

### 3.1 Tailwind CSS 4 `@theme` Tokens (`apps/web/app/globals.css`)
Preserve `@import "tailwindcss";`, `:root { color-scheme: dark; }`, and dark canvas defaults (`#09090b` background / `#f4f4f5` foreground). Extend via `@theme`:

- **Surfaces & Borders:**
  - `--color-bg-canvas: #09090b` (zinc-950 baseline)
  - `--color-bg-surface: #111114`
  - `--color-bg-elevated: #18181b` (zinc-900)
  - `--color-bg-muted: #27272a` (zinc-800)
  - `--color-border-subtle: #27272a`
  - `--color-border-default: #3f3f46`
  - `--color-border-strong: #52525b`
- **Typography & Foreground:**
  - `--color-fg-primary: #f4f4f5` (zinc-100)
  - `--color-fg-secondary: #a1a1aa` (zinc-400)
  - `--color-fg-muted: #71717a` (zinc-500)
  - `--font-sans: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`
  - `--font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace`
- **Brand & Semantic Creator Status Tokens:**
  - `--color-accent: #38bdf8` (sky-400) / `--color-accent-strong: #0ea5e9` (sky-500)
  - `--color-status-keep: #10b981` (emerald-500 — approved/keep segment)
  - `--color-status-cut: #f43f5e` (rose-500 — recommended removal/cut)
  - `--color-status-clip: #8b5cf6` (violet-500 — explainable clip candidate)
  - `--color-status-warning: #f59e0b` (amber-500 — caution / degraded)
  - `--color-status-info: #38bdf8` (sky-400)
  - `--color-status-success: #10b981` (emerald-500)
  - `--color-status-danger: #f43f5e` (rose-500)
- **Named Layout & Component Spacing Tokens:**
  - `--spacing-sidebar: 16rem`
  - `--spacing-sidebar-collapsed: 4.5rem`
  - `--spacing-topbar: 4rem`
  - `--spacing-section: 1.5rem`
  - `--spacing-card: 1.5rem`
  - *Invariant:* Never override Tailwind CSS v4's base `--spacing` multiplier (`0.25rem`), preserving all standard `p-*`, `m-*`, and `gap-*` utilities.
- **Radii, Shadows & Focus Rings:**
  - `--radius-sm: 0.375rem`, `--radius-md: 0.5rem`, `--radius-lg: 0.75rem`, `--radius-xl: 1rem`
  - `--shadow-card`, `--shadow-popover`, `--shadow-dialog`
  - Accessible focus-visible ring (`focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 focus-visible:ring-offset-2 focus-visible:ring-offset-zinc-950`) across all interactive controls for WCAG AA keyboard visibility.

### 3.2 Accessible UI & UX Primitives (`apps/web/components/ui/`)
All 10 primitives are strongly typed (`zero any`), support `className` composition, and implement native ARIA/keyboard accessibility:

| Primitive | File | Key Capabilities & Accessibility Invariants |
| --- | --- | --- |
| **Button** | `Button.tsx` | Variants (`primary`, `secondary`, `ghost`, `danger`), sizes (`sm`, `md`, `lg`), `loading` (`aria-busy`, disabled while loading), `leftIcon`/`rightIcon`, default `type="button"`. Exports `buttonVariants` and `ButtonLink` (Next.js `<Link>`) so link CTAs never nest `<button>` inside `<a>`. |
| **Card** | `Card.tsx` | Composable `Card` (`padding`, `interactive` variants) plus `CardHeader`, `CardTitle`, `CardDescription`, `CardContent`, `CardFooter`. |
| **Input** | `Input.tsx` | Labeled control (`useId()` fallback `id`), `label`, optional `hint`, optional `error`, `aria-invalid={Boolean(error)}`, `aria-describedby` linking hint/error IDs, `required` visual & semantic handling. |
| **Dialog** | `Dialog.tsx` | `<div>`-based modal (`role="dialog"`, `aria-modal="true"`, `aria-labelledby`, `aria-describedby` when `description` present) — avoids unguarded `HTMLDialogElement.showModal()` for `jsdom` compatibility. Returns `null` when `!open`; supports `Escape`, backdrop click, `Tab`/`Shift+Tab` focus trap, `initialFocusRef`, safe `previousFocus.isConnected` restoration, and `body.style.overflow` cleanup. |
| **Dropdown** | `Dropdown.tsx` | Trigger with `aria-haspopup="menu"`, `aria-expanded`, `aria-controls`. Optional `header`/`footer` slots rendered outside `role="menu"` (or `role="presentation"` wrapper) so notices do not violate ARIA `menu` semantics. Items use `role="menuitem"`, Next.js `<Link>` for internal `href`, and full `Enter`/`Space`/`ArrowDown`/`ArrowUp`/`Home`/`End`/`Escape` + outside-click keyboard/pointer handling. |
| **Notification** | `Notification.tsx` | Variants (`info`, `success`, `warning`, `error`), `title?`, `message`, `onDismiss?`. Uses `role="alert"` (`aria-live="assertive"`) for `error`/`warning` and `role="status"` (`aria-live="polite"`) for `info`/`success`, with `aria-label="Dismiss notification"` button. |
| **LoadingState** | `LoadingState.tsx` | UX state primitive supporting `variant?: "skeleton" \| "spinner"`, `label?`, `rows?`, `role="status"`, `aria-live="polite"`. |
| **ErrorState** | `ErrorState.tsx` | UX state primitive with `role="alert"`, `title?`, `message`, and optional `<Button>` retry (`onRetry`, `retryLabel?`). |
| **EmptyState** | `EmptyState.tsx` | UX state primitive with `title`, `description`, optional `icon`, and primary `action` slot. |
| **SuccessBanner** | `SuccessBanner.tsx` | UX state primitive with `role="status"`, `title?`, `message`, optional `action` slot, and optional `onDismiss`. |

---

## 4. Application Shell & Navigation Map (Section 2.2–2.3)

### 4.1 Shell Architecture (`apps/web/components/shell/` & `apps/web/lib/navigation.ts`)
- **`lib/navigation.ts`**: Single source of truth for the 6 primary sidebar routes (`Dashboard`, `Upload`, `Projects`, `Analysis`, `Clips`, `Settings`) and dynamic route metadata (`/projects/[projectId]` resolves breadcrumb/title `"Projects / Project Workspace"` and highlights `Projects` as the active parent item).
- **`AppShell.tsx`**: Provides an accessible skip link (`<a href="#main-content">Skip to main content</a>`), coordinates desktop `isSidebarCollapsed` and mobile `isMobileMenuOpen` state, wraps `<Sidebar>`, `<TopBar>`, and `<main id="main-content">`, and integrates into `app/layout.tsx`.
- **`Sidebar.tsx`**:
  - **Desktop (`lg+`):** Fixed/collapsible sidebar with collapse toggle (`aria-expanded`, `aria-label="Toggle sidebar"`).
  - **Mobile (`<lg`):** Slide-over drawer (`role="dialog"`, `aria-modal="true"`, `Escape` and backdrop close, explicit close button) **conditionally mounted only when `isMobileMenuOpen === true`** to avoid duplicate closed DOM trees, hidden tab stops, and `aria-modal` leakage.
  - **Primary Nav (`<nav aria-label="Primary">`):** Renders Next.js `<Link>` items with `aria-current="page"` on active routes (exact match or `/projects/` prefix for `Projects`).
  - **Quick-Access Project Switcher:** Compact `"Workspace Projects"` section rendering a truthful empty state (`"No live projects yet"` + quick link to `/upload` or `/projects`) without fake project lists.
- **`TopBar.tsx`**:
  - Mobile drawer trigger (`lg:hidden`, `aria-label="Open navigation menu"`).
  - Dynamic breadcrumb/title derived from `usePathname()` + `lib/navigation.ts`.
  - Primary CTA `<Link>` styled via `buttonVariants` (`ButtonLink`): `"Upload Video"` -> `/upload`.
  - **`BackendHealthIndicator.tsx`**: Live top-bar pill calling `fetchReadinessReport(signal)` on mount (with `AbortController` cleanup and `AbortError` suppression in `catch` for React 19 StrictMode) plus manual refresh. Displays `"API Checking..."` (`role="status"`), `"API Online"` (200 OK), `"API Degraded"` (503), or `"API Offline"` (network/HTTP error). Clicking opens an accessible disclosure popover (`aria-expanded`, `aria-controls`, `Escape` & outside-click close — not `role="menu"`) listing `Object.entries(report.dependencies)`, refresh button, and link to `/settings`.
  - **User Profile Dropdown:** Interactive `<Dropdown>` whose `header` displays `"Local Dev Workspace"` and `"Auth arrives in Phase 10"`, with Next.js `<Link>` menu items to `/settings` and `/dashboard`.

### 4.2 Core Route Map (7 Core Pages + `/` Redirect)
*Rule:* Step 3B pages MUST NOT populate fake analytics, mock project lists, or simulated pipeline runs. Each route renders proper page headers, breadcrumbs, and truthful `EmptyState` / `LoadingState` shells ready for Phases 3–9.

| Route | File | Title / Purpose | Scaffold Content |
| --- | --- | --- | --- |
| `/` | `app/page.tsx` | Entry Redirect | Server Component calling `redirect("/dashboard")` |
| `/dashboard` | `app/dashboard/page.tsx` | Creator Dashboard | Page header + `EmptyState` ("Creator Dashboard ready for Phase 3–7 project metrics", CTAs to `/upload` & `/projects`) + live `<HealthStatusCard />` Backend Connectivity section |
| `/upload` | `app/upload/page.tsx` | Video Upload | Page header + `EmptyState` scaffold ready for Phase 3 chunked video ingestion (magic-byte & `ffprobe` validation) |
| `/projects` | `app/projects/page.tsx` | Projects | Page header + `EmptyState` scaffold ready for Phase 3 project listing, with CTA to `/upload` |
| `/projects/[projectId]` | `app/projects/[projectId]/page.tsx` | Project Workspace | Async Next.js 15 Server Component (`params: Promise<{ projectId: string }>`), safely URI-decodes (`try/catch`), strips control chars, clamps display ID length, and renders header + `EmptyState`/`LoadingState` scaffold for Phase 3–7 media & transcript workspace |
| `/analysis` | `app/analysis/page.tsx` | Content Analysis | Page header + `EmptyState` scaffold ready for Phase 5–6 timestamped transcript & context-preserving topic analysis |
| `/clips` | `app/clips/page.tsx` | Clip Intelligence | Page header + `EmptyState` scaffold ready for Phase 7–9 7-signal explainable clip curation |
| `/settings` | `app/settings/page.tsx` | Workspace Settings | Page header + `Local Dev Workspace` settings & Phase 10 auth placeholder + live `<HealthStatusCard />` readiness inspector |

---

## 5. Typed Controlled Development Data Contract

### 5.1 Strict Domain Interfaces (`apps/web/lib/types/domain.ts`)
Aligned with `docs/ARCHITECTURE.md` §§3–5 and `AGENTS.md` §1 (zero `any`, strict union types):
- **Job & Pipeline Enums:**
  - `JobStatus = "PENDING" | "VALIDATING" | "PROCESSING" | "COMPLETED" | "FAILED" | "CANCELLED"`
  - `ProcessingStage = "ingest" | "probe" | "audio" | "thumbnails" | "transcribe" | "analyze" | "filter" | "score_clips" | "captions" | "export"`
- **Core Entities:**
  - `Project`: `id`, `title`, `description`, `createdAt`, `updatedAt`, `assetCount`, `activeJobStatus?`
  - `VideoMetadata`: `width`, `height`, `fps`, `aspectRatio`, `audioChannels`, `codec`, `durationMs`, `fileSizeBytes`
  - `MediaAsset`: `id`, `projectId`, `storageKey`, `originalFilename`, `mimeType`, `status`, `metadata: VideoMetadata | null`, `createdAt`
  - `ProcessingJob`: `id`, `projectId`, `mediaAssetId`, `status: JobStatus`, `stage: ProcessingStage`, `percent: number`, `message: string | null`, `errorDetail: string | null`, `updatedAt`
  - `TranscriptSegment`: `id`, `startMs`, `endMs`, `text`, `speakerId: string | null`, `confidence: number | null`
  - `VisualSegment`: `startMs`, `endMs`, `sceneChange: boolean`, `speakerBbox?: [number, number, number, number] | null`, `onScreenText?: string | null`, `keyframeKey?: string | null`
  - `MediaContext`: `mediaAssetId`, `durationMs`, `metadata: VideoMetadata`, `transcriptSegments: TranscriptSegment[]`, `visualSegments: VisualSegment[]`
- **Explainable Clip Signals (`ARCHITECTURE.md` §5):**
  - `ClipSignalKey = "hook_strength" | "context_completeness" | "standalone_value" | "information_density" | "storytelling_quality" | "opening_and_ending_quality" | "duration_suitability"`
  - `ClipSignalBreakdown`: `signal: ClipSignalKey`, `score: number` (`0–100` integer), `rationale: string`, `evidenceTimestampsMs: number[]`
  - `ClipCandidate`: `id`, `mediaAssetId`, `title`, `startMs`, `endMs`, `compositeScore: number`, `signals: Record<ClipSignalKey, ClipSignalBreakdown>`, `approvalStatus: "pending" | "approved" | "rejected"`
  - *Explainability Guardrail:* Clip scores never represent "viral guarantees"; every recommendation exposes all 7 independent signal scores, rationale, and timestamped evidence.
- **Workspace Identity:**
  - `WorkspaceProfile`: `displayName`, `roleLabel`, `workspaceLabel`, `isLocalDev: boolean`

### 5.2 Strict Isolation of Controlled Dev Fixtures (`apps/web/lib/dev-fixtures/`)
- Files: `apps/web/lib/dev-fixtures/workspace.ts` and `apps/web/lib/dev-fixtures/index.ts`.
- Exports explicitly tagged constants (`DEV_FIXTURE_BANNER`, `DEV_FIXTURE_WORKSPACE_PROFILE`, `DEV_FIXTURE_PROJECTS`, `DEV_FIXTURE_MEDIA_ASSETS`, `DEV_FIXTURE_JOBS`, `DEV_FIXTURE_TRANSCRIPT_SEGMENTS`, `DEV_FIXTURE_CLIP_CANDIDATES`) marked with `source: "dev-fixture"` and `@internal DEV FIXTURE ONLY — never disguise as live API data`.
- **Isolation Rules:**
  1. `apps/web/lib/api-client.ts` MUST NEVER import from `lib/dev-fixtures`.
  2. Step 3B route pages MUST NEVER import `DEV_FIXTURE_PROJECTS` or `DEV_FIXTURE_CLIP_CANDIDATES` to render fake project lists or fake analytics.
  3. Only `DEV_FIXTURE_WORKSPACE_PROFILE` (explicitly `"Local Dev Workspace"`) and automated test suites consume `lib/dev-fixtures` during Phase 2.

---

## 6. Incremental Build & Test Order

### File Tree Across Milestones
- **Milestone 1 (Steps 1–2 — Current):**
  - `docs/PHASE_2_PLAN.md`
  - `apps/web/eslint.config.mjs` (updated ignore rules)
  - `apps/web/.prettierignore`
- **Milestone 2 (Step 3A — Design System, Contracts & Primitives):**
  - `apps/web/app/globals.css` (`@theme` tokens + focus styles)
  - `apps/web/lib/types/domain.ts`
  - `apps/web/lib/dev-fixtures/workspace.ts`, `apps/web/lib/dev-fixtures/index.ts`
  - `apps/web/components/ui/Button.tsx`, `Card.tsx`, `Input.tsx`, `Dialog.tsx`, `Dropdown.tsx`, `Notification.tsx`, `LoadingState.tsx`, `ErrorState.tsx`, `EmptyState.tsx`, `SuccessBanner.tsx`, `index.ts`
  - `apps/web/tests/ui-primitives.test.tsx`, `apps/web/tests/ux-states.test.tsx`
- **Milestone 3 (Step 3B — AppShell, Navigation & 7 Core Routes):**
  - `apps/web/lib/navigation.ts`
  - `apps/web/components/shell/BackendHealthIndicator.tsx`, `Sidebar.tsx`, `TopBar.tsx`, `AppShell.tsx`, `index.ts`
  - `apps/web/app/layout.tsx`, `apps/web/app/page.tsx`
  - `apps/web/app/dashboard/page.tsx`, `upload/page.tsx`, `projects/page.tsx`, `projects/[projectId]/page.tsx`, `analysis/page.tsx`, `clips/page.tsx`, `settings/page.tsx`
  - `apps/web/tests/app-shell.test.tsx`, `apps/web/tests/routes.test.tsx`

### Vitest Coverage Plan & Verification Gate
1. **Steps 1–2 Gate:** `npm run lint` and `npm run format:check` pass in `apps/web/`.
2. **Step 3A Tests (`tests/ui-primitives.test.tsx`, `tests/ux-states.test.tsx`):**
   - `Button` variants, disabled state, `loading` (`aria-busy`), and `ButtonLink`.
   - `Card` composition and `Input` label/hint/error `aria-invalid` + `aria-describedby`.
   - `Dialog` open/close, `aria-modal="true"`, `Escape`, backdrop click, focus trap & safe restoration.
   - `Dropdown` toggle, `ArrowDown`/`ArrowUp`/`Home`/`End` navigation, item callback, `Escape` close, outside-click close.
   - `Notification` variants, `role="alert"` / `role="status"` live regions, and dismiss callback.
   - `LoadingState` (skeleton/spinner), `ErrorState` (`role="alert"` + `onRetry`), `EmptyState` (action slot), `SuccessBanner` (message + dismiss), plus `dev-fixtures` 7-signal schema validation (`0–100` integer bounds, all 7 keys present).
3. **Step 3B Tests (`tests/app-shell.test.tsx`, `tests/routes.test.tsx`):**
   - `BackendHealthIndicator` states (`API Online` 200, `API Degraded` 503, `API Offline` network error) and disclosure toggle.
   - `Sidebar` 6 primary routes, `aria-current="page"` highlighting, desktop collapse toggle, conditionally mounted mobile drawer open/`Escape`/close.
   - `TopBar` `Upload Video` `/upload` link CTA and `User Profile` dropdown showing `"Local Dev Workspace"`.
   - All 7 route scaffolds + async `/projects/[projectId]` URI decoding/control-char sanitization + `/` redirect + existing `tests/health-status-card.test.tsx` remaining green.
4. **Full Verification Gate (`apps/web/`):**
   - `npx tsc --noEmit` (0 errors)
   - `npm run lint` (0 errors, 0 warnings)
   - `npx vitest run` (all unit & component tests pass)
   - `npm run build` (`next build` succeeds cleanly)
   - `npm run format:check` (Prettier passes cleanly)
