from __future__ import annotations

import re

from app.clips.schemas import LLMClipBatchEvaluation, LLMClipEvaluationItem

_VIRALITY_GUARANTEE_RE = re.compile(
    r"\b(?:guaranteed\s+(?:to\s+go\s+)?viral|100%\s+viral|will\s+go\s+viral|certain\s+(?:viral\s+)?hit|guaranteed\s+(?:views|millions|success))\b",
    flags=re.IGNORECASE,
)


def _sanitize_virality_claims(text: str, warnings: list[str], *, context_label: str) -> str:
    if _VIRALITY_GUARANTEE_RE.search(text):
        warnings.append(
            f"Sanitized ungrounded virality-guarantee phrasing in {context_label}."
        )
        return _VIRALITY_GUARANTEE_RE.sub("potentially engaging", text).strip()
    return text.strip()


def validate_llm_clip_batch(
    batch: LLMClipBatchEvaluation,
    *,
    expected_indices: set[int],
) -> tuple[dict[int, LLMClipEvaluationItem], list[str]]:
    """Validate candidate index grounding and sanitize any deceptive virality promises."""
    validated: dict[int, LLMClipEvaluationItem] = {}
    warnings: list[str] = []

    for item in batch.evaluations:
        if item.candidate_index not in expected_indices:
            warnings.append(
                f"Dropped out-of-range LLM evaluation candidate_index={item.candidate_index}."
            )
            continue
        if item.candidate_index in validated:
            warnings.append(
                f"Ignored duplicate LLM evaluation for candidate_index={item.candidate_index}."
            )
            continue

        clean_title = _sanitize_virality_claims(
            item.title_hint, warnings, context_label=f"candidate {item.candidate_index} title_hint"
        )
        clean_reasoning = {
            k: _sanitize_virality_claims(
                str(v),
                warnings,
                context_label=f"candidate {item.candidate_index} reasoning.{k}",
            )
            for k, v in item.score_reasoning.items()
        }
        clean_strengths = [
            _sanitize_virality_claims(
                s, warnings, context_label=f"candidate {item.candidate_index} strengths"
            )
            for s in item.strengths
            if s.strip()
        ]
        clean_weaknesses = [
            _sanitize_virality_claims(
                w, warnings, context_label=f"candidate {item.candidate_index} weaknesses"
            )
            for w in item.weaknesses
            if w.strip()
        ]

        validated[item.candidate_index] = LLMClipEvaluationItem(
            candidate_index=item.candidate_index,
            title_hint=clean_title or item.title_hint,
            hook_strength=item.hook_strength,
            context_completeness=item.context_completeness,
            standalone_value=item.standalone_value,
            information_density=item.information_density,
            storytelling_quality=item.storytelling_quality,
            opening_and_ending_quality=item.opening_and_ending_quality,
            score_reasoning=clean_reasoning,
            strengths=clean_strengths,
            weaknesses=clean_weaknesses,
        )

    missing = sorted(expected_indices - set(validated.keys()))
    if missing:
        warnings.append(
            f"LLM omitted {len(missing)} candidate(s) ({missing}); deterministic fallback applied."
        )

    return validated, warnings
