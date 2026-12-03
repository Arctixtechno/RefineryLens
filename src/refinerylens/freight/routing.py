"""Cheapest delivered route from a loading point to a US refinery region.

Locations are nodes in a small graph. Edges are either sea voyages (costed per barrel by
:mod:`.voyage`, with the cheapest feasible vessel class picked per edge) or pipelines
(illustrative tariffs from :mod:`.locations`). A plain Dijkstra search then returns the
cheapest chain, so Canadian barrels can reach California via Trans Mountain plus an
Aframax, and Guyanese barrels can reach Chicago via a Gulf port plus pipelines.

US-to-US sea legs must use Jones Act tonnage, which is what makes Gulf-to-East-Coast
shipping expensive relative to imports.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field

from .locations import LOCATIONS, PIPELINES, resolve
from .rates import DEFAULT_OPTIONS, DEFAULT_RATES, FOREIGN_CLASSES, VESSELS, RateCard, RouteOptions
from .voyage import voyage_cost


class NoRouteError(LookupError):
    pass


@dataclass(frozen=True)
class Leg:
    mode: str
    """"sea" or "pipeline"."""
    origin: str
    destination: str
    usd_per_bbl: float
    vessel: str | None = None
    distance_nm: float | None = None
    voyage_days: float | None = None
    route: str | None = None
    canals: tuple[str, ...] = ()
    breakdown_usd_bbl: dict[str, float] = field(default_factory=dict)
    note: str = ""


@dataclass(frozen=True)
class FreightQuote:
    """Delivered freight from ``origin`` to ``destination``. ILLUSTRATIVE by default."""

    origin: str
    destination: str
    usd_per_bbl: float
    legs: tuple[Leg, ...]
    rates_label: str

    @property
    def illustrative(self) -> bool:
        return self.rates_label.startswith("illustrative")

    @property
    def distance_nm(self) -> float:
        return sum(leg.distance_nm or 0.0 for leg in self.legs)

    @property
    def vessel_class(self) -> str | None:
        """Vessel on the first sea leg, or None for pipeline-only deliveries."""
        return next((leg.vessel for leg in self.legs if leg.mode == "sea"), None)

    @property
    def voyage_days(self) -> float:
        """Round-trip days summed over sea legs."""
        return sum(leg.voyage_days or 0.0 for leg in self.legs)

    @property
    def breakdown_usd_bbl(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for leg in self.legs:
            if leg.mode == "pipeline":
                out["pipeline"] = out.get("pipeline", 0.0) + leg.usd_per_bbl
            for k, v in leg.breakdown_usd_bbl.items():
                out[k] = out.get(k, 0.0) + v
        return out

    def describe(self) -> str:
        parts = []
        for leg in self.legs:
            if leg.mode == "sea":
                via = f" via {'+'.join(leg.canals).title()}" if leg.canals else ""
                parts.append(
                    f"{leg.vessel} {leg.origin} -> {leg.destination}"
                    f" {leg.distance_nm:,.0f} nm{via} ${leg.usd_per_bbl:.2f}/bbl"
                )
            else:
                parts.append(
                    f"pipeline {leg.origin} -> {leg.destination} ${leg.usd_per_bbl:.2f}/bbl"
                )
        chain = "; ".join(parts) or "same location"
        return f"{self.origin} -> {self.destination}: ${self.usd_per_bbl:.2f}/bbl ({chain})"


def sea_pairs() -> list[tuple[str, str]]:
    """All (origin, destination) pairs that get a sea edge, before vessel checks."""
    pairs = []
    for o in LOCATIONS.values():
        if not (o.sea and o.can_load):
            continue
        for d in LOCATIONS.values():
            if not (d.sea and d.can_discharge) or d.id == o.id:
                continue
            if not (o.is_us or d.is_us):
                continue
            if o.is_us and d.is_us and o.region == d.region:
                continue  # intra-Gulf moves go by pipeline
            pairs.append((o.id, d.id))
    return pairs


def _sea_leg(
    o: str, d: str, vessel: str | None, rates: RateCard, options: RouteOptions
) -> Leg | None:
    domestic = LOCATIONS[o].is_us and LOCATIONS[d].is_us
    if domestic:
        candidates: tuple[str, ...] = ("JonesAct",)
    elif vessel is not None:
        candidates = (vessel,)
    else:
        candidates = FOREIGN_CLASSES
    costs = [c for c in (voyage_cost(o, d, v, rates, options) for v in candidates) if c]
    if not costs:
        return None
    best = min(costs, key=lambda c: c.usd_per_bbl)
    return Leg(
        "sea",
        o,
        d,
        best.usd_per_bbl,
        vessel=best.vessel,
        distance_nm=best.distance_nm,
        voyage_days=best.total_days,
        route=best.route,
        canals=best.canals,
        breakdown_usd_bbl=best.breakdown_usd_bbl,
        note="Jones Act" if domestic else "",
    )


_GRAPH_CACHE: dict[str, dict[str, list[Leg]]] = {}


def _graph(vessel: str | None, rates: RateCard, options: RouteOptions) -> dict[str, list[Leg]]:
    key = repr((vessel, rates, options))
    if key in _GRAPH_CACHE:
        return _GRAPH_CACHE[key]
    graph: dict[str, list[Leg]] = {loc: [] for loc in LOCATIONS}
    for o, d in sea_pairs():
        leg = _sea_leg(o, d, vessel, rates, options)
        if leg is not None:
            graph[o].append(leg)
    for p in PIPELINES:
        graph[p.origin].append(
            Leg("pipeline", p.origin, p.destination, p.tariff_usd_bbl, note=p.note)
        )
    if len(_GRAPH_CACHE) > 64:
        _GRAPH_CACHE.clear()
    _GRAPH_CACHE[key] = graph
    return graph


def quote(
    origin: str,
    destination: str,
    *,
    vessel: str | None = None,
    rates: RateCard = DEFAULT_RATES,
    options: RouteOptions = DEFAULT_OPTIONS,
) -> FreightQuote:
    """Cheapest delivered freight from a loading point to a refinery region.

    ``vessel`` forces the class on foreign-flag sea legs ("VLCC", "Suezmax", "Aframax");
    leave it None to let the model pick the cheapest feasible class. US-to-US sea legs are
    always Jones Act. Raises :class:`NoRouteError` if no chain of legs connects the two.
    """
    o, d = resolve(origin), resolve(destination)
    if vessel is not None and vessel not in FOREIGN_CLASSES:
        raise ValueError(f"vessel must be one of {FOREIGN_CLASSES} or None, got {vessel!r}")
    if not LOCATIONS[o].can_load:
        raise NoRouteError(f"{o} is not a loading point")
    if not LOCATIONS[d].can_discharge:
        raise NoRouteError(f"{d} is not a refinery destination")
    if o == d:
        return FreightQuote(o, d, 0.0, (), rates.label)

    graph = _graph(vessel, rates, options)
    best: dict[str, float] = {o: 0.0}
    prev: dict[str, Leg] = {}
    heap: list[tuple[float, str]] = [(0.0, o)]
    while heap:
        cost, node = heapq.heappop(heap)
        if node == d:
            break
        if cost > best.get(node, float("inf")):
            continue
        for leg in graph[node]:
            new = cost + leg.usd_per_bbl
            if new < best.get(leg.destination, float("inf")) - 1e-12:
                best[leg.destination] = new
                prev[leg.destination] = leg
                heapq.heappush(heap, (new, leg.destination))
    if d not in best:
        what = f" by {vessel}" if vessel else ""
        raise NoRouteError(f"No route from {o} to {d}{what}")

    legs: list[Leg] = []
    node = d
    while node != o:
        leg = prev[node]
        legs.append(leg)
        node = leg.origin
    legs.reverse()
    return FreightQuote(o, d, best[d], tuple(legs), rates.label)


def freight_usd_per_bbl(
    origin: str,
    destination: str,
    *,
    vessel: str | None = None,
    rates: RateCard = DEFAULT_RATES,
    options: RouteOptions = DEFAULT_OPTIONS,
) -> float:
    """Delivered freight in USD/bbl. See :func:`quote`."""
    return quote(origin, destination, vessel=vessel, rates=rates, options=options).usd_per_bbl


__all__ = ["FreightQuote", "Leg", "NoRouteError", "VESSELS", "freight_usd_per_bbl", "quote"]
