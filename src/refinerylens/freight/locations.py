"""Loading ports, US refinery regions and the pipeline links between them.

Every place the freight model knows about is a :class:`Location`. A location can be a
crude loading port (``can_load``), a discharge point for a US refinery region
(``can_discharge``), or both (US Gulf ports load exports and discharge imports). Inland
locations have no sea access and are reached only by pipeline.

Coordinates are approximate sea-side points (terminal, SPM or channel entrance) in
``(lon, lat)`` order, which is what ``searoute`` expects. They are used only to build the
distance table in ``data/sea_distances.csv``.

Vessel access is simplified to two numbers per port: the largest class that can berth
directly, and the largest class that can be handled with ship-to-ship lightering (which
adds a per-barrel cost). These are directional modelling assumptions, not terminal specs.
"""

from __future__ import annotations

from dataclasses import dataclass

# Vessel classes in increasing size. "JonesAct" is the US-flag coastwise tanker used for
# US-to-US sea moves and sits outside the size ladder.
SIZE_ORDER: tuple[str, ...] = ("Aframax", "Suezmax", "VLCC")


@dataclass(frozen=True)
class Location:
    id: str
    name: str
    country: str
    region: str
    lon: float
    lat: float
    can_load: bool = False
    can_discharge: bool = False
    sea: bool = True
    max_direct: str | None = None
    """Largest class that berths directly (None for inland locations)."""
    max_lightering: str | None = None
    """Largest class accepted with lightering. Equal to max_direct when there is none."""
    padd: int | None = None

    @property
    def is_us(self) -> bool:
        return self.country == "United States"

    def accepts(self, vessel: str) -> bool:
        """True if this port can handle ``vessel`` directly or by lightering."""
        if not self.sea or self.max_lightering is None:
            return False
        if vessel == "JonesAct":
            return self.is_us
        return SIZE_ORDER.index(vessel) <= SIZE_ORDER.index(self.max_lightering)

    def needs_lightering(self, vessel: str) -> bool:
        if vessel == "JonesAct" or self.max_direct is None:
            return False
        return SIZE_ORDER.index(vessel) > SIZE_ORDER.index(self.max_direct)


_US = "United States"

LOCATIONS: dict[str, Location] = {
    loc.id: loc
    for loc in (
        # ---------------- Foreign loading ports ----------------
        Location(
            "guyana_liza",
            "Guyana, Stabroek FPSOs (Liza, Unity)",
            "Guyana",
            "South America",
            -57.0,
            8.1,
            can_load=True,
            max_direct="VLCC",
            max_lightering="VLCC",
        ),
        Location(
            "brazil_santos",
            "Brazil, Santos Basin pre-salt FPSOs",
            "Brazil",
            "South America",
            -42.9,
            -25.5,
            can_load=True,
            max_direct="VLCC",
            max_lightering="VLCC",
        ),
        Location(
            "nigeria_bonny",
            "Nigeria, Bonny offshore terminal",
            "Nigeria",
            "West Africa",
            7.0,
            4.15,
            can_load=True,
            max_direct="VLCC",
            max_lightering="VLCC",
        ),
        Location(
            "angola_offshore",
            "Angola, deepwater FPSOs (Girassol area)",
            "Angola",
            "West Africa",
            11.8,
            -7.6,
            can_load=True,
            max_direct="VLCC",
            max_lightering="VLCC",
        ),
        Location(
            "saudi_ras_tanura",
            "Saudi Arabia, Ras Tanura",
            "Saudi Arabia",
            "Middle East",
            50.17,
            26.65,
            can_load=True,
            max_direct="VLCC",
            max_lightering="VLCC",
        ),
        Location(
            "iraq_basrah",
            "Iraq, Basrah Oil Terminal",
            "Iraq",
            "Middle East",
            48.8,
            29.7,
            can_load=True,
            max_direct="VLCC",
            max_lightering="VLCC",
        ),
        Location(
            "canada_hardisty",
            "Canada, Hardisty AB pipeline hub",
            "Canada",
            "Canada",
            -111.3,
            52.7,
            can_load=True,
            sea=False,
        ),
        Location(
            "canada_westridge",
            "Canada, Westridge Marine Terminal (TMX)",
            "Canada",
            "Canada",
            -123.2,
            49.3,
            can_load=True,
            max_direct="Aframax",
            max_lightering="Aframax",
        ),
        # ---------------- US Gulf: load and discharge ----------------
        Location(
            "padd3_houston",
            "Houston / Galveston Bay",
            _US,
            "US Gulf Coast",
            -94.70,
            29.30,
            can_load=True,
            can_discharge=True,
            max_direct="Aframax",
            max_lightering="VLCC",
            padd=3,
        ),
        Location(
            "padd3_corpus",
            "Corpus Christi",
            _US,
            "US Gulf Coast",
            -97.05,
            27.83,
            can_load=True,
            can_discharge=True,
            max_direct="Suezmax",
            max_lightering="VLCC",
            padd=3,
        ),
        Location(
            "padd3_beaumont",
            "Port Arthur / Beaumont (Sabine Pass)",
            _US,
            "US Gulf Coast",
            -93.85,
            29.65,
            can_load=True,
            can_discharge=True,
            max_direct="Aframax",
            max_lightering="VLCC",
            padd=3,
        ),
        Location(
            "padd3_louisiana",
            "Louisiana Offshore Oil Port (LOOP)",
            _US,
            "US Gulf Coast",
            -90.03,
            28.88,
            can_load=True,
            can_discharge=True,
            max_direct="VLCC",
            max_lightering="VLCC",
            padd=3,
        ),
        # ---------------- US East and West coast ----------------
        Location(
            "padd1_ny_harbor",
            "New York Harbor",
            _US,
            "US East Coast",
            -74.05,
            40.48,
            can_discharge=True,
            max_direct="Suezmax",
            max_lightering="Suezmax",
            padd=1,
        ),
        Location(
            "padd1_philadelphia",
            "Delaware River (Philadelphia area)",
            _US,
            "US East Coast",
            -75.05,
            38.80,
            can_discharge=True,
            max_direct="Aframax",
            max_lightering="Suezmax",
            padd=1,
        ),
        Location(
            "padd5_la",
            "Los Angeles / Long Beach",
            _US,
            "US West Coast",
            -118.25,
            33.70,
            can_discharge=True,
            max_direct="Suezmax",
            max_lightering="Suezmax",
            padd=5,
        ),
        Location(
            "padd5_sf_bay",
            "San Francisco Bay",
            _US,
            "US West Coast",
            -122.55,
            37.78,
            can_discharge=True,
            max_direct="Suezmax",
            max_lightering="Suezmax",
            padd=5,
        ),
        Location(
            "padd5_puget",
            "Puget Sound (Anacortes, Ferndale)",
            _US,
            "US West Coast",
            -123.0,
            48.3,
            can_discharge=True,
            max_direct="Aframax",
            max_lightering="Aframax",
            padd=5,
        ),
        Location(
            "padd5_hawaii",
            "Hawaii (Barbers Point)",
            _US,
            "US West Coast",
            -158.1,
            21.3,
            can_discharge=True,
            max_direct="Suezmax",
            max_lightering="Suezmax",
            padd=5,
        ),
        # ---------------- US inland (pipeline only) ----------------
        Location(
            "us_cushing",
            "Cushing OK pipeline hub",
            _US,
            "US Mid-Continent",
            -96.77,
            35.98,
            can_load=True,
            sea=False,
            padd=2,
        ),
        Location(
            "padd2_midcon",
            "Mid-Continent refiners (OK, KS)",
            _US,
            "US Mid-Continent",
            -97.5,
            36.5,
            can_discharge=True,
            sea=False,
            padd=2,
        ),
        Location(
            "padd2_chicago",
            "Chicago / Great Lakes refiners",
            _US,
            "US Midwest",
            -87.6,
            41.7,
            can_discharge=True,
            sea=False,
            padd=2,
        ),
        Location(
            "padd4_rockies",
            "Rocky Mountain refiners (WY, CO, MT, UT)",
            _US,
            "US Rockies",
            -106.3,
            42.8,
            can_discharge=True,
            sea=False,
            padd=4,
        ),
    )
}

# Friendlier names for the same places. Lookups go through :func:`resolve`.
ALIASES: dict[str, str] = {
    "usgc_houston": "padd3_houston",
    "usgc_corpus": "padd3_corpus",
    "usgc_beaumont": "padd3_beaumont",
    "usgc_loop": "padd3_louisiana",
    "loop": "padd3_louisiana",
    "houston": "padd3_houston",
    "corpus_christi": "padd3_corpus",
    "cushing": "us_cushing",
    "hardisty": "canada_hardisty",
    "westridge": "canada_westridge",
    "liza": "guyana_liza",
    "santos": "brazil_santos",
    "bonny": "nigeria_bonny",
    "ras_tanura": "saudi_ras_tanura",
    "basrah": "iraq_basrah",
}


@dataclass(frozen=True)
class PipelineLink:
    origin: str
    destination: str
    tariff_usd_bbl: float
    note: str


# ILLUSTRATIVE tariffs in USD/bbl. Rounded, order-of-magnitude figures for directional
# modelling only. They are not published tolls and must not be quoted as such.
PIPELINES: tuple[PipelineLink, ...] = (
    # Canada
    PipelineLink("canada_hardisty", "padd2_chicago", 4.50, "Mainline-type route to Chicago"),
    PipelineLink("canada_hardisty", "us_cushing", 6.50, "Keystone-type route to Cushing"),
    PipelineLink("canada_hardisty", "padd4_rockies", 2.50, "Express-type route to Rockies"),
    PipelineLink("canada_hardisty", "canada_westridge", 7.00, "Trans Mountain to Westridge"),
    PipelineLink("canada_hardisty", "padd5_puget", 7.50, "Trans Mountain Puget lateral"),
    # Cushing hub
    PipelineLink("us_cushing", "padd2_midcon", 0.50, "Local Mid-Continent delivery"),
    PipelineLink("us_cushing", "padd2_chicago", 1.75, "Cushing to Chicago area"),
    PipelineLink("us_cushing", "padd3_houston", 1.00, "Cushing to Houston"),
    PipelineLink("us_cushing", "padd3_beaumont", 1.25, "Cushing to Port Arthur"),
    PipelineLink("us_cushing", "padd3_louisiana", 2.00, "Cushing to St James area"),
    PipelineLink("us_cushing", "padd3_corpus", 1.50, "Cushing to Corpus Christi"),
    PipelineLink("us_cushing", "padd4_rockies", 3.00, "Notional Cushing to Rockies"),
    # Gulf Coast hub links, so sea-delivered barrels can reach inland refiners
    PipelineLink("padd3_houston", "us_cushing", 1.50, "Notional northbound Gulf to Cushing"),
    PipelineLink("padd3_houston", "padd3_beaumont", 0.40, "Houston to Port Arthur"),
    PipelineLink("padd3_beaumont", "padd3_houston", 0.40, "Port Arthur to Houston"),
    PipelineLink("padd3_corpus", "padd3_houston", 0.60, "Corpus Christi to Houston"),
    PipelineLink("padd3_houston", "padd3_corpus", 0.60, "Houston to Corpus Christi"),
    PipelineLink("padd3_louisiana", "padd3_beaumont", 0.75, "LOOP / St James to Port Arthur"),
    PipelineLink("padd3_beaumont", "padd3_louisiana", 0.75, "Port Arthur to St James"),
)


class UnknownLocationError(KeyError):
    pass


def resolve(location_id: str) -> str:
    """Return the canonical id for ``location_id`` (case-insensitive, aliases allowed)."""
    key = location_id.strip().lower()
    key = ALIASES.get(key, key)
    if key not in LOCATIONS:
        known = ", ".join(sorted(LOCATIONS))
        raise UnknownLocationError(f"Unknown location {location_id!r}. Known: {known}")
    return key


def get(location_id: str) -> Location:
    return LOCATIONS[resolve(location_id)]


def loading_ports() -> list[Location]:
    return [loc for loc in LOCATIONS.values() if loc.can_load]


def destinations() -> list[Location]:
    return [loc for loc in LOCATIONS.values() if loc.can_discharge]
