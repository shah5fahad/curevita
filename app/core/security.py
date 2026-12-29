"""Security utilities: Argon2id password hashing, keyed token hashing, OTPs, cookies, URLs."""

import hashlib
import hmac
import secrets
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from starlette.responses import Response

from app.core.config import Settings, settings

_password_hasher = PasswordHasher()

_COMMON_WEAK_PASSWORDS = frozenset(
    {
        "1234567890",
        "0123456789",
        "12345678901",
        "123456789012",
        "password123",
        "password1234",
        "qwerty12345",
        "admin12345",
        "letmein123",
        "welcome123",
        "curevita123",
        "iloveyou123",
        "changeme123",
    }
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash in constant time."""
    if not plain_password or not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if an existing Argon2id hash should be upgraded."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except (VerificationError, InvalidHashError):
        return True


def validate_password_policy(password: str, min_length: int | None = None) -> str | None:
    """Return an error message if password violates policy, otherwise None."""
    required = min_length if min_length is not None else settings.min_password_length
    if len(password) < required:
        return f"Password must be at least {required} characters long."
    if len(password) > 128:
        return "Password must be at most 128 characters long."
    if password.strip().lower() in _COMMON_WEAK_PASSWORDS:
        return "This password is too common. Please choose a stronger passphrase."
    if len(set(password)) == 1:
        return "Password cannot consist of a single repeated character."
    return None


def generate_session_token() -> str:
    """Generate a high-entropy opaque server-side session token."""
    return secrets.token_urlsafe(32)


def generate_reset_token() -> str:
    """Generate a high-entropy single-use password reset token."""
    return secrets.token_urlsafe(32)


def generate_otp_code(digits: int = 6) -> str:
    """Generate a cryptographically random numeric OTP of the requested length."""
    upper = 10**digits
    return f"{secrets.randbelow(upper):0{digits}d}"


def hash_token(raw_token: str, secret_key: str | None = None) -> str:
    """Compute a keyed HMAC-SHA256 hex digest for storing session/OTP/reset tokens."""
    key = (secret_key if secret_key is not None else settings.secret_key).encode("utf-8")
    return hmac.new(key, raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_token_hash(raw_token: str, expected_hash: str, secret_key: str | None = None) -> bool:
    """Verify a raw token against a stored keyed HMAC-SHA256 digest."""
    if not raw_token or not expected_hash:
        return False
    actual = hash_token(raw_token, secret_key=secret_key)
    return hmac.compare_digest(actual, expected_hash)


def safe_next_url(next_url: str | None, default: str = "/dashboard") -> str:
    """Allow only same-site relative redirect paths to prevent open redirects."""
    if not next_url:
        return default
    candidate = next_url.strip()
    if not candidate or "\\" in candidate or any(ord(ch) < 32 for ch in candidate):
        return default
    parts = urlsplit(candidate)
    if parts.scheme or parts.netloc:
        return default
    if not parts.path.startswith("/") or parts.path.startswith("//"):
        return default
    return candidate


def set_session_cookie(
    response: Response,
    raw_token: str,
    app_settings: Settings = settings,
) -> None:
    """Attach the HttpOnly server-side session cookie to a response."""
    response.set_cookie(
        key=app_settings.session_cookie_name,
        value=raw_token,
        max_age=app_settings.session_absolute_timeout_hours * 3600,
        httponly=True,
        secure=app_settings.session_cookie_secure,
        samesite=app_settings.session_cookie_samesite,
        path="/",
    )


def clear_session_cookie(response: Response, app_settings: Settings = settings) -> None:
    """Delete the server-side session cookie from the browser."""
    response.delete_cookie(
        key=app_settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=app_settings.session_cookie_secure,
        samesite=app_settings.session_cookie_samesite,
    )
