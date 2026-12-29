"""Business logic for registration, OTP verification, login, sessions, and password reset."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    RateLimitedError,
    UnauthorizedError,
)
from app.core.security import (
    generate_otp_code,
    generate_reset_token,
    generate_session_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    validate_password_policy,
    verify_password,
    verify_token_hash,
)
from app.models.base import utcnow
from app.models.identity import OTPToken, PasswordResetToken, Role, User, UserSession
from app.repositories.auth import AuthRepository
from app.schemas.auth import RegisterRequest

logger = logging.getLogger(__name__)

# Roles allowed to authenticate through the separate admin portal (ADM01).
STAFF_ROLES: frozenset[str] = frozenset({"super_admin", "admin", "editor", "reviewer"})

MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15
OTP_RESEND_WINDOW_MINUTES = 10
OTP_RESEND_MAX_COUNT = 3

# Email dispatcher hook signature: (recipient_email, subject, body) -> None
AuthEmailSender = Callable[[str, str, str], None]


def _default_email_sender(to_email: str, subject: str, body: str) -> None:
    """Dev console email fallback; never logs bodies/tokens outside debug mode."""
    if settings.debug:
        logger.info("auth_email_queued to=%s subject=%r body=%s", to_email, subject, body)
    else:
        logger.info("auth_email_queued to=%s subject=%r", to_email, subject)


def _as_utc(dt: datetime) -> datetime:
    """Ensure SQLite-returned naive datetimes are treated as UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


class AuthService:
    """Orchestrates authentication workflows and server-side session lifecycle."""

    def __init__(
        self,
        db: Session,
        app_settings: Settings | None = None,
        email_sender: AuthEmailSender | None = None,
    ) -> None:
        self.db = db
        self.settings = app_settings or settings
        self.repo = AuthRepository(db)
        self._send_email = email_sender or _default_email_sender

    def _ensure_user_role(self) -> Role:
        role = self.repo.get_role_by_name("user")
        if role is None:
            role = Role(name="user", description="Standard registered user")
            self.db.add(role)
            self.db.flush()
        return role

    def _issue_otp(self, user: User) -> str:
        now = utcnow()
        self.repo.invalidate_active_otps(user.id, "email_verify", now)
        code = generate_otp_code(digits=6)
        otp = OTPToken(
            user_id=user.id,
            purpose="email_verify",
            code_hash=hash_token(f"{user.id}:{code}", secret_key=self.settings.secret_key),
            attempts=0,
            max_attempts=self.settings.max_otp_attempts,
            expires_at=now + timedelta(minutes=self.settings.otp_expire_minutes),
        )
        self.repo.create_otp(otp)
        return code

    def register(self, payload: RegisterRequest) -> tuple[User, str]:
        """Register a new unverified user, or re-issue OTP if email exists but is unverified."""
        policy_error = validate_password_policy(payload.password, self.settings.min_password_length)
        if policy_error:
            raise BadRequestError(policy_error, code="weak_password")

        normalized_email = payload.email.strip().lower()
        existing = self.repo.get_user_by_email(normalized_email)
        if existing is not None:
            if existing.email_verified:
                raise ConflictError(
                    "An account with this email already exists.", code="email_exists"
                )
            # Pending unverified account: throttle OTP regeneration and allow proceeding to OTP.
            since = utcnow() - timedelta(minutes=OTP_RESEND_WINDOW_MINUTES)
            if (
                self.repo.count_recent_otps(existing.id, "email_verify", since)
                >= OTP_RESEND_MAX_COUNT
            ):
                raise RateLimitedError(
                    "Too many OTP requests. Please wait before requesting another code.",
                    headers={"Retry-After": str(OTP_RESEND_WINDOW_MINUTES * 60)},
                )
            existing.full_name = payload.full_name.strip()
            existing.mobile = payload.mobile.strip()
            existing.password_hash = hash_password(payload.password)
            existing.country = payload.country.strip()
            existing.organization = payload.organization.strip()
            existing.email_verified = False
            existing.is_active = False
            otp_code = self._issue_otp(existing)
            self.db.commit()
            self.db.refresh(existing)
            return existing, otp_code

        user = User(
            full_name=payload.full_name.strip(),
            email=normalized_email,
            mobile=payload.mobile.strip(),
            password_hash=hash_password(payload.password),
            country=payload.country.strip(),
            organization=payload.organization.strip(),
            email_verified=False,
            is_active=False,
        )
        user.roles.append(self._ensure_user_role())
        self.repo.add_user(user)
        otp_code = self._issue_otp(user)
        self.db.commit()
        self.db.refresh(user)
        return user, otp_code

    def send_otp_email(self, email: str, otp_code: str) -> None:
        subject = f"{self.settings.app_name} – Verify Your Email"
        body = (
            f"Your verification OTP is {otp_code}. "
            f"It expires in {self.settings.otp_expire_minutes} minutes and can only be used once."
        )
        self._send_email(email, subject, body)

    def send_reset_email(self, email: str, raw_token: str) -> None:
        reset_url = f"{self.settings.site_url.rstrip('/')}/auth/reset-password?token={raw_token}"
        subject = f"{self.settings.app_name} – Password Reset Request"
        body = (
            f"Use this link to reset your password (valid for "
            f"{self.settings.reset_token_expire_minutes} minutes): {reset_url}"
        )
        self._send_email(email, subject, body)

    def verify_email_otp(self, email: str, otp_code: str) -> User:
        """Verify a 6-digit email OTP with expiry, single-use, and attempt limits."""
        user = self.repo.get_user_by_email(email)
        if user is None:
            raise BadRequestError("Invalid or expired verification code.", code="invalid_otp")

        if user.email_verified:
            return user

        otp = self.repo.get_latest_active_otp(user.id, "email_verify")
        now = utcnow()
        if otp is None or _as_utc(otp.expires_at) <= now:
            raise BadRequestError("Invalid or expired verification code.", code="invalid_otp")

        if otp.attempts >= otp.max_attempts:
            otp.consumed_at = now
            self.db.commit()
            raise RateLimitedError(
                "Maximum verification attempts exceeded. Please request a new OTP.",
                code="otp_attempts_exceeded",
            )

        expected_payload = f"{user.id}:{otp_code}"
        if not verify_token_hash(
            expected_payload, otp.code_hash, secret_key=self.settings.secret_key
        ):
            otp.attempts += 1
            if otp.attempts >= otp.max_attempts:
                otp.consumed_at = now
            self.db.commit()
            raise BadRequestError("Invalid or expired verification code.", code="invalid_otp")

        otp.consumed_at = now
        user.email_verified = True
        user.is_active = True
        self.db.commit()
        return user

    def resend_otp(self, email: str) -> tuple[str, str] | None:
        """Generate a new OTP if eligible; returns (email, code) or None (no user enumeration)."""
        user = self.repo.get_user_by_email(email)
        if user is None or user.email_verified:
            return None

        since = utcnow() - timedelta(minutes=OTP_RESEND_WINDOW_MINUTES)
        if self.repo.count_recent_otps(user.id, "email_verify", since) >= OTP_RESEND_MAX_COUNT:
            raise RateLimitedError(
                "Too many OTP requests. Please wait before requesting another code.",
                headers={"Retry-After": str(OTP_RESEND_WINDOW_MINUTES * 60)},
            )

        code = self._issue_otp(user)
        self.db.commit()
        return user.email, code

    def authenticate(
        self,
        email: str,
        password: str,
        *,
        ip_address: str = "",
        user_agent: str = "",
        require_staff: bool = False,
        existing_session_token: str | None = None,
    ) -> tuple[User, str]:
        """Validate credentials, enforce lockout/verification/staff checks, and create session."""
        generic_err = UnauthorizedError("Invalid email or password.", code="invalid_credentials")
        user = self.repo.get_user_by_email(email)
        now = utcnow()

        if user is None or (not user.is_active and user.email_verified):
            # Spend roughly equivalent hashing work to reduce timing side-channel.
            verify_password(password, hash_password("dummy-timing-shield-value"))
            raise generic_err

        if user.locked_until is not None and _as_utc(user.locked_until) > now:
            raise RateLimitedError(
                "Account temporarily locked due to repeated failed attempts. Try again later.",
                code="account_locked",
                headers={"Retry-After": str(LOCKOUT_MINUTES * 60)},
            )

        if not verify_password(password, user.password_hash):
            user.failed_login_count += 1
            if user.failed_login_count >= MAX_FAILED_LOGINS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                user.failed_login_count = 0
            self.db.commit()
            raise generic_err

        if require_staff and not (STAFF_ROLES & set(user.role_names)):
            raise generic_err

        if not user.email_verified:
            raise UnauthorizedError(
                "Please verify your email address before signing in.",
                code="email_not_verified",
            )

        # Reset lockout counters and upgrade password hash if parameters changed.
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        # Session fixation defense: revoke any prior cookie session and issue a new token.
        if existing_session_token:
            old_hash = hash_token(existing_session_token, secret_key=self.settings.secret_key)
            old_session = self.repo.get_session_by_hash(old_hash)
            if old_session is not None and old_session.revoked_at is None:
                old_session.revoked_at = now

        raw_session_token = generate_session_token()
        session_row = UserSession(
            token_hash=hash_token(raw_session_token, secret_key=self.settings.secret_key),
            user_id=user.id,
            ip_address=ip_address[:64],
            user_agent=user_agent[:255],
            last_activity_at=now,
            expires_at=now + timedelta(hours=self.settings.session_absolute_timeout_hours),
        )
        self.repo.create_session(session_row)
        self.db.commit()
        return user, raw_session_token

    def resolve_session(self, raw_token: str | None) -> UserSession | None:
        """Return active UserSession if valid and unexpired, else None."""
        if not raw_token:
            return None
        token_hash = hash_token(raw_token, secret_key=self.settings.secret_key)
        session_row = self.repo.get_session_by_hash(token_hash)
        if session_row is None or session_row.revoked_at is not None:
            return None

        now = utcnow()
        idle_cutoff = now - timedelta(minutes=self.settings.session_idle_timeout_minutes)
        if (
            _as_utc(session_row.expires_at) <= now
            or _as_utc(session_row.last_activity_at) <= idle_cutoff
        ):
            session_row.revoked_at = now
            self.db.commit()
            return None

        user = session_row.user
        if user is None or not user.is_active or user.deleted_at is not None:
            session_row.revoked_at = now
            self.db.commit()
            return None

        # Slide idle window on activity (commit only if > 60s elapsed to limit SQLite writes).
        if (now - _as_utc(session_row.last_activity_at)).total_seconds() >= 60:
            session_row.last_activity_at = now
            self.db.commit()

        return session_row

    def logout(self, raw_token: str | None) -> None:
        """Revoke the server-side session row if present."""
        if not raw_token:
            return
        token_hash = hash_token(raw_token, secret_key=self.settings.secret_key)
        session_row = self.repo.get_session_by_hash(token_hash)
        if session_row is not None and session_row.revoked_at is None:
            session_row.revoked_at = utcnow()
            self.db.commit()

    def request_password_reset(self, email: str) -> tuple[str, str] | None:
        """Create a single-use reset token if the user exists (always silent externally)."""
        user = self.repo.get_user_by_email(email)
        if user is None or not user.is_active:
            return None

        now = utcnow()
        self.repo.invalidate_active_reset_tokens(user.id, now)
        raw_token = generate_reset_token()
        reset_row = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token, secret_key=self.settings.secret_key),
            expires_at=now + timedelta(minutes=self.settings.reset_token_expire_minutes),
        )
        self.repo.create_reset_token(reset_row)
        self.db.commit()
        return user.email, raw_token

    def reset_password(self, raw_token: str, new_password: str) -> User:
        """Validate reset token, enforce password policy, update hash, revoke all sessions."""
        policy_error = validate_password_policy(new_password, self.settings.min_password_length)
        if policy_error:
            raise BadRequestError(policy_error, code="weak_password")

        token_hash = hash_token(raw_token, secret_key=self.settings.secret_key)
        reset_row = self.repo.get_reset_token_by_hash(token_hash)
        now = utcnow()

        if reset_row is None or reset_row.used_at is not None:
            raise BadRequestError("Invalid or expired reset token.", code="invalid_reset_token")
        if _as_utc(reset_row.expires_at) <= now:
            reset_row.used_at = now
            self.db.commit()
            raise BadRequestError("Invalid or expired reset token.", code="invalid_reset_token")

        user = self.repo.get_user_by_id(reset_row.user_id)
        if user is None or not user.is_active:
            raise BadRequestError("Invalid or expired reset token.", code="invalid_reset_token")

        user.password_hash = hash_password(new_password)
        user.failed_login_count = 0
        user.locked_until = None
        reset_row.used_at = now
        self.repo.revoke_user_sessions(user.id, now)
        self.db.commit()
        return user

    def change_password(
        self,
        user: User,
        current_password: str,
        new_password: str,
        *,
        keep_session_id: int | None = None,
    ) -> None:
        """Change password for an authenticated user and revoke other active sessions."""
        if not verify_password(current_password, user.password_hash):
            raise BadRequestError("Current password is incorrect.", code="wrong_password")
        policy_error = validate_password_policy(new_password, self.settings.min_password_length)
        if policy_error:
            raise BadRequestError(policy_error, code="weak_password")

        user.password_hash = hash_password(new_password)
        self.repo.revoke_user_sessions(user.id, utcnow(), exclude_session_id=keep_session_id)
        self.db.commit()
