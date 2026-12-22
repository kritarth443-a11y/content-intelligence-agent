from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
import inspect

from pydantic import BaseModel

from app.intelligence.prep import RawTranscriptSegmentInput
from app.intelligence.providers import (
    LLMError,
    LLMErrorCode,
    LLMProvider,
    LLMRequest,
    LLMUsageTelemetry,
    generate_structured_with_repair,
)
from app.publishing.heuristic import heuristic_generate_publishing
from app.publishing.prompts import (
    build_full_package_prompt,
    build_publishing_repair_prompt,
    build_section_regenerate_prompt,
)
from app.publishing.schemas import (
    CTAsSectionPayload,
    CaptionsSectionPayload,
    DescriptionSectionPayload,
    HashtagsSectionPayload,
    HooksSectionPayload,
    PUBLISHING_PROMPT_VERSION,
    PUBLISHING_SCHEMA_VERSION,
    PlatformName,
    PublishingContentResult,
    PublishingTone,
    PublishingVideoPurpose,
    SectionKey,
    TitlesSectionPayload,
)
from app.publishing.validator import validate_and_ground_publishing

SECTION_PAYLOAD_MODELS: dict[SectionKey, type[BaseModel]] = {
    "hooks": HooksSectionPayload,
    "titles": TitlesSectionPayload,
    "captions": CaptionsSectionPayload,
    "description": DescriptionSectionPayload,
    "hashtags": HashtagsSectionPayload,
    "ctas": CTAsSectionPayload,
}


@dataclass(frozen=True, slots=True)
class PublishingEngineConfig:
    """Budget caps, timeout, and retry settings for PublishingEngine."""

    max_repair_attempts: int = 2
    request_timeout_seconds: float = 60.0
    max_llm_calls_per_run: int = 6
    max_estimated_cost_usd_per_run: Decimal = Decimal("0.25")
    use_heuristic_fallback: bool = False


@dataclass(frozen=True, slots=True)
class PublishingStageUpdate:
    stage: str
    percent: int
    message: str


@dataclass(frozen=True, slots=True)
class PublishingExecutionResult:
    content: PublishingContentResult
    telemetry: tuple[LLMUsageTelemetry, ...]
    provider: str
    model: str


PublishingStageObserver = Callable[[PublishingStageUpdate], Awaitable[None] | None]


async def _notify_stage(
    observer: PublishingStageObserver | None,
    stage: str,
    percent: int,
    message: str,
) -> None:
    if observer is None:
        return
    res = observer(PublishingStageUpdate(stage=stage, percent=percent, message=message))
    if inspect.isawaitable(res):
        await res


def _check_budget(
    telemetry_log: Sequence[LLMUsageTelemetry],
    config: PublishingEngineConfig,
) -> None:
    calls_used = len(telemetry_log)
    cost_used = sum((item.estimated_cost_usd for item in telemetry_log), Decimal("0.00"))
    if calls_used >= config.max_llm_calls_per_run:
        raise LLMError(
            LLMErrorCode.BUDGET_EXCEEDED,
            f"Publishing LLM call budget exceeded ({calls_used}/{config.max_llm_calls_per_run}).",
            retryable=False,
            telemetry_records=telemetry_log,
        )
    if cost_used >= config.max_estimated_cost_usd_per_run:
        raise LLMError(
            LLMErrorCode.BUDGET_EXCEEDED,
            f"Publishing estimated cost budget exceeded (${cost_used}).",
            retryable=False,
            telemetry_records=telemetry_log,
        )


class PublishingEngine:
    """Orchestrates full and per-section publishing generation with grounding & budget guards."""

    def __init__(
        self,
        provider: LLMProvider,
        config: PublishingEngineConfig | None = None,
    ) -> None:
        self._provider = provider
        self._config = config or PublishingEngineConfig()

    async def generate_full(
        self,
        *,
        title_hint: str,
        opening_hook_excerpt: str,
        transcript_segments: Sequence[RawTranscriptSegmentInput],
        transcript_excerpt: str,
        video_purpose: PublishingVideoPurpose,
        target_platforms: Sequence[PlatformName],
        tone: PublishingTone,
        audience: str | None = None,
        analysis_summary: str | None = None,
        topic_labels: Sequence[str] = (),
        instruction_note: str | None = None,
        stage_observer: PublishingStageObserver | None = None,
    ) -> PublishingExecutionResult:
        platforms = list(target_platforms or ("youtube_shorts",))
        seg_ids = [s.segment_id for s in transcript_segments]
        valid_seg_ids = set(seg_ids)
        corpus = self._build_corpus(
            transcript_segments=transcript_segments,
            transcript_excerpt=transcript_excerpt,
            opening_hook_excerpt=opening_hook_excerpt,
            title_hint=title_hint,
            analysis_summary=analysis_summary,
        )

        if self._config.use_heuristic_fallback:
            await _notify_stage(stage_observer, "generating_publishing", 50, "Generating heuristic fallback copy")
            result = heuristic_generate_publishing(
                title_hint=title_hint,
                opening_hook_excerpt=opening_hook_excerpt,
                transcript_excerpt=transcript_excerpt,
                segment_ids=seg_ids,
                video_purpose=video_purpose,
                target_platforms=platforms,
                tone=tone,
                audience=audience,
                analysis_summary=analysis_summary,
                topic_labels=topic_labels,
            )
            return PublishingExecutionResult(
                content=result,
                telemetry=(),
                provider="heuristic",
                model="heuristic-v1",
            )

        telemetry_log: list[LLMUsageTelemetry] = []
        _check_budget(telemetry_log, self._config)
        await _notify_stage(stage_observer, "generating_publishing", 40, "Generating publishing copy via LLM")

        sys_p, usr_p = build_full_package_prompt(
            title_hint=title_hint,
            opening_hook_excerpt=opening_hook_excerpt,
            transcript_segments=transcript_segments,
            transcript_excerpt=transcript_excerpt,
            video_purpose=video_purpose,
            target_platforms=platforms,
            tone=tone,
            audience=audience,
            analysis_summary=analysis_summary,
            instruction_note=instruction_note,
        )
        req = LLMRequest(
            system_prompt=sys_p,
            user_prompt=usr_p,
            stage="publishing_full",
            timeout_seconds=self._config.request_timeout_seconds,
            temperature=0.2,
            json_schema=PublishingContentResult.model_json_schema(),
        )
        try:
            raw_result, call_telemetry = await generate_structured_with_repair(
                self._provider,
                req,
                PublishingContentResult,
                max_repair_attempts=self._config.max_repair_attempts,
                repair_prompt_builder=build_publishing_repair_prompt,
                repair_stage="publishing_repair",
            )
            telemetry_log.extend(call_telemetry)
        except LLMError as exc:
            telemetry_log.extend(exc.telemetry_records)
            raise LLMError(
                exc.code,
                exc.message,
                retryable=exc.retryable,
                telemetry_records=telemetry_log,
            ) from exc

        _check_budget(telemetry_log, self._config)
        await _notify_stage(stage_observer, "validating_grounding", 75, "Validating grounding, claims, and tags")
        validated = validate_and_ground_publishing(
            raw_result.model_copy(
                update={
                    "prompt_version": PUBLISHING_PROMPT_VERSION,
                    "schema_version": PUBLISHING_SCHEMA_VERSION,
                }
            ),
            valid_segment_ids=valid_seg_ids,
            source_corpus=corpus,
            target_platforms=platforms,
        )
        return PublishingExecutionResult(
            content=validated,
            telemetry=tuple(telemetry_log),
            provider=self._provider.provider_name,
            model=self._provider.model_name,
        )

    async def regenerate_section(
        self,
        *,
        section_key: SectionKey,
        existing_content: PublishingContentResult,
        title_hint: str,
        opening_hook_excerpt: str,
        transcript_segments: Sequence[RawTranscriptSegmentInput],
        transcript_excerpt: str,
        video_purpose: PublishingVideoPurpose,
        target_platforms: Sequence[PlatformName],
        tone: PublishingTone,
        audience: str | None = None,
        analysis_summary: str | None = None,
        topic_labels: Sequence[str] = (),
        instruction_note: str | None = None,
        stage_observer: PublishingStageObserver | None = None,
    ) -> PublishingExecutionResult:
        platforms = list(target_platforms or ("youtube_shorts",))
        seg_ids = [s.segment_id for s in transcript_segments]
        valid_seg_ids = set(seg_ids)
        corpus = self._build_corpus(
            transcript_segments=transcript_segments,
            transcript_excerpt=transcript_excerpt,
            opening_hook_excerpt=opening_hook_excerpt,
            title_hint=title_hint,
            analysis_summary=analysis_summary,
        )

        if self._config.use_heuristic_fallback:
            fresh = heuristic_generate_publishing(
                title_hint=title_hint,
                opening_hook_excerpt=opening_hook_excerpt,
                transcript_excerpt=transcript_excerpt,
                segment_ids=seg_ids,
                video_purpose=video_purpose,
                target_platforms=platforms,
                tone=tone,
                audience=audience,
                analysis_summary=analysis_summary,
                topic_labels=topic_labels,
            )
            merged = existing_content.model_copy(
                update={section_key: getattr(fresh, section_key)}
            )
            validated = validate_and_ground_publishing(
                merged,
                valid_segment_ids=valid_seg_ids,
                source_corpus=corpus,
                target_platforms=platforms,
            )
            return PublishingExecutionResult(
                content=validated,
                telemetry=(),
                provider="heuristic",
                model="heuristic-v1",
            )

        telemetry_log: list[LLMUsageTelemetry] = []
        _check_budget(telemetry_log, self._config)
        await _notify_stage(
            stage_observer,
            "generating_publishing",
            45,
            f"Regenerating {section_key} section via LLM",
        )

        section_model = SECTION_PAYLOAD_MODELS[section_key]
        sys_p, usr_p = build_section_regenerate_prompt(
            section_key=section_key,
            existing_package=existing_content,
            title_hint=title_hint,
            opening_hook_excerpt=opening_hook_excerpt,
            transcript_segments=transcript_segments,
            transcript_excerpt=transcript_excerpt,
            video_purpose=video_purpose,
            target_platforms=platforms,
            tone=tone,
            audience=audience,
            analysis_summary=analysis_summary,
            instruction_note=instruction_note,
        )
        req = LLMRequest(
            system_prompt=sys_p,
            user_prompt=usr_p,
            stage="publishing_section",
            timeout_seconds=self._config.request_timeout_seconds,
            temperature=0.25,
            json_schema=section_model.model_json_schema(),
        )
        try:
            section_obj, call_telemetry = await generate_structured_with_repair(
                self._provider,
                req,
                section_model,
                max_repair_attempts=self._config.max_repair_attempts,
                repair_prompt_builder=build_publishing_repair_prompt,
                repair_stage="publishing_repair",
            )
            telemetry_log.extend(call_telemetry)
        except LLMError as exc:
            telemetry_log.extend(exc.telemetry_records)
            raise LLMError(
                exc.code,
                exc.message,
                retryable=exc.retryable,
                telemetry_records=telemetry_log,
            ) from exc

        _check_budget(telemetry_log, self._config)
        await _notify_stage(stage_observer, "validating_grounding", 75, "Validating regenerated section")
        merged = existing_content.model_copy(
            update={
                section_key: getattr(section_obj, section_key),
                "validation_warnings": [],
            }
        )
        validated = validate_and_ground_publishing(
            merged,
            valid_segment_ids=valid_seg_ids,
            source_corpus=corpus,
            target_platforms=platforms,
        )
        return PublishingExecutionResult(
            content=validated,
            telemetry=tuple(telemetry_log),
            provider=self._provider.provider_name,
            model=self._provider.model_name,
        )

    @staticmethod
    def _build_corpus(
        *,
        transcript_segments: Sequence[RawTranscriptSegmentInput],
        transcript_excerpt: str,
        opening_hook_excerpt: str,
        title_hint: str,
        analysis_summary: str | None,
    ) -> str:
        seg_text = " ".join(s.text for s in transcript_segments)
        return "\n".join(
            part
            for part in (
                seg_text,
                transcript_excerpt,
                opening_hook_excerpt,
                title_hint,
                analysis_summary or "",
            )
            if part
        )
