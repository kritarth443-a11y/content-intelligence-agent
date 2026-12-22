# CDN & Caching Policy (Production Baseline)

| Route / Asset Class | `Cache-Control` Policy | Rationale |
|---|---|---|
| `/_next/static/*` | `public, max-age=31536000, immutable` | Content-hashed immutable JS/CSS chunks |
| `/api/v1/health/*` | `no-store` | Live readiness/liveness must never cache stale state |
| `/api/v1/auth/*`, `/api/v1/ops/*`, `/api/v1/workspaces/*` | `private, no-store` | Tenant-sensitive & cookie-authenticated responses |
| Signed R2 Object Downloads (`workspaces/{ws_id}/...`) | `private, max-age=300` | Presigned URLs expire `<= 900s`; `Vary: Range` supported for MP4 scrubbing |
| Public Marketing Assets / Favicons | `public, max-age=86400, stale-while-revalidate=3600` | Low origin load without exposing tenant state |
