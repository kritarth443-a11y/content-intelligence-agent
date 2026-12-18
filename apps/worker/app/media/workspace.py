from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import shutil
import tempfile
import time
from types import TracebackType
import uuid


@dataclass(slots=True)
class TempMediaWorkspace:
    """Isolated per-job scratch directory with deterministic try/finally cleanup."""

    video_id: uuid.UUID | str
    temp_root: Path | None = None
    prefix: str = "cia_media_"
    root: Path = field(init=False)
    source_dir: Path = field(init=False)
    artifacts_dir: Path = field(init=False)
    _closed: bool = field(init=False, default=False)

    def __post_init__(self) -> None:
        base_dir = Path(tempfile.gettempdir()) if self.temp_root is None else Path(self.temp_root)
        base_dir.mkdir(parents=True, exist_ok=True)
        unique_dir = f"{self.prefix}{self.video_id}_{uuid.uuid4().hex[:8]}"
        self.root = base_dir.resolve() / unique_dir
        self.source_dir = self.root / "source"
        self.artifacts_dir = self.root / "artifacts"
        self.source_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        if not self._closed:
            shutil.rmtree(self.root, ignore_errors=True)
            self._closed = True

    def __enter__(self) -> TempMediaWorkspace:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    async def __aenter__(self) -> TempMediaWorkspace:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()


def sweep_stale_workspaces(
    temp_root: Path | None = None,
    *,
    max_age_seconds: float = 3600.0,
    prefix: str = "cia_media_",
    now_ts: float | None = None,
) -> int:
    """Remove abandoned media scratch directories older than max_age_seconds."""
    base_dir = Path(tempfile.gettempdir()) if temp_root is None else Path(temp_root)
    if not base_dir.is_dir():
        return 0

    current_ts = time.time() if now_ts is None else now_ts
    cutoff_ts = current_ts - max(0.0, max_age_seconds)
    removed = 0

    for entry in base_dir.iterdir():
        if not entry.is_dir() or not entry.name.startswith(prefix):
            continue
        try:
            mtime = entry.stat().st_mtime
        except OSError:
            continue
        if mtime <= cutoff_ts:
            shutil.rmtree(entry, ignore_errors=True)
            removed += 1

    return removed
