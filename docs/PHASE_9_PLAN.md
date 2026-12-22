# Phase 9 Implementation Plan — Video Editing & Export (Sections 9.1–9.6)

**Status:** PLANNED  
**Last updated:** 2026-12-22  
**Target Branch:** `main` (`origin/main`)  
**Migration Chain:** `0006_phase8_publishing_tables` -> `0007_phase9_video_editing_export_tables`

---

## 1. Scope & Non-Goals

Phase 9 builds real, non-destructive video editing, styled subtitle burning & SRT export, template/brand customization, quality verification, Range-capable video streaming, and Export Studio UI strictly for **approved** clip candidates (`ClipCandidate.review_status == "approved"`):
- **9.1** Frame-accurate FFmpeg trimming (`setpts`/`asetpts`), multi-segment splicing/concat (`anullsrc` fallback when audio absent), optional `loudnorm`, safe `afade` clamping
- **9.2** Aspect ratio framing (`9:16`, `16:9`, `1:1`) × even-dimension resolutions (`720p`, `1080p`, `2160p`)
- **9.3** Clip-relative editable subtitles (`SubtitleTrack`), line wrapping, monotonic non-overlapping cue validation, UTF-8 `.srt` export, styled `.ass` burn-in with ASS override-tag neutralization & automatic `+intro_duration_ms` render offset
- **9.4** Built-in & custom templates (`ExportTemplate`) + workspace-scoped branding assets (`BrandAsset`: `.png`/`.jpg`/`.webp` logos, `.mp4`/`.mov`/`.webm` intro/outro clips)
- **9.5** Format & quality encoding presets (`mp4` `libx264`/`aac`, `mov` `libx264`/`aac`, `webm` `libvpx-vp9`/`libopus`, `draft`/`standard`/`high`), streaming `-progress pipe:1` tracking, cancellation, retry, and HTTP `Range` (`206`/`416`) streaming downloads
- **9.6** Automated 6-check post-render quality & A/V sync verifier (`file_integrity`, `timestamps_and_duration`, `av_sync`, `subtitle_timing`, `aspect_ratio_and_dimensions`, `encoding_quality`) gating completion

### Explicit Non-Goals (Deferred to Phases 10–12)
- No multi-user authentication, login, billing, or team RBAC (Phase 10)
- No live YouTube/Instagram/TikTok upload APIs or social analytics (Phase 11)
- No S3/R2 signed-URL production infrastructure wiring (Phase 12; signed-URL seam documented)

---

## 2. Architecture, Security & Boundaries

- **Strict `apps/api/` <-> `apps/worker/` separation:** `apps/api/` NEVER imports `apps/worker/`. API-side subtitle rebasing/validation/SRT serialization, template color/font allowlists, and resolution math live cleanly in `apps/api/app/domain/editing_rules.py`.
- **Storage & Brand Assets:** `apps/api/app/infrastructure/storage/keys.py` expands safe storage extensions to include derived sidecars (`.srt`) and brand assets (`.png`, `.jpg`, `.jpeg`, `.webp`, `.wav`) alongside video formats (`.mp4`, `.mov`, `.mkv`, `.webm`). `StorageBackend` adds chunked `open_read_range(key, start, end)` so HTTP `206 Partial Content` never buffers entire MP4 files into RAM.
- **FFmpeg Subprocess Hardening:**
  - `list[str]` argv ONLY (`shell=False`), `-nostdin`, `-protocol_whitelist file,pipe`, `-hide_banner`, `-progress pipe:1`, `-nostats`.
  - Temp scratch workspace confined via `TempMediaWorkspace` (`cwd=workspace.root`), short alphanumeric local filenames (`source.mp4`, `logo.png`, `intro.mp4`, `outro.mp4`, `subs.ass`, `output.mp4`), dedicated FFmpeg filter-value escaping, and guaranteed `try/finally` cleanup on success, timeout (`kill()`+`wait()`), cancellation, and failed verification.
  - Pre-flight disk check (`ensure_sufficient_disk_space`) before rendering.

---

## 3. Quality Verification Thresholds (Section 9.6)

Every rendered artifact runs through `verify_rendered_export(...)` BEFORE publishing to `StorageBackend` or marking `ExportJob.status = "completed"`:
1. **`file_integrity`:** non-empty file + `ffprobe` parses container & video stream without errors.
2. **`timestamps_and_duration`:** `|actual_duration_ms - expected_total_ms| <= max(500, int(expected_total_ms * 0.02))`.
3. **`av_sync`:** when source audio expected, checks `|video_duration_ms - audio_duration_ms| <= 350` ms and `|video_start_ms - audio_start_ms| <= 150` ms; emits `warn` when source lacks audio.
4. **`subtitle_timing`:** validates clip-relative cues (`0 <= start_ms < end_ms <= clip_duration_ms`, strictly non-overlapping, non-empty text).
5. **`aspect_ratio_and_dimensions`:** exact even width & height matching target matrix + DAR check.
6. **`encoding_quality`:** expected video/audio codec per container (`h264`/`aac` for `mp4`/`mov`, `vp9`/`opus` for `webm`), `yuv420p` pixel format for `mp4`/`mov`, non-zero bitrate, and `48000` Hz audio sample rate.

Any `fail` check triggers cleanup of the corrupt temp artifact and sets `ExportJob.status = "failed"` cleanly.

---

## 4. Checkpoint Split

### Checkpoint 9A — DB Models, Migration `0007`, Schemas, Subtitles, FFmpeg Builder, Progress & Quality Verifier
- `docs/PHASE_9_PLAN.md`
- `apps/api/app/domain/ingestion.py` (Phase 9 enums)
- `apps/api/app/infrastructure/db/models.py` (`BrandAsset`, `ExportTemplate`, `SubtitleTrack`, `ExportJob`)
- `apps/api/alembic/versions/0007_phase9_video_editing_export_tables.py`
- `apps/api/tests/test_phase9_export_models.py`
- `apps/worker/app/editing/{__init__.py,schemas.py,templates.py,subtitles.py,ffmpeg_builder.py,progress.py,verify.py}`
- `apps/worker/tests/test_editing_core.py`

### Checkpoint 9B — Orchestrator, ARQ Job, Storage Range Streaming & FastAPI Routes
- `apps/worker/app/editing/pipeline.py`
- `apps/worker/app/jobs/render_export.py`
- `apps/worker/app/{config.py,main.py}`
- `apps/worker/tests/test_editing_pipeline.py`
- `apps/api/app/infrastructure/storage/{base.py,keys.py,local.py,s3.py}`
- `apps/api/app/domain/{jobs.py,editing_rules.py}`
- `apps/api/app/infrastructure/queue/arq_client.py`
- `apps/api/app/api/v1/{schemas.py,exports.py,router.py}`
- `apps/api/app/api/deps.py`
- `apps/api/app/services/export_service.py`
- `apps/api/tests/test_exports_api.py`

### Checkpoint 9C — Export Studio UI, ClipsView/PublishingView Handoffs, Audit & Docs
- `apps/web/lib/{api-client.ts,navigation.ts}`
- `apps/web/components/shell/Sidebar.tsx`
- `apps/web/components/{clips/ClipsView.tsx,publishing/PublishingView.tsx}`
- `apps/web/components/exports/{ExportStudioView.tsx,constants.ts,index.ts}`
- `apps/web/app/exports/page.tsx`
- `apps/web/tests/{app-shell.test.tsx,routes.test.tsx,exports.test.tsx}`
- `docs/{IMPLEMENTATION_STATUS.md,KNOWN_ISSUES.md}`
