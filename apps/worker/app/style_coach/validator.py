from __future__ import annotations

from collections.abc import Iterable, Sequence
import re

from app.style_coach.schemas import (
    NarrativeBlueprintResult,
    STANDARD_LIMITATIONS_DISCLOSURE,
    StyleCoachingLLMOutput,
    TimestampedCoachingAction,
    TranscriptSegmentInput,
)

_WORD_NORM_RE = re.compile(r"[a-z0-9']+")

_VIRALITY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bguarantee[sd]?\s+(?:to\s+)?(?:go\s+)?viral\b", re.I),
    re.compile(r"\bguaranteed\s+(?:views|retention|reach|algorithm|million)\b", re.I),
    re.compile(r"\bwill\s+(?:100%\s+)?go\s+viral\b", re.I),
    re.compile(r"\bclone\s+(?:their|the\s+creator'?s)\s+voice\b", re.I),
    re.compile(r"\bafter\s+effects\s+keyframe\s+curve", re.I),
)


def _normalize_words(text: str) -> list[str]:
    return _WORD_NORM_RE.findall(text.lower())


def find_six_gram_overlaps(
    candidate_texts: Iterable[str],
    ephemeral_reference_texts: Sequence[str],
    *,
    ngram_size: int = 6,
) -> list[str]:
    """Detect verbatim >=6-word n-gram copying from ephemeral reference speech."""
    if not ephemeral_reference_texts:
        return []

    ref_ngrams: set[tuple[str, ...]] = set()
    for ref_text in ephemeral_reference_texts:
        words = _normalize_words(ref_text)
        if len(words) < ngram_size:
            continue
        for idx in range(len(words) - ngram_size + 1):
            ref_ngrams.add(tuple(words[idx : idx + ngram_size]))

    if not ref_ngrams:
        return []

    matched: list[str] = []
    for text in candidate_texts:
        words = _normalize_words(text)
        if len(words) < ngram_size:
            continue
        for idx in range(len(words) - ngram_size + 1):
            gram = tuple(words[idx : idx + ngram_size])
            if gram in ref_ngrams:
                matched.append(" ".join(gram))
                break
    return matched


def contains_prohibited_virality_claim(text: str) -> bool:
    return any(pattern.search(text) for pattern in _VIRALITY_PATTERNS)


def _scrub_prohibited_claims(text: str) -> str:
    cleaned = text
    for pattern in _VIRALITY_PATTERNS:
        cleaned = pattern.sub("aligns closer with blueprint pacing targets", cleaned)
    return " ".join(cleaned.split())


def validate_narrative_profile(
    profile: NarrativeBlueprintResult,
    *,
    ephemeral_reference_texts: Sequence[str] = (),
    creator_label: str | None = None,
) -> tuple[NarrativeBlueprintResult, list[str]]:
    """Enforce originality, creator-name non-impersonation, and non-virality honesty."""
    warnings: list[str] = []
    candidate_fields = [
        profile.open_loop_cadence,
        profile.cta_style,
        profile.editing_signature_summary,
        *profile.hook_archetypes,
    ]

    overlaps = find_six_gram_overlaps(candidate_fields, ephemeral_reference_texts)
    if overlaps:
        warnings.append(
            "Filtered verbatim reference phrasing from blueprint summary to preserve originality."
        )
        profile = profile.model_copy(
            update={
                "editing_signature_summary": (
                    "Structural pacing, shot rhythm, loudness, and narrative cadence summary "
                    "extracted without copying reference phrasing."
                )
            }
        )

    if creator_label and len(creator_label.strip()) >= 3:
        escaped_label = re.escape(creator_label.strip())
        if re.search(rf"\b(?:say|copy|imitate|like)\s+{escaped_label}\b", profile.editing_signature_summary, re.I):
            warnings.append("Removed creator imitation phrasing from blueprint summary.")
            cleaned_summary = re.sub(
                escaped_label,
                "reference blueprint",
                profile.editing_signature_summary,
                flags=re.I,
            )
            profile = profile.model_copy(update={"editing_signature_summary": cleaned_summary})

    if contains_prohibited_virality_claim(profile.editing_signature_summary):
        warnings.append("Removed unsupported virality or VFX guarantee phrasing from blueprint summary.")
        profile = profile.model_copy(
            update={
                "editing_signature_summary": _scrub_prohibited_claims(
                    profile.editing_signature_summary
                )
            }
        )

    return profile, warnings


def validate_coaching_output(
    output: StyleCoachingLLMOutput,
    *,
    user_segments: Sequence[TranscriptSegmentInput],
    user_duration_ms: int,
    ephemeral_reference_texts: Sequence[str] = (),
    creator_label: str | None = None,
) -> tuple[StyleCoachingLLMOutput, list[str], str]:
    """Validate segment IDs, bounds, originality, and honesty on coaching recommendations."""
    warnings: list[str] = []
    valid_seg_ids = {seg.id for seg in user_segments}
    validated_actions: list[TimestampedCoachingAction] = []

    for idx, action in enumerate(output.timestamped_actions):
        if action.start_ms > user_duration_ms or action.end_ms > user_duration_ms:
            warnings.append(
                f"Dropped action {action.id or idx}: timestamp [{action.start_ms}, {action.end_ms}] exceeds video duration {user_duration_ms}ms."
            )
            continue

        kept_seg_ids = [sid for sid in action.segment_ids if sid in valid_seg_ids]
        dropped_seg_ids = [sid for sid in action.segment_ids if sid not in valid_seg_ids]
        if dropped_seg_ids:
            warnings.append(
                f"Action {action.id}: removed unknown segment_ids {dropped_seg_ids}."
            )
            if action.segment_ids and not kept_seg_ids:
                warnings.append(
                    f"Dropped action {action.id}: no cited segment_ids exist in user transcript."
                )
                continue

        combined_text = f"{action.observation} {action.recommended_edit} {action.expected_structural_effect}"
        overlaps = find_six_gram_overlaps([combined_text], ephemeral_reference_texts)
        if overlaps:
            warnings.append(
                f"Dropped action {action.id}: contained verbatim 6-gram overlap with reference script."
            )
            continue

        safe_effect = action.expected_structural_effect
        safe_edit = action.recommended_edit
        if contains_prohibited_virality_claim(combined_text):
            warnings.append(
                f"Sanitized unsupported virality or VFX guarantee claim in action {action.id}."
            )
            safe_effect = _scrub_prohibited_claims(safe_effect)
            safe_edit = _scrub_prohibited_claims(safe_edit)

        if creator_label and len(creator_label.strip()) >= 3:
            escaped_label = re.escape(creator_label.strip())
            if re.search(rf"\b(?:say|copy|imitate|sound\s+like)\b.*\b{escaped_label}\b", safe_edit, re.I):
                warnings.append(f"Removed creator imitation wording in action {action.id}.")
                safe_edit = re.sub(escaped_label, "target blueprint style", safe_edit, flags=re.I)

        validated_actions.append(
            action.model_copy(
                update={
                    "segment_ids": kept_seg_ids,
                    "recommended_edit": safe_edit,
                    "expected_structural_effect": safe_effect,
                }
            )
        )

    safe_summary = output.summary
    if contains_prohibited_virality_claim(safe_summary):
        warnings.append("Sanitized unsupported virality claim in coaching summary.")
        safe_summary = _scrub_prohibited_claims(safe_summary)

    cleaned_output = output.model_copy(
        update={
            "summary": safe_summary,
            "timestamped_actions": validated_actions,
        }
    )
    return cleaned_output, warnings, STANDARD_LIMITATIONS_DISCLOSURE
