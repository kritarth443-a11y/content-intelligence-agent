---
name: ui-ux-design
description: >-
  Creator SaaS design system, visual hierarchy, typography, spacing, accessible
  review workflows, and loading/empty/error states for Content Intelligence Agent.
  Use when designing screens, Tailwind component primitives, or creator review UX.
  Do NOT use for API client plumbing or React state hooks (use frontend-engineering).
---

# UI/UX Design

Defines product experience and visual standards for long-form video review and short-form clip curation.

## Activation Rules
- **Activate when:** Designing dashboard layouts, workspace navigation, transcript/clip review views, design tokens, or empty/loading/error states.
- **Do NOT activate for:** TypeScript API clients, backend logic, or database schemas.

## Core UX Principles
1. **Creator decision clarity:** Surface *why* a section is flagged for removal or recommended as a clip. Display the 7 explainable clip signals transparently—never badge scores as "viral guarantees."
2. **Human-in-the-loop control:** Make approve/reject/adjust-timestamps effortless before exporting. Visually distinguish original timeline vs. proposed cuts.
3. **Complete UI states:** Every async view (upload, transcription, analysis, clip export) must define explicit **skeleton/progress**, **empty**, **partial**, and **actionable error** states.
4. **Design system discipline:** Use consistent Tailwind tokens for spacing, typography scale, semantic status colors (keep/cut/clip/warning), and responsive breakpoints (desktop-first editing workspace with clean tablet/mobile review).
5. **Accessibility:** Enforce semantic landmarks, keyboard navigation for transcript/clip review, visible focus rings, and WCAG AA contrast.

## Verification
- Inspect rendered views (via `/browser` when live) across desktop and narrow viewports for overflow, contrast, keyboard reachability, and all async UI states.
