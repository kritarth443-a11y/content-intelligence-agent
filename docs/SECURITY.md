# Security Architecture & Controls

## 1. Threat Surface Overview
Processing untrusted creator video files, executing FFmpeg subprocesses, calling external LLM providers, and serving multi-tenant SaaS assets introduces high-risk boundaries that must be hardened by design.

---

## 2. Upload & Storage Security
1. **Streaming / Chunked Uploads:** Uploads stream to `StorageBackend` in bounded chunks with running byte counters—aborting immediately if `MAX_UPLOAD_BYTES` is exceeded rather than buffering in RAM.
2. **Multi-Layer File Validation:**
   - Extension and MIME allowlist (`mp4`, `mov`, `mkv`, `webm` as configured).
   - Header **magic-byte verification** before storing permanently.
   - `ffprobe` inspection verifying valid media container, video/audio streams, and duration within `MAX_VIDEO_DURATION_SECONDS`.
3. **UUID Keys & Path Confinement:**
   - Storage paths use server-generated UUIDs (`media/{project_uuid}/{asset_uuid}.{ext}`).
   - User-supplied filenames are sanitized for display metadata only and never touch filesystem paths.
   - `LocalStorage` resolves every path and asserts `resolved_path.is_relative_to(storage_root)`.

---

## 3. Safe Media Subprocess Execution
- Invoke `ffmpeg` and `ffprobe` exclusively via argument lists (`asyncio.create_subprocess_exec`, `shell=False`).
- Never pass unvalidated user strings into FFmpeg filter graphs or metadata flags.
- Enforce explicit timeouts on every `ffprobe` and `ffmpeg` invocation to prevent resource-exhaustion hangs on crafted files.
- Isolate per-job scratch files in unique temporary directories, deleted unconditionally in `try/finally` plus periodic orphan sweeps.

---

## 4. Secrets, Providers & Environment Isolation
- Never commit `.env` files, API keys, DB passwords, or signed URLs; load strictly via environment variables.
- Redact credentials and auth headers from structured logs.
- **Production Mock Guard:** Application startup in `ENV=production` MUST abort if `LLM_PROVIDER=mock` or `TRANSCRIPTION_PROVIDER=mock` is set.

---

## 5. Multi-Tenant Access Control (Phase 10+)
- Every project, media asset, transcript, clip, and export must enforce workspace/user ownership authorization on all read/write/download routes (preventing IDOR).
- Pre-signed short-lived URLs or authenticated streaming endpoints for media downloads in production.
- Automated dependency auditing (`pip-audit` / `npm audit`) integrated into Phase 12 readiness gates.
