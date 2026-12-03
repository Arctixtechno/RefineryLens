"""API-key auth stub.

Clients send ``X-API-Key: <key>``. Keys come from ``REFINERYLENS_API_KEYS``
(comma-separated). This is deliberately minimal: swap ``verify_key`` for a
database or billing-provider lookup when paid tiers go live.
"""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from refinerylens.api.config import Settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def verify_key(key: str, settings: Settings) -> bool:
    return any(hmac.compare_digest(key, k) for k in settings.api_keys)


def require_api_key(
    key: Annotated[str | None, Security(api_key_header)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> str | None:
    if settings.auth_mode == "disabled":
        return None
    if not key:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Missing X-API-Key header.",
            headers={"WWW-Authenticate": "APIKey"},
        )
    if not verify_key(key, settings):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid API key.")
    return key
