"""Re-export authentication and RBAC dependencies."""

from app.core.dependencies import (
    assert_owner_or_role,
    get_auth_service,
    get_current_session,
    get_current_user,
    get_optional_user,
    require_login_redirect,
    require_permission,
    require_role,
)

__all__ = [
    "assert_owner_or_role",
    "get_auth_service",
    "get_current_session",
    "get_current_user",
    "get_optional_user",
    "require_login_redirect",
    "require_permission",
    "require_role",
]
