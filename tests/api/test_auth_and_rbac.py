"""End-to-end API & security tests for authentication, OTP, password reset, sessions, and RBAC."""

import re
from datetime import timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine, get_db
from app.core.dependencies import (
    assert_owner_or_role,
    get_current_user,
    require_permission,
    require_role,
)
from app.core.middleware import CSRF_COOKIE_NAME, InMemoryRateLimiter
from app.core.security import safe_next_url
from app.main import create_app
from app.models.base import utcnow
from app.models.identity import Role, User, UserSession
from app.scripts.seed import run_seed


def _setup_app(tmp_path: Path):
    db_file = tmp_path / "auth.db"
    db_url = f"sqlite:///{db_file}"
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    with session_factory() as db:
        run_seed(
            db,
            admin_email="super@example.org",
            admin_password="SuperAdmin-Passphrase-2026!",
        )

    sent_emails: list[dict[str, str]] = []

    def capture_email(to_email: str, subject: str, body: str) -> None:
        sent_emails.append({"to": to_email, "subject": subject, "body": body})

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="auth-test-secret-" + ("z" * 32),
        database_url=db_url,
        session_cookie_secure=False,
    )
    app = create_app(
        cfg,
        rate_limiter=InMemoryRateLimiter(default_limit=500, rules=()),
        enable_trusted_hosts=False,
    )
    app.state.auth_email_sender = capture_email

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    @app.get("/api/v1/test/admin-only")
    def admin_only(_user: User = Depends(require_role("admin"))):
        return {"ok": True}

    @app.get("/api/v1/test/payments-perm")
    def payments_perm(_user: User = Depends(require_permission("payments.verify"))):
        return {"ok": True}

    @app.get("/api/v1/test/owned/{owner_id}")
    def owned(owner_id: int, user: User = Depends(get_current_user)):
        assert_owner_or_role(owner_id, user, "admin")
        return {"owner_id": owner_id}

    return app, engine, session_factory, sent_emails


def _csrf_headers(client: TestClient) -> dict[str, str]:
    client.get("/health")
    return {"X-CSRF-Token": client.cookies.get(CSRF_COOKIE_NAME) or ""}


def test_register_otp_login_me_logout_flow(tmp_path: Path) -> None:
    app, engine, session_factory, sent_emails = _setup_app(tmp_path)
    client = TestClient(app)
    headers = _csrf_headers(client)

    # Register (A02)
    reg = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "full_name": "Dr. R. Verma",
            "email": "r.verma@example.org",
            "password": "Unique-Research-Passphrase-99",
            "accepted_terms": True,
        },
    )
    assert reg.status_code == 201
    assert reg.json()["data"]["email_verified"] is False

    # User must remain inactive until email OTP verification succeeds
    with session_factory() as db:
        pending_user = db.scalar(select(User).where(User.email == "r.verma@example.org"))
        assert pending_user is not None
        assert pending_user.email_verified is False
        assert pending_user.is_active is False

    # Re-registering an existing UNVERIFIED email proceeds to OTP with updated details
    rereg = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "full_name": "Dr. R. Verma Updated",
            "email": "r.verma@example.org",
            "password": "Unique-Research-Passphrase-99",
            "accepted_terms": True,
        },
    )
    assert rereg.status_code == 201
    assert rereg.json()["data"]["email_verified"] is False
    assert len(sent_emails) == 2

    # Login before verification must fail
    unverified_login = client.post(
        "/api/v1/auth/login",
        headers=headers,
        json={"email": "r.verma@example.org", "password": "Unique-Research-Passphrase-99"},
    )
    assert unverified_login.status_code == 401
    assert unverified_login.json()["error"]["code"] == "email_not_verified"

    # Extract latest OTP from the second (re-registration) email
    otp_match = re.search(r"\b(\d{6})\b", sent_emails[-1]["body"])
    assert otp_match is not None
    otp = otp_match.group(1)

    # Wrong OTP fails
    bad_otp = client.post(
        "/api/v1/auth/verify-email",
        headers=headers,
        json={"email": "r.verma@example.org", "otp": "000000" if otp != "000000" else "111111"},
    )
    assert bad_otp.status_code == 400

    # Correct OTP succeeds (A03) and activates the account
    ok_otp = client.post(
        "/api/v1/auth/verify-email",
        headers=headers,
        json={"email": "r.verma@example.org", "otp": otp},
    )
    assert ok_otp.status_code == 200
    assert ok_otp.json()["data"]["email_verified"] is True

    with session_factory() as db:
        activated = db.scalar(select(User).where(User.email == "r.verma@example.org"))
        assert activated is not None
        assert activated.email_verified is True
        assert activated.is_active is True
        assert activated.full_name == "Dr. R. Verma Updated"

    # Re-registering an already VERIFIED email must fail with 409 Conflict
    dup_verified = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "full_name": "Duplicate Attempt",
            "email": "r.verma@example.org",
            "password": "Another-Unique-Passphrase-100",
            "accepted_terms": True,
        },
    )
    assert dup_verified.status_code == 409
    assert dup_verified.json()["error"]["code"] == "email_exists"

    # Login (A01)
    login_resp = client.post(
        "/api/v1/auth/login",
        headers=headers,
        json={"email": "r.verma@example.org", "password": "Unique-Research-Passphrase-99"},
    )
    assert login_resp.status_code == 200
    user_id = login_resp.json()["data"]["user"]["id"]
    old_cookie = client.cookies.get("curevita_session")
    assert old_cookie

    # /me succeeds
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["data"]["user"]["roles"] == ["user"]

    # RBAC blocks regular user from admin-only and permission-guarded endpoints
    assert client.get("/api/v1/test/admin-only").status_code == 403
    assert client.get("/api/v1/test/payments-perm").status_code == 403

    # IDOR ownership guard returns 404 (not 403) for another user's resource
    assert client.get(f"/api/v1/test/owned/{user_id}").status_code == 200
    assert client.get(f"/api/v1/test/owned/{user_id + 999}").status_code == 404

    # Regular user cannot use admin login (ADM01)
    denied_admin = client.post(
        "/api/v1/admin/auth/login",
        headers=headers,
        json={"email": "r.verma@example.org", "password": "Unique-Research-Passphrase-99"},
    )
    assert denied_admin.status_code == 401
    assert denied_admin.json()["error"]["code"] == "invalid_credentials"

    # Logout invalidates server-side session
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    # Replaying old cookie must still be rejected
    client.cookies.set("curevita_session", old_cookie)
    assert client.get("/api/v1/auth/me").status_code == 401

    # Ensure password was stored as Argon2id
    with session_factory() as db:
        stored_user = db.scalar(select(User).where(User.id == user_id))
        assert stored_user is not None
        assert stored_user.password_hash.startswith("$argon2id$")

    engine.dispose()


def test_admin_login_forgot_reset_and_session_expiry(tmp_path: Path) -> None:
    app, engine, session_factory, sent_emails = _setup_app(tmp_path)
    client = TestClient(app)
    headers = _csrf_headers(client)

    # Admin login (ADM01) succeeds for super_admin
    adm = client.post(
        "/api/v1/admin/auth/login",
        headers=headers,
        json={"email": "super@example.org", "password": "SuperAdmin-Passphrase-2026!"},
    )
    assert adm.status_code == 200
    assert "super_admin" in adm.json()["data"]["user"]["roles"]
    assert client.get("/api/v1/test/admin-only").status_code == 200
    assert client.get("/api/v1/test/payments-perm").status_code == 200

    # Forgot password (A04) returns generic 200 for both unknown and known emails
    unknown = client.post(
        "/api/v1/auth/forgot-password",
        headers=headers,
        json={"email": "nobody@example.org"},
    )
    assert unknown.status_code == 200
    assert len(sent_emails) == 0

    known = client.post(
        "/api/v1/auth/forgot-password",
        headers=headers,
        json={"email": "super@example.org"},
    )
    assert known.status_code == 200
    assert len(sent_emails) == 1
    token_match = re.search(r"token=([A-Za-z0-9_\-]+)", sent_emails[0]["body"])
    assert token_match is not None
    reset_token = token_match.group(1)

    # Reset password (A05) revokes existing sessions and updates credentials
    rst = client.post(
        "/api/v1/auth/reset-password",
        headers=headers,
        json={"token": reset_token, "new_password": "BrandNew-Admin-Passphrase-2027!"},
    )
    assert rst.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    # Single-use reset token cannot be reused
    reused = client.post(
        "/api/v1/auth/reset-password",
        headers=headers,
        json={"token": reset_token, "new_password": "Another-Passphrase-2028!"},
    )
    assert reused.status_code == 400

    # Log in with new password, then expire session to verify timeout
    relogin = client.post(
        "/api/v1/admin/auth/login",
        headers=headers,
        json={"email": "super@example.org", "password": "BrandNew-Admin-Passphrase-2027!"},
    )
    assert relogin.status_code == 200
    with session_factory() as db:
        sess = db.scalar(select(UserSession).order_by(UserSession.id.desc()))
        assert sess is not None
        sess.last_activity_at = utcnow() - timedelta(minutes=90)
        db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401

    # Verify open-redirect protection helper
    assert safe_next_url("/dashboard/applications?status=submitted") == (
        "/dashboard/applications?status=submitted"
    )
    assert safe_next_url("https://evil.example/phish") == "/dashboard"
    assert safe_next_url("//evil.example/phish") == "/dashboard"

    # Also verify non-super editor lacks payments.verify permission
    with session_factory() as db:
        editor_role = db.scalar(select(Role).where(Role.name == "editor"))
        assert editor_role is not None
        assert all(p.code != "payments.verify" for p in editor_role.permissions)

    engine.dispose()


def test_account_lockout_and_otp_resend_throttle(tmp_path: Path) -> None:
    app, engine, _session_factory, _sent_emails = _setup_app(tmp_path)
    client = TestClient(app)
    headers = _csrf_headers(client)

    client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "full_name": "Lock Test",
            "email": "lock@example.org",
            "password": "Valid-Lock-Passphrase-2026!",
            "accepted_terms": True,
        },
    )

    # 5 bad passwords lock the account
    for _ in range(5):
        r = client.post(
            "/api/v1/auth/login",
            headers=headers,
            json={"email": "lock@example.org", "password": "wrong-password-123"},
        )
        assert r.status_code == 401

    locked = client.post(
        "/api/v1/auth/login",
        headers=headers,
        json={"email": "lock@example.org", "password": "Valid-Lock-Passphrase-2026!"},
    )
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "account_locked"

    # Resend OTP allowed twice more (total 3 in 10 min), then throttled
    assert (
        client.post(
            "/api/v1/auth/resend-otp", headers=headers, json={"email": "lock@example.org"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/resend-otp", headers=headers, json={"email": "lock@example.org"}
        ).status_code
        == 200
    )
    throttled = client.post(
        "/api/v1/auth/resend-otp", headers=headers, json={"email": "lock@example.org"}
    )
    assert throttled.status_code == 429

    engine.dispose()


def test_logged_in_hides_login_register_and_redirects_auth_pages(tmp_path: Path) -> None:
    app, engine, _session_factory, sent_emails = _setup_app(tmp_path)
    client = TestClient(app)
    headers = _csrf_headers(client)

    # Anonymous user sees User Login and Register in public header
    anon_html = client.get("/missing-public-page", headers={"Accept": "text/html"}).text
    assert "User Login" in anon_html
    assert "Register" in anon_html
    assert "Sign Out" not in anon_html

    # Register, verify OTP, and log in as regular user
    client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "full_name": "Nav Test User",
            "email": "nav@example.org",
            "password": "Nav-Test-Passphrase-2026!",
            "accepted_terms": True,
        },
    )
    otp = re.search(r"\b(\d{6})\b", sent_emails[-1]["body"]).group(1)
    client.post(
        "/api/v1/auth/verify-email", headers=headers, json={"email": "nav@example.org", "otp": otp}
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            headers=headers,
            json={"email": "nav@example.org", "password": "Nav-Test-Passphrase-2026!"},
        ).status_code
        == 200
    )

    # Header hides User Login & Register and shows Dashboard (/dashboard) + Sign Out
    user_html = client.get("/missing-public-page", headers={"Accept": "text/html"}).text
    assert "User Login" not in user_html
    assert ">Register<" not in user_html
    assert 'href="/dashboard"' in user_html
    assert "Sign Out" in user_html

    # Auth pages auto-redirect when logged in
    for path, expected in (
        ("/auth/login", "/dashboard"),
        ("/auth/login?next=/dashboard/profile", "/dashboard/profile"),
        ("/auth/register", "/dashboard"),
        ("/auth/verify-email", "/dashboard"),
        ("/auth/forgot-password", "/dashboard"),
        ("/admin/login", "/dashboard"),
    ):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 303, f"Expected 303 for {path}"
        assert resp.headers["location"] == expected

    # Log out and log in as staff super_admin
    client.post("/api/v1/auth/logout", headers=headers)
    assert (
        client.post(
            "/api/v1/admin/auth/login",
            headers=headers,
            json={"email": "super@example.org", "password": "SuperAdmin-Passphrase-2026!"},
        ).status_code
        == 200
    )

    staff_html = client.get("/missing-public-page", headers={"Accept": "text/html"}).text
    assert "User Login" not in staff_html
    assert 'href="/admin"' in staff_html

    adm_redirect = client.get("/admin/login", follow_redirects=False)
    assert adm_redirect.status_code == 303
    assert adm_redirect.headers["location"] == "/admin"

    engine.dispose()
