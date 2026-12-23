# India-First Product Strategy & Differentiation Audit

**Date:** 2026-12-24  
**Mode:** Audit & Strategy ONLY (zero feature implementation, zero schema/code changes)  
**Grounded in:** Repo `HEAD` after commit `0c774c3` (Phases 0–10, 11.5, and 12 implemented; Phase 11 not implemented).  
**Status Legend:** `CODE IMPLEMENTED` · `LIVE RUNTIME VERIFIED` · `LIVE/MOCKED PROVIDER` · `PARTIALLY IMPLEMENTED` · `NOT IMPLEMENTED`.

---

## 1. Existing Capability Audit (Code-Grounded on `HEAD`)

### Verified Documentation Inventory
All referenced core documents exist on `HEAD`: `PROJECT_HISTORY.md`, `IMPLEMENTATION_STATUS.md`, `ROADMAP.md`, `ARCHITECTURE.md`, `KNOWN_ISSUES.md`, `CLOUD_E2E_VERIFICATION_REPORT.md`, `PROJECT_SPEC.md`, `AI_COST_STRATEGY.md`, and `SECURITY.md` (plus `STAGING_QUICKSTART.md`, `PHASE_2..12_PLAN.md`, `LAUNCH_CHECKLIST.md`, and runbooks).

### A. Implemented & Live-Verified (Docker / PostgreSQL 16 / Redis 7 / Real FFmpeg 7)
Per [CLOUD_E2E_VERIFICATION_REPORT.md](./CLOUD_E2E_VERIFICATION_REPORT.md) (2026-12-22):
- **Media ingestion & probe (Phases 3–4):** Streaming upload (`initiate/stream/complete`), SHA256 dedup, FFprobe metadata, 16 kHz mono WAV extraction, `VideoAsset` persistence.
- **Real FFmpeg export & Range download (Phase 9):** `apps/worker/app/editing/` (`ffmpeg_builder.py`, `subtitles.py`, `templates.py`, `verify.py`) rendered 720×1280 9:16 H.264/AAC MP4 with burned subtitles + SRT sidecar, passed 6/6 quality checks, and served HTTP `206` Range downloads with `nosniff`.
- **Style Blueprints & Editing Coach (Phase 11.5):** `apps/worker/app/style_coach/` + `apps/api/app/services/style_coach_service.py` — false attestation rejected (`422`), real FFmpeg `scdet`/`silencedetect`/`ebur128` metrics extracted, raw reference physically deleted (`is_source_deleted=true`), deterministic alignment score (`98.20`) and Phase 9 template persisted.
- **Auth, RBAC, tenant isolation & retry (Phase 10/12):** Register/login/`/me`, identical `202` forgot-password, cross-tenant `404` isolation, typed retry with attempt-specific ARQ IDs, ops deep health & bearer-gated metrics, Postgres dump/restore (36 tables, Alembic head `0010_phase12_cost_dlq_feedback_and_perf_indexes`).

### B. Implemented & Mocked / Pending Real AI & External Runtime
- **Transcription (Phase 5):** `apps/worker/app/transcription/faster_whisper_adapter.py` (`CODE IMPLEMENTED`, `LIVE/FAKE` in Docker). Lazy CTranslate2 CPU `int8` adapter (`model_size="base"`, `beam_size=5`, `vad_filter=True`). `worker.prod.Dockerfile` now supports `ARG INSTALL_WHISPER=true` and `docker-compose.prod.yml` mounts `whisper_cache:/var/cache/whisper`, but **zero real `faster-whisper` audio inference has run yet**.
- **Content Intelligence (Phase 6):** `apps/worker/app/intelligence/` (`CODE IMPLEMENTED`, `LIVE/FAKE` in Docker). `GeminiHTTPProvider` in `providers.py` reads `GEMINI_API_KEY` + `LLM_MODEL_ID`/`LLM_MODEL` (default `gemini-2.5-flash`), but **zero live Gemini calls have been executed**.
- **Clip Intelligence (Phase 7):** `apps/worker/app/clips/` (`CODE IMPLEMENTED`, `LIVE/MOCKED LLM`). 7-dimension weighted rubric (weights sum to `1.0`), sentence-safe boundary editing/reset, and `409` approval gates are live-verified; real LLM clip evaluation is pending.
- **Publishing Copy (Phase 8):** `apps/worker/app/publishing/` (`CODE IMPLEMENTED`, `LIVE/MOCKED LLM`). 5 caption modes, virality-guarantee scrubbing, hashtag denylist, `PublishingRevision`, `409` overwrite guard, and `md`/`txt`/`json` exports work; real LLM copy quality is pending.
- **Cloudflare R2 / S3 storage & malware/error/email seams (Phase 12):** `apps/api/app/infrastructure/storage/s3.py` (`STORAGE_BACKEND=s3`), ClamAV, Sentry, SMTP, and Neon/Redis Cloud are **code implemented, live cloud deployment pending**.

### C. Partially Implemented
- **Pricing & Billing Seam:** `apps/api/app/services/quotas.py` defines `PlanLimits` with `display_price_monthly_cents: int | None = None` and `currency: str | None = None` (currency-agnostic seam, currently preview USD cost caps only: `$2/$25/$100`). `apps/api/app/services/billing.py` defines `BillingProvider` Protocol + HMAC replay protection, but only `NoOpBillingProvider` (`501 BILLING_PROVIDER_NOT_CONFIGURED`) is active. **Razorpay/Stripe checkout & UPI billing are NOT wired.**
- **Cost Transparency:** `apps/api/app/services/cost_control.py` implements `COST_UNIT_RATES_USD` (`llm_gemini_flash_*`, `transcription_cpu_per_minute`, `video_export_per_minute`, `r2_storage_per_gb_month`) and `CostCircuitBreakerService` with `CostLedgerEvent`. Internal USD accounting works; **creator-facing INR/credit estimates before clicking Run are missing**.
- **Subtitle Font Pipeline:** `apps/worker/app/editing/schemas.py:17-23` allowlists only `("DejaVu Sans", "Liberation Sans", "Noto Sans", "Arial", "Inter")`. Both `infra/docker/worker.Dockerfile` and `infra/docker/worker.prod.Dockerfile` install only `ffmpeg` — **zero Indic Noto font packages** (`Noto Sans Devanagari`, Tamil, Telugu, Bengali, Kannada, Malayalam, Gujarati).
- **Clip Heuristic Scoring:** `apps/worker/app/clips/scoring.py:13-20` regexes (`_HOOK_STRONG_RE`, `_STORY_ARC_RE`) are **English-only**.

### D. Genuine Product Gaps (`NOT IMPLEMENTED`)
- **Phase 11 Performance Analytics & Feedback Loop:** Explicitly not implemented; no YouTube/Instagram/TikTok analytics ingestion or clip-outcome learning loop.
- **Speaker Diarization:** `faster_whisper_adapter.py:111` hardcodes `speaker_label=None`. Long bilingual podcasts/interviews cannot separate Host vs Guest.
- **Indic ASR & Code-Switching Router:** No Indic-specialized STT adapter (e.g., Sarvam Saaras, IndicConformer, Gemini Audio fallback), no Romanized ↔ native-script transliteration, no Hinglish/Tanglish/Tenglish quality controls.
- **Indic `libass` Shaping/Rendering Verification:** No Indic fonts installed in worker images, no HarfBuzz/libass complex-script rendering tests (matras/conjuncts in Devanagari, Tamil, Telugu, Bengali, etc.).
- **Education / Local Business Modes:** No formula/equation/slide preservation, no concept-boundary detector, no local-business offer/address/CTA templates.
- **Low-Bandwidth Mobile-First Capture/Upload:** Resumable TUS/multipart chunk retry UI and audio-first proxy preview are not built (current upload is single-stream `initiate/stream/complete`).
- **Regional Language Localization:** UI and publishing prompts are English-first; no verified regional-script/Romanized toggle for captions, hooks, and hashtags.

---

## 2. India-Specific Opportunity Research

| Area | Opportunity & Reality Check | Grounded Repo Implication |
| --- | --- | --- |
| **A. Multilingual content** (Hindi, Hinglish, Tamil, Telugu, Bengali, Marathi, Kannada, Malayalam, Gujarati) | Global auto-clippers still lag on pure regional Indian scripts and mixed speech (e.g., OpusClip community trackers flag Hindi/code-switching gaps; see [COMPETITIVE_ANALYSIS.md](./COMPETITIVE_ANALYSIS.md)). Generic `faster-whisper` `base` (CPU `int8`) struggles on fast regional speech, noisy rooms, and Indian proper nouns. | Add a pluggable `TranscriptionBackend` adapter (already abstracted in `apps/worker/app/transcription/base.py`) so Indic ASR / Gemini Audio can be benchmarked against `faster-whisper` `base`/`small` without rewriting Phase 5–9. |
| **B. Code-switching & transliteration** (Hinglish / Tanglish / Tenglish) | Most Indian YouTube, podcast, and Reels creators speak English nouns/verbs inside Hindi/Tamil/Telugu grammar. Many audiences prefer **Romanized** captions (e.g., *"Aaj hum seekhenge..."*) while education/news channels prefer native script (Devanagari/Tamil/Telugu) or bilingual lines. | Requires dual-representation output (`native_script` + `romanized_text`) stored per segment so clips/captions/subtitles never corrupt timestamps when switching scripts. |
| **C. Indian educational creators & coaching** | Massive creator base (JEE/NEET, UPSC, coding, CA, finance, spoken English). Standard "viral clip" tools cut mid-derivation, drop formulas on whiteboards, or chop setup before payoff. | Phase 6–7 already enforce **context preservation** and 7-signal explainable scoring (standalone value, context completeness). Adding a transcript-first `education` profile (concept boundaries, summary/revision clip target 60–120s) is low-risk and high-retention. |
| **D. Podcast & interview creators** | Long 60–120 min bilingual Hindi-English / Tamil-English interviews are a top clip-factory segment. Without diarization, speaker attribution in captions/hooks breaks. | `speaker_label` column/field already exists in `TranscriptSegmentData`, currently `None`. Adding optional diarization unlocks speaker-aware clip boundaries and 2-line captions. |
| **E. Small businesses & local marketing agencies** | Clinics, salons, realtors, coaching centers, D2C brands, and tier-2/3 agencies need clean 9:16 Reels with accurate local brand names, WhatsApp/call CTAs, and transparent INR pricing rather than USD `$29/mo` card subscriptions. | Phase 8 publishing schemas + Phase 9 brand assets/export templates already exist. Needs INR billing + lightweight "Local Business" CTA/purpose preset (no heavy AI avatar/B-roll bloat). |
| **F. Mobile-first & low-bandwidth workflows** | Creators upload over unstable 4G/5G/broadband; large 1–2 GB videos fail on single-shot uploads. Reviewing clips on mobile before downloading heavy MP4s saves data. | Phase 12 R2 SigV4 seam (`s3.py`) is ready for multipart resumable uploads + low-bitrate preview proxy / audio-first review mode. |
| **G. Indian pricing, Razorpay/UPI & cost transparency** | Global tools price in USD (`$15–$29/mo` ≈ ₹1,250–₹2,450+ forex fees on cards). Indian creators strongly prefer **UPI/Razorpay**, predictable **INR packs/plans**, and **pre-run cost visibility** (knowing a 60-min video won't drain their monthly balance unexpectedly). | `PlanLimits` already supports `currency` + `display_price_monthly_cents`, `BillingProvider` has webhook replay protection, and `CostCircuitBreakerService` + `CostLedgerEvent` already track per-unit spend. |
| **H. Culturally appropriate localization** | Good Hinglish/regional publishing copy uses natural phrasing, accurate topic tags, and avoids cringe literal translations or fake "99% viral!" scores. | Preserves existing anti-virality guardrails in `apps/worker/app/publishing/` and `apps/worker/app/clips/`. |

---

## 3. Evaluation of All 10 Proposed Differentiators

### 1. India Language Intelligence Engine
- **User problem:** Generic English-first Whisper/LLM pipelines mis-transcribe Indian languages, accents, and proper nouns.
- **Target customer:** Regional & bilingual Indian creators, educators, podcasters.
- **Existing implementation:** `apps/worker/app/transcription/base.py`, `factory.py`, `faster_whisper_adapter.py` (pluggable backend interface).
- **Missing implementation:** Indic-capable ASR adapter(s) (e.g., Sarvam Saaras or Gemini Audio / Whisper large-v3-turbo eval), language auto-detection confidence flags, Indian proper-noun glossary prompt hints.
- **Technical complexity:** Medium–High.
- **Estimated dev effort:** 2–3 weeks (adapter + eval harness + routing).
- **AI & infra cost impact:** Moderate–High if using paid Indic ASR APIs (approx. ₹25–₹40/hr based on public Sarvam STT pricing; exact tier check pending) vs low CPU cost for `faster-whisper` (`$0.004/min` placeholder in `cost_control.py`).
- **Competitive advantage:** High vs OpusClip/Vizard; moderate vs Dubverse/Captions (defensibility comes from pairing ASR + context-safe clipping).
- **Measurable success metric:** WER ≤ 12% on clean Hindi/Hinglish test set and ≥ 85% proper-noun accuracy on consent-based eval corpus.

### 2. Hinglish and Code-Switching Support
- **User problem:** Pure-Devanagari output is hard for casual Reels viewers to read, while naive Romanization garbles English technical terms.
- **Target customer:** Urban & semi-urban Hindi-English, Tamil-English, Telugu-English creators.
- **Existing implementation:** `apps/worker/app/transcription/base.py` (segment schema) and `apps/worker/app/intelligence/providers.py` (`GeminiHTTPProvider`).
- **Missing implementation:** Optional dual-script transcript fields (`native_text`, `romanized_text`), script-preference toggle in project/export settings, code-switch-aware LLM prompt instructions.
- **Technical complexity:** Medium.
- **Estimated dev effort:** 1–2 weeks (after live Gemini/Whisper baseline).
- **AI & infra cost impact:** Low–Moderate (one extra lightweight transliteration pass or unified prompt; Gemini Flash input/output is inexpensive).
- **Competitive advantage:** Very High — OpusClip lacks strong native Hinglish workflow; creators manually retype captions today.
- **Measurable success metric:** ≥ 90% human-rated readability on Hinglish clips without corrupted timestamps or mangled English technical words.

### 3. Creator DNA Personalization
- **User problem:** Generic auto-clippers give every creator the same pacing, cut style, and caption look.
- **Target customer:** Repeat creators, YouTubers, editors, and agencies managing multiple client channels.
- **Existing implementation:** **Phase 11.5 (`LIVE/REAL FFMPEG VERIFIED`)** — `apps/worker/app/style_coach/` (`engine.py`, `metrics.py`, `presets.py`, `gap_analysis.py`) + `apps/api/app/services/style_coach_service.py`. Extracts `scdet`/`silencedetect`/`ebur128`, computes 6-dim alignment score, auto-deletes raw references, emits Phase 9 `ExportTemplate`.
- **Missing implementation:** Connecting blueprints dynamically into Phase 7 clip duration/hook weights and Phase 8 tone presets (handoff structs exist in `presets.py:build_phase_handoff_presets`; live Gemini narrative extraction still pending).
- **Technical complexity:** Low–Medium (foundation already built!).
- **Estimated dev effort:** 1 week to close the live loop with Gemini + Phase 7/8 wiring.
- **AI & infra cost impact:** Low (blueprint extracted once per reference, reused across many videos).
- **Competitive advantage:** High — differentiates clearly from generic one-click clippers (OpusClip/Vizard) without copying creator branding/scripts.
- **Measurable success metric:** ≥ 40% reduction in manual boundary/caption edits when a blueprint is active vs default template.

### 4. Education Creator Mode
- **User problem:** Standard "viral" clippers cut mid-explanation, lose setup/formula context, and optimize for 25s hype over 60–120s teaching clarity.
- **Target customer:** Coaching institutes, JEE/NEET/UPSC/CA/coding educators, finance explainers.
- **Existing implementation:** `apps/worker/app/clips/boundaries.py`, `scoring.py` (7-dim rubric already scores `context_completeness` and `standalone_value`), `apps/worker/app/publishing/schemas.py` (`VideoPurpose` already includes `"educational"`).
- **Missing implementation:** Education preset (longer duration window 45–150s, higher weight on `context_completeness` + `information_density`, prompt rules banning mid-derivation cuts, revision-card summary output). Visual whiteboard/formula detection is future/optional.
- **Technical complexity:** Low (transcript-first prompt + weight profile).
- **Estimated dev effort:** 3–5 days (v1 transcript-first); 3+ weeks if adding frame/OCR formula detection later.
- **AI & infra cost impact:** Neutral (reuses existing Phase 6–7 LLM pass).
- **Competitive advantage:** High in India's massive EdTech/creator ecosystem; under-served by Western entertainment clippers.
- **Measurable success metric:** ≥ 75% of top-3 suggested clips rated "complete concept, usable without watching full lecture" by educators.

### 5. Indian Subtitle Studio
- **User problem:** Burned-in Indic subtitles break (`□□□` tofu, split matras, broken conjuncts) without proper fonts and complex-script shaping, and creators want clean Hinglish/native presets.
- **Target customer:** All Indian creators exporting 9:16 Reels/Shorts.
- **Existing implementation:** `apps/worker/app/editing/subtitles.py` (ASS sanitizer, word wrap, rebasing), `schemas.py` (`ALLOWED_FONT_FAMILIES`), `templates.py` (3 presets), `infra/docker/worker*.Dockerfile`.
- **Missing implementation:** Installing Noto Indic fonts (`fonts-noto-core` / specific Devanagari, Tamil, Telugu, Bengali, Kannada, Malayalam, Gujarati TTFs) in both worker Dockerfiles; expanding `ALLOWED_FONT_FAMILIES`; verifying FFmpeg `libass`/HarfBuzz shaping visually per script; adding Hinglish/bilingual safe-margin templates.
- **Technical complexity:** Low–Medium (font packaging + visual QA per script).
- **Estimated dev effort:** 3–5 days (Hindi/Devanagari + Romanized Hinglish first; +1 week to verify 6+ regional scripts).
- **AI & infra cost impact:** Zero AI cost; minor Docker image size increase (~15–40 MB for Noto Indic subset).
- **Competitive advantage:** High — directly solves a visible failure mode that stops Indian creators from using self-hosted/generic FFmpeg pipelines.
- **Measurable success metric:** 0 missing glyphs / broken matras across all tested scripts in 9:16 720p/1080p MP4 visual audit.

### 6. Regional Repurposing Engine
- **User problem:** Creators want to turn one Hindi or English video into captions/hooks/descriptions/titles tailored for Tamil, Telugu, Marathi, Bengali, or English audiences.
- **Target customer:** Multi-channel creators, media brands, marketing agencies.
- **Existing implementation:** `apps/worker/app/publishing/` (5 caption modes, grounding, revision history, `md`/`txt`/`json` export).
- **Missing implementation:** Target-language selector on publishing generation, localization prompt templates (natural phrasing, not literal translation), side-by-side human review before export.
- **Technical complexity:** Low–Medium (text-only first; AI voice dubbing is explicitly out of scope for now).
- **Estimated dev effort:** 1 week for text/publishing localization.
- **AI & infra cost impact:** Low (small extra Gemini Flash token cost per target language).
- **Competitive advantage:** Medium–High (Dubverse owns dubbing; we win on lightweight grounded copy + clip workflow).
- **Measurable success metric:** ≥ 80% human-approved publishing copy needing only minor edits in 2nd language.

### 7. Local Business Content Mode
- **User problem:** Clinics, salons, gyms, realtors, and local agencies don't want "creator growth hacks" — they need trustworthy offer/FAQ/testimonial clips with clean brand logo and WhatsApp/call CTAs.
- **Target customer:** SMBs and social-media agencies across Tier 1–3 Indian cities.
- **Existing implementation:** Phase 8 publishing CTAs & tone (`schemas.py`), Phase 9 `BrandAsset` + `ExportTemplate` (logo overlay, colors, aspect ratio), Phase 10 multi-workspace agency RBAC.
- **Missing implementation:** Simple SMB purpose/CTA presets (`appointment_booking`, `whatsapp_inquiry`, `location_visit`), non-hype professional subtitle template.
- **Technical complexity:** Low.
- **Estimated dev effort:** 3–4 days.
- **AI & infra cost impact:** Zero extra cost.
- **Competitive advantage:** Medium (easy to replicate, useful retention booster for agency plans).
- **Measurable success metric:** Agency workspace export completion rate and repeat monthly usage.

### 8. Low-Bandwidth Upload & Processing Experience
- **User problem:** Unstable Indian mobile/broadband connections drop large 1–2 GB video uploads halfway, wasting data and time.
- **Target customer:** Mobile-first creators, solo educators, regional creators outside fiber hubs.
- **Existing implementation:** `apps/api/app/infrastructure/storage/s3.py` (Cloudflare R2 SigV4 seam), Phase 3 chunk-size config (`upload_chunk_size_bytes`), Phase 12 presigned URL TTL (`presigned_url_ttl_seconds`).
- **Missing implementation:** Direct-to-R2 multipart resumable upload with per-part retry & progress persistence in browser, optional low-bitrate 360p/audio-only preview before full export.
- **Technical complexity:** Medium.
- **Estimated dev effort:** 1.5–2 weeks.
- **AI & infra cost impact:** Reduces API server bandwidth/memory; Cloudflare R2 has zero egress fees (huge cost win).
- **Competitive advantage:** High for Tier 2/3 India retention and lower upload abandonment.
- **Measurable success metric:** Upload failure/abandonment rate < 5% for files ≥ 500 MB on throttled 4G simulation.

### 9. Feedback-Driven Clip Recommendations
- **User problem:** Static clip scores never learn what a specific creator actually approves, trims, or discards.
- **Target customer:** Active weekly creators & agencies.
- **Existing implementation:** Phase 7 preserves original vs edited clip boundaries + approval/rejection status; Phase 12 `feedback` DB table exists (Alembic `0010`).
- **Missing implementation:** Aggregating approved/rejected signal patterns into workspace weight nudges (and eventually Phase 11 real retention analytics ingestion).
- **Technical complexity:** Medium (heuristic weight nudging) to High (ML ranking + platform OAuth analytics).
- **Estimated dev effort:** 1–2 weeks for simple in-app preference tuning; 4+ weeks for full Phase 11 analytics loop.
- **AI & infra cost impact:** Zero/negligible for heuristic preference tuning.
- **Competitive advantage:** Medium initially, high compounding moat once creators approve 20+ clips.
- **Measurable success metric:** Clip approval rate (without boundary edits) improves ≥ 15% after 20+ labeled clips per workspace.

### 10. Cost-Aware Processing & Transparent Credit Usage
- **User problem:** Creators hate opaque "black box credits" and surprise USD card bills; founders need hard margin protection on cheap INR tiers.
- **Target customer:** Every Indian creator, educator, and agency.
- **Existing implementation:** `apps/api/app/services/quotas.py` (`PlanLimits` with `currency` + `display_price_monthly_cents`), `billing.py` (`BillingProvider` Protocol + HMAC replay check), `cost_control.py` (`COST_UNIT_RATES_USD`, `CostCircuitBreakerService`, `CostLedgerEvent`), Phase 12 Settings **Cost & Caps** UI.
- **Missing implementation:** `RazorpayBillingProvider` (UPI/cards/GST-ready invoicing), INR plan catalog, pre-run cost/credit estimator shown before clicking Transcribe/Analyze/Export, optional "Fast/Budget vs High-Accuracy" model toggle.
- **Technical complexity:** Medium (Razorpay webhook + pre-run estimator UI).
- **Estimated dev effort:** 1.5–2 weeks.
- **AI & infra cost impact:** **Positive** — protects unit economics and prevents runaway free-tier bills.
- **Competitive advantage:** Very High vs USD-only Western tools (OpusClip/Riverside/Vizard).
- **Measurable success metric:** Zero surprise-billing support tickets; gross margin ≥ 65% on paid INR plans.

---

## 4. Prioritized Anti-Bloat Backlog

Scored 1–5 (5 = best for value/defensibility; 1 = lowest risk/cost, 5 = highest risk/cost):

| Priority | Item | Customer Value | Defensibility | Risk | Unit Cost Impact | Why Now / Gate |
| --- | --- | :---: | :---: | :---: | :---: | --- |
| **P0** | Real `faster-whisper` + real Gemini staging smoke test (`STAGING_QUICKSTART.md`) | 5 | — | 2 | 2 | **Launch blocker:** zero real AI runs verified yet; measure real WER, latency & Gemini cost first. |
| **P0** | Deploy managed staging (Neon + Redis Cloud + R2 + Vercel + VPS) & fix 4 frontend lint warnings | 5 | — | 2 | 1 | **Launch blocker:** replaces local mocks with live cloud stack. |
| **P1** | **Indic Font Packaging & `libass` Subtitle Shaping Fix** (Diff #5) | 5 | 4 | 1 | 1 | Prevents broken `□□□` boxes on Hindi/regional MP4 exports; tiny 3–5 day win. |
| **P1** | **Hinglish & Code-Switching Transcript/Caption Mode** (Diff #2) | 5 | 5 | 2 | 2 | Core Indian creator pain point; highest wedge vs OpusClip. |
| **P1** | **Transparent INR Pricing, Pre-Run Credit Estimate & Razorpay/UPI** (Diff #10) | 5 | 4 | 2 | 1 (saves margin) | Removes USD card friction; reuses existing `quotas.py` + `billing.py` + `cost_control.py`. |
| **P1** | **Creator DNA Live Loop** (Diff #3: Phase 11.5 → live Gemini + Phase 7/8 wiring) | 4 | 5 | 2 | 1 | Foundation already live-verified in Docker; just close the loop. |
| **P2** | **India Language Intelligence Engine** (Diff #1: Indic ASR adapter benchmark) | 5 | 5 | 3 | 3 | Add paid Indic ASR (e.g., Sarvam) *only* where real eval proves `faster-whisper` falls short. |
| **P2** | **Education Creator Mode** (Diff #4: transcript-first profile) | 4 | 4 | 1 | 1 | High-retention niche; no CV/OCR needed in v1. |
| **P2** | **Low-Bandwidth Direct-to-R2 Multipart Resumable Uploads** (Diff #8) | 4 | 3 | 2 | 1 (saves egress) | Crucial before scaling to large lecture/podcast files. |
| **P2** | **Regional Text Repurposing** (Diff #6: localized captions/hooks) | 3 | 3 | 2 | 2 | Simple text-only expansion on top of Phase 8. |
| **P3** | **Local Business Content Mode** (Diff #7) | 3 | 2 | 1 | 1 | Nice preset pack once core creator retention works. |
| **P3** | **Feedback-Driven Clip Ranking & Phase 11 Analytics** (Diff #9) | 4 | 5 | 4 | 2 | Needs real user clip approvals & OAuth apps first. |

### What NOT to Build Yet (Anti-Bloat Guardrails)
- **NO AI Voice Dubbing / Lip-Sync:** Heavy cost, high uncanny-valley risk, Dubverse already owns this niche.
- **NO AI Avatars / Digital Twins / Eye-Contact Correction:** Competes head-on with Captions/Mirage on massive GPU spend; off-mission for repurposing long videos.
- **NO Full Timeline Video Editor (CapCut clone):** Huge engineering sink; our wedge is intelligent selection, context safety, and clean export.
- **NO Auto-Posting / Social OAuth Integrations (Phase 11)** until real-video quality & INR conversion are proven with 10+ beta creators.
- **NO OCR/Whiteboard Vision Pipeline** for Education Mode until transcript-first concept boundaries are validated.

---

## 5. Executive Recommendation — Top 3 Opportunities for Next Cycle

1. **Close P0 First, Then Ship Hinglish + Indic Subtitle Studio (#2 + #5):** Run the live staging smoke test with real `faster-whisper` + Gemini, install Noto Indic fonts in `worker*.Dockerfile` (allowlist them in `editing/schemas.py`), and add Romanized/native Hinglish subtitle toggling. This immediately beats OpusClip on the #1 pain point for Indian creators with minimal infra cost.
2. **Activate Creator DNA Live Loop (#3):** Phase 11.5 FFmpeg extraction and alignment scoring are already live-verified. Wiring live Gemini narrative extraction into Phase 7/8 gives us a defensible personalization moat far ahead of generic one-click clippers.
3. **Ship Razorpay/UPI + Pre-Run INR Credit Transparency (#10):** Build directly on the existing `quotas.py` currency seam, `billing.py` webhook verification, and `cost_control.py` ledger so Indian creators see exact cost before running a job and can pay via UPI instead of USD cards.
