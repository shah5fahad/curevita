"""Centralized File Service: magic-byte validation, local UUID storage, secure downloads."""

import hashlib
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.core.exceptions import AppError, BadRequestError, NotFoundError
from app.models.identity import User
from app.models.platform import UploadedFile

ALLOWED_PURPOSES: frozenset[str] = frozenset(
    {
        "application",
        "enquiry",
        "profile_photo",
        "news_attachment",
        "gallery",
        "certificate",
        "receipt",
        "other",
    }
)

STAFF_ROLES: frozenset[str] = frozenset({"super_admin", "admin", "editor", "reviewer"})

# Pure-Python magic-byte verification (works identically on Windows & Linux without libmagic).
_SIGNATURES: dict[str, tuple[tuple[bytes, ...], str]] = {
    "pdf": ((b"%PDF-",), "application/pdf"),
    "png": ((b"\x89PNG\r\n\x1a\n",), "image/png"),
    "jpg": ((b"\xff\xd8\xff",), "image/jpeg"),
    "jpeg": ((b"\xff\xd8\xff",), "image/jpeg"),
    "docx": (
        (b"PK\x03\x04", b"PK\x05\x06"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "doc": ((b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",), "application/msword"),
}

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
_UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MB streaming chunks


def _format_limit_mb(limit_bytes: int) -> str:
    mb = limit_bytes / (1024 * 1024)
    return f"{int(mb)} MB" if mb >= 1 and mb.is_integer() else f"{mb:.1f} MB"


def sanitize_original_filename(filename: str | None) -> str:
    """Strip paths/control chars and truncate while keeping a readable display name."""
    if not filename:
        return "upload"
    base = Path(filename.replace("\\", "/")).name
    base = base.replace("\x00", "")
    cleaned = _SAFE_NAME_RE.sub("_", base).strip(" .")
    return (cleaned or "upload")[:255]


def _detect_verified_mime(ext: str, content: bytes) -> str:
    """Verify file magic bytes match extension; return canonical MIME type or raise 415."""
    spec = _SIGNATURES.get(ext)
    if spec is None:
        raise AppError(
            f"Unsupported file extension '.{ext}'.",
            code="unsupported_media_type",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )
    prefixes, canonical_mime = spec
    if not any(content.startswith(prefix) for prefix in prefixes):
        raise AppError(
            "File content does not match the declared file type.",
            code="unsupported_media_type",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )
    return canonical_mime


class FileService:
    """Handles validated uploads, UUID disk persistence outside web root, and secure reads."""

    def __init__(self, db: Session, app_settings: Settings | None = None) -> None:
        self.db = db
        self.settings = app_settings or settings

    def _base_dir(self) -> Path:
        base = self.settings.resolved_upload_dir
        base.mkdir(parents=True, exist_ok=True)
        return base.resolve()

    def _safe_resolve(self, stored_path: str) -> Path:
        base = self._base_dir()
        target = (base / stored_path).resolve()
        try:
            target.relative_to(base)
        except ValueError as exc:
            raise NotFoundError("The requested file was not found.") from exc
        return target

    async def save_upload(
        self,
        upload: UploadFile,
        *,
        purpose: str = "other",
        uploaded_by: int | None = None,
        allowed_extensions: set[str] | None = None,
        max_bytes: int | None = None,
        is_public: bool = False,
    ) -> UploadedFile:
        """Validate and persist an uploaded file under a random UUID filename."""
        normalized_purpose = purpose.strip().lower()
        if normalized_purpose not in ALLOWED_PURPOSES:
            raise BadRequestError("Invalid file purpose.", code="invalid_purpose")

        original_name = sanitize_original_filename(upload.filename)
        ext = Path(original_name).suffix.lower().lstrip(".")
        allowed = (
            {e.lower().lstrip(".") for e in allowed_extensions}
            if allowed_extensions is not None
            else set(self.settings.allowed_upload_extensions)
        )
        if not ext or ext not in allowed:
            raise AppError(
                "This file type is not allowed for upload.",
                code="unsupported_media_type",
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )

        limit = max_bytes if max_bytes is not None else self.settings.max_upload_size_bytes
        file_uuid = str(uuid.uuid4())
        now = datetime.now(UTC)
        relative_path = f"{now:%Y}/{now:%m}/{file_uuid}.{ext}"
        destination = self._safe_resolve(relative_path)
        destination.parent.mkdir(parents=True, exist_ok=True)

        hasher = hashlib.sha256()
        total_bytes = 0
        header = b""
        mime_type: str | None = None
        try:
            with destination.open("wb") as out:
                while True:
                    chunk = await upload.read(_UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > limit:
                        raise AppError(
                            f"File exceeds the maximum allowed size ({_format_limit_mb(limit)}).",
                            code="file_too_large",
                            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        )
                    if mime_type is None:
                        header += chunk[: 16 - len(header)]
                        if len(header) >= 8 or len(chunk) < _UPLOAD_CHUNK_BYTES:
                            mime_type = _detect_verified_mime(ext, header)
                    hasher.update(chunk)
                    out.write(chunk)

            if total_bytes == 0:
                raise BadRequestError("Uploaded file is empty.", code="empty_file")
            if mime_type is None:
                mime_type = _detect_verified_mime(ext, header)
        except Exception:
            if destination.exists():
                destination.unlink(missing_ok=True)
            raise

        digest = hasher.hexdigest()
        record = UploadedFile(
            uuid=file_uuid,
            original_name=original_name,
            stored_path=relative_path,
            mime_type=mime_type,
            size_bytes=total_bytes,
            sha256=digest,
            purpose=normalized_purpose,
            uploaded_by=uploaded_by,
            is_public=is_public,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_file_record(self, file_id: int) -> UploadedFile | None:
        stmt = select(UploadedFile).where(
            UploadedFile.id == file_id,
            UploadedFile.deleted_at.is_(None),
        )
        return self.db.scalar(stmt)

    def _can_access(self, record: UploadedFile, user: User | None, *, write: bool = False) -> bool:
        if not write and record.is_public:
            return True
        if user is None:
            return False
        if user.has_role("super_admin") or user.has_role("admin"):
            return True
        if not write and (STAFF_ROLES & set(user.role_names)):
            return True
        return record.uploaded_by is not None and record.uploaded_by == user.id

    def get_download_target(self, file_id: int, user: User | None) -> tuple[UploadedFile, Path]:
        """Return (record, resolved_path) if authorized; raises 404 to prevent IDOR leaks."""
        record = self.get_file_record(file_id)
        if record is None or not self._can_access(record, user, write=False):
            raise NotFoundError("The requested file was not found.")
        disk_path = self._safe_resolve(record.stored_path)
        if not disk_path.is_file():
            raise NotFoundError("The requested file was not found.")
        return record, disk_path

    def soft_delete(self, file_id: int, user: User | None) -> UploadedFile:
        """Soft-delete a file record if caller is owner or admin."""
        record = self.get_file_record(file_id)
        if record is None or not self._can_access(record, user, write=True):
            raise NotFoundError("The requested file was not found.")
        record.soft_delete()
        self.db.commit()
        return record
