---
name: security-engineering
description: >-
  Upload security, magic-byte validation, path confinement, safe subprocess
  execution, secrets management, auth/authorization, and mock-provider guards.
  Use when handling file uploads, media paths, user auth, secrets, or API input
  validation. Do NOT use for general UI layout or LLM prompt wording.
---

# Security Engineering

Embeds security controls into upload ingestion, media processing, AI adapters, and multi-tenant SaaS access.

## Activation Rules
- **Activate when:** Implementing file uploads, storage paths, FFmpeg invocations, environment secrets, authentication, authorization, or dependency audits.
- **Do NOT activate for:** Visual UI design (`ui-ux-design`) or database indexing (`database-engineering`).

## Non-Negotiable Controls
1. **Untrusted uploads:** Never trust `Content-Type` or filename extensions alone. Validate header **magic bytes** AND `ffprobe` container/stream metadata; enforce strict max byte size and max duration limits.
2. **Path confinement:** Store files under server-generated UUID keys (`StorageBackend`). Resolve paths with `.resolve()` and verify `is_relative_to(root)` to block path traversal.
3. **Command injection prevention:** Execute `ffmpeg`/`ffprobe` via argument lists with `shell=False` and explicit timeouts. Never pass unvalidated user metadata into filter strings without escaping/allowlisting.
4. **Secrets & mock isolation:** Never hardcode secrets or log tokens/URLs with credentials. Fail fast at startup if `ENV=production` configures `MockLLMProvider` or `MockTranscriptionProvider`.
5. **Tenant isolation (Phase 10+):** Enforce workspace/project ownership checks on every read, analysis, export, and download endpoint (prevent IDOR).

## Verification
- Run negative security tests (path traversal key, spoofed `.mp4` magic bytes, oversized stream, `ENV=production` with mock provider) and inspect dependency vulnerability reports.
