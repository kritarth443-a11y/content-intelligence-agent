---
name: ai-content-intelligence
description: >-
  TranscriptionProvider and LLMProvider abstractions, structured transcript
  analysis, context-preserving filtering, 7-signal explainable clip scoring,
  caption generation, and token accounting. Use when building transcription,
  filtering, clip scoring, or caption logic. Do NOT use for FFmpeg video cutting.
---

# AI Content Intelligence

Governs speech-to-text, topic/context analysis, content filtering, explainable clip scoring, and caption generation.

## Activation Rules
- **Activate when:** Implementing `TranscriptionProvider`, `LLMProvider` adapters, transcript chunking, unnecessary-section detection, 7-signal clip scoring, or caption/hook generation.
- **Do NOT activate for:** FFmpeg subprocess work (`video-pipeline`) or database migrations (`database-engineering`).

## Core Principles
1. **Provider-neutral interfaces:** Route all LLM calls through `LLMProvider` (structured Pydantic output validation, explicit timeouts, bounded retries, token/cost logging). Never couple domain logic to a single LLM vendor SDK.
2. **Mock isolation:** `MockTranscriptionProvider` and `MockLLMProvider` are allowed only in `test`/`development` configs; production startup must fail fast if a mock provider is selected.
3. **Context preservation:** Never flag a segment for removal solely due to pauses, filler words, or non-standard phrasing. Require timestamped evidence and a clear reason (`repetition`, `off_topic`, `weak_intro`, `excessive_pause`, `redundant_conclusion`).
4. **MediaContext contract:** Analyze against `MediaContext` (`transcript_segments` + optional `visual_segments`) so future visual cues enrich analysis without rewriting prompts or schemas.
5. **Explainable 7-signal clip scoring:** Evaluate each candidate independently across: `hook_strength`, `context_completeness`, `standalone_value`, `information_density`, `storytelling_quality`, `opening_and_ending_quality`, and `duration_suitability`—each with rationale and supporting timestamps. Never claim guaranteed virality.

## Verification
- Test with `MockLLMProvider` / `MockTranscriptionProvider` across valid JSON, malformed JSON retry/failure, timeout handling, token accounting, and boundary timestamp preservation.
