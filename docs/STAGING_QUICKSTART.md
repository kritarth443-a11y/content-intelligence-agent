# Staging Quickstart — Real AI, Whisper & Managed Cloud Stack

**Goal:** Stand up a live staging deployment of Content Intelligence Agent using managed free/low-cost cloud services, real `faster-whisper` transcription, and real Gemini API intelligence — then complete a 5-minute end-to-end smoke check with a real 30–60s video.

---

## 1. Provision External Services

### A. Neon PostgreSQL (TLS Required)
1. Create a Neon project (PostgreSQL 16) and database `content_intelligence`.
2. Copy the **async** SQLAlchemy connection string (replace `postgresql://` with `postgresql+asyncpg://` and keep `sslmode=require`):
   ```env
   DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@ep-xxxx.us-east-2.aws.neon.tech/content_intelligence?sslmode=require
   ALLOW_NON_TLS_DB_IN_PRIVATE_VPC=false
   ```

### B. Redis Cloud (TLS Required)
1. Create a Redis Cloud database (enable TLS if supported by your plan; if using a private VPC plain-TCP endpoint inside your host network, explicitly set `ALLOW_NON_TLS_REDIS_IN_PRIVATE_VPC=true`).
2. Copy the connection URL:
   ```env
   REDIS_URL=rediss://default:PASSWORD@redis-xxxxx.c1.us-east-1-2.ec2.cloud.redislabs.com:12345/0
   ALLOW_NON_TLS_REDIS_IN_PRIVATE_VPC=false
   ```
3. Note: `ARQ_POLL_DELAY_SECONDS=1.0` (or `2.0` on strict free-tier command quotas) keeps idle Redis operations low while staying responsive.

### C. Cloudflare R2 (Object Storage)
> **Important Config Note:** The backend Pydantic config accepts `STORAGE_BACKEND=s3` for all S3-compatible providers (including Cloudflare R2). Set `STORAGE_BACKEND=s3` and point `S3_ENDPOINT_URL` to your R2 endpoint.

1. Create an R2 bucket (e.g., `cia-staging-media`).
2. Apply CORS & lifecycle rules from [r2-cors-and-lifecycle.json](../infra/deploy/r2-cors-and-lifecycle.json) (update `AllowedOrigins` to match your Vercel URL).
3. Create an R2 API Token with **Object Read & Write** scoped strictly to `cia-staging-media`.
   ```env
   STORAGE_BACKEND=s3
   S3_BUCKET=cia-staging-media
   S3_REGION=auto
   S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
   S3_ACCESS_KEY_ID=<R2_ACCESS_KEY_ID>
   S3_SECRET_ACCESS_KEY=<R2_SECRET_ACCESS_KEY>
   PRESIGNED_URL_TTL_SECONDS=900
   ```

### D. Gemini API & Real `faster-whisper`
- `worker.prod.Dockerfile` installs `.[transcription]` (`faster-whisper`) by default via `ARG INSTALL_WHISPER=true` — **model weights are NOT baked into the image**.
- Weights download once at runtime into `/var/cache/whisper` (mount a persistent Docker volume there to avoid re-downloading on restarts).
- `GeminiHTTPProvider` reads `LLM_MODEL_ID` (primary) and falls back to `LLM_MODEL` if unset, defaulting to `gemini-2.5-flash`.
  ```env
  LLM_PROVIDER=gemini
  LLM_MODEL_ID=gemini-2.5-flash
  GEMINI_API_KEY=<YOUR_GEMINI_API_KEY>

  TRANSCRIPTION_PROVIDER=faster_whisper
  TRANSCRIPTION_MODEL_SIZE=base
  TRANSCRIPTION_DEVICE=cpu
  TRANSCRIPTION_COMPUTE_TYPE=int8
  WHISPER_CACHE_DIR=/var/cache/whisper
  TRANSCRIPTION_DOWNLOAD_ROOT=/var/cache/whisper
  ```
  *(Use `TRANSCRIPTION_MODEL_SIZE=tiny` on very low-RAM staging VMs.)*

---

## 2. Copy-Paste Staging `.env.prod` Template

Create `.env.prod` on your Docker host (never commit `.env.prod`):

```env
ENV=staging
DEBUG=false
LOG_LEVEL=INFO
API_VERSION=0.1.0

AUTH_MODE=strict
ALLOW_DEV_AUTH_BYPASS=false
ALLOW_MOCK_PROVIDERS=false
DEBUG_LOCAL_OUTBOX=false
COOKIE_SECURE=true
APP_BASE_URL=https://cia-staging.vercel.app
CORS_ORIGINS=["https://cia-staging.vercel.app"]
TRUSTED_PROXY_IPS=["127.0.0.1","10.0.0.0/8"]

# Generate each with: openssl rand -hex 32
SECRET_KEY=<32+_random_hex_chars>
SESSION_SECRET=<32+_random_hex_chars>
INTEGRATION_ENCRYPTION_KEY=<32+_random_hex_chars>
OPS_METRICS_TOKEN=<32+_random_hex_chars>

DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@ep-xxxx.aws.neon.tech/content_intelligence?sslmode=require
DB_POOL_SIZE=5
DB_MAX_OVERFLOW=10
DB_STATEMENT_TIMEOUT_MS=15000

REDIS_URL=rediss://default:PASSWORD@redis-xxxxx.cloud.redislabs.com:PORT/0

STORAGE_BACKEND=s3
S3_BUCKET=cia-staging-media
S3_REGION=auto
S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
S3_ACCESS_KEY_ID=<R2_ACCESS_KEY_ID>
S3_SECRET_ACCESS_KEY=<R2_SECRET_ACCESS_KEY>
PRESIGNED_URL_TTL_SECONDS=900

LLM_PROVIDER=gemini
LLM_MODEL_ID=gemini-2.5-flash
GEMINI_API_KEY=<YOUR_GEMINI_API_KEY>

TRANSCRIPTION_PROVIDER=faster_whisper
TRANSCRIPTION_MODEL_SIZE=base
TRANSCRIPTION_DEVICE=cpu
TRANSCRIPTION_COMPUTE_TYPE=int8
WHISPER_CACHE_DIR=/var/cache/whisper
TRANSCRIPTION_DOWNLOAD_ROOT=/var/cache/whisper

# Optional for staging without ClamAV daemon:
MALWARE_SCANNER_MODE=noop
ALLOW_UNSCANNED_UPLOADS_IN_PROD=true

ERROR_TRACKER_BACKEND=null
RATE_LIMIT_ENABLED=true
ENABLE_HSTS=true

WEB_CONCURRENCY=1
WORKER_IO_CONCURRENCY=2
WORKER_MEDIA_CONCURRENCY=1
FFMPEG_THREADS=2
ARQ_MAX_TRIES=3
ARQ_JOB_TIMEOUT_SECONDS=900
ARQ_POLL_DELAY_SECONDS=1.0
EXPORT_FFMPEG_TIMEOUT_SECONDS=600
NEXT_PUBLIC_API_BASE_URL=https://api-staging.yourdomain.com
```

---

## 3. Deploy Backend (`docker-compose.prod.yml` + Caddy) & Frontend (Vercel)

### A. Backend & Workers (Linux VM / VPS)
1. Update domains inside [Caddyfile.prod.example](../infra/deploy/Caddyfile.prod.example) to point `api-staging.yourdomain.com` -> `api:8000`.
2. Build, run Alembic migrations (`0001` -> `0010`), and start services:
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod config >/dev/null
   docker compose -f docker-compose.prod.yml --env-file .env.prod build api worker-io worker-media
   docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm api alembic upgrade head
   docker compose -f docker-compose.prod.yml --env-file .env.prod --profile proxy up -d api worker-io worker-media caddy
   ```
   *(To skip `faster-whisper` on a lightweight API-only build test, pass `--build-arg INSTALL_WHISPER=false`.)*
3. Confirm health:
   ```bash
   curl -fsS https://api-staging.yourdomain.com/api/v1/health/live
   curl -fsS https://api-staging.yourdomain.com/api/v1/health/ready
   ```

### B. Frontend (`apps/web` on Vercel)
1. Import the GitHub repository in Vercel and set **Root Directory** to `apps/web`.
2. Set Environment Variable:
   - `NEXT_PUBLIC_API_BASE_URL=https://api-staging.yourdomain.com`
3. Deploy and verify the live `/login` page shows backend readiness.

---

## 4. 5-Minute Real-Video Smoke Checklist

Run against your live staging URL with a real **30–60 second MP4 containing clear speech**:

- [ ] **Auth & Workspace:** Register/sign in, confirm session cookie & active workspace switcher work.
- [ ] **Real Upload & Media Probe:** Create project -> upload real 30–60s MP4 -> confirm `probe_video_metadata` extracts duration/resolution/audio (`16 kHz` WAV asset ready).
- [ ] **Real `faster-whisper` Transcription:** Trigger transcription -> verify timestamped segments appear accurately in `/analysis` (first run downloads `tiny`/`base` model weights into `/var/cache/whisper`).
- [ ] **Real Gemini Intelligence & Clips:** Run Content Intelligence -> verify grounded summary/topics/key moments -> run Clip Discovery (`/clips`) -> verify 7-signal explainable scores (no virality guarantees) -> approve 1 clip.
- [ ] **Real Publishing Copy:** Generate Publishing Package on the approved clip (`/clips/[clipId]/publishing`) -> confirm hooks, titles, captions, hashtags, CTAs render and export to `.md`/`.txt`/`.json`.
- [ ] **Real 9:16 Video Export:** Open Export Studio (`/exports`) -> render 9:16 MP4 with subtitles -> verify playable HTML5 preview & `Download MP4` / `Download .SRT`.
- [ ] **Real Style Coach:** Open `/style-coach` -> upload a short reference clip (accept attestation) -> extract blueprint -> generate coaching report on your project video -> confirm alignment score + timestamped checklist + auto-cleanup of reference source.
- [ ] **Ops & Cost Check:** Open `/settings` -> **Cost & Caps** (verify `cost_ledger_events` populated) and **Operations & DLQ** (confirm `active_worker_heartbeats >= 2`, `pending_dlq: 0`).
