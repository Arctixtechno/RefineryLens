"""Process unit models (delta-base yields).

Every conversion unit has a *base* yield vector, measured at a reference feed quality,
plus *shift* vectors that move the yields as feed quality departs from the reference:

    yield = base + sum_k shift_k * (q_k - q_k_ref)

This is the delta-base method used in refinery planning LPs. Because each run fixes
the crude, the quality of every feed stream is known in advance, so the shifted yields
are constants for that stream and the LP stays linear.

All yields are mass fractions of feed. Each unit closes its own mass balance exactly
(feed + hydrogen consumed + purchased reactants = products) and its own sulfur
balance (feed sulfur = product sulfur + sulfur leaving as H2S), so every LP solution
balances by construction; the tests check it anyway.

The numbers are typical textbook values (Gary, Handwerk & Kaiser; public FCC/coker
correlations), chosen to be directionally right. Calibrate them against EIA PADD yields
before relying on absolute values.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from refinerylens.refinery.streams import Stream

H2S_S_FRAC = 32.06 / 34.08  # mass fraction of sulfur in H2S


@dataclass
class Product:
    kind: str
    mass_yield: float
    props: dict[str, float] = field(default_factory=dict)


@dataclass
class UnitOutput:
    products: list[Product]
    h2_consumed: float = 0.0  # t H2 per t feed; negative means the unit makes hydrogen
    purchased: dict[str, float] = field(default_factory=dict)  # t per t feed

    @property
    def mass_out(self) -> float:
        return sum(p.mass_yield for p in self.products)


@dataclass
class UnitModel:
    name: str
    label: str
    accepts: tuple[str, ...]
    opex_usd_bbl: float
    process: Callable[[Stream], UnitOutput]
    feed_limits: dict[str, float] = field(default_factory=dict)
    capacity_on: str = "feed"  # "feed" or a product kind (alkylation is rated on product)


# ----------------------------------------------------------------------- helpers
def _sulfur(s: Stream) -> float:
    return s.p("sulfur_wt") / 100.0


def hydrotreat(
    feed: Stream,
    out_kind: str,
    h2: float,
    s_out_wt: float,
    light_ends: float,
    props: dict[str, float],
) -> UnitOutput:
    """Hydrotreating: removes sulfur as H2S, consumes hydrogen, makes some light ends."""
    s_in = _sulfur(feed)
    s_out = s_out_wt / 100.0
    if s_out >= s_in:
        s_out = s_in
    liquid = (1.0 + h2 - light_ends - s_in / H2S_S_FRAC) / (1.0 - s_out / H2S_S_FRAC)
    h2s = (s_in - liquid * s_out) / H2S_S_FRAC
    out_props = {**feed.props, **props, "sulfur_wt": s_out * 100.0}
    return UnitOutput(
        products=[
            Product(out_kind, liquid, out_props),
            Product("fuel_gas", light_ends, {"sg": 0.45}),
            Product("h2s", h2s, {"sg": 0.8, "sulfur_wt": 100.0 * H2S_S_FRAC}),
        ],
        h2_consumed=h2,
    )


def crack(
    feed: Stream,
    yields: dict[str, tuple[float, dict[str, float]]],
    s_shares: dict[str, float],
    h2: float = 0.0,
    purchased: dict[str, float] | None = None,
) -> UnitOutput:
    """Generic conversion: yields are rescaled so mass closes exactly, and feed sulfur
    is split by ``s_shares`` with the remainder leaving as H2S."""
    purchased = purchased or {}
    s_in = _sulfur(feed)
    share_sum = sum(s_shares.values())
    if share_sum > 1.0 + 1e-9:
        raise ValueError("sulfur shares exceed 1")
    h2s = s_in * (1.0 - share_sum) / H2S_S_FRAC
    raw = {k: max(v[0], 0.0) for k, v in yields.items()}
    total = sum(raw.values())
    k = (1.0 + h2 + sum(purchased.values()) - h2s) / total
    products = []
    for kind, (_, props) in yields.items():
        y = raw[kind] * k
        s_frac = s_in * s_shares.get(kind, 0.0) / y if y > 0 else 0.0
        products.append(Product(kind, y, {**props, "sulfur_wt": 100.0 * s_frac}))
    products.append(Product("h2s", h2s, {"sg": 0.8, "sulfur_wt": 100.0 * H2S_S_FRAC}))
    return UnitOutput(products=products, h2_consumed=h2, purchased=dict(purchased))


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


# ------------------------------------------------------------------- unit models
def _nht(feed: Stream) -> UnitOutput:
    s = feed.p("sulfur_wt")
    if feed.kind == "light_naphtha":
        return hydrotreat(
            feed, "ln_treated", 0.0005 + 0.0010 * s, 0.00005, 0.003, {"rvp_psi": 12.0}
        )
    olefinic = feed.kind == "coker_naphtha"
    h2 = 0.0010 + 0.0012 * s + (0.006 if olefinic else 0.0)
    props = {"rvp_psi": 2.0}
    if olefinic:
        props.update({"ron": 55.0, "n2a": 40.0})
    return hydrotreat(feed, "hn_treated", h2, 0.00005, 0.005, props)


def _reformer(feed: Stream) -> UnitOutput:
    # base at N+2A = 50; richer (naphthenic/aromatic) feed gives more reformate and H2
    n2a = feed.p("n2a") or 50.0
    reformate = _clip(0.83 + 0.0030 * (n2a - 50.0), 0.70, 0.93)
    h2_make = _clip(0.026 + 0.00020 * (n2a - 50.0), 0.015, 0.04)
    rest = 1.0 - reformate - h2_make
    return UnitOutput(
        products=[
            Product(
                "reformate",
                reformate,
                {"sg": min(feed.sg * 1.07, 0.84), "ron": 98.0, "rvp_psi": 4.5},
            ),
            Product("lpg", 0.6 * rest, {"sg": 0.55, "ron": 95.0, "rvp_psi": 60.0}),
            Product("fuel_gas", 0.4 * rest, {"sg": 0.45}),
        ],
        h2_consumed=-h2_make,
    )


def _isom(feed: Stream) -> UnitOutput:
    h2 = 0.004
    return UnitOutput(
        products=[
            Product("isomerate", 0.970 + h2 * 0.5, {"sg": feed.sg, "ron": 87.0, "rvp_psi": 13.0}),
            Product("lpg", 0.025 + h2 * 0.5, {"sg": 0.55, "ron": 95.0, "rvp_psi": 60.0}),
            Product("fuel_gas", 0.005, {"sg": 0.45}),
        ],
        h2_consumed=h2,
    )


def _kero_ht(feed: Stream) -> UnitOutput:
    h2 = 0.0005 + 0.0012 * feed.p("sulfur_wt")
    return hydrotreat(
        feed,
        "kero_treated",
        h2,
        0.001,
        0.005,
        {"smoke_mm": feed.p("smoke_mm") + 1.0, "sg": feed.sg * 0.995},
    )


def _diesel_ht(feed: Stream) -> UnitOutput:
    cet = feed.p("cetane_index") or 45.0
    s = feed.p("sulfur_wt")
    h2 = 0.0010 + 0.0020 * s + 0.0002 * max(0.0, 45.0 - cet)
    cet_out = cet + (0.20 * (45.0 - cet) if cet < 45.0 else 1.0)
    return hydrotreat(
        feed, "ulsd_component", h2, 0.0008, 0.015, {"cetane_index": cet_out, "sg": feed.sg * 0.99}
    )


def _fcc(feed: Stream) -> UnitOutput:
    ccr = feed.p("ccr_wt")
    kw = feed.p("kw")
    nive = feed.p("nive_ppm")
    s_pct = feed.p("sulfur_wt")
    # conversion shift: +5 wt% conversion per unit of Watson K (paraffinic feed cracks)
    dc = _clip(0.05 * (kw - 11.9), -0.15, 0.10)
    dccr = max(ccr - 0.5, 0.0)
    dmet = max(nive - 1.0, 0.0)
    y = {
        "fuel_gas": 0.035 + 0.05 * dc + 0.0003 * dmet,
        "fcc_olefins": 0.075 + 0.15 * dc,
        "lpg": 0.050 + 0.10 * dc,
        "fcc_gasoline": 0.520 + 0.60 * dc - 0.005 * dccr - 0.0006 * dmet,
        "fcc_lco": 0.165 - 0.55 * dc - 0.0015 * dccr,
        "fcc_slurry": 0.080 - 0.45 * dc - 0.0015 * dccr,
        "fcc_coke": 0.055 + 0.10 * dc + 0.008 * dccr + 0.0003 * dmet,
    }
    gasoline_s_share = y["fcc_gasoline"] * 0.0008 * s_pct / max(s_pct, 1e-9)  # post-treated
    props = {
        "fuel_gas": {"sg": 0.45},
        "fcc_olefins": {"sg": 0.56, "ron": 95.0, "rvp_psi": 60.0},
        "lpg": {"sg": 0.55, "ron": 95.0, "rvp_psi": 60.0},
        "fcc_gasoline": {"sg": 0.74, "ron": 92.0, "rvp_psi": 7.0},
        "fcc_lco": {"sg": 0.94, "cetane_index": 22.0, "cloud_c": -10.0, "visc50": 3.0, "kw": 10.6},
        "fcc_slurry": {"sg": 1.05, "visc50": 150.0, "ccr_wt": 6.0, "kw": 10.2},
        "fcc_coke": {"sg": 1.4},
    }
    shares = {
        "fcc_gasoline": gasoline_s_share,
        "fcc_lco": 0.25,
        "fcc_slurry": 0.20,
        "fcc_coke": 0.08,
    }
    return crack(feed, {k: (v, props[k]) for k, v in y.items()}, shares)


def _hydrocracker(feed: Stream) -> UnitOutput:
    kw = feed.p("kw")
    h2 = _clip(0.022 + 0.004 * feed.p("sulfur_wt") + 0.006 * (12.0 - kw), 0.015, 0.045)
    y = {
        "fuel_gas": (0.025, {"sg": 0.45}),
        "lpg": (0.040, {"sg": 0.55, "ron": 95.0, "rvp_psi": 60.0}),
        "hck_light_naphtha": (0.070, {"sg": 0.66, "ron": 75.0, "rvp_psi": 12.0}),
        "hck_heavy_naphtha": (0.150, {"sg": 0.75, "n2a": 55.0, "ron": 55.0}),
        "hck_jet": (0.220, {"sg": 0.80, "smoke_mm": 28.0, "freeze_c": -50.0}),
        "hck_diesel": (0.280, {"sg": 0.83, "cetane_index": 58.0, "cloud_c": -15.0, "visc50": 3.0}),
        "hck_uco": (0.200, {"sg": 0.84, "kw": 12.6, "visc50": 15.0}),
    }
    # products are ~10 ppm sulfur
    shares = {
        k: 0.00001 * v[0] / max(feed.p("sulfur_wt") / 100.0, 1e-9)
        for k, v in y.items()
        if k not in ("fuel_gas",)
    }
    shares = {k: min(v, 0.01) for k, v in shares.items()}
    return crack(feed, y, shares, h2=h2)


def _coker(feed: Stream) -> UnitOutput:
    # Gary, Handwerk & Kaiser delayed-coker correlations: linear in feed CCR (wt%)
    ccr = feed.p("ccr_wt")
    coke = _clip(1.6 * ccr, 10.0, 45.0) / 100.0
    gas = (7.8 + 0.144 * ccr) / 100.0
    naphtha = (11.29 + 0.343 * ccr) / 100.0
    gasoil = max(1.0 - coke - gas - naphtha, 0.05)
    y = {
        "fuel_gas": (0.6 * gas, {"sg": 0.45}),
        "lpg": (0.4 * gas, {"sg": 0.55, "ron": 95.0, "rvp_psi": 60.0}),
        "coker_naphtha": (naphtha, {"sg": 0.74, "n2a": 40.0}),
        "coker_lgo": (
            0.45 * gasoil,
            {"sg": 0.88, "cetane_index": 38.0, "cloud_c": -12.0, "visc50": 3.5, "kw": 11.5},
        ),
        "coker_hgo": (
            0.55 * gasoil,
            {"sg": 0.95, "ccr_wt": 0.8, "nive_ppm": 1.0, "kw": 11.6, "visc50": 30.0},
        ),
        "petcoke": (coke, {"sg": 1.4, "nive_ppm": feed.p("nive_ppm") / max(coke, 0.05)}),
    }
    shares = {"coker_naphtha": 0.05, "coker_lgo": 0.12, "coker_hgo": 0.23, "petcoke": 0.35}
    return crack(feed, y, shares)


def _alkylation(feed: Stream) -> UnitOutput:
    # 1 t olefin + 1.1 t purchased isobutane -> ~2 t alkylate
    return UnitOutput(
        products=[
            Product("alkylate", 2.00, {"sg": 0.70, "ron": 95.0, "rvp_psi": 4.5}),
            Product("lpg", 0.08, {"sg": 0.51, "ron": 95.0, "rvp_psi": 60.0}),
            Product("fuel_gas", 0.02, {"sg": 0.45}),
        ],
        purchased={"isobutane": 1.10},
    )


def _vdu_placeholder(feed: Stream) -> UnitOutput:  # pragma: no cover - set per crude
    raise RuntimeError("the VDU split comes from the crude assay; see model.lp")


UNITS: dict[str, UnitModel] = {
    "vdu": UnitModel("vdu", "Vacuum distillation", ("atm_residue",), 0.40, _vdu_placeholder),
    "nht": UnitModel(
        "nht",
        "Naphtha hydrotreater",
        ("light_naphtha", "heavy_naphtha", "coker_naphtha"),
        0.50,
        _nht,
    ),
    "reformer": UnitModel(
        "reformer", "Catalytic reformer", ("hn_treated", "hck_heavy_naphtha"), 1.50, _reformer
    ),
    "isomerization": UnitModel(
        "isomerization", "Isomerisation", ("ln_treated", "hck_light_naphtha"), 1.00, _isom
    ),
    "kero_ht": UnitModel("kero_ht", "Kerosene hydrotreater", ("kerosene",), 0.60, _kero_ht),
    "diesel_ht": UnitModel(
        "diesel_ht",
        "Diesel hydrotreater",
        ("kerosene", "diesel", "atm_gasoil", "fcc_lco", "coker_lgo"),
        0.90,
        _diesel_ht,
    ),
    "fcc": UnitModel(
        "fcc",
        "Fluid catalytic cracker",
        ("atm_gasoil", "vgo", "coker_hgo", "hck_uco"),
        2.00,
        _fcc,
        feed_limits={"ccr_wt": 2.5, "nive_ppm": 10.0},
    ),
    "hydrocracker": UnitModel(
        "hydrocracker",
        "Hydrocracker",
        ("atm_gasoil", "vgo", "coker_hgo", "fcc_lco"),
        2.50,
        _hydrocracker,
        feed_limits={"ccr_wt": 1.5, "nive_ppm": 3.0},
    ),
    "coker": UnitModel("coker", "Delayed coker", ("vacuum_residue",), 2.00, _coker),
    "alkylation": UnitModel(
        "alkylation", "Alkylation", ("fcc_olefins",), 3.00, _alkylation, capacity_on="alkylate"
    ),
}

# Non-stream units with their own constraints in the LP.
HYDROGEN_PLANT_OPEX_USD_T = 60.0  # excluding natural gas
H2_PLANT_MMBTU_PER_T = 156.0  # natural gas (feed + fuel) per tonne of hydrogen
SRU_OPEX_USD_T = 30.0  # per tonne of sulfur recovered
CDU_OPEX_USD_BBL = 0.60
T_PER_MMCF_H2 = 2.41  # tonnes of hydrogen per million standard cubic feet
T_PER_SHORT_TON = 0.907185
FUEL_GAS_MMBTU_PER_T = 47.0

UNIT_LABELS = {
    "cdu": "Crude distillation",
    "hydrogen": "Hydrogen plant",
    "sulfur": "Sulfur recovery",
    **{k: u.label for k, u in UNITS.items()},
}
