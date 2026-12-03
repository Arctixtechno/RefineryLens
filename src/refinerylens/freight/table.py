"""Origin x destination freight tables, for the value matrix and reports."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .locations import destinations, loading_ports
from .rates import DEFAULT_OPTIONS, DEFAULT_RATES, RateCard, RouteOptions
from .routing import NoRouteError, quote


def freight_table(
    origins: Iterable[str] | None = None,
    destinations_: Iterable[str] | None = None,
    *,
    vessel: str | None = None,
    rates: RateCard = DEFAULT_RATES,
    options: RouteOptions = DEFAULT_OPTIONS,
) -> list[dict[str, Any]]:
    """One row per (origin, destination) with cost, vessel, distance and route.

    Unreachable pairs are left out. Wrap with ``polars.DataFrame(rows)`` for analysis.
    """
    os_ = list(origins) if origins is not None else [p.id for p in loading_ports()]
    ds = list(destinations_) if destinations_ is not None else [d.id for d in destinations()]
    rows = []
    for o in os_:
        for d in ds:
            try:
                q = quote(o, d, vessel=vessel, rates=rates, options=options)
            except NoRouteError:
                continue
            rows.append(
                {
                    "origin": q.origin,
                    "destination": q.destination,
                    "usd_per_bbl": round(q.usd_per_bbl, 4),
                    "vessel": q.vessel_class,
                    "distance_nm": round(q.distance_nm),
                    "voyage_days": round(q.voyage_days, 1),
                    "modes": "+".join(leg.mode for leg in q.legs),
                    "route": q.describe(),
                    "rates": q.rates_label,
                }
            )
    return rows
