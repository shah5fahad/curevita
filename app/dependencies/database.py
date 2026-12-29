"""Re-export database session dependency for routers."""

from app.core.database import get_db

__all__ = ["get_db"]
