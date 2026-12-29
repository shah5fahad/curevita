"""Custom exceptions and unified HTML/JSON error handlers."""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_ctx
from app.core.templates import render_template

logger = logging.getLogger(__name__)

_HTTP_CODE_MAP: dict[int, str] = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "file_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "server_error",
    503: "unavailable",
}

_ERROR_TITLES: dict[int, tuple[str, str]] = {
    403: (
        "Access Denied",
        "You do not have permission to view this page or perform this action.",
    ),
    404: (
        "Page Not Found",
        "The page or resource you requested could not be found.",
    ),
    500: (
        "Something Went Wrong",
        "An unexpected server error occurred. Please try again later.",
    ),
}


class AppError(Exception):
    """Base application exception rendered consistently as JSON or HTML."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "server_error"
    default_message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.code = code or self.code
        self.status_code = status_code or self.status_code
        self.details = details or []
        self.headers = headers or {}
        super().__init__(self.message)


class BadRequestError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "bad_request"
    default_message = "Malformed request."


class UnauthorizedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthenticated"
    default_message = "Authentication is required."


class ForbiddenError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"
    default_message = "You do not have permission to perform this action."


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"
    default_message = "The requested resource was not found."


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"
    default_message = "The request conflicts with the current state."


class RateLimitedError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"
    default_message = "Too many requests. Please try again later."


class DatabaseUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "unavailable"
    default_message = "Database temporarily busy. Please retry shortly."


def get_request_id(request: Request) -> str:
    """Return the active request correlation ID."""
    return getattr(request.state, "request_id", None) or request_id_ctx.get()


def wants_json_response(request: Request) -> bool:
    """Determine whether the client expects a JSON error payload."""
    if request.url.path.startswith("/api/"):
        return True
    accept = request.headers.get("accept", "").lower()
    if "application/json" in accept and "text/html" not in accept:
        return True
    return request.headers.get("x-requested-with", "").lower() == "xmlhttprequest"


def build_error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> Response:
    """Render an error as API-spec JSON or a standalone Jinja2 error page."""
    req_id = get_request_id(request)
    response_headers = {"X-Request-ID": req_id}
    if headers:
        response_headers.update(headers)

    if wants_json_response(request):
        payload: dict[str, Any] = {
            "error": {
                "code": code,
                "message": message,
                "request_id": req_id,
            }
        }
        if details:
            payload["error"]["details"] = details
        return JSONResponse(status_code=status_code, content=payload, headers=response_headers)

    template_status = status_code if status_code in (403, 404, 500) else 500
    title, fallback_msg = _ERROR_TITLES.get(status_code, (f"Error {status_code}", message))

    return render_template(
        request,
        f"errors/{template_status}.html",
        {
            "status_code": status_code,
            "title": title,
            "message": message or fallback_msg,
            "request_id": req_id,
        },
        status_code=status_code,
        headers=response_headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers for HTML and JSON responses."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> Response:
        return build_error_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> Response:
        code = _HTTP_CODE_MAP.get(exc.status_code, "error")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        if exc.status_code == 404 and message == "Not Found":
            message = "The requested resource was not found."
        elif exc.status_code == 403 and message == "Forbidden":
            message = "You do not have permission to perform this action."
        return build_error_response(
            request,
            status_code=exc.status_code,
            code=code,
            message=message,
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> Response:
        details = [
            {
                "field": ".".join(str(part) for part in err.get("loc", ()) if part != "body"),
                "message": err.get("msg", "Invalid value."),
            }
            for err in exc.errors()
        ]
        return build_error_response(
            request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="validation_error",
            message="Validation failed. Please review the highlighted fields.",
            details=details,
        )

    @app.exception_handler(OperationalError)
    async def handle_operational_error(request: Request, exc: OperationalError) -> Response:
        err_text = str(exc).lower()
        if "locked" in err_text or "busy" in err_text:
            logger.warning("SQLite busy/locked on %s %s", request.method, request.url.path)
            return build_error_response(
                request,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="unavailable",
                message="Database temporarily busy. Please retry shortly.",
                headers={"Retry-After": "1"},
            )
        logger.exception("Database operational error on %s %s", request.method, request.url.path)
        return build_error_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="server_error",
            message="A server error occurred. Please try again later.",
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> Response:
        logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
        return build_error_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="server_error",
            message="An unexpected server error occurred. Please try again later.",
        )
