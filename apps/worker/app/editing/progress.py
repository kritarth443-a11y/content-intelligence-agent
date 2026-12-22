from __future__ import annotations

from dataclasses import dataclass
import time


@dataclass(frozen=True, slots=True)
class RenderProgressSnapshot:
    out_time_ms: int
    progress_pct: int
    fps: float | None
    speed: float | None
    eta_seconds: int | None
    is_end: bool = False


class FFmpegProgressParser:
    """Incremental parser for FFmpeg `-progress pipe:1` key=value stream lines."""

    def __init__(self, expected_duration_ms: int, *, started_monotonic: float | None = None) -> None:
        self._expected_ms = max(1, int(expected_duration_ms))
        self._started = time.monotonic() if started_monotonic is None else started_monotonic
        self._out_time_ms = 0
        self._fps: float | None = None
        self._speed: float | None = None

    @staticmethod
    def _parse_time_str_ms(raw: str) -> int | None:
        text = raw.strip()
        if not text or text.upper() == "N/A":
            return None
        parts = text.split(":")
        if len(parts) != 3:
            return None
        try:
            hours = float(parts[0])
            minutes = float(parts[1])
            seconds = float(parts[2])
        except ValueError:
            return None
        total_ms = int(round((hours * 3600 + minutes * 60 + seconds) * 1000))
        return max(0, total_ms)

    def feed_line(
        self, line: str, *, now_monotonic: float | None = None
    ) -> RenderProgressSnapshot | None:
        text = line.strip()
        if not text or "=" not in text:
            return None

        key, value = text.split("=", 1)
        key = key.strip()
        value = value.strip()

        if key == "fps" and value.upper() != "N/A":
            try:
                parsed_fps = float(value)
                self._fps = round(parsed_fps, 2) if parsed_fps >= 0 else None
            except ValueError:
                pass
        elif key == "speed" and value.upper() != "N/A":
            cleaned_speed = value.rstrip("xX").strip()
            try:
                parsed_speed = float(cleaned_speed)
                self._speed = parsed_speed if parsed_speed > 0 else None
            except ValueError:
                pass
        elif key in {"out_time_us", "out_time_ms"} and value.upper() != "N/A":
            # In FFmpeg -progress, both out_time_us and out_time_ms are reported in microseconds.
            try:
                raw_us = int(value)
                if raw_us >= 0:
                    self._out_time_ms = raw_us // 1000
            except ValueError:
                pass
        elif key == "out_time":
            parsed = self._parse_time_str_ms(value)
            if parsed is not None:
                self._out_time_ms = parsed

        if key != "progress":
            return None

        is_end = value == "end"
        if is_end:
            pct = 100
            eta = 0
        else:
            raw_pct = int(round((self._out_time_ms / self._expected_ms) * 100))
            pct = max(0, min(99, raw_pct))
            remaining_ms = max(0, self._expected_ms - self._out_time_ms)
            if self._speed and self._speed > 0:
                eta = int(round((remaining_ms / 1000.0) / self._speed))
            else:
                elapsed = max(0.1, (time.monotonic() if now_monotonic is None else now_monotonic) - self._started)
                if self._out_time_ms > 200:
                    rate = self._out_time_ms / elapsed
                    eta = max(0, int(round(remaining_ms / rate))) if rate > 0 else None
                else:
                    eta = None

        return RenderProgressSnapshot(
            out_time_ms=self._out_time_ms,
            progress_pct=pct,
            fps=self._fps,
            speed=self._speed,
            eta_seconds=eta,
            is_end=is_end,
        )
