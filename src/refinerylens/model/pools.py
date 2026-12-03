"""Product pools and the specifications that bind.

Following the spec, each pool carries only the 2-3 specs that usually bind. Specs on
properties that do not blend linearly use blending indices (RVP index for vapour
pressure, the pour/cloud/freeze index for cold flow, the Refutas VBN for viscosity).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from refinerylens.crude import correlations as cor

# Annual-average gasoline RVP: summer grades are ~9.0 psi, winter grades up to 13.5 psi.
# 11.5 approximates the annual butane-blending capacity used to calibrate to EIA yields.
GASOLINE_RVP_PSI = 11.5


@dataclass(frozen=True)
class Spec:
    prop: str
    sense: str  # ">=" or "<="
    limit: float
    basis: str  # "vol" or "mass"
    label: str
    index: Callable[[float], float] | None = None

    def transform(self, value: float) -> float:
        return float(self.index(value)) if self.index else float(value)


def _rvp(v: float) -> float:
    return float(cor.rvp_index(max(v, 0.0)))


def _cold(v: float) -> float:
    return float(cor.pour_index(v))


def _vbn(v: float) -> float:
    return float(cor.vbn(max(v, 0.3)))


@dataclass(frozen=True)
class Pool:
    name: str
    label: str
    price_key: str | None  # key in the PriceDeck; None = no value
    specs: tuple[Spec, ...] = field(default_factory=tuple)
    group: str = "other"
    # USD/t deducted per wt% sulfur (no-spec residue is discounted for its sulfur)
    sulfur_penalty_usd_t: float = 0.0

    def price_per_t(self, prices, stream) -> float:
        """Realised price per tonne of a component stream sold into this pool."""
        if self.price_key is None:
            return 0.0
        if prices.unit(self.price_key) == "bbl":
            base = prices[self.price_key] * stream.bbl_per_t()
        else:
            base = prices[self.price_key]
        return base - self.sulfur_penalty_usd_t * stream.p("sulfur_wt")


POOLS: dict[str, Pool] = {
    "gasoline": Pool(
        "gasoline",
        "Gasoline",
        "gasoline",
        (
            Spec("ron", ">=", 91.5, "vol", "RON >= 91.5"),
            Spec("rvp_psi", "<=", GASOLINE_RVP_PSI, "vol", f"RVP <= {GASOLINE_RVP_PSI} psi", _rvp),
            Spec("sulfur_wt", "<=", 0.0010, "mass", "Sulfur <= 10 ppm"),
        ),
        "light",
    ),
    "jet": Pool(
        "jet",
        "Jet / kerosene",
        "jet",
        (
            Spec("sulfur_wt", "<=", 0.30, "mass", "Sulfur <= 0.3 wt%"),
            Spec("smoke_mm", ">=", 20.0, "vol", "Smoke point >= 20 mm"),
            Spec("freeze_c", "<=", -40.0, "vol", "Freeze point <= -40 C", _cold),
        ),
        "middle",
    ),
    "ulsd": Pool(
        "ulsd",
        "ULSD",
        "ulsd",
        (
            Spec("sulfur_wt", "<=", 0.0015, "mass", "Sulfur <= 15 ppm"),
            Spec("cetane_index", ">=", 40.0, "vol", "Cetane index >= 40"),
            Spec("cloud_c", "<=", -5.0, "vol", "Cloud point <= -5 C", _cold),
        ),
        "middle",
    ),
    "hs_gasoil": Pool(
        "hs_gasoil",
        "High-sulfur gasoil",
        "hs_gasoil",
        (Spec("sulfur_wt", "<=", 0.50, "mass", "Sulfur <= 0.5 wt%"),),
        "middle",
    ),
    "naphtha": Pool("naphtha", "Naphtha", "naphtha", (), "light"),
    "lpg": Pool("lpg", "LPG", "lpg", (), "light"),
    "vgo": Pool("vgo", "VGO (sold)", "vgo", (), "heavy"),
    "vlsfo": Pool(
        "vlsfo",
        "VLSFO 0.5%",
        "vlsfo",
        (
            Spec("sulfur_wt", "<=", 0.50, "mass", "Sulfur <= 0.5 wt%"),
            Spec("visc50", "<=", 380.0, "mass", "Viscosity <= 380 cSt @50C", _vbn),
        ),
        "heavy",
    ),
    "hsfo": Pool(
        "hsfo",
        "HSFO 3.5%",
        "hsfo",
        (
            Spec("sulfur_wt", "<=", 3.50, "mass", "Sulfur <= 3.5 wt%"),
            Spec("visc50", "<=", 380.0, "mass", "Viscosity <= 380 cSt @50C", _vbn),
        ),
        "heavy",
    ),
    "residue": Pool(
        "residue", "Residue / asphalt", "residue", (), "heavy", sulfur_penalty_usd_t=15.0
    ),
    "coke": Pool("coke", "Petroleum coke", "coke", (), "solid"),
    "sulfur": Pool("sulfur", "Sulfur", "sulfur", (), "solid"),
    "fuel_gas": Pool("fuel_gas", "Refinery fuel gas", None, (), "fuel"),
    "burned": Pool("burned", "FCC coke (burned)", None, (), "fuel"),
}

SALEABLE_GROUP_ORDER = ("light", "middle", "heavy", "solid", "fuel", "other")
