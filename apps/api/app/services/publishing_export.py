from __future__ import annotations

from collections.abc import Sequence
import json
import re
from typing import Any, Literal

_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
PublishingExportFormat = Literal["json", "md", "txt"]


def sanitize_export_filename(
    base_name: str,
    extension: str,
    *,
    fallback: str = "publishing-package",
) -> str:
    """Produce a safe single-segment filename preventing path traversal and CRLF header injection."""
    ext = extension.strip().lstrip(".").lower()
    if ext not in {"json", "md", "txt"}:
        ext = "txt"
    cleaned = base_name.replace("\r", " ").replace("\n", " ").replace("/", "-").replace("\\", "-")
    cleaned = cleaned.replace("..", "-")
    slug = _UNSAFE_FILENAME_RE.sub("-", cleaned).strip("-._").lower()
    if not slug:
        slug = fallback
    slug = slug[:80].rstrip("-._") or fallback
    return f"{slug}.{ext}"


def format_single_package_json(package_data: dict[str, Any]) -> str:
    return json.dumps(package_data, indent=2, ensure_ascii=False, sort_keys=False)


def format_single_package_markdown(package_data: dict[str, Any]) -> str:
    clip_title = str(
        package_data.get("clip_title") or package_data.get("clip_id") or "Clip Publishing Pack"
    )
    approval_status = str(package_data.get("approval_status") or "draft")
    purpose = str(package_data.get("video_purpose") or "general")
    tone = str(package_data.get("tone") or "informative")
    revision = package_data.get("revision_number", 1)

    lines: list[str] = [
        f"# Publishing Copy: {clip_title}",
        "",
        f"- **Approval Status:** `{approval_status}`",
        f"- **Video Purpose:** `{purpose}`",
        f"- **Tone:** `{tone}`",
        f"- **Revision:** `v{revision}`",
        f"- **Provider / Model:** `{package_data.get('provider', 'unknown')}` / `{package_data.get('model', 'unknown')}`",
        "",
    ]

    warnings = list(package_data.get("validation_warnings") or [])
    desc = dict(package_data.get("description") or {})
    claim_flags = list(desc.get("unsupported_claim_flags") or [])
    if warnings or claim_flags:
        lines.extend(["## Review & Grounding Warnings", ""])
        for flag in claim_flags:
            lines.append(f"- [Claim Review] {flag}")
        for warn in warnings:
            lines.append(f"- {warn}")
        lines.append("")

    lines.extend(["## Hooks", ""])
    for idx, hook in enumerate(package_data.get("hooks") or [], start=1):
        lines.append(f"{idx}. **[{hook.get('style', 'hook')}]** {hook.get('text', '')}")
        if hook.get("rationale"):
            lines.append(f"   - Rationale: {hook['rationale']}")
    lines.append("")

    lines.extend(["## Platform Titles", ""])
    for title in package_data.get("titles") or []:
        lines.append(
            f"- **{title.get('platform')}** ({title.get('char_count', 0)} chars, "
            f"{title.get('platform_limit_status', 'within_limit')}): {title.get('text', '')}"
        )
    lines.append("")

    captions = dict(package_data.get("captions") or {})
    lines.extend(["## Captions", ""])
    for mode in ("short", "long", "informative", "conversational"):
        item = captions.get(mode) or {}
        if item:
            lines.extend(
                [
                    f"### {mode.title()} ({item.get('char_count', 0)} chars)",
                    "",
                    str(item.get("text") or ""),
                    "",
                ]
            )
    platform_caps = captions.get("platform_specific") or {}
    if platform_caps:
        lines.extend(["### Platform-Specific Captions", ""])
        for plat, item in platform_caps.items():
            lines.extend(
                [
                    f"#### {plat} ({item.get('char_count', 0)} chars, "
                    f"{item.get('platform_limit_status', 'within_limit')})",
                    "",
                    str(item.get("text") or ""),
                    "",
                ]
            )

    lines.extend(["## Description", "", str(desc.get("text") or ""), ""])
    bullets = list(desc.get("summary_bullets") or [])
    if bullets:
        lines.append("### Key Takeaways")
        for bullet in bullets:
            lines.append(f"- {bullet}")
        lines.append("")

    hashtags = dict(package_data.get("hashtags") or {})
    lines.extend(["## Hashtags", ""])
    tag_line = " ".join(
        str(tag_item.get("tag") or "") for tag_item in (hashtags.get("tags") or []) if tag_item.get("tag")
    )
    lines.append(tag_line or "_None_")
    lines.append("")
    for plat, subset in (hashtags.get("platform_sets") or {}).items():
        lines.append(f"- **{plat}:** {' '.join(subset)}")
    lines.append("")

    lines.extend(["## Calls to Action", ""])
    for cta in package_data.get("ctas") or []:
        lines.append(
            f"- **[{cta.get('cta_type')}]** {cta.get('text', '')} ({cta.get('fits_purpose_reason', '')})"
        )
    lines.append("")
    return "\n".join(lines)


def format_single_package_txt(package_data: dict[str, Any]) -> str:
    clip_title = str(
        package_data.get("clip_title") or package_data.get("clip_id") or "Clip Publishing Pack"
    )
    lines: list[str] = [
        f"PUBLISHING COPY: {clip_title}",
        f"Approval: {package_data.get('approval_status', 'draft')} | "
        f"Purpose: {package_data.get('video_purpose', 'general')} | "
        f"Tone: {package_data.get('tone', 'informative')}",
        "=" * 60,
        "",
        "HOOKS:",
    ]
    for idx, hook in enumerate(package_data.get("hooks") or [], start=1):
        lines.append(f"{idx}. [{hook.get('style')}] {hook.get('text')}")
    lines.extend(["", "TITLES:"])
    for title in package_data.get("titles") or []:
        lines.append(f"- {title.get('platform')} ({title.get('char_count', 0)} chars): {title.get('text')}")

    captions = dict(package_data.get("captions") or {})
    lines.extend(["", "CAPTIONS:"])
    for mode in ("short", "long", "informative", "conversational"):
        item = captions.get(mode) or {}
        if item:
            lines.extend([f"[{mode.upper()}]", str(item.get("text") or ""), ""])
    for plat, item in (captions.get("platform_specific") or {}).items():
        lines.extend([f"[{str(plat).upper()}]", str(item.get("text") or ""), ""])

    desc = dict(package_data.get("description") or {})
    lines.extend(["DESCRIPTION:", str(desc.get("text") or ""), ""])

    hashtags = dict(package_data.get("hashtags") or {})
    lines.extend(
        [
            "HASHTAGS:",
            " ".join(str(t.get("tag") or "") for t in (hashtags.get("tags") or []) if t.get("tag")),
            "",
            "CALLS TO ACTION:",
        ]
    )
    for cta in package_data.get("ctas") or []:
        lines.append(f"- [{cta.get('cta_type')}] {cta.get('text')}")
    return "\n".join(lines).strip() + "\n"


def export_single_package(
    package_data: dict[str, Any],
    fmt: PublishingExportFormat,
) -> tuple[str, str, str]:
    base = str(
        package_data.get("clip_title") or package_data.get("clip_id") or "publishing-package"
    )
    filename = sanitize_export_filename(base, fmt)
    if fmt == "json":
        return format_single_package_json(package_data), "application/json; charset=utf-8", filename
    if fmt == "md":
        return format_single_package_markdown(package_data), "text/markdown; charset=utf-8", filename
    return format_single_package_txt(package_data), "text/plain; charset=utf-8", filename


def export_project_bundle(
    project_title: str,
    packages: Sequence[dict[str, Any]],
    fmt: PublishingExportFormat,
) -> tuple[str, str, str]:
    filename = sanitize_export_filename(f"{project_title}-publishing-bundle", fmt)
    if fmt == "json":
        payload = {
            "project_title": project_title,
            "package_count": len(packages),
            "packages": list(packages),
        }
        return (
            json.dumps(payload, indent=2, ensure_ascii=False),
            "application/json; charset=utf-8",
            filename,
        )
    if fmt == "md":
        sections = [
            f"# Publishing Bundle — {project_title}",
            f"Approved Packages: {len(packages)}",
            "",
        ]
        for pkg in packages:
            sections.append(format_single_package_markdown(pkg))
            sections.append("---")
            sections.append("")
        return "\n".join(sections), "text/markdown; charset=utf-8", filename
    sections = [
        f"PUBLISHING BUNDLE — {project_title}",
        f"Approved Packages: {len(packages)}",
        "=" * 60,
        "",
    ]
    for pkg in packages:
        sections.append(format_single_package_txt(pkg))
        sections.append("-" * 60)
        sections.append("")
    return "\n".join(sections), "text/plain; charset=utf-8", filename
