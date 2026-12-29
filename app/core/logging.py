"""Structured console and rotating file logging with per-request correlation IDs."""

import logging
import sys
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from pathlib import Path

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | req=%(request_id)s | %(message)s"
_CONFIGURED_KEY: tuple[str, str, int, int] | None = None


class RequestIDFilter(logging.Filter):
    """Attach the active request ID from contextvars to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        return True


def _build_rotating_handler(
    path: Path,
    *,
    level: int,
    max_bytes: int,
    backup_count: int,
    formatter: logging.Formatter,
    req_filter: RequestIDFilter,
) -> RotatingFileHandler:
    handler = RotatingFileHandler(
        filename=path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    handler.setLevel(level)
    handler.setFormatter(formatter)
    handler.addFilter(req_filter)
    return handler


def configure_logging(
    level: str = "INFO",
    *,
    log_dir: Path | None = None,
    log_file: str = "curevita.log",
    max_bytes: int = 10 * 1024 * 1024,
    backup_count: int = 5,
) -> None:
    """Configure root console and rotating file logging idempotently."""
    global _CONFIGURED_KEY
    root_logger = logging.getLogger()
    log_level = getattr(logging, level.upper(), logging.INFO)
    root_logger.setLevel(log_level)

    resolved_dir = log_dir.resolve() if log_dir is not None else None
    config_key = (str(resolved_dir or ""), log_file, max_bytes, backup_count)

    existing_names = {handler.get_name() for handler in root_logger.handlers}
    expected_names = {"console"}
    if resolved_dir is not None:
        expected_names |= {"app_file", "error_file"}
    if config_key == _CONFIGURED_KEY and expected_names.issubset(existing_names):
        for handler in root_logger.handlers:
            if handler.get_name() == "error_file":
                continue
            handler.setLevel(log_level)
        return

    # Close any previously registered file handlers before reconfiguring.
    for existing in list(root_logger.handlers):
        root_logger.removeHandler(existing)
        if isinstance(existing, RotatingFileHandler):
            existing.close()

    formatter = logging.Formatter(_LOG_FORMAT)
    req_filter = RequestIDFilter()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.set_name("console")
    console_handler.setLevel(log_level)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(req_filter)
    root_logger.addHandler(console_handler)

    if resolved_dir is not None:
        resolved_dir.mkdir(parents=True, exist_ok=True)
        app_handler = _build_rotating_handler(
            resolved_dir / log_file,
            level=log_level,
            max_bytes=max_bytes,
            backup_count=backup_count,
            formatter=formatter,
            req_filter=req_filter,
        )
        app_handler.set_name("app_file")
        root_logger.addHandler(app_handler)

        error_handler = _build_rotating_handler(
            resolved_dir / "error.log",
            level=logging.ERROR,
            max_bytes=max_bytes,
            backup_count=backup_count,
            formatter=formatter,
            req_filter=req_filter,
        )
        error_handler.set_name("error_file")
        root_logger.addHandler(error_handler)

    _CONFIGURED_KEY = config_key
