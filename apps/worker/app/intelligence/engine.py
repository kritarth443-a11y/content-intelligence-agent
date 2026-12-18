from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
import inspect
from typing import Literal

from app.intelligence.prep import (
    RawTranscriptSegmentInput,
    build_transcript_plan,
)
from app.intelligence.prompts import (
    PROMPT_VERSION,
    SCHEMA_VERSION,
    build_json_repair_prompt,
    build_map_chunk_prompt,
    build_reduce_synthesis_prompt,
    build_single_pass_prompt,
)
from app.intelligence.providers import (
    LLMError,
    LLMErrorCode,
    LLMProvider,
    LLMRequest,
    LLMUsageTelemetry,
    generate_structured_with_repair,
)
from app.intelligence.schemas import ContentIntelligenceResult
from app.intelligence.validator import validate_and_ground_intelligence


@dataclass(frozen=True, slots=True)
class IntelligenceEngineConfig:
    """Budget, chunking, and schema-repair controls for ContentIntelligenceEngine."""

    max_chunk_chars: int = 8000
    overlap_units: int = 2
    max_repair_attempts: int = 2
    request_timeout_seconds: float = 60.0
    max_llm_calls_per_analysis: int = 24
    max_estimated_cost_usd_per_analysis: Decimal = Decimal("0.50")
    strict_drop_invalid: bool = True
    timestamp_tolerance_ms: int = 2000


@dataclass(frozen=True, slots=True)
class EngineStageUpdate:
    stage: str
    percent: int
    message: str


@dataclass(frozen=True, slots=True)
class EngineExecutionResult:
    result: ContentIntelligenceResult
    telemetry: tuple[LLMUsageTelemetry, ...]
    input_transcript_hash: str
    mode: Literal["single_pass", "map_reduce"]
    chunks_processed: int


StageObserver = Callable[[EngineStageUpdate], Awaitable[None] | None]


async def _notify_stage(
    observer: StageObserver | None,
    stage: str,
    percent: int,
    message: str,
) -> None:
    if observer is None:
        return
    res = observer(EngineStageUpdate(stage=stage, percent=percent, message=message))
    if inspect.isawaitable(res):
        await res


def _enforce_budget(
    *,
    telemetry_log: list[LLMUsageTelemetry],
    config: IntelligenceEngineConfig,
) -> None:
    calls_made = len(telemetry_log)
    if calls_made >= config.max_llm_calls_per_analysis:
        raise LLMError(
            LLMErrorCode.BUDGET_EXCEEDED,
            f"Analysis exceeded max_llm_calls_per_analysis ({config.max_llm_calls_per_analysis}).",
            retryable=False,
            telemetry_records=telemetry_log,
        )
    spent_usd = sum((t.estimated_cost_usd for t in telemetry_log), Decimal("0.00000000"))
    if spent_usd > config.max_estimated_cost_usd_per_analysis:
        raise LLMError(
            LLMErrorCode.BUDGET_EXCEEDED,
            f"Analysis exceeded max_estimated_cost_usd_per_analysis (${config.max_estimated_cost_usd_per_analysis}).",
            retryable=False,
            telemetry_records=telemetry_log,
        )


class ContentIntelligenceEngine:
    """Hierarchical single-pass / map-reduce transcript analyzer with strict grounding."""

    def __init__(self, config: IntelligenceEngineConfig | None = None) -> None:
        self._config = config or IntelligenceEngineConfig()

    async def analyze(
        self,
        segments: Sequence[RawTranscriptSegmentInput],
        *,
        provider: LLMProvider,
        observer: StageObserver | None = None,
    ) -> EngineExecutionResult:
        await _notify_stage(observer, "preparing", 15, "Normalizing and chunking transcript segments.")
        plan = build_transcript_plan(
            segments,
            max_chunk_chars=self._config.max_chunk_chars,
            overlap_units=self._config.overlap_units,
        )
        if not plan.chunks:
            raise LLMError(
                LLMErrorCode.VALIDATION,
                "Transcript contains zero non-empty speech segments to analyze.",
                retryable=False,
            )

        segment_lookup = {seg.segment_id: seg for seg in segments}
        telemetry_log: list[LLMUsageTelemetry] = []

        async def _call_and_track(req: LLMRequest) -> ContentIntelligenceResult:
            _enforce_budget(telemetry_log=telemetry_log, config=self._config)
            try:
                parsed, call_telemetry = await generate_structured_with_repair(
                    provider,
                    req,
                    ContentIntelligenceResult,
                    max_repair_attempts=self._config.max_repair_attempts,
                    repair_prompt_builder=build_json_repair_prompt,
                )
                telemetry_log.extend(call_telemetry)
                return parsed
            except LLMError as exc:
                if exc.telemetry_records:
                    telemetry_log.extend(exc.telemetry_records)
                raise LLMError(
                    exc.code,
                    exc.message,
                    retryable=exc.retryable,
                    telemetry_records=telemetry_log,
                ) from exc

        schema_dict = ContentIntelligenceResult.model_json_schema()

        if plan.mode == "single_pass":
            await _notify_stage(
                observer,
                "mapping_chunks",
                45,
                "Analyzing transcript via single-pass structured LLM call.",
            )
            sys_p, usr_p = build_single_pass_prompt(plan.chunks[0], duration_ms=plan.duration_ms)
            raw_result = await _call_and_track(
                LLMRequest(
                    system_prompt=sys_p,
                    user_prompt=usr_p,
                    stage="single_pass",
                    timeout_seconds=self._config.request_timeout_seconds,
                    json_schema=schema_dict,
                )
            )
        else:
            chunk_outputs: list[ContentIntelligenceResult] = []
            total_chunks = len(plan.chunks)
            for idx, chunk in enumerate(plan.chunks):
                pct = 25 + int((idx / max(1, total_chunks)) * 40)
                await _notify_stage(
                    observer,
                    "mapping_chunks",
                    pct,
                    f"Analyzing transcript chunk {idx + 1} of {total_chunks}.",
                )
                sys_p, usr_p = build_map_chunk_prompt(chunk, duration_ms=plan.duration_ms)
                chunk_res = await _call_and_track(
                    LLMRequest(
                        system_prompt=sys_p,
                        user_prompt=usr_p,
                        stage="map",
                        timeout_seconds=self._config.request_timeout_seconds,
                        json_schema=schema_dict,
                    )
                )
                chunk_outputs.append(chunk_res)

            await _notify_stage(
                observer,
                "reducing",
                70,
                "Synthesizing topics, cross-chunk repetitions, and context-preserving findings.",
            )
            sys_r, usr_r = build_reduce_synthesis_prompt(chunk_outputs, duration_ms=plan.duration_ms)
            raw_result = await _call_and_track(
                LLMRequest(
                    system_prompt=sys_r,
                    user_prompt=usr_r,
                    stage="reduce",
                    timeout_seconds=self._config.request_timeout_seconds,
                    json_schema=schema_dict,
                )
            )

        await _notify_stage(
            observer,
            "validating_evidence",
            85,
            "Verifying transcript segment citations, timestamps, and human review gates.",
        )
        grounded = validate_and_ground_intelligence(
            raw_result,
            segment_lookup=segment_lookup,
            transcript_duration_ms=plan.duration_ms,
            timestamp_tolerance_ms=self._config.timestamp_tolerance_ms,
            strict_drop_invalid=self._config.strict_drop_invalid,
        )
        final_result = grounded.model_copy(
            update={
                "prompt_version": PROMPT_VERSION,
                "schema_version": SCHEMA_VERSION,
            }
        )

        return EngineExecutionResult(
            result=final_result,
            telemetry=tuple(telemetry_log),
            input_transcript_hash=plan.input_transcript_hash,
            mode=plan.mode,
            chunks_processed=len(plan.chunks),
        )
