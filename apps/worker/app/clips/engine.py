from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import inspect

from app.clips.boundaries import refine_candidate_boundaries
from app.clips.candidates import generate_candidate_seeds
from app.clips.prompts import (
    CLIP_PROMPT_VERSION,
    build_clip_repair_prompt,
    build_clip_scoring_prompt,
)
from app.clips.ranking import (
    DEFAULT_CONTAINMENT_THRESHOLD,
    DEFAULT_IOU_THRESHOLD,
    rank_and_deduplicate_clips,
)
from app.clips.schemas import (
    CLIP_SCHEMA_VERSION,
    RUBRIC_WEIGHTS,
    LLMClipBatchEvaluation,
    LLMClipEvaluationItem,
    ScoredClipCandidate,
    get_clip_evaluation_json_schema,
)
from app.clips.scoring import merge_llm_evaluation, score_candidate_heuristically
from app.clips.validator import validate_llm_clip_batch
from app.intelligence.prep import RawTranscriptSegmentInput, compute_transcript_hash
from app.intelligence.providers import (
    LLMError,
    LLMErrorCode,
    LLMProvider,
    LLMRequest,
    LLMUsageTelemetry,
    generate_structured_with_repair,
)


@dataclass(frozen=True, slots=True)
class ClipEngineConfig:
    """Budget, duration target, batching, and dedup settings for ClipDiscoveryEngine."""

    target_min_duration_ms: int = 20_000
    target_max_duration_ms: int = 60_000
    max_candidates: int = 12
    candidate_pool_limit: int = 24
    llm_batch_size: int = 8
    max_repair_attempts: int = 2
    request_timeout_seconds: float = 60.0
    max_clip_llm_calls_per_run: int = 12
    max_clip_estimated_cost_usd_per_run: Decimal = Decimal("0.35")
    iou_threshold: float = DEFAULT_IOU_THRESHOLD
    containment_threshold: float = DEFAULT_CONTAINMENT_THRESHOLD
    use_llm_scoring: bool = True


@dataclass(frozen=True, slots=True)
class ClipStageUpdate:
    stage: str
    percent: int
    message: str


@dataclass(frozen=True, slots=True)
class ClipEngineExecutionResult:
    candidates: tuple[ScoredClipCandidate, ...]
    telemetry: tuple[LLMUsageTelemetry, ...]
    source_mode: str
    warnings: tuple[str, ...]
    input_fingerprint: str
    rubric_weights: dict[str, float]
    prompt_version: str = CLIP_PROMPT_VERSION
    schema_version: str = CLIP_SCHEMA_VERSION


ClipStageObserver = Callable[[ClipStageUpdate], Awaitable[None] | None]


async def _notify_stage(
    observer: ClipStageObserver | None,
    stage: str,
    percent: int,
    message: str,
) -> None:
    if observer is None:
        return
    res = observer(ClipStageUpdate(stage=stage, percent=percent, message=message))
    if inspect.isawaitable(res):
        await res


def _compute_run_fingerprint(
    segments: Sequence[RawTranscriptSegmentInput],
    *,
    target_min_ms: int,
    target_max_ms: int,
    max_candidates: int,
    analysis_id: str | None,
) -> str:
    base = compute_transcript_hash(segments)
    raw = f"{base}|{target_min_ms}|{target_max_ms}|{max_candidates}|{analysis_id or 'none'}|{CLIP_PROMPT_VERSION}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class ClipDiscoveryEngine:
    """Orchestrates candidate discovery, boundary snapping, 7-dim scoring, and deduplication."""

    def __init__(self, provider: LLMProvider, config: ClipEngineConfig | None = None) -> None:
        self._provider = provider
        self._config = config or ClipEngineConfig()

    async def run(
        self,
        segments: Sequence[RawTranscriptSegmentInput],
        *,
        duration_ms: int,
        analysis_payload: dict[str, object] | None = None,
        analysis_id: str | None = None,
        on_stage: ClipStageObserver | None = None,
    ) -> ClipEngineExecutionResult:
        cfg = self._config
        await _notify_stage(
            on_stage,
            "generating_candidates",
            15,
            "Discovering candidate short-form clip intervals from analysis and transcript.",
        )

        seeds, source_mode, warnings = generate_candidate_seeds(
            segments,
            duration_ms=duration_ms,
            analysis_payload=analysis_payload,
            target_min_ms=cfg.target_min_duration_ms,
            target_max_ms=cfg.target_max_duration_ms,
            max_pool_size=cfg.candidate_pool_limit,
        )
        fingerprint = _compute_run_fingerprint(
            segments,
            target_min_ms=cfg.target_min_duration_ms,
            target_max_ms=cfg.target_max_duration_ms,
            max_candidates=cfg.max_candidates,
            analysis_id=analysis_id,
        )

        if not seeds:
            return ClipEngineExecutionResult(
                candidates=(),
                telemetry=(),
                source_mode=source_mode,
                warnings=tuple(warnings),
                input_fingerprint=fingerprint,
                rubric_weights=dict(RUBRIC_WEIGHTS),
            )

        await _notify_stage(
            on_stage,
            "refining_boundaries",
            35,
            f"Refining sentence-safe boundaries and structure markers for {len(seeds)} candidates.",
        )
        proposals = [
            refine_candidate_boundaries(
                seed,
                segments,
                duration_ms=duration_ms,
                target_max_ms=cfg.target_max_duration_ms,
            )
            for seed in seeds
        ]

        llm_evaluations: dict[int, LLMClipEvaluationItem] = {}
        telemetry_all: list[LLMUsageTelemetry] = []
        run_warnings = list(warnings)

        if cfg.use_llm_scoring:
            await _notify_stage(
                on_stage,
                "scoring_candidates",
                55,
                f"Evaluating {len(proposals)} clip candidates against the 7-dimension rubric.",
            )
            total_calls = 0
            total_cost = Decimal("0.00000000")
            schema = get_clip_evaluation_json_schema()

            batch_size = max(1, cfg.llm_batch_size)
            for offset in range(0, len(proposals), batch_size):
                batch = proposals[offset : offset + batch_size]
                if total_calls >= cfg.max_clip_llm_calls_per_run:
                    raise LLMError(
                        LLMErrorCode.BUDGET_EXCEEDED,
                        (
                            f"Clip scoring LLM call budget exceeded "
                            f"({total_calls}/{cfg.max_clip_llm_calls_per_run})."
                        ),
                        retryable=False,
                        telemetry_records=telemetry_all,
                    )
                if total_cost >= cfg.max_clip_estimated_cost_usd_per_run:
                    raise LLMError(
                        LLMErrorCode.BUDGET_EXCEEDED,
                        (
                            f"Clip scoring cost budget exceeded "
                            f"(${total_cost} >= ${cfg.max_clip_estimated_cost_usd_per_run})."
                        ),
                        retryable=False,
                        telemetry_records=telemetry_all,
                    )

                sys_p, usr_p = build_clip_scoring_prompt(
                    batch,
                    target_min_ms=cfg.target_min_duration_ms,
                    target_max_ms=cfg.target_max_duration_ms,
                )
                req = LLMRequest(
                    system_prompt=sys_p,
                    user_prompt=usr_p,
                    stage="clip_scoring",
                    timeout_seconds=cfg.request_timeout_seconds,
                    temperature=0.1,
                    json_schema=schema,
                )
                try:
                    parsed, batch_tel = await generate_structured_with_repair(
                        self._provider,
                        req,
                        LLMClipBatchEvaluation,
                        max_repair_attempts=cfg.max_repair_attempts,
                        repair_prompt_builder=build_clip_repair_prompt,
                        repair_stage="clip_repair",
                    )
                except LLMError as exc:
                    telemetry_all.extend(exc.telemetry_records)
                    raise LLMError(
                        exc.code,
                        exc.message,
                        retryable=exc.retryable,
                        telemetry_records=telemetry_all,
                    ) from exc

                telemetry_all.extend(batch_tel)
                total_calls += len(batch_tel)
                total_cost = sum(
                    (t.estimated_cost_usd for t in telemetry_all),
                    Decimal("0.00000000"),
                )

                expected_ids = {p.candidate_index for p in batch}
                batch_valid, val_warnings = validate_llm_clip_batch(
                    parsed, expected_indices=expected_ids
                )
                llm_evaluations.update(batch_valid)
                run_warnings.extend(val_warnings)

        scored: list[ScoredClipCandidate] = []
        for proposal in proposals:
            llm_item = llm_evaluations.get(proposal.candidate_index)
            if llm_item is not None:
                scored.append(
                    merge_llm_evaluation(
                        proposal,
                        llm_item,
                        target_min_ms=cfg.target_min_duration_ms,
                        target_max_ms=cfg.target_max_duration_ms,
                    )
                )
            else:
                scored.append(
                    score_candidate_heuristically(
                        proposal,
                        target_min_ms=cfg.target_min_duration_ms,
                        target_max_ms=cfg.target_max_duration_ms,
                    )
                )

        await _notify_stage(
            on_stage,
            "ranking_dedup",
            85,
            "Ranking scored candidates and suppressing near-duplicate overlaps.",
        )
        ranked = rank_and_deduplicate_clips(
            scored,
            max_candidates=cfg.max_candidates,
            iou_threshold=cfg.iou_threshold,
            containment_threshold=cfg.containment_threshold,
        )

        return ClipEngineExecutionResult(
            candidates=tuple(ranked),
            telemetry=tuple(telemetry_all),
            source_mode=source_mode,
            warnings=tuple(dict.fromkeys(run_warnings)),
            input_fingerprint=fingerprint,
            rubric_weights=dict(RUBRIC_WEIGHTS),
        )
