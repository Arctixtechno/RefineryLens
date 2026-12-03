"""Minimal EIA API v2 client (https://www.eia.gov/opendata/documentation.php).

Requests look like::

    GET https://api.eia.gov/v2/{route}/data/?api_key=KEY&frequency=daily&data[0]=value
        &facets[series][]=RWTC&start=2024-01-01&sort[0][column]=period
        &sort[0][direction]=asc&offset=0&length=5000

and return ``{"response": {"total": N, "data": [{"period": ..., "value": ..., ...}]}}``.
The API caps a page at 5000 rows, so we page with ``offset``.

The key comes from ``$EIA_API_KEY`` (register free at https://www.eia.gov/opendata/).
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Protocol

BASE_URL = "https://api.eia.gov/v2"
PAGE = 5000


class EIAError(RuntimeError):
    pass


class _Session(Protocol):  # requests.Session-compatible, so tests can inject a fake
    def get(self, url: str, params: Any = ..., timeout: float = ...) -> Any: ...


def api_key(explicit: str | None = None) -> str:
    key = explicit or os.environ.get("EIA_API_KEY")
    if not key:
        raise EIAError("set EIA_API_KEY (free key: https://www.eia.gov/opendata/register.php)")
    return key


class EIAClient:
    def __init__(
        self,
        key: str | None = None,
        session: _Session | None = None,
        *,
        base_url: str = BASE_URL,
        retries: int = 4,
        backoff: float = 2.0,
        timeout: float = 60.0,
    ) -> None:
        self.key = api_key(key)
        if session is None:
            import requests

            session = requests.Session()
        self.session = session
        self.base_url = base_url.rstrip("/")
        self.retries = retries
        self.backoff = backoff
        self.timeout = timeout

    def _params(
        self,
        frequency: str | None,
        facets: Mapping[str, Sequence[str]] | None,
        start: str | None,
        end: str | None,
        offset: int,
        length: int,
    ) -> list[tuple[str, str]]:
        p: list[tuple[str, str]] = [("api_key", self.key), ("data[0]", "value")]
        if frequency:
            p.append(("frequency", frequency))
        for facet, values in (facets or {}).items():
            p.extend((f"facets[{facet}][]", v) for v in values)
        if start:
            p.append(("start", start))
        if end:
            p.append(("end", end))
        p += [
            ("sort[0][column]", "period"),
            ("sort[0][direction]", "asc"),
            ("offset", str(offset)),
            ("length", str(length)),
        ]
        return p

    def _get(self, url: str, params: list[tuple[str, str]]) -> dict:
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
                status = getattr(resp, "status_code", 200)
                if status == 429 or status >= 500:
                    raise EIAError(f"HTTP {status}")
                if status >= 400:
                    raise EIAError(f"HTTP {status}: {getattr(resp, 'text', '')[:300]}")
                body = resp.json()
                if "error" in body:
                    raise EIAError(str(body["error"]))
                return body
            except EIAError as exc:
                if not str(exc).startswith(("HTTP 429", "HTTP 5")):
                    raise
                last = exc
            except Exception as exc:  # network errors
                last = exc
            if attempt < self.retries:
                time.sleep(self.backoff * 2**attempt)
        raise EIAError(f"EIA request failed after {self.retries + 1} attempts: {last}")

    def iter_data(
        self,
        route: str,
        *,
        frequency: str | None = None,
        facets: Mapping[str, Sequence[str]] | None = None,
        start: str | None = None,
        end: str | None = None,
        page: int = PAGE,
    ) -> Iterator[dict]:
        url = f"{self.base_url}/{route.strip('/')}/data/"
        offset = 0
        while True:
            body = self._get(url, self._params(frequency, facets, start, end, offset, page))
            resp = body.get("response", {})
            rows = resp.get("data", []) or []
            yield from rows
            total = int(resp.get("total") or 0)
            offset += len(rows)
            if not rows or offset >= total:
                break
