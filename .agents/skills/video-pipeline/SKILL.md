---
name: video-pipeline
description: >-
  FFmpeg and ffprobe media processing, streaming upload inspection, audio
  extraction, thumbnails, timestamp-accurate trimming, 9:16 exports, subprocess
  timeouts, and temp-file cleanup. Use for any media-handling code. Do NOT use
  for Whisper transcription or LLM transcript analysis.
---

# Video Pipeline

Governs safe, bounded, timestamp-accurate media processing via FFmpeg and `ffprobe`.

## Activation Rules
- **Activate when:** Implementing upload inspection, metadata probing, audio extraction, thumbnail generation, clip trimming, subtitle burn-in, 9:16 rendering, or future visual frame extraction.
- **Do NOT activate for:** Speech-to-text model calls (`ai-content-intelligence` / transcription) or HTTP upload routing (`backend-engineering`).

## Mandatory Safeguards
1. **Validation before processing:** Verify magic bytes + `ffprobe` container/codec streams, and enforce configured `MAX_UPLOAD_BYTES` and `MAX_VIDEO_DURATION_SECONDS` before queueing heavy jobs.
2. **Safe subprocess execution:** Invoke `ffmpeg`/`ffprobe` exclusively via argument lists (`asyncio.create_subprocess_exec` or `subprocess.run([...], shell=False)`). Never interpolate raw user strings or use `shell=True`.
3. **Path confinement:** Read/write only via UUID storage keys resolved strictly inside configured storage/temp root directories.
4. **Timeouts & resource bounds:** Every `ffprobe` and `ffmpeg` command MUST have an explicit timeout and capture `stderr` for structured diagnostics on non-zero exit.
5. **Cleanup & non-destructive output:** Always wrap temporary working directories in `try/finally` cleanup, backed by a scheduled orphan-temp sweeper. Never overwrite source media; write derived audio, thumbnails, and exports to new keys.
6. **Timestamp precision & visual hook:** Preserve millisecond timestamps (`start_ms`, `end_ms`) across probing, extraction, and exports. Keep frame/scene sampling hooks aligned with `MediaContext` for future OpenCV integration.

## Verification
- Test against tiny synthetic FFmpeg fixtures (valid clip, audio-only/no-video, corrupt header, timeout simulation, and guaranteed temp-dir cleanup on failure).
