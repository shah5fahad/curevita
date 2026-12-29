"""Authentication and RBAC FastAPI dependencies (server-side enforcement)."""

from collections.abc import Callable
from urllib.parse import quote

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.security import safe_next_url
from app.models.identity import User, UserSession
from app.services.auth_service import AuthService


def get_app_settings(request: Request) -> Settings:
    """Retrieve runtime Settings attached to app.state."""
    return request.app.state.settings


def get_auth_service(
    request: Request,
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> AuthService:
    """Build an AuthService wired with optional app-level email sender override."""
    sender = getattr(request.app.state, "auth_email_sender", None)
    return AuthService(db, app_settings=cfg, email_sender=sender)


def get_current_session(
    request: Request,
    auth_service: AuthService = Depends(get_auth_service),
    cfg: Settings = Depends(get_app_settings),
) -> UserSession | None:
    """Resolve the active server-side session from the cookie, if valid."""
    raw_token = request.cookies.get(cfg.session_cookie_name)
    session_row = auth_service.resolve_session(raw_token)
    if session_row is not None:
        request.state.user_id = session_row.user_id
        request.state.user = session_row.user
    else:
        request.state.user = None
    return session_row


def get_optional_user(
    session_row: UserSession | None = Depends(get_current_session),
) -> User | None:
    """Return the authenticated User or None."""
    return session_row.user if session_row is not None else None


def get_current_user(
    user: User | None = Depends(get_optional_user),
) -> User:
    """Require an authenticated user; raises 401 otherwise."""
    if user is None:
        raise UnauthorizedError("Authentication is required.")
    return user


def require_login_redirect(request: Request, login_path: str = "/auth/login") -> RedirectResponse:
    """Build a safe redirect response to the login page preserving relative `next` URL."""
    target = safe_next_url(str(request.url.path), default="/dashboard")
    if request.url.query:
        target = safe_next_url(f"{request.url.path}?{request.url.query}", default="/dashboard")
    return RedirectResponse(url=f"{login_path}?next={quote(target, safe='')}", status_code=303)


def require_role(*allowed_roles: str) -> Callable[..., User]:
    """Dependency enforcing that the caller holds at least one of the specified roles."""
    allowed = set(allowed_roles)

    def _dependency(user: User = Depends(get_current_user)) -> User:
        if user.has_role("super_admin") or (allowed & set(user.role_names)):
            return user
        raise ForbiddenError("You do not have the required role to access this resource.")

    return _dependency


def require_permission(*required_permissions: str) -> Callable[..., User]:
    """Dependency enforcing that the caller holds ALL specified RBAC permissions."""

    def _dependency(user: User = Depends(get_current_user)) -> User:
        if user.has_role("super_admin"):
            return user
        user_perms = user.permission_codes
        missing = [perm for perm in required_permissions if perm not in user_perms]
        if missing:
            raise ForbiddenError("You do not have permission to perform this action.")
        return user

    return _dependency


def assert_owner_or_role(
    owner_id: int | None,
    user: User,
    *override_roles: str,
) -> None:
    """Guard user-scoped resources against IDOR; returns 404 to prevent existence leakage."""
    if owner_id == user.id:
        return
    if user.has_role("super_admin"):
        return
    if override_roles and (set(override_roles) & set(user.role_names)):
        return
    raise NotFoundError("The requested resource was not found.")
