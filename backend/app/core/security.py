"""Authentication and security dependencies for administrative endpoints."""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, status

from backend.app.core.config import get_settings


def require_admin_key(
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
) -> str:
    """Verify administrative API key using constant-time comparison."""
    settings = get_settings()
    if not x_admin_key or not hmac.compare_digest(x_admin_key, settings.admin_api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Admin-Key header for administrative endpoint.",
        )
    return "admin"
