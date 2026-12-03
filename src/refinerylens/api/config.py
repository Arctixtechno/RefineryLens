"""Runtime settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEV_KEY = "dev-key"


@dataclass(frozen=True)
class Settings:
    api_keys: frozenset[str]
    auth_mode: str  # "enabled" | "dev" | "disabled"
    cors_origins: tuple[str, ...]

    @classmethod
    def from_env(cls) -> Settings:
        if os.environ.get("REFINERYLENS_AUTH_DISABLED", "").lower() in ("1", "true", "yes"):
            return cls(frozenset(), "disabled", _cors())
        raw = os.environ.get("REFINERYLENS_API_KEYS", "")
        keys = frozenset(k.strip() for k in raw.split(",") if k.strip())
        if keys:
            return cls(keys, "enabled", _cors())
        # No keys configured: accept only the well-known development key.
        return cls(frozenset({DEV_KEY}), "dev", _cors())


def _cors() -> tuple[str, ...]:
    raw = os.environ.get("REFINERYLENS_CORS_ORIGINS", "")
    return tuple(o.strip() for o in raw.split(",") if o.strip())
