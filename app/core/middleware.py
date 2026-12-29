"""Core HTTP middleware: request IDs, security headers, rate limiting, CSRF, and audit hooks."""

import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs

from fastapi import Request, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response
from starlette.types import ASGIApp

from app.core.config import Settings, settings
from app.core.exceptions import build_error_response
from app.core.logging import request_id_ctx

logger = logging.getLogger(__name__)

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

CSRF_COOKIE_NAME = "curevita_csrf"
CSRF_FORM_FIELD = "_csrf_token"

AuditHookCallback = Callable[[dict[str, Any]], None]


_CSRF_MULTIPART_RE = re.compile(rb'name="_csrf_token"\r?\n(?:[^\r\n]*\r?\n)*?\r?\n([^\r\n]+)')


def _extract_multipart_csrf(raw_body: bytes) -> str:
    """Read _csrf_token from cached raw multipart body without consuming UploadFile streams."""
    match = _CSRF_MULTIPART_RE.search(raw_body)
    return match.group(1).decode("utf-8", errors="ignore").strip() if match else ""


def _client_ip(request: Request) -> str:
    """Resolve client IP (uses X-Forwarded-For left-most value when behind proxy)."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Assign a correlation ID to each request, expose it in logs, and log request summary."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        inbound = request.headers.get("x-request-id", "").strip()
        req_id = inbound if _SAFE_REQUEST_ID_RE.match(inbound) else uuid.uuid4().hex
        request.state.request_id = req_id
        token = request_id_ctx.set(req_id)

        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled error during %s %s", request.method, request.url.path)
            response = build_error_response(
                request,
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                code="server_error",
                message="An unexpected server error occurred. Please try again later.",
            )
        finally:
            duration_ms = (time.perf_counter() - start) * 1000

        response.headers["X-Request-ID"] = req_id
        logger.info(
            "%s %s -> %s (%.1fms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        request_id_ctx.reset(token)
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply baseline security headers to every HTTP response."""

    def __init__(self, app: ASGIApp, app_settings: Settings = settings) -> None:
        super().__init__(app)
        self._settings = app_settings
        self._csp = (
            "default-src 'self'; "
            "script-src 'self' https://cdn.jsdelivr.net https://code.jquery.com; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
            "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com; "
            "img-src 'self' data: https:; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=()",
        )
        response.headers.setdefault("Content-Security-Policy", self._csp)
        if self._settings.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response


@dataclass(frozen=True)
class RateLimitRule:
    """Sliding-window limit rule matching a path prefix."""

    prefix: str
    limit: int
    window_seconds: int
    bucket: str


DEFAULT_RATE_LIMIT_RULES: tuple[RateLimitRule, ...] = (
    RateLimitRule("/api/v1/auth/login", limit=5, window_seconds=900, bucket="login"),
    RateLimitRule("/api/v1/admin/auth/login", limit=5, window_seconds=900, bucket="admin_login"),
    RateLimitRule("/auth/login", limit=10, window_seconds=900, bucket="login_page"),
    RateLimitRule("/admin/login", limit=10, window_seconds=900, bucket="admin_login_page"),
    RateLimitRule("/api/v1/auth/register", limit=5, window_seconds=3600, bucket="register"),
    RateLimitRule("/api/v1/auth/forgot-password", limit=5, window_seconds=3600, bucket="reset"),
    RateLimitRule("/api/v1/auth/resend-otp", limit=3, window_seconds=600, bucket="otp_resend"),
    RateLimitRule("/api/v1/contact", limit=10, window_seconds=3600, bucket="contact"),
    RateLimitRule("/api/v1/newsletter", limit=10, window_seconds=3600, bucket="newsletter"),
    RateLimitRule("/api/v1/files", limit=20, window_seconds=3600, bucket="uploads"),
    RateLimitRule("/api/v1/free/health", limit=60, window_seconds=60, bucket="health_tools"),
)


class InMemoryRateLimiter:
    """Thread-safe sliding-window in-memory rate limiter (complemented by Nginx in prod)."""

    def __init__(
        self,
        rules: tuple[RateLimitRule, ...] = DEFAULT_RATE_LIMIT_RULES,
        default_limit: int = 120,
        default_window_seconds: int = 60,
    ) -> None:
        self._rules = rules
        self._default_limit = default_limit
        self._default_window_seconds = default_window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _select_rule(self, path: str) -> RateLimitRule:
        for rule in self._rules:
            if path.startswith(rule.prefix):
                return rule
        return RateLimitRule("", self._default_limit, self._default_window_seconds, "global")

    def check(self, client_key: str, path: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        rule = self._select_rule(path)
        now = time.monotonic()
        cutoff = now - rule.window_seconds
        key = f"{rule.bucket}:{client_key}"

        with self._lock:
            window = self._hits[key]
            while window and window[0] <= cutoff:
                window.popleft()
            if len(window) >= rule.limit:
                retry_after = max(1, int(rule.window_seconds - (now - window[0])) + 1)
                return False, retry_after
            window.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear tracked buckets (useful for tests)."""
        with self._lock:
            self._hits.clear()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply per-IP in-memory rate limiting, returning 429 with Retry-After when exceeded."""

    def __init__(
        self,
        app: ASGIApp,
        limiter: InMemoryRateLimiter | None = None,
        exempt_prefixes: tuple[str, ...] = ("/static/", "/health"),
    ) -> None:
        super().__init__(app)
        self.limiter = limiter or InMemoryRateLimiter()
        self._exempt_prefixes = exempt_prefixes

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if any(path.startswith(prefix) for prefix in self._exempt_prefixes):
            return await call_next(request)

        allowed, retry_after = self.limiter.check(_client_ip(request), path)
        if not allowed:
            logger.warning("Rate limit exceeded for %s on %s", _client_ip(request), path)
            return build_error_response(
                request,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                code="rate_limited",
                message="Too many requests. Please slow down and try again shortly.",
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)


class CSRFMiddleware(BaseHTTPMiddleware):
    """Double-submit HMAC-signed CSRF token protection for state-changing requests."""

    def __init__(
        self,
        app: ASGIApp,
        secret_key: str,
        *,
        header_name: str = "X-CSRF-Token",
        cookie_secure: bool = False,
        cookie_samesite: str = "lax",
        exempt_paths: tuple[str, ...] = (),
    ) -> None:
        super().__init__(app)
        self._secret = secret_key.encode("utf-8")
        self._header_name = header_name
        self._cookie_secure = cookie_secure
        self._cookie_samesite = cookie_samesite
        self._exempt_paths = set(exempt_paths)

    def _sign(self, nonce: str) -> str:
        sig = hmac.new(self._secret, nonce.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{nonce}.{sig}"

    def _verify_signed(self, token: str | None) -> bool:
        if not token or "." not in token:
            return False
        nonce, provided_sig = token.split(".", 1)
        if not nonce or not provided_sig:
            return False
        expected_sig = hmac.new(self._secret, nonce.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(provided_sig, expected_sig)

    async def _extract_submitted_token(self, request: Request) -> str:
        header_token = request.headers.get(self._header_name, "").strip()
        if header_token:
            return header_token

        content_type = request.headers.get("content-type", "").lower()
        if "application/x-www-form-urlencoded" in content_type:
            raw_body = await request.body()
            parsed = parse_qs(raw_body.decode("utf-8", errors="ignore"))
            values = parsed.get(CSRF_FORM_FIELD)
            return values[0].strip() if values else ""
        if "multipart/form-data" in content_type:
            raw_body = await request.body()
            return _extract_multipart_csrf(raw_body)
        return ""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
        issued_new = False
        if not self._verify_signed(cookie_token):
            cookie_token = self._sign(secrets.token_urlsafe(24))
            issued_new = True

        request.state.csrf_token = cookie_token

        if request.method in _MUTATING_METHODS and request.url.path not in self._exempt_paths:
            raw_cookie = request.cookies.get(CSRF_COOKIE_NAME)
            submitted = await self._extract_submitted_token(request)
            if (
                not self._verify_signed(raw_cookie)
                or not submitted
                or not hmac.compare_digest(raw_cookie or "", submitted)
            ):
                logger.warning("CSRF check failed on %s %s", request.method, request.url.path)
                return build_error_response(
                    request,
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="csrf_failed",
                    message="CSRF token missing or invalid.",
                )

        response = await call_next(request)
        if issued_new or (
            request.method in _SAFE_METHODS and CSRF_COOKIE_NAME not in request.cookies
        ):
            response.set_cookie(
                key=CSRF_COOKIE_NAME,
                value=cookie_token,
                httponly=False,  # readable by jQuery to populate X-CSRF-Token header
                secure=self._cookie_secure,
                samesite=self._cookie_samesite,
                path="/",
            )
        return response


class AuditHookMiddleware(BaseHTTPMiddleware):
    """Capture mutating request metadata and dispatch to a registered audit sink hook."""

    def __init__(
        self,
        app: ASGIApp,
        on_event: AuditHookCallback | None = None,
    ) -> None:
        super().__init__(app)
        self._on_event = on_event

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        if request.method in _MUTATING_METHODS:
            event_payload: dict[str, Any] = {
                "request_id": getattr(request.state, "request_id", "-"),
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "ip_address": _client_ip(request),
                "user_agent": request.headers.get("user-agent", "")[:255],
                "actor_id": getattr(request.state, "user_id", None),
            }
            if self._on_event is not None:
                try:
                    self._on_event(event_payload)
                except Exception:
                    logger.exception("Audit hook callback failed for %s", request.url.path)
            else:
                logger.info(
                    "audit_hook method=%s path=%s status=%s ip=%s",
                    event_payload["method"],
                    event_payload["path"],
                    event_payload["status_code"],
                    event_payload["ip_address"],
                )
        return response
