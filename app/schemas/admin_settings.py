"""Pydantic schemas for ADM26 Website Settings (super_admin only)."""

from typing import Literal

from pydantic import BaseModel, Field

SettingValueType = Literal["string", "int", "bool", "json"]


class SiteSettingUpsertRequest(BaseModel):
    """Create or update a single SiteSetting record."""

    key: str = Field(min_length=2, max_length=100)
    value: str = Field(default="", max_length=10000)
    value_type: SettingValueType = "string"
    is_public: bool = False
    description: str = Field(default="", max_length=255)


class SiteSettingUpdateRequest(BaseModel):
    """Update an existing SiteSetting value and metadata."""

    value: str = Field(default="", max_length=10000)
    value_type: SettingValueType | None = None
    is_public: bool | None = None
    description: str | None = Field(default=None, max_length=255)
