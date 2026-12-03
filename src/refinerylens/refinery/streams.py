"""Streams and routing.

Each stream is a material with fixed properties. Because every run fixes the crude,
the properties of every stream are known before the LP is built. Product streams of a
unit are kept *segregated by feed* (FCC gasoline made from VGO is a different stream
from FCC gasoline made from coker gasoil), so pool blending stays linear: there is no
pooling problem and no successive LP is needed for version 1.
"""

from __future__ import annotations

from dataclasses import dataclass, field

BBL_M3 = 0.158987  # m3 per barrel
LPG_KINDS = ("lpg",)

# Where each stream kind may go: a process unit or a product pool ("pool:<name>").
ROUTES: dict[str, tuple[str, ...]] = {
    "lpg": ("pool:lpg", "pool:gasoline"),
    "light_naphtha": ("nht", "pool:naphtha"),
    "heavy_naphtha": ("nht", "pool:naphtha"),
    "kerosene": (
        "kero_ht",
        "diesel_ht",
        "pool:jet",
        "pool:hs_gasoil",
        "pool:vlsfo",
        "pool:hsfo",
    ),
    "diesel": ("diesel_ht", "pool:hs_gasoil", "pool:vlsfo", "pool:hsfo"),
    "atm_gasoil": (
        "diesel_ht",
        "fcc",
        "hydrocracker",
        "pool:hs_gasoil",
        "pool:vgo",
        "pool:vlsfo",
        "pool:hsfo",
    ),
    "atm_residue": ("vdu", "pool:vlsfo", "pool:hsfo", "pool:residue"),
    "vgo": ("fcc", "hydrocracker", "pool:vgo", "pool:vlsfo", "pool:hsfo"),
    "vacuum_residue": ("coker", "pool:vlsfo", "pool:hsfo", "pool:residue"),
    "ln_treated": ("isomerization", "pool:gasoline", "pool:naphtha"),
    "hn_treated": ("reformer", "pool:gasoline", "pool:naphtha"),
    "isomerate": ("pool:gasoline",),
    "reformate": ("pool:gasoline",),
    "kero_treated": ("pool:jet", "pool:ulsd", "pool:hs_gasoil"),
    "ulsd_component": ("pool:ulsd", "pool:hs_gasoil"),
    "fcc_gasoline": ("pool:gasoline",),
    "fcc_lco": ("diesel_ht", "hydrocracker", "pool:hs_gasoil", "pool:vlsfo", "pool:hsfo"),
    "fcc_slurry": ("pool:vlsfo", "pool:hsfo", "pool:residue"),
    "fcc_olefins": ("alkylation", "pool:lpg"),
    "hck_light_naphtha": ("isomerization", "pool:gasoline", "pool:naphtha"),
    "hck_heavy_naphtha": ("reformer", "pool:naphtha"),
    "hck_jet": ("pool:jet", "pool:ulsd"),
    "hck_diesel": ("pool:ulsd",),
    "hck_uco": ("fcc", "pool:vgo", "pool:vlsfo"),
    "coker_naphtha": ("nht",),
    "coker_lgo": ("diesel_ht", "pool:hs_gasoil", "pool:hsfo"),
    "coker_hgo": ("fcc", "hydrocracker", "pool:vgo", "pool:hsfo"),
    "petcoke": ("pool:coke",),
    "alkylate": ("pool:gasoline",),
    "fuel_gas": ("pool:fuel_gas",),
    "h2s": ("sru",),  # no other outlet: H2S must be recovered, so the SRU limits sulfur
    "fcc_coke": ("pool:burned",),
    "sulfur": ("pool:sulfur",),
}

# Default blending properties for streams whose quality is set by the unit, not the crude.
DEFAULT_PROPS: dict[str, float] = {
    "sg": 0.80,
    "sulfur_wt": 0.0,
    "ron": 0.0,
    "rvp_psi": 0.0,
    "cetane_index": 0.0,
    "smoke_mm": 0.0,
    "freeze_c": 0.0,
    "cloud_c": 0.0,
    "visc50": 1.0,
    "ccr_wt": 0.0,
    "nive_ppm": 0.0,
    "nitrogen_ppm": 0.0,
    "kw": 12.0,
    "n2a": 0.0,
    "tan": 0.0,
}


@dataclass
class Stream:
    """A material stream with fixed properties.

    ``sid`` is unique (it encodes the lineage, e.g. ``fcc_gasoline<fcc<vgo``),
    ``kind`` decides where it can go, ``mass_frac`` is its yield per tonne of the
    parent arc's flow (or per tonne of crude for crude cuts).
    """

    sid: str
    kind: str
    props: dict[str, float] = field(default_factory=dict)
    lineage: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        merged = dict(DEFAULT_PROPS)
        merged.update({k: v for k, v in self.props.items() if v == v})  # drop NaNs
        self.props = merged

    @property
    def sg(self) -> float:
        return float(self.props["sg"])

    def p(self, name: str) -> float:
        return float(self.props.get(name, DEFAULT_PROPS.get(name, 0.0)))

    def bbl_per_t(self) -> float:
        return 1.0 / (self.sg * BBL_M3)
