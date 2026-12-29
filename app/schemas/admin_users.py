"""Pydantic schemas for Admin User Management (ADM03)."""

from pydantic import BaseModel, Field


class AdminUserStatusUpdateRequest(BaseModel):
    """Payload to activate or deactivate a user account."""

    is_active: bool
    reason: str = Field(default="", max_length=255)


class AdminUserRolesUpdateRequest(BaseModel):
    """Payload to replace a user's assigned RBAC roles (super_admin only)."""

    roles: list[str] = Field(min_length=1, max_length=10)
