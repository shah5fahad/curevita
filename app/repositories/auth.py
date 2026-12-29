"""Data-access layer for users, roles, sessions, OTPs, and password reset tokens."""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.identity import OTPToken, PasswordResetToken, Role, User, UserSession


class AuthRepository:
    """Encapsulates SQLAlchemy queries for authentication and RBAC."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_user_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        stmt = (
            select(User)
            .options(selectinload(User.roles).selectinload(Role.permissions))
            .where(func.lower(User.email) == normalized, User.deleted_at.is_(None))
        )
        return self.db.scalar(stmt)

    def get_user_by_id(self, user_id: int) -> User | None:
        stmt = (
            select(User)
            .options(selectinload(User.roles).selectinload(Role.permissions))
            .where(User.id == user_id, User.deleted_at.is_(None))
        )
        return self.db.scalar(stmt)

    def get_role_by_name(self, name: str) -> Role | None:
        return self.db.scalar(select(Role).where(Role.name == name))

    def add_user(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        return user

    # --- Sessions ---
    def create_session(self, session_obj: UserSession) -> UserSession:
        self.db.add(session_obj)
        self.db.flush()
        return session_obj

    def get_session_by_hash(self, token_hash: str) -> UserSession | None:
        stmt = (
            select(UserSession)
            .options(
                selectinload(UserSession.user)
                .selectinload(User.roles)
                .selectinload(Role.permissions)
            )
            .where(UserSession.token_hash == token_hash)
        )
        return self.db.scalar(stmt)

    def revoke_user_sessions(
        self,
        user_id: int,
        revoked_at: datetime,
        *,
        exclude_session_id: int | None = None,
    ) -> None:
        stmt = (
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=revoked_at)
        )
        if exclude_session_id is not None:
            stmt = stmt.where(UserSession.id != exclude_session_id)
        self.db.execute(stmt)

    # --- OTP Tokens ---
    def count_recent_otps(self, user_id: int, purpose: str, since: datetime) -> int:
        stmt = select(func.count(OTPToken.id)).where(
            OTPToken.user_id == user_id,
            OTPToken.purpose == purpose,
            OTPToken.created_at >= since,
        )
        return int(self.db.scalar(stmt) or 0)

    def invalidate_active_otps(self, user_id: int, purpose: str, consumed_at: datetime) -> None:
        stmt = (
            update(OTPToken)
            .where(
                OTPToken.user_id == user_id,
                OTPToken.purpose == purpose,
                OTPToken.consumed_at.is_(None),
            )
            .values(consumed_at=consumed_at)
        )
        self.db.execute(stmt)

    def get_latest_active_otp(self, user_id: int, purpose: str) -> OTPToken | None:
        stmt = (
            select(OTPToken)
            .where(
                OTPToken.user_id == user_id,
                OTPToken.purpose == purpose,
                OTPToken.consumed_at.is_(None),
            )
            .order_by(OTPToken.id.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def create_otp(self, otp: OTPToken) -> OTPToken:
        self.db.add(otp)
        self.db.flush()
        return otp

    # --- Password Reset Tokens ---
    def invalidate_active_reset_tokens(self, user_id: int, used_at: datetime) -> None:
        stmt = (
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=used_at)
        )
        self.db.execute(stmt)

    def create_reset_token(self, token: PasswordResetToken) -> PasswordResetToken:
        self.db.add(token)
        self.db.flush()
        return token

    def get_reset_token_by_hash(self, token_hash: str) -> PasswordResetToken | None:
        return self.db.scalar(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        )
