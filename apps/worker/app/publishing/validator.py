from __future__ import annotations

from collections.abc import Iterable, Sequence
import re
import unicodedata

from app.publishing.schemas import (
    CTAOption,
    CaptionItem,
    CaptionSet,
    DescriptionDraft,
    HashtagItem,
    HashtagSet,
    HookOption,
    PLATFORM_CAPTION_SOFT_LIMITS,
    PLATFORM_MAX_HASHTAGS,
    PLATFORM_TITLE_SOFT_LIMITS,
    PlatformCaptionItem,
    PlatformLimitStatus,
    PlatformName,
    PublishingContentResult,
    RejectedHashtagItem,
    TitleOption,
)

GENERIC_SPAM_HASHTAGS: frozenset[str] = frozenset(
    {
        "#viral",
        "#fyp",
        "#foryou",
        "#foryoupage",
        "#trending",
        "#explore",
        "#explorepage",
        "#follow4follow",
        "#like4like",
        "#sub4sub",
        "#blowthisup",
        "#viraltiktok",
        "#reelsviral",
        "#viralvideo",
        "#f4f",
        "#l4l",
        "#followme",
        "#trendingnow",
    }
)

_VIRALITY_GUARANTEE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bguaranteed\s+(?:to\s+go\s+)?viral\b", re.IGNORECASE),
    re.compile(r"\bwill\s+(?:definitely\s+)?get\s+\d+[kmb]?\+?\s+views\b", re.IGNORECASE),
    re.compile(r"\balgorithm\s+hack\s+that\s+always\s+works\b", re.IGNORECASE),
    re.compile(r"\b100%\s+guaranteed\s+(?:views|growth|reach|viral)\b", re.IGNORECASE),
    re.compile(r"\bguaranteed\s+(?:views|growth|virality|engagement)\b", re.IGNORECASE),
)

_NUMERIC_CLAIM_RE = re.compile(
    r"(?:[$€£]\s?\d+(?:[.,]\d+)?(?:\s?[kKmMbB])?)|"
    r"(?:\b\d+(?:[.,]\d+)?%)|"
    r"(?:\b\d+(?:\.\d+)?x\b)|"
    r"(?:\b\d+(?:,\d{3})+\b)|"
    r"(?:\b\d+(?:\.\d+)?\s?(?:million|billion|thousand|percent|users|customers|founders|creators|hours|minutes|days|weeks|months|years)\b)",
    re.IGNORECASE,
)

_AUTHORITY_CLAIM_RE = re.compile(
    r"\b(?:proven\s+by\s+[a-z0-9\s]{2,30}|studies?\s+(?:prove|show)|scientists?\s+found)\b",
    re.IGNORECASE,
)


def compute_limit_status(
    text: str,
    *,
    soft_limit: int,
) -> tuple[int, PlatformLimitStatus]:
    """Deterministically compute character count and soft platform limit status."""
    count = len(text.strip())
    if count > soft_limit:
        return count, "over_limit"
    near_threshold = max(1, int(soft_limit * 0.85))
    if count > near_threshold:
        return count, "near_limit"
    return count, "within_limit"


def _normalize_numeric_token(token: str) -> str:
    return re.sub(r"[\s,]+", "", token.strip().lower())


def detect_unsupported_claims(
    texts: Sequence[str],
    *,
    source_corpus: str,
) -> list[str]:
    """Flag numeric stats, percentages, currencies, multipliers, and authority claims absent from source."""
    corpus_lower = source_corpus.lower()
    corpus_compact = _normalize_numeric_token(source_corpus)
    corpus_digits = set(re.findall(r"\d+(?:\.\d+)?", source_corpus.replace(",", "")))

    flagged: list[str] = []
    seen: set[str] = set()

    for block in texts:
        for match in _NUMERIC_CLAIM_RE.finditer(block):
            raw = match.group(0).strip()
            norm = _normalize_numeric_token(raw)
            digits_in_claim = re.findall(r"\d+(?:\.\d+)?", raw.replace(",", ""))
            supported = (
                raw.lower() in corpus_lower
                or norm in corpus_compact
                or (bool(digits_in_claim) and all(d in corpus_digits for d in digits_in_claim))
            )
            if not supported:
                msg = f"ungrounded_numeric_claim:{raw}"
                if msg not in seen:
                    seen.add(msg)
                    flagged.append(msg)

        for match in _AUTHORITY_CLAIM_RE.finditer(block):
            raw = " ".join(match.group(0).split())
            if raw.lower() not in corpus_lower:
                msg = f"ungrounded_authority_claim:{raw}"
                if msg not in seen:
                    seen.add(msg)
                    flagged.append(msg)

    return flagged


def scrub_virality_guarantees(
    text: str,
    *,
    label: str,
    warnings: list[str],
) -> str:
    """Detect and neutralize fabricated virality-guarantee phrasing."""
    updated = text
    for pattern in _VIRALITY_GUARANTEE_PATTERNS:
        if pattern.search(updated):
            warnings.append(f"virality_guarantee_removed:{label}")
            updated = pattern.sub("[unverified outcome claim removed]", updated)
    return " ".join(updated.split()) if updated != text else text


def _is_valid_hashtag_body(body: str) -> bool:
    if len(body) < 2 or len(body) > 48:
        return False
    for ch in body:
        if ch == "_":
            continue
        cat = unicodedata.category(ch)
        if not (cat.startswith("L") or cat.startswith("N")):
            return False
    return True


def normalize_hashtags(
    hashtag_set: HashtagSet,
    *,
    target_platforms: Sequence[PlatformName],
    denylist: frozenset[str] = GENERIC_SPAM_HASHTAGS,
    max_total_tags: int = 12,
    warnings: list[str] | None = None,
) -> HashtagSet:
    """Normalize casing, block spam/stuffing tags, deduplicate, and bound per-platform tag sets."""
    warn_list = warnings if warnings is not None else []
    rejected: list[RejectedHashtagItem] = list(hashtag_set.rejected_tags)
    accepted: list[HashtagItem] = []
    seen_lower: set[str] = set()

    for item in hashtag_set.tags:
        raw_tag = item.tag.strip().lstrip("#").strip(".,;:!?\"'()[]{}")
        raw_tag = re.sub(r"\s+", "", raw_tag)
        if not raw_tag:
            rejected.append(RejectedHashtagItem(tag=item.tag, reason="empty_after_normalization"))
            continue

        normalized = f"#{raw_tag}"
        lowered = normalized.lower()

        if not _is_valid_hashtag_body(raw_tag):
            rejected.append(RejectedHashtagItem(tag=normalized, reason="invalid_hashtag_syntax"))
            warn_list.append(f"rejected_invalid_hashtag:{normalized}")
            continue

        if lowered in denylist:
            rejected.append(
                RejectedHashtagItem(tag=normalized, reason="generic_spam_stuffing_denylist")
            )
            warn_list.append(f"rejected_spam_hashtag:{normalized}")
            continue

        if lowered in seen_lower:
            rejected.append(RejectedHashtagItem(tag=normalized, reason="duplicate_hashtag"))
            continue

        if len(accepted) >= max_total_tags:
            rejected.append(
                RejectedHashtagItem(tag=normalized, reason="exceeded_max_hashtag_budget")
            )
            warn_list.append(f"trimmed_hashtag_budget:{normalized}")
            continue

        seen_lower.add(lowered)
        accepted.append(
            HashtagItem(
                tag=normalized,
                category=item.category,
                relevance_reason=item.relevance_reason.strip(),
            )
        )

    accepted_by_lower = {item.tag.lower(): item.tag for item in accepted}
    accepted_ordered = [item.tag for item in accepted]

    platform_sets: dict[PlatformName, list[str]] = {}
    for platform in target_platforms:
        cap = PLATFORM_MAX_HASHTAGS.get(platform, 5)
        raw_subset = hashtag_set.platform_sets.get(platform, [])
        clean_subset: list[str] = []
        seen_sub: set[str] = set()

        for candidate in raw_subset:
            c_norm = "#" + re.sub(r"\s+", "", candidate.strip().lstrip("#")).strip(".,;:!?")
            c_low = c_norm.lower()
            if c_low in accepted_by_lower and c_low not in seen_sub:
                seen_sub.add(c_low)
                clean_subset.append(accepted_by_lower[c_low])
            elif c_low in denylist:
                warn_list.append(f"rejected_spam_hashtag:{platform}:{c_norm}")

        for fallback_tag in accepted_ordered:
            if len(clean_subset) >= min(cap, max(3, cap)):
                break
            if fallback_tag.lower() not in seen_sub:
                seen_sub.add(fallback_tag.lower())
                clean_subset.append(fallback_tag)

        platform_sets[platform] = clean_subset[:cap]

    return HashtagSet(
        tags=accepted,
        platform_sets=platform_sets,
        rejected_tags=rejected,
    )


def _filter_segment_ids(
    segment_ids: Iterable[str],
    *,
    valid_segment_ids: set[str],
    label: str,
    warnings: list[str],
) -> list[str]:
    kept: list[str] = []
    seen: set[str] = set()
    invalid: list[str] = []
    for sid in segment_ids:
        if sid in valid_segment_ids:
            if sid not in seen:
                seen.add(sid)
                kept.append(sid)
        else:
            invalid.append(sid)
    if invalid:
        warnings.append(f"invalid_grounded_segment_ids:{label}:{','.join(invalid)}")
    return kept


def validate_and_ground_publishing(
    result: PublishingContentResult,
    *,
    valid_segment_ids: set[str],
    source_corpus: str,
    target_platforms: Sequence[PlatformName],
    denylist: frozenset[str] = GENERIC_SPAM_HASHTAGS,
    max_total_tags: int = 12,
) -> PublishingContentResult:
    """Validate grounding, numeric claim safety, virality promises, hashtags, and char limits."""
    warnings: list[str] = list(result.validation_warnings)

    cleaned_hooks: list[HookOption] = []
    for hook in result.hooks:
        safe_text = scrub_virality_guarantees(hook.text, label=f"hook:{hook.id}", warnings=warnings)
        seg_ids = _filter_segment_ids(
            hook.grounded_segment_ids,
            valid_segment_ids=valid_segment_ids,
            label=f"hook:{hook.id}",
            warnings=warnings,
        )
        cleaned_hooks.append(
            hook.model_copy(update={"text": safe_text, "grounded_segment_ids": seg_ids})
        )

    cleaned_titles: list[TitleOption] = []
    for title in result.titles:
        safe_text = scrub_virality_guarantees(title.text, label=f"title:{title.id}", warnings=warnings)
        seg_ids = _filter_segment_ids(
            title.grounded_segment_ids,
            valid_segment_ids=valid_segment_ids,
            label=f"title:{title.id}",
            warnings=warnings,
        )
        limit = PLATFORM_TITLE_SOFT_LIMITS.get(title.platform, 120)
        count, status = compute_limit_status(safe_text, soft_limit=limit)
        cleaned_titles.append(
            title.model_copy(
                update={
                    "text": safe_text,
                    "char_count": count,
                    "platform_limit_status": status,
                    "grounded_segment_ids": seg_ids,
                }
            )
        )

    def _clean_caption(item: CaptionItem, name: str) -> CaptionItem:
        safe_text = scrub_virality_guarantees(item.text, label=f"caption:{name}", warnings=warnings)
        seg_ids = _filter_segment_ids(
            item.grounded_segment_ids,
            valid_segment_ids=valid_segment_ids,
            label=f"caption:{name}",
            warnings=warnings,
        )
        return item.model_copy(
            update={
                "text": safe_text,
                "char_count": len(safe_text.strip()),
                "grounded_segment_ids": seg_ids,
            }
        )

    cleaned_platform_captions: dict[PlatformName, PlatformCaptionItem] = {}
    for platform, cap_item in result.captions.platform_specific.items():
        safe_text = scrub_virality_guarantees(
            cap_item.text, label=f"caption:{platform}", warnings=warnings
        )
        seg_ids = _filter_segment_ids(
            cap_item.grounded_segment_ids,
            valid_segment_ids=valid_segment_ids,
            label=f"caption:{platform}",
            warnings=warnings,
        )
        limit = PLATFORM_CAPTION_SOFT_LIMITS.get(platform, 2200)
        count, status = compute_limit_status(safe_text, soft_limit=limit)
        cleaned_platform_captions[platform] = cap_item.model_copy(
            update={
                "text": safe_text,
                "char_count": count,
                "platform_limit_status": status,
                "grounded_segment_ids": seg_ids,
            }
        )

    cleaned_captions = CaptionSet(
        short=_clean_caption(result.captions.short, "short"),
        long=_clean_caption(result.captions.long, "long"),
        informative=_clean_caption(result.captions.informative, "informative"),
        conversational=_clean_caption(result.captions.conversational, "conversational"),
        platform_specific=cleaned_platform_captions,
    )

    desc_text = scrub_virality_guarantees(
        result.description.text, label="description", warnings=warnings
    )
    desc_bullets = [
        scrub_virality_guarantees(b, label="description_bullet", warnings=warnings)
        for b in result.description.summary_bullets
        if b.strip()
    ]
    desc_segs = _filter_segment_ids(
        result.description.grounded_segment_ids,
        valid_segment_ids=valid_segment_ids,
        label="description",
        warnings=warnings,
    )

    cleaned_ctas: list[CTAOption] = []
    for cta in result.ctas:
        safe_text = scrub_virality_guarantees(cta.text, label=f"cta:{cta.id}", warnings=warnings)
        cleaned_ctas.append(cta.model_copy(update={"text": safe_text}))

    cleaned_hashtags = normalize_hashtags(
        result.hashtags,
        target_platforms=target_platforms,
        denylist=denylist,
        max_total_tags=max_total_tags,
        warnings=warnings,
    )

    texts_to_audit: list[str] = [
        *(h.text for h in cleaned_hooks),
        *(t.text for t in cleaned_titles),
        cleaned_captions.short.text,
        cleaned_captions.long.text,
        cleaned_captions.informative.text,
        cleaned_captions.conversational.text,
        *(pc.text for pc in cleaned_platform_captions.values()),
        desc_text,
        *desc_bullets,
        *(c.text for c in cleaned_ctas),
    ]
    claim_flags = detect_unsupported_claims(texts_to_audit, source_corpus=source_corpus)
    for flag in claim_flags:
        if flag not in warnings:
            warnings.append(flag)

    # Deduplicate validation warnings while preserving order
    dedup_warnings: list[str] = []
    seen_w: set[str] = set()
    for w in warnings:
        if w not in seen_w:
            seen_w.add(w)
            dedup_warnings.append(w)

    cleaned_description = DescriptionDraft(
        text=desc_text,
        summary_bullets=desc_bullets,
        grounded_segment_ids=desc_segs,
        unsupported_claim_flags=claim_flags,
    )

    return PublishingContentResult(
        hooks=cleaned_hooks,
        titles=cleaned_titles,
        captions=cleaned_captions,
        description=cleaned_description,
        hashtags=cleaned_hashtags,
        ctas=cleaned_ctas,
        validation_warnings=dedup_warnings,
        prompt_version=result.prompt_version,
        schema_version=result.schema_version,
    )
