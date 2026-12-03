"""Glue between the freight model and the refinery engine.

The engine never needs to import this package. It asks for a function
``freight(assay, refinery) -> float`` and subtracts the result from netback:

    from refinerylens.freight import make_freight_fn
    best_homes(assay, refineries, freight=make_freight_fn())

Objects are read duck-typed, so this module has no dependency on the engine's classes:

* refinery: ``freight_destination`` (a destination id) wins; otherwise ``city`` / ``name``
  hints, then ``state``, then ``padd`` choose a default destination.
* assay: ``meta["load_port"]`` (an origin id) wins; otherwise ``meta["origin"]`` (country)
  gives the candidate loading points, and the cheapest one is used.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Literal

from .locations import UnknownLocationError, resolve
from .rates import DEFAULT_OPTIONS, DEFAULT_RATES, RateCard, RouteOptions
from .routing import FreightQuote, NoRouteError, quote

log = logging.getLogger(__name__)

PADD_DEFAULT_DESTINATION: dict[int, str] = {
    1: "padd1_philadelphia",
    2: "padd2_chicago",
    3: "padd3_houston",
    4: "padd4_rockies",
    5: "padd5_la",
}

STATE_DESTINATION: dict[str, str] = {
    # PADD 1
    "NY": "padd1_ny_harbor",
    "NJ": "padd1_ny_harbor",
    "PA": "padd1_philadelphia",
    "DE": "padd1_philadelphia",
    # PADD 2
    "OK": "padd2_midcon",
    "KS": "padd2_midcon",
    "IL": "padd2_chicago",
    "IN": "padd2_chicago",
    "OH": "padd2_chicago",
    "MI": "padd2_chicago",
    "MN": "padd2_chicago",
    "WI": "padd2_chicago",
    "ND": "padd2_chicago",
    "TN": "padd2_chicago",
    "KY": "padd2_chicago",
    # PADD 3
    "TX": "padd3_houston",
    "LA": "padd3_louisiana",
    "MS": "padd3_louisiana",
    "AL": "padd3_louisiana",
    "NM": "padd3_houston",
    "AR": "padd3_louisiana",
    # PADD 4
    "WY": "padd4_rockies",
    "CO": "padd4_rockies",
    "MT": "padd4_rockies",
    "UT": "padd4_rockies",
    "ID": "padd4_rockies",
    # PADD 5
    "CA": "padd5_la",
    "WA": "padd5_puget",
    "HI": "padd5_hawaii",
    "AK": "padd5_puget",
}

# Substrings of a refinery's city or name that pick a more specific destination.
CITY_HINTS: tuple[tuple[str, str], ...] = (
    ("corpus christi", "padd3_corpus"),
    ("three rivers", "padd3_corpus"),
    ("port arthur", "padd3_beaumont"),
    ("beaumont", "padd3_beaumont"),
    ("lake charles", "padd3_beaumont"),
    ("sulphur", "padd3_beaumont"),
    ("richmond", "padd5_sf_bay"),
    ("martinez", "padd5_sf_bay"),
    ("benicia", "padd5_sf_bay"),
    ("rodeo", "padd5_sf_bay"),
    ("anacortes", "padd5_puget"),
    ("ferndale", "padd5_puget"),
    ("linden", "padd1_ny_harbor"),
    ("bayway", "padd1_ny_harbor"),
)

COUNTRY_ORIGINS: dict[str, tuple[str, ...]] = {
    "united states": ("us_cushing", "padd3_houston", "padd3_corpus"),
    "guyana": ("guyana_liza",),
    "brazil": ("brazil_santos",),
    "nigeria": ("nigeria_bonny",),
    "angola": ("angola_offshore",),
    "saudi arabia": ("saudi_ras_tanura",),
    "iraq": ("iraq_basrah",),
    "canada": ("canada_hardisty",),
}
_COUNTRY_ALIASES = {
    "usa": "united states",
    "us": "united states",
    "u.s.": "united states",
    "ksa": "saudi arabia",
    "saudi": "saudi arabia",
}


def _get(obj: Any, name: str) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name)
    return getattr(obj, name, None)


def destination_for_padd(padd: int) -> str:
    """Default destination id for a PADD number (1 to 5)."""
    try:
        return PADD_DEFAULT_DESTINATION[int(padd)]
    except (KeyError, ValueError, TypeError):
        raise UnknownLocationError(f"No default destination for PADD {padd!r}") from None


def destination_for_refinery(refinery: Any) -> str:
    """Pick the freight destination id for a refinery-like object or mapping."""
    explicit = _get(refinery, "freight_destination")
    if explicit:
        return resolve(explicit)
    state = (_get(refinery, "state") or "").strip().upper()
    for attr in ("city", "name"):
        text = (_get(refinery, attr) or "").lower()
        for hint, dest in CITY_HINTS:
            if hint in text and (not state or STATE_DESTINATION.get(state, "")[:5] == dest[:5]):
                return dest
    if state in STATE_DESTINATION:
        return STATE_DESTINATION[state]
    padd = _get(refinery, "padd")
    if padd is not None:
        return destination_for_padd(padd)
    raise UnknownLocationError(f"Cannot place refinery {refinery!r}: no destination, state or PADD")


def origins_for_country(country: str) -> tuple[str, ...]:
    key = country.strip().lower()
    key = _COUNTRY_ALIASES.get(key, key)
    if key not in COUNTRY_ORIGINS:
        raise UnknownLocationError(f"No loading points modelled for {country!r}")
    return COUNTRY_ORIGINS[key]


def origins_for_assay(assay: Any) -> tuple[str, ...]:
    """Candidate loading points for an assay-like object or mapping."""
    meta = _get(assay, "meta") or {}
    load_port = meta.get("load_port") if isinstance(meta, Mapping) else None
    if load_port:
        return (resolve(load_port),)
    country = meta.get("origin") if isinstance(meta, Mapping) else None
    if country:
        return origins_for_country(country)
    raise UnknownLocationError(
        f"Assay {_get(assay, 'name') or assay!r} has no load_port or origin in meta"
    )


def cheapest_quote(origins: Iterable[str], destination: str, **kw: Any) -> FreightQuote:
    """Cheapest quote over several candidate loading points."""
    quotes = []
    for o in origins:
        try:
            quotes.append(quote(o, destination, **kw))
        except NoRouteError:
            continue
    if not quotes:
        raise NoRouteError(f"No route to {destination} from any of {list(origins)}")
    return min(quotes, key=lambda q: q.usd_per_bbl)


def quote_for(
    assay: Any,
    refinery: Any,
    *,
    vessel: str | None = None,
    rates: RateCard = DEFAULT_RATES,
    options: RouteOptions = DEFAULT_OPTIONS,
) -> FreightQuote:
    """Full freight quote for delivering ``assay`` to ``refinery``."""
    return cheapest_quote(
        origins_for_assay(assay),
        destination_for_refinery(refinery),
        vessel=vessel,
        rates=rates,
        options=options,
    )


def make_freight_fn(
    *,
    vessel: str | None = None,
    rates: RateCard = DEFAULT_RATES,
    options: RouteOptions = DEFAULT_OPTIONS,
    on_unknown: Literal["zero", "raise", "nan"] = "zero",
) -> Callable[[Any, Any], float]:
    """Build ``freight(assay, refinery) -> USD/bbl`` for the engine's rankings.

    ``on_unknown`` decides what happens when a crude's origin or a refinery's location
    can't be placed, or no route exists: ``"zero"`` (default) returns 0.0 and logs once
    per pair, ``"raise"`` re-raises, ``"nan"`` returns NaN.
    """
    if on_unknown not in ("zero", "raise", "nan"):
        raise ValueError("on_unknown must be 'zero', 'raise' or 'nan'")
    warned: set[tuple[str, str]] = set()

    def freight(assay: Any, refinery: Any) -> float:
        try:
            return quote_for(
                assay, refinery, vessel=vessel, rates=rates, options=options
            ).usd_per_bbl
        except (UnknownLocationError, NoRouteError) as exc:
            if on_unknown == "raise":
                raise
            key = (str(_get(assay, "name")), str(_get(refinery, "name")))
            if key not in warned:
                warned.add(key)
                log.warning("freight unavailable for %s -> %s: %s", *key, exc)
            return 0.0 if on_unknown == "zero" else math.nan

    freight.rates_label = rates.label  # type: ignore[attr-defined]
    return freight
