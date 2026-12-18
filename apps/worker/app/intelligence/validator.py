from __future__ import annotations

from collections.abc import Mapping
import re

from app.intelligence.prep import RawTranscriptSegmentInput
from app.intelligence.schemas import (
    ContentIntelligenceResult,
    ImportantTimestampItem,
    KeyMomentItem,
    RepeatedSectionItem,
    TimestampEvidence,
    TopicItem,
    UnnecessarySectionItem,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return {tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) >= 2}


def _excerpt_matches_segments(
    excerpt: str,
    segment_ids: list[str],
    segment_lookup: Mapping[str, RawTranscriptSegmentInput],
) -> bool:
    joined = " ".join(segment_lookup[sid].text for sid in segment_ids if sid in segment_lookup).lower()
    excerpt_norm = " ".join(excerpt.lower().split())
    if not excerpt_norm or not joined:
        return False
    if excerpt_norm in joined:
        return True
    excerpt_tokens = _tokenize(excerpt_norm)
    source_tokens = _tokenize(joined)
    if not excerpt_tokens or not source_tokens:
        return False
    overlap = len(excerpt_tokens & source_tokens) / len(excerpt_tokens)
    return overlap >= 0.35


def _validate_evidence(
    evidence: TimestampEvidence,
    *,
    item_label: str,
    segment_lookup: Mapping[str, RawTranscriptSegmentInput],
    transcript_duration_ms: int,
    timestamp_tolerance_ms: int,
    warnings: list[str],
) -> tuple[bool, bool]:
    """Return (evidence_structurally_valid, excerpt_supported)."""
    unknown_ids = [sid for sid in evidence.segment_ids if sid not in segment_lookup]
    if unknown_ids:
        warnings.append(f"hallucinated_segment_ids:{item_label}:{','.join(unknown_ids)}")
        return False, False

    max_ms = max(0, transcript_duration_ms) + max(0, timestamp_tolerance_ms)
    if evidence.start_ms < 0 or evidence.end_ms < evidence.start_ms or evidence.end_ms > max_ms:
        warnings.append(
            f"out_of_range_timestamps:{item_label}:{evidence.start_ms}-{evidence.end_ms}>{max_ms}"
        )
        return False, False

    excerpt_ok = _excerpt_matches_segments(
        evidence.verbatim_excerpt,
        evidence.segment_ids,
        segment_lookup,
    )
    if not excerpt_ok:
        warnings.append(f"excerpt_mismatch:{item_label}")
    return True, excerpt_ok


def validate_and_ground_intelligence(
    result: ContentIntelligenceResult,
    *,
    segment_lookup: Mapping[str, RawTranscriptSegmentInput],
    transcript_duration_ms: int,
    timestamp_tolerance_ms: int = 2000,
    strict_drop_invalid: bool = True,
) -> ContentIntelligenceResult:
    """Validate citations/timestamps against immutable transcript and enforce review gates."""
    warnings: list[str] = list(result.validation_warnings)

    valid_topics: list[TopicItem] = []
    for topic in result.main_topics:
        ok, excerpt_ok = _validate_evidence(
            topic.evidence,
            item_label=f"topic:{topic.id}",
            segment_lookup=segment_lookup,
            transcript_duration_ms=transcript_duration_ms,
            timestamp_tolerance_ms=timestamp_tolerance_ms,
            warnings=warnings,
        )
        if not ok and strict_drop_invalid:
            warnings.append(f"dropped_invalid_topic:{topic.id}")
            continue
        if not excerpt_ok:
            topic = topic.model_copy(
                update={
                    "discussion_summary": (
                        f"{topic.discussion_summary} [Warning: excerpt unverified]"
                    )[:1000]
                }
            )
        valid_topics.append(topic)

    valid_moments: list[KeyMomentItem] = []
    for moment in result.key_moments:
        ok, excerpt_ok = _validate_evidence(
            moment.evidence,
            item_label=f"moment:{moment.id}",
            segment_lookup=segment_lookup,
            transcript_duration_ms=transcript_duration_ms,
            timestamp_tolerance_ms=timestamp_tolerance_ms,
            warnings=warnings,
        )
        if not ok and strict_drop_invalid:
            warnings.append(f"dropped_invalid_moment:{moment.id}")
            continue
        if not excerpt_ok:
            moment = moment.model_copy(update={"confidence": min(moment.confidence, 0.55)})
        valid_moments.append(moment)

    valid_repeated: list[RepeatedSectionItem] = []
    for rep in result.repeated_sections:
        ok, excerpt_ok = _validate_evidence(
            rep.evidence,
            item_label=f"repeated:{rep.id}",
            segment_lookup=segment_lookup,
            transcript_duration_ms=transcript_duration_ms,
            timestamp_tolerance_ms=timestamp_tolerance_ms,
            warnings=warnings,
        )
        unknown_rel = [sid for sid in rep.related_segment_ids if sid not in segment_lookup]
        if unknown_rel:
            warnings.append(f"hallucinated_related_segments:repeated:{rep.id}")
            ok = False
        if not ok and strict_drop_invalid:
            warnings.append(f"dropped_invalid_repeated:{rep.id}")
            continue
        # Never allow LLM output to disable human review on removal/repetition candidates.
        valid_repeated.append(
            rep.model_copy(
                update={
                    "human_review_required": True,
                    "confidence": rep.confidence if excerpt_ok else min(rep.confidence, 0.55),
                }
            )
        )

    valid_unnecessary: list[UnnecessarySectionItem] = []
    for item in result.potentially_unnecessary_sections:
        ok, excerpt_ok = _validate_evidence(
            item.evidence,
            item_label=f"unnecessary:{item.id}",
            segment_lookup=segment_lookup,
            transcript_duration_ms=transcript_duration_ms,
            timestamp_tolerance_ms=timestamp_tolerance_ms,
            warnings=warnings,
        )
        if not ok and strict_drop_invalid:
            warnings.append(f"dropped_invalid_unnecessary:{item.id}")
            continue
        # Always enforce human_review_required=True so media is never auto-removed.
        valid_unnecessary.append(
            item.model_copy(
                update={
                    "human_review_required": True,
                    "confidence": item.confidence if excerpt_ok else min(item.confidence, 0.55),
                }
            )
        )

    valid_timestamps: list[ImportantTimestampItem] = []
    max_ms = max(0, transcript_duration_ms) + max(0, timestamp_tolerance_ms)
    for ts_item in result.important_timestamps:
        unknown_ids = [sid for sid in ts_item.segment_ids if sid not in segment_lookup]
        if unknown_ids or ts_item.timestamp_ms < 0 or ts_item.timestamp_ms > max_ms:
            warnings.append(f"dropped_invalid_timestamp:{ts_item.label}")
            if strict_drop_invalid:
                continue
        valid_timestamps.append(ts_item)

    return result.model_copy(
        update={
            "main_topics": valid_topics,
            "key_moments": valid_moments,
            "repeated_sections": valid_repeated,
            "potentially_unnecessary_sections": valid_unnecessary,
            "important_timestamps": valid_timestamps,
            "validation_warnings": list(dict.fromkeys(warnings)),
        }
    )
