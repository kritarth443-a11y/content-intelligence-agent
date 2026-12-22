from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_MIN_PASSWORD_LEN = 10
_MAX_PASSWORD_LEN = 128

_COMMON_WEAK_PASSWORDS: frozenset[str] = frozenset(
    {
        "1234567890",
        "123456789012",
        "password123",
        "password1234",
        "qwerty12345",
        "letmein1234",
        "admin123456",
        "welcome1234",
        "changeme123",
    }
)


class PasswordPolicyError(ValueError):
    """Raised when a supplied password violates complexity or length bounds."""


def validate_password_strength(password: str, *, email: str | None = None) -> None:
    if len(password) < _MIN_PASSWORD_LEN:
        raise PasswordPolicyError(
            f"Password must be at least {_MIN_PASSWORD_LEN} characters long."
        )
    if len(password) > _MAX_PASSWORD_LEN:
        raise PasswordPolicyError(
            f"Password must not exceed {_MAX_PASSWORD_LEN} characters."
        )
    lowered = password.strip().lower()
    if lowered in _COMMON_WEAK_PASSWORDS:
        raise PasswordPolicyError("Choose a less common password.")
    has_letter = any(ch.isalpha() for ch in password)
    has_digit_or_symbol = any(not ch.isalpha() and not ch.isspace() for ch in password)
    if not (has_letter and has_digit_or_symbol):
        raise PasswordPolicyError(
            "Password must include letters and at least one number or symbol."
        )
    if email:
        local_part = email.strip().lower().split("@", 1)[0]
        if len(local_part) >= 4 and local_part in lowered:
            raise PasswordPolicyError("Password must not contain your email username.")


def hash_password(password: str) -> str:
    """Hash password with stdlib salted scrypt (`$scrypt$n=16384,r=8,p=1$salt$dk`).

    Note: A future Linux deployment can add `$argon2id$` support cleanly as a prefix branch
    inside `verify_password` when `argon2-cffi` is installed.
    """
    if len(password) > _MAX_PASSWORD_LEN:
        raise PasswordPolicyError(
            f"Password must not exceed {_MAX_PASSWORD_LEN} characters."
        )
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"$scrypt$n={_SCRYPT_N},r={_SCRYPT_R},p={_SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, encoded_hash: str | None) -> bool:
    """Constant-time verification against versioned `$scrypt$` hash."""
    if not encoded_hash or len(password) > _MAX_PASSWORD_LEN:
        return False
    parts = encoded_hash.split("$")
    # Format: ['', 'scrypt', 'n=16384,r=8,p=1', '<salt_b64>', '<dk_b64>']
    if len(parts) != 5 or parts[1] != "scrypt":
        return False
    try:
        param_map = dict(item.split("=", 1) for item in parts[2].split(","))
        n = int(param_map["n"])
        r = int(param_map["r"])
        p = int(param_map["p"])
        salt = base64.b64decode(parts[3].encode("ascii"), validate=True)
        expected_dk = base64.b64decode(parts[4].encode("ascii"), validate=True)
    except Exception:
        return False

    if n <= 1 or r <= 0 or p <= 0 or len(salt) < 8 or not expected_dk:
        return False

    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected_dk),
    )
    return hmac.compare_digest(derived, expected_dk)


_DUMMY_HASH: str = hash_password("Dummy!Timing#Mitigation99")


def dummy_verify_password(password: str) -> bool:
    """Run constant-cost scrypt verify when email does not exist to mitigate timing leaks."""
    verify_password(password, _DUMMY_HASH)
    return False
