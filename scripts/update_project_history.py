#!/usr/bin/env python3
"""Maintain docs/PROJECT_HISTORY.md automatically from CLI args or Git HEAD."""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import re
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
HISTORY_FILE = REPO_ROOT / "docs" / "PROJECT_HISTORY.md"
START_MARKER = "<!-- PROJECT_HISTORY_LOG_START -->"
END_MARKER = "<!-- PROJECT_HISTORY_LOG_END -->"


def _run_git(args: list[str]) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=str(REPO_ROOT), text=True, stderr=subprocess.DEVNULL
    ).strip()


def _insert_entry(entry_line: str, *, commit_hash: str | None = None, today: str | None = None) -> bool:
    if not HISTORY_FILE.is_file():
        raise FileNotFoundError(f"Missing master ledger file: {HISTORY_FILE}")

    text = HISTORY_FILE.read_text(encoding="utf-8")
    if START_MARKER not in text or END_MARKER not in text:
        raise ValueError("PROJECT_HISTORY.md is missing PROJECT_HISTORY_LOG markers.")

    if commit_hash and f"`{commit_hash}`" in text.split(START_MARKER, 1)[1]:
        return False  # Already recorded idempotently

    day = today or date.today().isoformat()
    text = re.sub(r"^\*\*Last Updated:\*\* .*$", f"**Last Updated:** {day}", text, count=1, flags=re.M)
    if commit_hash:
        text = re.sub(
            r"^\*\*Latest Baseline Commit:\*\* .*$",
            f"**Latest Baseline Commit:** `{commit_hash}` (`main` -> `origin/main`)",
            text,
            count=1,
            flags=re.M,
        )

    before, rest = text.split(START_MARKER, 1)
    updated = f"{before}{START_MARKER}\n{entry_line.rstrip()}{rest}"
    HISTORY_FILE.write_text(updated, encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auto-update or verify docs/PROJECT_HISTORY.md")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--append", help="Append a custom summary entry to docs/PROJECT_HISTORY.md")
    mode.add_argument("--from-git", action="store_true", help="Record the latest Git HEAD commit automatically")
    mode.add_argument(
        "--verify-structure",
        action="store_true",
        help="Verify docs/PROJECT_HISTORY.md exists and contains valid auto-append markers",
    )
    mode.add_argument(
        "--check-diff",
        action="store_true",
        help="Fail if code/infra files changed in HEAD/working tree without touching docs/PROJECT_HISTORY.md",
    )
    parser.add_argument("--title", default="Update", help="Short label used with --append")
    parser.add_argument("--commit", default=None, help="Optional commit hash override")
    args = parser.parse_args(argv)

    if args.verify_structure:
        if not HISTORY_FILE.is_file():
            print("FAIL: docs/PROJECT_HISTORY.md missing", file=sys.stderr)
            return 1
        content = HISTORY_FILE.read_text(encoding="utf-8")
        if START_MARKER not in content or END_MARKER not in content:
            print("FAIL: PROJECT_HISTORY.md missing auto-log markers", file=sys.stderr)
            return 1
        print("OK: docs/PROJECT_HISTORY.md structure valid.")
        return 0

    if args.check_diff:
        try:
            changed = _run_git(["diff", "--name-only", "HEAD~1..HEAD"]).splitlines()
        except Exception:
            changed = []
        code_changed = any(
            p.startswith(("apps/", "infra/", "scripts/", "docker-compose")) for p in changed
        )
        history_changed = "docs/PROJECT_HISTORY.md" in changed
        if code_changed and not history_changed:
            print(
                "NOTICE: Code/infra files changed without updating docs/PROJECT_HISTORY.md. "
                "Run `python scripts/update_project_history.py --from-git`.",
                file=sys.stderr,
            )
            return 1
        print("OK: docs/PROJECT_HISTORY.md sync check passed.")
        return 0

    if args.from_git:
        short_hash = _run_git(["rev-parse", "--short", "HEAD"])
        commit_date = _run_git(["log", "-1", "--format=%ad", "--date=short"])
        subject = _run_git(["log", "-1", "--format=%s"])
        files_raw = _run_git(["diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"]).splitlines()
        top_areas = sorted({f.split("/", 2)[0] if "/" in f else f for f in files_raw})[:5]
        areas_note = f" ({', '.join(top_areas)})" if top_areas else ""
        line = f"- **{commit_date}** | `{short_hash}` | **Commit:** {subject}{areas_note}"
        wrote = _insert_entry(line, commit_hash=short_hash, today=commit_date)
        print("Recorded HEAD commit." if wrote else "HEAD commit already recorded.")
        return 0

    today = date.today().isoformat()
    commit_part = f" `{args.commit}` |" if args.commit else ""
    line = f"- **{today}** |{commit_part} **{args.title}:** {args.append.strip()}"
    _insert_entry(line, commit_hash=args.commit, today=today)
    print("Appended entry to docs/PROJECT_HISTORY.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
