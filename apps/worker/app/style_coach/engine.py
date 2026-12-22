from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.intelligence.providers import (
    LLMError,
    LLMErrorCode,
    LLMProvider,
    LLMRequest,
    LLMUsageTelemetry,
    generate_structured_with_repair,
)
from app.style_coach.gap_analysis import analyze_style_gaps
from app.style_coach.heuristic import (
    build_heuristic_coaching_output,
    build_heuristic_narrative_profile,
)
from app.style_coach.presets import build_phase_handoff_presets
from app.style_coach.prompts import (
    STYLE_PROMPT_VERSION,
    STYLE_SCHEMA_VERSION,
    build_blueprint_narrative_prompt,
    build_coaching_actions_prompt,
    build_style_json_repair_prompt,
)
from app.style_coach.schemas import (
    GapAnalysisResult,
    NarrativeBlueprintResult,
    QuantitativeStyleProfile,
    STANDARD_LIMITATIONS_DISCLOSURE,
    StyleCoachingLLMOutput,
    TranscriptSegmentInput,
    VideoStyleMetrics,
)
from app.style_coach.validator import (
    validate_coaching_output,
    validate_narrative_profile,
)


@dataclass(frozen=True, slots=True)
class StyleCoachEngineConfig:
    max_llm_calls_per_run: int = 4
    max_estimated_cost_usd_per_run: Decimal = Decimal("0.35")
    request_timeout_seconds: float = 60.0
    max_repair_attempts: int = 2
    use_heuristic_fallback: bool = False


@dataclass(frozen=True, slots=True)
class BlueprintSynthesisResult:
    narrative_profile: NarrativeBlueprintResult
    telemetry: tuple[LLMUsageTelemetry, ...]
    warnings: tuple[str, ...]
    limitations_disclosure: str
    provider_name: str
    model_name: str
    prompt_version: str
    schema_version: str


@dataclass(frozen=True, slots=True)
class CoachingSynthesisResult:
    gap_analysis: GapAnalysisResult
    coaching_output: StyleCoachingLLMOutput
    phase_handoff_presets: dict[str, object]
    telemetry: tuple[LLMUsageTelemetry, ...]
    warnings: tuple[str, ...]
    limitations_disclosure: str
    provider_name: str
    model_name: str
    prompt_version: str
    schema_version: str


def _enforce_style_budget(
    telemetry_log: Sequence[LLMUsageTelemetry],
    config: StyleCoachEngineConfig,
) -> None:
    if len(telemetry_log) >= config.max_llm_calls_per_run:
        raise LLMError(
            LLMErrorCode.BUDGET_EXCEEDED,
            f"Style run exceeded max_llm_calls_per_run ({config.max_llm_calls_per_run}).",
            retryable=False,
            telemetry_records=telemetry_log,
        )
    spent = sum((item.estimated_cost_usd for item in telemetry_log), Decimal("0.00000000"))
    if spent > config.max_estimated_cost_usd_per_run:
        raise LLMError(
            LLMErrorCode.BUDGET_EXCEEDED,
            f"Style run exceeded max_estimated_cost_usd_per_run (${config.max_estimated_cost_usd_per_run}).",
            retryable=False,
            telemetry_records=telemetry_log,
        )


class StyleCoachEngine:
    """Orchestrates style blueprint narrative abstraction and grounded video coaching."""

    def __init__(self, config: StyleCoachEngineConfig | None = None) -> None:
        self._config = config or StyleCoachEngineConfig()

    async def synthesize_blueprint_narrative(
        self,
        *,
        quantitative_profile: QuantitativeStyleProfile,
        reference_transcripts: Sequence[Sequence[TranscriptSegmentInput]],
        creator_label: str | None = None,
        provider: LLMProvider | None = None,
    ) -> BlueprintSynthesisResult:
        ephemeral_texts = [
            " ".join(seg.text for seg in segments if seg.text.strip())
            for segments in reference_transcripts
        ]

        if self._config.use_heuristic_fallback or provider is None:
            raw_narrative = build_heuristic_narrative_profile(
                quantitative_profile=quantitative_profile
            )
            cleaned, val_warnings = validate_narrative_profile(
                raw_narrative,
                ephemeral_reference_texts=ephemeral_texts,
                creator_label=creator_label,
            )
            return BlueprintSynthesisResult(
                narrative_profile=cleaned,
                telemetry=(),
                warnings=tuple([*quantitative_profile.warnings, *val_warnings]),
                limitations_disclosure=STANDARD_LIMITATIONS_DISCLOSURE,
                provider_name="heuristic",
                model_name="deterministic-v1",
                prompt_version=STYLE_PROMPT_VERSION,
                schema_version=STYLE_SCHEMA_VERSION,
            )

        sys_p, usr_p = build_blueprint_narrative_prompt(
            quantitative_profile=quantitative_profile,
            reference_transcripts=reference_transcripts,
            creator_label=creator_label,
        )
        req = LLMRequest(
            system_prompt=sys_p,
            user_prompt=usr_p,
            stage="style_blueprint",
            timeout_seconds=self._config.request_timeout_seconds,
            temperature=0.1,
        )
        parsed, telemetry_log = await generate_structured_with_repair(
            provider,
            req,
            NarrativeBlueprintResult,
            max_repair_attempts=self._config.max_repair_attempts,
            repair_prompt_builder=build_style_json_repair_prompt,
            repair_stage="style_repair",
        )
        _enforce_style_budget(telemetry_log, self._config)
        cleaned, val_warnings = validate_narrative_profile(
            parsed,
            ephemeral_reference_texts=ephemeral_texts,
            creator_label=creator_label,
        )
        return BlueprintSynthesisResult(
            narrative_profile=cleaned,
            telemetry=tuple(telemetry_log),
            warnings=tuple([*quantitative_profile.warnings, *val_warnings]),
            limitations_disclosure=STANDARD_LIMITATIONS_DISCLOSURE,
            provider_name=provider.provider_name,
            model_name=provider.model_name,
            prompt_version=STYLE_PROMPT_VERSION,
            schema_version=STYLE_SCHEMA_VERSION,
        )

    async def generate_coaching_report(
        self,
        *,
        blueprint_name: str,
        user_metrics: VideoStyleMetrics,
        blueprint_profile: QuantitativeStyleProfile,
        blueprint_narrative: NarrativeBlueprintResult,
        user_segments: Sequence[TranscriptSegmentInput],
        creator_label: str | None = None,
        provider: LLMProvider | None = None,
    ) -> CoachingSynthesisResult:
        gap_analysis = analyze_style_gaps(
            user_metrics=user_metrics,
            blueprint_profile=blueprint_profile,
        )
        presets = build_phase_handoff_presets(
            blueprint_name=blueprint_name,
            quantitative_profile=blueprint_profile,
            narrative_profile=blueprint_narrative,
        )

        if self._config.use_heuristic_fallback or provider is None:
            raw_output = build_heuristic_coaching_output(
                user_metrics=user_metrics,
                blueprint_profile=blueprint_profile,
                gap_analysis=gap_analysis,
                user_segments=user_segments,
            )
            cleaned, val_warnings, disclosure = validate_coaching_output(
                raw_output,
                user_segments=user_segments,
                user_duration_ms=user_metrics.duration_ms,
                creator_label=creator_label,
            )
            return CoachingSynthesisResult(
                gap_analysis=gap_analysis,
                coaching_output=cleaned,
                phase_handoff_presets=presets,
                telemetry=(),
                warnings=tuple([*user_metrics.warnings, *val_warnings]),
                limitations_disclosure=disclosure,
                provider_name="heuristic",
                model_name="deterministic-v1",
                prompt_version=STYLE_PROMPT_VERSION,
                schema_version=STYLE_SCHEMA_VERSION,
            )

        sys_p, usr_p = build_coaching_actions_prompt(
            user_metrics=user_metrics,
            blueprint_profile=blueprint_profile,
            blueprint_narrative=blueprint_narrative,
            gap_analysis=gap_analysis,
            user_segments=user_segments,
        )
        req = LLMRequest(
            system_prompt=sys_p,
            user_prompt=usr_p,
            stage="style_coaching",
            timeout_seconds=self._config.request_timeout_seconds,
            temperature=0.1,
        )
        parsed, telemetry_log = await generate_structured_with_repair(
            provider,
            req,
            StyleCoachingLLMOutput,
            max_repair_attempts=self._config.max_repair_attempts,
            repair_prompt_builder=build_style_json_repair_prompt,
            repair_stage="style_repair",
        )
        _enforce_style_budget(telemetry_log, self._config)
        cleaned, val_warnings, disclosure = validate_coaching_output(
            parsed,
            user_segments=user_segments,
            user_duration_ms=user_metrics.duration_ms,
            creator_label=creator_label,
        )
        return CoachingSynthesisResult(
            gap_analysis=gap_analysis,
            coaching_output=cleaned,
            phase_handoff_presets=presets,
            telemetry=tuple(telemetry_log),
            warnings=tuple([*user_metrics.warnings, *val_warnings]),
            limitations_disclosure=disclosure,
            provider_name=provider.provider_name,
            model_name=provider.model_name,
            prompt_version=STYLE_PROMPT_VERSION,
            schema_version=STYLE_SCHEMA_VERSION,
        )
