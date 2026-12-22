---
name: phase-execution
description: >-
  Controls phase-gated delivery, prerequisite checks, scope boundaries, acceptance
  criteria, and phase completion handoffs for Content Intelligence Agent. Use at
  the start and end of every roadmap phase or when validating whether work belongs
  in the current phase. Do NOT use for detailed implementation rules (use the
  domain engineering skill for that layer).
---

# Phase Execution

Enforces strict single-phase delivery across Phases 0–12 defined in [ROADMAP.md](../../../docs/ROADMAP.md).

## Activation Rules
- **Activate when:** Starting a phase, scoping tasks, checking prerequisites, or closing out a phase.
- **Do NOT activate for:** Deep FastAPI, React, FFmpeg, SQL, or LLM implementation details; load the domain skill instead.

## Procedure
1. **Verify current state:** Read [IMPLEMENTATION_STATUS.md](../../../docs/IMPLEMENTATION_STATUS.md) and [ROADMAP.md](../../../docs/ROADMAP.md) to confirm the active phase and verify prior phase prerequisites are `PASS`.
2. **Enforce phase boundary:** Reject or defer any work belonging to a later phase unless the user explicitly approves a roadmap amendment recorded in [DECISIONS.md](../../../docs/DECISIONS.md).
3. **Define acceptance criteria upfront:** Before writing code, list concrete, testable exit criteria aligned with the phase deliverables.
4. **Gate transitions:** Never start the next phase automatically. Complete verification first via `verification-audit`.
5. **Update status & close out:** Update [IMPLEMENTATION_STATUS.md](../../../docs/IMPLEMENTATION_STATUS.md) and append a compact entry to [PROJECT_HISTORY.md](../../../docs/PROJECT_HISTORY.md) (`python scripts/update_project_history.py --append "..."`), then deliver the 10-item Phase Completion Report:
   - What was implemented; files created/modified; skills used/created.
   - Tests actually executed and exact observed results.
   - Known limitations, blockers, and `PASS` / `FAIL` / `BLOCKED` verdict.
   - Updated status and recommended next phase, then stop for user approval.

## Verification
- Confirm zero files or dependencies from unapproved future phases were added.
- Confirm `IMPLEMENTATION_STATUS.md` and `PROJECT_HISTORY.md` reflect actual verified results, never projections.
