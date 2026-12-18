# AI & Token Cost Strategy

## 1. Core Financial Rules
1. **Zero paid API spend in Phases 0–4** and in all automated CI test suites.
2. **Local-first transcription:** Target local `faster-whisper` (`TranscriptionProvider`) in Phase 5 to eliminate per-minute transcription API fees during core product development.
3. **Provider-neutral evaluation:** Keep `LLMProvider` vendor-agnostic (`ADR-004`) and benchmark cost vs. quality across candidate models in Phase 6 before selecting an initial production default.

---

## 2. Token & Cost Controls in `LLMProvider`
Every `LLMProvider` call must enforce:
- **Structured JSON schemas (Pydantic v2):** Eliminates verbose prose responses and retry waste from free-form parsing.
- **Timeouts & bounded retries:** Hard request timeout + capped retries (e.g., max 2 retries on transient/schema failure) so runaway loops cannot burn quota.
- **Mandatory usage telemetry:** Persist `(project_id, job_id, stage, provider, model_id, input_tokens, output_tokens, estimated_cost_usd, latency_ms)` on every call.

---

## 3. Pipeline Cost-Reduction Patterns
1. **Deterministic Caching:** Key cached analysis artifacts by `(media_sha256, pipeline_version, prompt_version)` so re-runs or UI refreshes never re-bill identical inputs.
2. **Scoped Context Windows:**
   - Pass compact timestamped transcripts (not redundant metadata) for topic segmentation.
   - Pass only the relevant topic/window slice when scoring candidate clips or generating captions—never resend an entire 60-minute transcript for every individual clip or caption call.
3. **Two-Pass Funnel:**
   - Stage 1 (cheap/fast pass or heuristic + coarse windowing): identify topic boundaries and candidate clip spans.
   - Stage 2 (focused evaluation): run 7-signal scoring and caption generation only on high-potential candidate windows.
4. **Budget Guardrails (Phase 10+):** Enforce per-project/per-workspace duration and monthly token/processing quotas before enqueueing AI jobs.
