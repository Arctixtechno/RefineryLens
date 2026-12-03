"""Freight module: delivered crude freight to US refinery regions, in USD/bbl.

Default rates are ILLUSTRATIVE (see :mod:`.rates`), so treat every number as directional.

    >>> from refinerylens.freight import quote
    >>> print(quote("guyana_liza", "padd1_ny_harbor").describe())  # doctest: +SKIP

Engine hook: ``netback = GPW - OPEX - freight_usd_per_bbl``. Use
:func:`make_freight_fn` for rankings, or :func:`freight_usd_per_bbl` for a single run.
"""

from .adapter import (
    destination_for_padd,
    destination_for_refinery,
    make_freight_fn,
    origins_for_assay,
    origins_for_country,
    quote_for,
)
from .locations import LOCATIONS, UnknownLocationError, destinations, loading_ports
from .rates import DEFAULT_RATES, VESSELS, RateCard, RouteOptions, VesselClass
from .routing import FreightQuote, Leg, NoRouteError, freight_usd_per_bbl, quote
from .table import freight_table

__all__ = [
    "DEFAULT_RATES",
    "LOCATIONS",
    "VESSELS",
    "FreightQuote",
    "Leg",
    "NoRouteError",
    "RateCard",
    "RouteOptions",
    "UnknownLocationError",
    "VesselClass",
    "destination_for_padd",
    "destination_for_refinery",
    "destinations",
    "freight_table",
    "freight_usd_per_bbl",
    "loading_ports",
    "make_freight_fn",
    "origins_for_assay",
    "origins_for_country",
    "quote",
    "quote_for",
]
