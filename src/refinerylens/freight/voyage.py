"""Round-trip tanker voyage costing for one sea leg.

The cost of a cargo is built up the way a chartering desk would sanity-check a freight
quote: (time-charter hire + bunkers) over the whole round trip, plus port calls, canal
tolls and any lightering, divided by the barrels carried.

    days    = laden sea days + ballast sea days + load/discharge days + canal days
    cost    = TCE * days + bunker price * fuel burnt + port calls + canal tolls
    $/bbl   = cost / cargo barrels  (+ lightering $/bbl if a port needs it)
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import cache
from importlib import resources

from .locations import LOCATIONS
from .rates import DEFAULT_OPTIONS, VESSELS, RateCard, RouteOptions

ROUTE_NAMES: tuple[str, ...] = ("open", "no_suez", "no_canals")


@dataclass(frozen=True)
class SeaRoute:
    route: str
    distance_nm: float
    canals: tuple[str, ...]


@cache
def _distance_table() -> dict[tuple[str, str], tuple[SeaRoute, ...]]:
    text = resources.files("refinerylens.freight").joinpath("data/sea_distances.csv")
    table: dict[tuple[str, str], list[SeaRoute]] = {}
    with text.open() as fh:
        lines = (line for line in fh if not line.startswith("#"))
        for row in csv.DictReader(lines):
            canals = tuple(c for c in row["canals"].split("+") if c)
            table.setdefault((row["origin"], row["destination"]), []).append(
                SeaRoute(row["route"], float(row["distance_nm"]), canals)
            )
    return {k: tuple(v) for k, v in table.items()}


def sea_routes(origin: str, destination: str) -> tuple[SeaRoute, ...]:
    """All stored routes between two sea locations (canonical ids)."""
    return _distance_table().get((origin, destination), ())


def pick_route(
    origin: str, destination: str, vessel: str, options: RouteOptions = DEFAULT_OPTIONS
) -> SeaRoute | None:
    """Shortest stored route whose canals ``vessel`` may use, or None."""
    v = VESSELS[vessel]
    allowed = set()
    if v.can_transit_suez_laden and not options.avoid_suez:
        allowed.add("suez")
    if v.can_transit_panama:
        allowed.add("panama")
    ok = [r for r in sea_routes(origin, destination) if set(r.canals) <= allowed]
    return min(ok, key=lambda r: r.distance_nm, default=None)


@dataclass(frozen=True)
class VoyageCost:
    origin: str
    destination: str
    vessel: str
    route: str
    distance_nm: float
    canals: tuple[str, ...]
    cargo_bbl: int
    sea_days: float
    total_days: float
    cost_usd: dict[str, float]
    """Cargo cost by component: hire, bunkers, port, canal, lightering."""

    @property
    def total_usd(self) -> float:
        return sum(self.cost_usd.values())

    @property
    def usd_per_bbl(self) -> float:
        return self.total_usd / self.cargo_bbl

    @property
    def breakdown_usd_bbl(self) -> dict[str, float]:
        return {k: v / self.cargo_bbl for k, v in self.cost_usd.items()}


def voyage_cost(
    origin: str,
    destination: str,
    vessel: str,
    rates: RateCard,
    options: RouteOptions = DEFAULT_OPTIONS,
) -> VoyageCost | None:
    """Cost one round-trip cargo, or None if the vessel cannot do the voyage."""
    o, d = LOCATIONS[origin], LOCATIONS[destination]
    if not (o.accepts(vessel) and d.accepts(vessel)):
        return None
    lighter = o.needs_lightering(vessel) or d.needs_lightering(vessel)
    if lighter and vessel == "VLCC" and not options.allow_vlcc_lightering:
        return None
    route = pick_route(origin, destination, vessel, options)
    if route is None:
        return None

    v = VESSELS[vessel]
    laden_days = route.distance_nm / (v.speed_laden_kn * 24)
    ballast_days = route.distance_nm / (v.speed_ballast_kn * 24) if rates.ballast_return else 0.0
    port_days = rates.load_days + rates.discharge_days
    transits = len(route.canals) * (2 if rates.ballast_return else 1)
    canal_days = rates.canal_days * transits
    total_days = laden_days + ballast_days + port_days + canal_days

    fuel_t = (
        v.fuel_laden_t_day * laden_days
        + v.fuel_ballast_t_day * ballast_days
        + v.fuel_port_t_day * port_days
        + v.fuel_laden_t_day * canal_days
    )
    toll_scale = 1.0 if rates.ballast_return else 0.6  # one-way laden share of round trip
    canal_usd = sum(rates.canal_toll_usd[c].get(vessel, 0.0) for c in route.canals) * toll_scale

    cost = {
        "hire": rates.tce_usd_day[vessel] * total_days,
        "bunkers": fuel_t * rates.bunker_usd_t,
        "port": 2 * rates.port_cost_usd[vessel],
        "canal": canal_usd,
        "lightering": rates.lightering_usd_bbl * v.cargo_bbl if lighter else 0.0,
    }
    return VoyageCost(
        origin,
        destination,
        vessel,
        route.route,
        route.distance_nm,
        route.canals,
        v.cargo_bbl,
        laden_days + ballast_days,
        total_days,
        cost,
    )
