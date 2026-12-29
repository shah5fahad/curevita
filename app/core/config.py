"""Application configuration loaded from environment variables via Pydantic v2."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_INSECURE_SECRET_DEFAULTS = {
    "",
    "change-me",
    "change-me-generate-a-long-random-secret-key",
    "secret",
}

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Typed runtime settings for the Curevita Research platform."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Curevita Research"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = True
    secret_key: str = "change-me-generate-a-long-random-secret-key"
    site_url: str = "http://127.0.0.1:8000"
    allowed_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["localhost", "127.0.0.1"]
    )
    show_docs: bool = True

    # Database (SQLite for local and production)
    database_url: str = "sqlite:///./db/curevita.db"

    # Server-side sessions
    session_cookie_name: str = "curevita_session"
    session_cookie_secure: bool = False
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    session_idle_timeout_minutes: int = Field(default=60, ge=5, le=1440)
    session_absolute_timeout_hours: int = Field(default=24, ge=1, le=720)

    # Security / Auth
    csrf_header_name: str = "X-CSRF-Token"
    otp_expire_minutes: int = Field(default=10, ge=1, le=60)
    max_otp_attempts: int = Field(default=5, ge=1, le=10)
    reset_token_expire_minutes: int = Field(default=30, ge=5, le=120)
    min_password_length: int = Field(default=10, ge=8, le=128)

    # External Journals Platform (links only)
    journals_site_url: str = "https://curevitajournals.com"

    # Email / SMTP
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    email_from: str = "noreply@curevita.org"
    email_from_name: str = "Curevita Research"

    # File storage (local disk outside web root)
    upload_dir: Path = Path("./uploads")
    max_upload_size_mb: int = Field(default=20, ge=1, le=100)
    allowed_upload_extensions: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["pdf", "doc", "docx", "jpg", "jpeg", "png"]
    )

    # Free facilities / health privacy
    allow_health_data_save: bool = True

    # Seed script / startup super_admin bootstrap (never hardcoded)
    seed_admin_name: str = "System Administrator"
    seed_admin_email: str = "admin@curevita.org"
    seed_admin_password: str = "Admin123!"  # Must be changed immediately after first login

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_dir: Path = Path("./logs")
    log_file: str = "curevita.log"
    log_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024)
    log_backup_count: int = Field(default=5, ge=1, le=50)

    @field_validator("allowed_hosts", "allowed_upload_extensions", mode="before")
    @classmethod
    def _parse_csv_list(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("allowed_upload_extensions")
    @classmethod
    def _normalize_extensions(cls, value: list[str]) -> list[str]:
        return [ext.lower().lstrip(".") for ext in value]

    @field_validator("journals_site_url")
    @classmethod
    def _validate_journals_url(cls, value: str) -> str:
        cleaned = value.rstrip("/")
        if not cleaned.startswith("https://"):
            raise ValueError("JOURNALS_SITE_URL must start with https://")
        return cleaned

    @model_validator(mode="after")
    def _enforce_production_safety(self) -> "Settings":
        if self.app_env == "production":
            if self.debug:
                raise ValueError("DEBUG must be false when APP_ENV=production")
            if self.secret_key in _INSECURE_SECRET_DEFAULTS or len(self.secret_key) < 32:
                raise ValueError(
                    "SECRET_KEY must be a unique secret of at least 32 characters in production"
                )
            if not self.session_cookie_secure:
                raise ValueError("SESSION_COOKIE_SECURE must be true in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def sqlite_path(self) -> Path | None:
        """Return the resolved filesystem path for file-based SQLite URLs."""
        if not self.is_sqlite:
            return None
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            return None
        raw = self.database_url[len(prefix) :]
        if raw in ("", ":memory:"):
            return None
        path = Path(raw)
        return path if path.is_absolute() else (BASE_DIR / path).resolve()

    @property
    def resolved_database_url(self) -> str:
        """Return database URL with relative SQLite file paths anchored to BASE_DIR."""
        db_path = self.sqlite_path
        if db_path is not None:
            return f"sqlite:///{db_path.as_posix()}"
        return self.database_url

    @property
    def resolved_upload_dir(self) -> Path:
        return (
            self.upload_dir
            if self.upload_dir.is_absolute()
            else (BASE_DIR / self.upload_dir).resolve()
        )

    @property
    def resolved_log_dir(self) -> Path:
        return self.log_dir if self.log_dir.is_absolute() else (BASE_DIR / self.log_dir).resolve()

    def ensure_directories(self) -> None:
        """Ensure local database parent directory, upload directory, and log directory exist."""
        db_path = self.sqlite_path
        if db_path is not None:
            db_path.parent.mkdir(parents=True, exist_ok=True)
        self.resolved_upload_dir.mkdir(parents=True, exist_ok=True)
        self.resolved_log_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


settings = get_settings()
