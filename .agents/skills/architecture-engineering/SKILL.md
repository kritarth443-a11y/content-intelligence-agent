---
name: architecture-engineering
description: >-
  Enforces modular boundaries, acyclic dependencies, domain interfaces, and
  Architecture Decision Records (ADRs). Use when designing new modules, defining
  cross-service contracts, introducing dependencies, or proposing structural
  changes. Do NOT use for routine endpoint coding or UI styling inside an existing
  module.
---

# Architecture Engineering

Maintains clean modular boundaries across the Content Intelligence Agent platform as specified in [ARCHITECTURE.md](../../../docs/ARCHITECTURE.md).

## Activation Rules
- **Activate when:** Adding a module, changing cross-module contracts, adding a package/dependency, or modifying `StorageBackend`, `LLMProvider`, `TranscriptionProvider`, or `MediaContext`.
- **Do NOT activate for:** Implementing inside an already-defined module without changing boundaries.

## Core Boundaries
1. **Unidirectional layering:** `api/routes` → `services/pipeline` → `modules/*` → `adapters/*`. Inner layers must never import outer transport layers.
2. **Module isolation:** Domain modules (`ingestion`, `media`, `transcription`, `content_intelligence`, `content_filtering`, `clip_intelligence`, `caption_generation`, `editing`, `accounts`) interact only via typed Pydantic schemas or explicit service interfaces—never by importing another module's internal ORM models or private helpers.
3. **Single queue commitment:** Use Redis + ARQ only (`ADR-003`). Do not introduce Celery, RabbitMQ, or multi-broker abstractions prematurely.
4. **Replaceable external boundaries:** Keep `StorageBackend`, `TranscriptionProvider`, and `LLMProvider` behind narrow protocol/ABC interfaces.
5. **Visual intelligence hook:** Preserve `MediaContext` compatibility so future visual extractors attach as optional `visual_segments` without breaking transcript-first pipelines.

## Decision Protocol
- Any new dependency, schema boundary change, or architectural trade-off MUST be added as a numbered ADR in [DECISIONS.md](../../../docs/DECISIONS.md) before implementation.

## Verification
- Check import graphs for circular dependencies or cross-module internal imports.
- Confirm new dependencies have documented justification and no duplicate capability.
