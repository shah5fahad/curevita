"""API and middleware tests for FastAPI core app factory, errors, headers, CSRF, rate limit."""

from typing import Any

from fastapi import Form
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.exceptions import ForbiddenError
from app.core.middleware import CSRF_COOKIE_NAME, InMemoryRateLimiter, RateLimitRule
from app.main import create_app


class _EchoBody(BaseModel):
    name: str


def _build_test_app(
    *,
    is_prod: bool = False,
    rate_limiter: InMemoryRateLimiter | None = None,
    audit_events: list[dict[str, Any]] | None = None,
):
    cfg = Settings(
        app_env="production" if is_prod else "development",
        debug=not is_prod,
        secret_key="test-secret-key-" + ("a" * 32),
        session_cookie_secure=is_prod,
        allowed_hosts=["testserver", "curevita.org"],
    )
    sink = audit_events.append if audit_events is not None else None
    app = create_app(
        cfg,
        rate_limiter=rate_limiter or InMemoryRateLimiter(),
        audit_hook=sink,
        enable_trusted_hosts=False,
    )

    @app.get("/api/v1/test/forbidden")
    def api_forbidden():
        raise ForbiddenError("Nope.")

    @app.get("/test/forbidden")
    def html_forbidden():
        raise ForbiddenError("Denied page.")

    @app.get("/api/v1/test/boom")
    def api_boom():
        raise RuntimeError("sensitive internal traceback detail")

    @app.get("/test/boom")
    def html_boom():
        raise RuntimeError("sensitive internal traceback detail")

    @app.post("/api/v1/test/echo")
    def api_echo(body: _EchoBody):
        return {"data": {"name": body.name}}

    @app.post("/test/form")
    def html_form(title: str = Form(...)):
        return {"title": title}

    return app


def test_health_and_security_headers() -> None:
    app = _build_test_app()
    client = TestClient(app)
    resp = client.get("/health", headers={"X-Request-ID": "custom-req-123"})
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "ok", "request_id": "custom-req-123"}
    assert resp.headers["X-Request-ID"] == "custom-req-123"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "Content-Security-Policy" in resp.headers
    assert "Strict-Transport-Security" not in resp.headers


def test_production_adds_hsts_and_hides_docs() -> None:
    app = _build_test_app(is_prod=True)
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert "Strict-Transport-Security" in resp.headers
    assert client.get("/docs").status_code == 404


def test_error_responses_json_and_html() -> None:
    app = _build_test_app()
    client = TestClient(app, raise_server_exceptions=False)

    # 404 JSON & HTML
    r404_json = client.get("/api/v1/does-not-exist")
    assert r404_json.status_code == 404
    assert r404_json.json()["error"]["code"] == "not_found"
    assert r404_json.json()["error"]["request_id"]

    r404_html = client.get("/does-not-exist", headers={"Accept": "text/html"})
    assert r404_html.status_code == 404
    assert "Page Not Found" in r404_html.text

    # 403 JSON & HTML
    assert client.get("/api/v1/test/forbidden").json()["error"]["code"] == "forbidden"
    r403_html = client.get("/test/forbidden", headers={"Accept": "text/html"})
    assert r403_html.status_code == 403
    assert "Access Denied" in r403_html.text

    # 500 JSON & HTML must NOT leak exception internals
    r500_json = client.get("/api/v1/test/boom")
    assert r500_json.status_code == 500
    assert "sensitive internal" not in r500_json.text
    assert r500_json.json()["error"]["code"] == "server_error"

    r500_html = client.get("/test/boom", headers={"Accept": "text/html"})
    assert r500_html.status_code == 500
    assert "sensitive internal" not in r500_html.text
    assert "Something Went Wrong" in r500_html.text


def test_csrf_protection_and_audit_hook() -> None:
    audit_events: list[dict[str, Any]] = []
    app = _build_test_app(audit_events=audit_events)
    client = TestClient(app)

    # Missing CSRF token -> 403
    denied = client.post("/api/v1/test/echo", json={"name": "alice"})
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "csrf_failed"

    # Bootstrap CSRF cookie via safe GET
    client.get("/health")
    csrf_token = client.cookies.get(CSRF_COOKIE_NAME)
    assert csrf_token

    # Valid header token -> 200 and audit hook called
    ok = client.post(
        "/api/v1/test/echo",
        json={"name": "alice"},
        headers={"X-CSRF-Token": csrf_token},
    )
    assert ok.status_code == 200
    assert ok.json() == {"data": {"name": "alice"}}

    # Valid form-encoded token -> 200
    form_ok = client.post(
        "/test/form",
        data={"title": "Hello", "_csrf_token": csrf_token},
    )
    assert form_ok.status_code == 200
    assert form_ok.json() == {"title": "Hello"}

    # Validation error -> 422 JSON format
    bad = client.post(
        "/api/v1/test/echo",
        json={},
        headers={"X-CSRF-Token": csrf_token},
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"
    assert bad.json()["error"]["details"][0]["field"] == "name"

    assert any(e["path"] == "/api/v1/test/echo" and e["status_code"] == 200 for e in audit_events)


def test_in_memory_rate_limiting() -> None:
    limiter = InMemoryRateLimiter(
        rules=(RateLimitRule("/api/v1/test", limit=2, window_seconds=60, bucket="test"),)
    )
    app = _build_test_app(rate_limiter=limiter)
    client = TestClient(app)

    assert client.get("/api/v1/test/forbidden").status_code == 403
    assert client.get("/api/v1/test/forbidden").status_code == 403
    blocked = client.get("/api/v1/test/forbidden")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1


def test_rotating_log_files_written(tmp_path) -> None:
    import logging

    from app.core.logging import configure_logging

    log_dir = tmp_path / "logs"
    configure_logging("INFO", log_dir=log_dir, log_file="curevita.log", max_bytes=102400)
    try:
        app = _build_test_app()
        # Re-apply temp log_dir after _build_test_app calls create_app()
        configure_logging("INFO", log_dir=log_dir, log_file="curevita.log", max_bytes=102400)
        client = TestClient(app, raise_server_exceptions=False)
        assert client.get("/health", headers={"X-Request-ID": "log-trace-42"}).status_code == 200
        assert client.get("/api/v1/test/boom").status_code == 500

        for handler in logging.getLogger().handlers:
            handler.flush()

        app_log = (log_dir / "curevita.log").read_text(encoding="utf-8")
        err_log = (log_dir / "error.log").read_text(encoding="utf-8")
        assert "req=log-trace-42" in app_log
        assert "GET /health -> 200" in app_log
        assert "Unhandled error" in err_log or "Unhandled exception" in err_log
        assert "GET /health -> 200" not in err_log
    finally:
        configure_logging("INFO", log_dir=None)
