from __future__ import annotations

from collections.abc import Sequence
import copy
import re
from typing import Any
import unicodedata

# Soft UX reference character guides only — NOT rigid external platform API guarantees.
PLATFORM_TITLE_SOFT_LIMITS: dict[str, int] = {
    "youtube_shorts": 100,
    "youtube_long": 100,
    "instagram_reels": 120,
    "tiktok": 150,
    "linkedin": 150,
    "x_twitter": 280,
}

PLATFORM_CAPTION_SOFT_LIMITS: dict[str, int] = {
    "youtube_shorts": 1000,
    "youtube_long": 5000,
    "instagram_reels": 2200,
    "tiktok": 2200,
    "linkedin": 3000,
    "x_twitter": 280,
}

PLATFORM_MAX_HASHTAGS: dict[str, int] = {
    "youtube_shorts": 5,
    "youtube_long": 5,
    "instagram_reels": 8,
    "tiktok": 6,
    "linkedin": 5,
    "x_twitter": 3,
}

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


def compute_limit_status(text: str, *, soft_limit: int) -> tuple[int, str]:
    count = len(text.strip())
    if count > soft_limit:
        return count, "over_limit"
    near_threshold = max(1, int(soft_limit * 0.85))
    if count > near_threshold:
        return count, "near_limit"
    return count, "within_limit"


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


def _detect_ungrounded_claims(texts: Sequence[str], *, source_corpus: str) -> list[str]:
    corpus_lower = source_corpus.lower()
    corpus_compact = re.sub(r"[\s,]+", "", corpus_lower)
    corpus_digits = set(re.findall(r"\d+(?:\.\d+)?", source_corpus.replace(",", "")))
    flagged: list[str] = []
    seen: set[str] = set()

    for block in texts:
        for match in _NUMERIC_CLAIM_RE.finditer(block):
            raw = match.group(0).strip()
            norm = re.sub(r"[\s,]+", "", raw.lower())
            digits = re.findall(r"\d+(?:\.\d+)?", raw.replace(",", ""))
            supported = (
                raw.lower() in corpus_lower
                or norm in corpus_compact
                or (bool(digits) and all(d in corpus_digits for d in digits))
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


def _scrub_virality(text: str, *, label: str, warnings: list[str]) -> str:
    updated = text
    for pat in _VIRALITY_GUARANTEE_PATTERNS:
        if pat.search(updated):
            warnings.append(f"virality_guarantee_removed:{label}")
            updated = pat.sub("[unverified outcome claim removed]", updated)
    return " ".join(updated.split()) if updated != text else text


def validate_and_recompute_publishing_draft(
    *,
    hooks: list[dict[str, Any]],
    titles: list[dict[str, Any]],
    captions: dict[str, Any],
    description: dict[str, Any],
    hashtags: dict[str, Any],
    ctas: list[dict[str, Any]],
    target_platforms: Sequence[str],
    source_corpus: str,
) -> dict[str, Any]:
    """Deterministically recompute char counts, platform limits, hashtag hygiene, and claim warnings."""
    warnings: list[str] = []

    clean_hooks = copy.deepcopy(hooks)
    for h in clean_hooks:
        h["text"] = _scrub_virality(str(h.get("text") or "").strip(), label=f"hook:{h.get('id', '')}", warnings=warnings)

    clean_titles = copy.deepcopy(titles)
    for t in clean_titles:
        plat = str(t.get("platform") or "youtube_shorts")
        txt = _scrub_virality(str(t.get("text") or "").strip(), label=f"title:{t.get('id', '')}", warnings=warnings)
        count, status = compute_limit_status(txt, soft_limit=PLATFORM_TITLE_SOFT_LIMITS.get(plat, 120))
        t["text"] = txt
        t["char_count"] = count
        t["platform_limit_status"] = status

    clean_captions = copy.deepcopy(captions)
    for mode in ("short", "long", "informative", "conversational"):
        item = dict(clean_captions.get(mode) or {})
        txt = _scrub_virality(str(item.get("text") or "").strip(), label=f"caption:{mode}", warnings=warnings)
        item["text"] = txt
        item["char_count"] = len(txt.strip())
        clean_captions[mode] = item

    plat_caps = dict(clean_captions.get("platform_specific") or {})
    for plat, item in list(plat_caps.items()):
        entry = dict(item or {})
        txt = _scrub_virality(str(entry.get("text") or "").strip(), label=f"caption:{plat}", warnings=warnings)
        count, status = compute_limit_status(txt, soft_limit=PLATFORM_CAPTION_SOFT_LIMITS.get(plat, 2200))
        entry["platform"] = plat
        entry["text"] = txt
        entry["char_count"] = count
        entry["platform_limit_status"] = status
        plat_caps[plat] = entry
    clean_captions["platform_specific"] = plat_caps

    clean_desc = copy.deepcopy(description)
    clean_desc["text"] = _scrub_virality(
        str(clean_desc.get("text") or "").strip(), label="description", warnings=warnings
    )
    clean_desc["summary_bullets"] = [
        _scrub_virality(str(b).strip(), label="description_bullet", warnings=warnings)
        for b in (clean_desc.get("summary_bullets") or [])
        if str(b).strip()
    ]

    clean_ctas = copy.deepcopy(ctas)
    for c in clean_ctas:
        c["text"] = _scrub_virality(str(c.get("text") or "").strip(), label=f"cta:{c.get('id', '')}", warnings=warnings)

    raw_tags = list((hashtags or {}).get("tags") or [])
    rejected = list((hashtags or {}).get("rejected_tags") or [])
    accepted: list[dict[str, Any]] = []
    seen_low: set[str] = set()
    for item in raw_tags:
        raw_tag = str(item.get("tag") or "").strip().lstrip("#").strip(".,;:!?\"'()[]{}")
        raw_tag = re.sub(r"\s+", "", raw_tag)
        if not raw_tag:
            continue
        norm = f"#{raw_tag}"
        low = norm.lower()
        if not _is_valid_hashtag_body(raw_tag):
            rejected.append({"tag": norm, "reason": "invalid_hashtag_syntax"})
            warnings.append(f"rejected_invalid_hashtag:{norm}")
            continue
        if low in GENERIC_SPAM_HASHTAGS:
            rejected.append({"tag": norm, "reason": "generic_spam_stuffing_denylist"})
            warnings.append(f"rejected_spam_hashtag:{norm}")
            continue
        if low in seen_low:
            rejected.append({"tag": norm, "reason": "duplicate_hashtag"})
            continue
        if len(accepted) >= 12:
            rejected.append({"tag": norm, "reason": "exceeded_max_hashtag_budget"})
            continue
        seen_low.add(low)
        accepted.append(
            {
                "tag": norm,
                "category": str(item.get("category") or "topic"),
                "relevance_reason": str(item.get("relevance_reason") or "Creator edited topic tag."),
            }
        )

    accepted_by_low = {t["tag"].lower(): t["tag"] for t in accepted}
    ordered_tags = [t["tag"] for t in accepted]
    raw_plat_sets = dict((hashtags or {}).get("platform_sets") or {})
    clean_plat_sets: dict[str, list[str]] = {}
    for plat in target_platforms:
        cap = PLATFORM_MAX_HASHTAGS.get(plat, 5)
        subset: list[str] = []
        seen_sub: set[str] = set()
        for cand in raw_plat_sets.get(plat, []):
            c_norm = "#" + re.sub(r"\s+", "", str(cand).strip().lstrip("#")).strip(".,;:!?")
            c_low = c_norm.lower()
            if c_low in accepted_by_low and c_low not in seen_sub:
                seen_sub.add(c_low)
                subset.append(accepted_by_low[c_low])
        for fallback in ordered_tags:
            if len(subset) >= min(cap, max(3, cap)):
                break
            if fallback.lower() not in seen_sub:
                seen_sub.add(fallback.lower())
                subset.append(fallback)
        clean_plat_sets[plat] = subset[:cap]

    clean_hashtags = {
        "tags": accepted,
        "platform_sets": clean_plat_sets,
        "rejected_tags": rejected,
    }

    audit_texts = [
        *(str(h.get("text") or "") for h in clean_hooks),
        *(str(t.get("text") or "") for t in clean_titles),
        *(str((clean_captions.get(m) or {}).get("text") or "") for m in ("short", "long", "informative", "conversational")),
        *(str((pc or {}).get("text") or "") for pc in plat_caps.values()),
        str(clean_desc.get("text") or ""),
        *(str(b) for b in clean_desc.get("summary_bullets") or []),
        *(str(c.get("text") or "") for c in clean_ctas),
    ]
    claim_flags = _detect_ungrounded_claims(audit_texts, source_corpus=source_corpus)
    clean_desc["unsupported_claim_flags"] = claim_flags
    for flag in claim_flags:
        if flag not in warnings:
            warnings.append(flag)

    return {
        "hooks": clean_hooks,
        "titles": clean_titles,
        "captions": clean_captions,
        "description": clean_desc,
        "hashtags": clean_hashtags,
        "ctas": clean_ctas,
        "validation_warnings": list(dict.fromkeys(warnings)),
        "unsupported_claim_flags": claim_flags,
    }
