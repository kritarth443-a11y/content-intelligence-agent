from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
import shutil
import time

from app.media.errors import MediaErrorCode, MediaProcessingError


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Result captured from an executed media subprocess."""

    returncode: int
    stdout: bytes
    stderr: bytes
    elapsed_ms: int


def truncate_stderr(stderr_bytes: bytes, limit: int = 300) -> str:
    """Decode and bound subprocess stderr previews to avoid log amplification."""
    collapsed = " ".join(stderr_bytes.decode("utf-8", errors="replace").split())
    return collapsed[:limit]


def _resolve_existing_ancestor(target_path: Path) -> Path:
    probe = target_path.resolve()
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return probe


def ensure_sufficient_disk_space(
    target_path: Path,
    min_free_bytes: int,
    *,
    stage: str | None = "validating_source",
) -> int:
    """Fail fast if host volume free disk space drops below the safety threshold."""
    probe = _resolve_existing_ancestor(target_path)
    usage = shutil.disk_usage(probe)
    if min_free_bytes > 0 and usage.free < min_free_bytes:
        raise MediaProcessingError(
            MediaErrorCode.INSUFFICIENT_DISK_SPACE,
            f"Insufficient free disk space ({usage.free} bytes available < {min_free_bytes} bytes required).",
            retryable=True,
            stage=stage,
        )
    return usage.free


async def run_media_command(
    argv: Sequence[str],
    *,
    timeout_seconds: float,
    exec_error_code: str,
    timeout_error_code: str,
    stage: str | None = None,
) -> CommandResult:
    """Execute a media CLI tool safely with explicit argv (never shell=True) and hard timeout."""
    if not argv:
        raise MediaProcessingError(
            exec_error_code,
            "Media command argv cannot be empty.",
            retryable=False,
            stage=stage,
        )
    if timeout_seconds <= 0:
        raise MediaProcessingError(
            exec_error_code,
            "Media command timeout_seconds must be positive.",
            retryable=False,
            stage=stage,
        )

    binary = argv[0]
    started = time.monotonic()

    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        raise MediaProcessingError(
            exec_error_code,
            f"Failed to start {binary}: {type(exc).__name__}",
            retryable=True,
            stage=stage,
        ) from exc

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout_seconds,
        )
    except TimeoutError as exc:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        await proc.wait()
        raise MediaProcessingError(
            timeout_error_code,
            f"{binary} exceeded timeout of {timeout_seconds}s.",
            retryable=True,
            stage=stage,
        ) from exc

    elapsed_ms = max(0, int((time.monotonic() - started) * 1000))
    return CommandResult(
        returncode=int(proc.returncode or 0),
        stdout=stdout_bytes,
        stderr=stderr_bytes,
        elapsed_ms=elapsed_ms,
    )
