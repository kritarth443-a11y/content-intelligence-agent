---
name: performance-optimization
description: >-
  Streaming uploads, memory bounds, FFmpeg worker resource management, database
  query efficiency, deterministic caching, and LLM token/cost optimization. Use
  when profiling bottlenecks, optimizing media pipelines, or reducing API spend.
  Do NOT use for premature micro-optimizations in unbuilt phases.
---

# Performance Optimization

Keeps media processing, database access, and AI inference fast, memory-bounded, and cost-efficient.

## Activation Rules
- **Activate when:** Designing streaming upload I/O, chunked transcript analysis, caching layers, ARQ worker concurrency, or diagnosing slow queries/high memory/high token usage.
- **Do NOT activate for:** Speculative optimization of modules not yet built in the current phase.

## Core Guidelines
1. **Bounded memory:** Stream uploads to `StorageBackend` in fixed chunks (e.g., 1–8 MB); never read multi-GB videos into RAM.
2. **Media pipeline efficiency:** Extract lightweight mono 16 kHz audio once for Whisper rather than passing full video streams repeatedly. Clean up temp files immediately after each stage.
3. **Token & LLM cost control:** Cache transcripts and deterministic analysis keyed by `(media_sha256, pipeline_version, prompt_version)`. Send scoped topic/window segments instead of resending entire 60-minute transcripts for every clip or caption call.
4. **Database & API efficiency:** Avoid N+1 queries with explicit `selectinload`/`joinedload`; paginate segment/clip lists; use Redis/ARQ for all operations exceeding fast HTTP request budgets (>500 ms).
5. **Measure before tuning:** Record `latency_ms`, `input_tokens`, `output_tokens`, and `estimated_cost_usd` before optimizing prompts or worker pools.

## Verification
- Benchmark memory footprint on large-file streaming tests, query counts on list endpoints, and token usage logs per analysis run.
