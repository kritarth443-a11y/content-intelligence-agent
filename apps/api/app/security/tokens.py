from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
from typing import Any
from urllib.parse import urlparse

SESSION_COOKIE_NAME = "cia_session"
CSRF_COOKIE_NAME = "cia_csrf"


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a high-entropy URL-safe CSPRNG opaque token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """Return lowercase SHA-256 hex digest; raw tokens are never stored in the DB."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def normalize_email(raw_email: str) -> str:
    return raw_email.strip().lower()


def mask_ip_prefix(raw_ip: str | None) -> str:
    if not raw_ip:
        return ""
    cleaned = raw_ip.strip()
    try:
        addr = ipaddress.ip_address(cleaned)
        if isinstance(addr, ipaddress.IPv4Address):
            octets = cleaned.split(".")
            return f"{octets[0]}.{octets[1]}.{octets[2]}.0/24"
        hextets = addr.exploded.split(":")
        return ":".join(hextets[:3]) + "::/48"
    except ValueError:
        return cleaned[:32]


def build_session_cookie_kwargs(
    *,
    raw_token: str,
    max_age_seconds: int,
    secure: bool,
) -> dict[str, Any]:
    return {
        "key": SESSION_COOKIE_NAME,
        "value": raw_token,
        "max_age": max_age_seconds,
        "httponly": True,
        "secure": secure,
        "samesite": "lax",
        "path": "/",
    }


def build_csrf_cookie_kwargs(
    *,
    raw_csrf_token: str,
    max_age_seconds: int,
    secure: bool,
) -> dict[str, Any]:
    return {
        "key": CSRF_COOKIE_NAME,
        "value": raw_csrf_token,
        "max_age": max_age_seconds,
        "httponly": False,
        "secure": secure,
        "samesite": "lax",
        "path": "/",
    }


def verify_csrf_double_submit(
    *,
    cookie_csrf: str | None,
    header_csrf: str | None,
    session_csrf_hash: str | None,
) -> bool:
    """Verify non-empty CSRF cookie matches X-CSRF-Token header and stored session CSRF hash."""
    if not cookie_csrf or not header_csrf or not session_csrf_hash:
        return False
    if not constant_time_equals(cookie_csrf, header_csrf):
        return False
    return constant_time_equals(hash_token(header_csrf), session_csrf_hash)


def verify_request_origin(
    *,
    origin_header: str | None,
    referer_header: str | None,
    allowed_origins: list[str] | tuple[str, ...],
) -> bool:
    """Allow safe same-origin/allowlisted Origin/Referer on browser cookie unsafe requests."""
    if not allowed_origins:
        return False
    normalized_allowed = {o.strip().rstrip("/").lower() for o in allowed_origins if o.strip()}
    candidate = origin_header.strip() if origin_header else ""
    if not candidate and referer_header:
        parsed = urlparse(referer_header.strip())
        if parsed.scheme and parsed.netloc:
            candidate = f"{parsed.scheme}://{parsed.netloc}"
    if not candidate:
        # Non-browser API clients using valid cookie+CSRF double-submit without Origin still require exact CSRF match;
        # when Origin or Referer IS supplied, reject mismatches strictly.
        return True
    return candidate.rstrip("/").lower() in normalized_allowed
