"""Vessel classes and the ILLUSTRATIVE rate card behind the voyage cost model.

!!! Every number in this file is an illustrative assumption for directional modelling. !!!
None of it is a market assessment: time-charter rates, bunker prices, port costs and canal
tolls move daily and differ by voyage. To use real numbers, build your own
:class:`RateCard` (for example with :func:`dataclasses.replace`) and pass it to
:func:`refinerylens.freight.quote`. Outputs carry ``rates.label`` so a result always says
which card produced it.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class VesselClass:
    name: str
    dwt: int
    """Approximate summer deadweight, tonnes (for reference only)."""
    cargo_bbl: int
    """Typical full crude cargo, barrels."""
    speed_laden_kn: float
    speed_ballast_kn: float
    fuel_laden_t_day: float
    fuel_ballast_t_day: float
    fuel_port_t_day: float
    can_transit_suez_laden: bool
    can_transit_panama: bool


VESSELS: dict[str, VesselClass] = {
    v.name: v
    for v in (
        VesselClass(
            "VLCC",
            300_000,
            2_000_000,
            13.0,
            13.5,
            62.0,
            50.0,
            8.0,
            can_transit_suez_laden=False,
            can_transit_panama=False,
        ),
        VesselClass(
            "Suezmax",
            155_000,
            1_000_000,
            13.0,
            13.5,
            46.0,
            38.0,
            6.0,
            can_transit_suez_laden=True,
            can_transit_panama=True,
        ),
        VesselClass(
            "Aframax",
            110_000,
            700_000,
            13.0,
            13.5,
            38.0,
            32.0,
            5.0,
            can_transit_suez_laden=True,
            can_transit_panama=True,
        ),
        # US-flag coastwise crude tanker required by the Jones Act for US-to-US sea moves.
        VesselClass(
            "JonesAct",
            50_000,
            330_000,
            13.0,
            13.5,
            30.0,
            26.0,
            4.0,
            can_transit_suez_laden=True,
            can_transit_panama=True,
        ),
    )
}

FOREIGN_CLASSES: tuple[str, ...] = ("VLCC", "Suezmax", "Aframax")


@dataclass(frozen=True)
class RateCard:
    """All money inputs for the voyage model. Defaults are ILLUSTRATIVE."""

    label: str = "illustrative-default"
    tce_usd_day: dict[str, float] = field(
        default_factory=lambda: {
            "VLCC": 45_000.0,
            "Suezmax": 38_000.0,
            "Aframax": 35_000.0,
            "JonesAct": 75_000.0,
        }
    )
    """Time-charter-equivalent hire per day by class."""
    bunker_usd_t: float = 600.0
    """Very-low-sulphur fuel oil price, USD per tonne."""
    port_cost_usd: dict[str, float] = field(
        default_factory=lambda: {
            "VLCC": 150_000.0,
            "Suezmax": 110_000.0,
            "Aframax": 90_000.0,
            "JonesAct": 60_000.0,
        }
    )
    """Port and terminal charges per call (one at load, one at discharge)."""
    load_days: float = 2.0
    discharge_days: float = 2.0
    canal_toll_usd: dict[str, dict[str, float]] = field(
        default_factory=lambda: {
            "panama": {"Suezmax": 450_000.0, "Aframax": 350_000.0, "JonesAct": 200_000.0},
            "suez": {
                "VLCC": 500_000.0,
                "Suezmax": 350_000.0,
                "Aframax": 250_000.0,
                "JonesAct": 150_000.0,
            },
        }
    )
    """Toll per round trip (laden plus ballast transit)."""
    canal_days: float = 1.0
    """Extra days per transit, including waiting."""
    lightering_usd_bbl: float = 0.35
    """Ship-to-ship transfer cost when a vessel is too big to berth directly."""
    ballast_return: bool = True
    """Charge the ballast leg back to the load area (standard round-trip costing)."""

    def with_tce(self, **rates: float) -> RateCard:
        """Copy with some TCE rates replaced, e.g. ``card.with_tce(VLCC=60_000)``."""
        return replace(self, tce_usd_day={**self.tce_usd_day, **rates})


DEFAULT_RATES = RateCard()


@dataclass(frozen=True)
class RouteOptions:
    """Routing switches that change which sea route a vessel may take."""

    avoid_suez: bool = False
    """Close Suez and the Red Sea to every class (e.g. for a security scenario)."""
    allow_vlcc_lightering: bool = True
    """Allow VLCCs into US Gulf ports that need reverse lightering."""


DEFAULT_OPTIONS = RouteOptions()
