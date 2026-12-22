---
name: verification-audit
description: >-
  Independent quality, security, contract, and acceptance-criteria verification
  at phase boundaries. Use at the end of any phase or major feature to run
  checks and report PASS, FAIL, or BLOCKED. Do NOT use for authoring feature code.
---

# Verification Audit

Performs independent, evidence-based verification before any phase can be marked complete.

## Activation Rules
- **Activate when:** Auditing a completed phase, verifying `AGENTS.md`/skill/doc integrity, validating API/DB contracts, or verifying test results before user sign-off.
- **Do NOT activate for:** Writing application code or fixing bugs directly (report exact failures for the implementation step to fix).

## Audit Checklist
1. **Phase boundary check:** Confirm no unapproved future-phase code, endpoints, or dependencies were introduced.
2. **Existing files & Git safety:** Confirm unrelated user files and pre-existing Git state were not altered unexpectedly.
3. **Contract & doc alignment:** Verify schemas, ADRs (`DECISIONS.md`), `ARCHITECTURE.md`, `IMPLEMENTATION_STATUS.md`, and `PROJECT_HISTORY.md` agree (and ensure any new feature/fix appended a compact entry to `PROJECT_HISTORY.md`).
4. **Actual test execution:** Run real test/lint/validation commands (unit, integration, failure cases). Never mark `PASS` from memory or skipped tests.
5. **Security & mock guard:** Verify upload validation, path/subprocess safety, secrets hygiene, and production mock-provider rejection where applicable.

## Output Format
Always report:
- Checks/commands actually executed and their exact outputs.
- Per-criterion status: `PASS`, `FAIL`, or `BLOCKED` (with exact reason/gap).
- Overall phase verdict: `PASS`, `FAIL`, or `BLOCKED`.
