"""Calibration of unit yields against published EIA refinery yields.

``EIA_US_YIELDS_PCT`` holds APPROXIMATE US refinery yields (percent of crude and other
inputs, volume basis) in line with EIA's annual "Refinery Yield" series for 2022-2024
(EIA table PET_PNP_PCT_DC_NUS_PCT_A). They were entered from memory of the published
series, not downloaded, because this build environment could not reach eia.gov.
Verify them against the EIA table and replace them with the ingest layer's figures.

:func:`system_yields` runs each archetype on a representative slate, weights the
archetypes by their approximate share of US crude capacity, and compares the result
with EIA. The unit yields in ``refinery/units.py`` and the illustrative price deck were
adjusted on 2026-12-03 so the weighted system lands near these figures:

* FCC: LPG lowered from 17 to 12.5 wt% of feed, gasoline raised from 48 to 52 wt%
  (US FCCs run nearer 50-55 wt% gasoline than maximum-olefin mode);
* reformer: C5+ reformate raised from 80 to 83 wt% at N+2A = 50;
* hydrocracking archetype: a smaller FCC (15% of CDU) and alkylation added, as at most
  US hydrocracking refineries;
* gasoline RVP limit set to an annual-average 11.5 psi (summer 9.0, winter 13.5);
* price deck: jet at a small premium to ULSD and HSFO at ~88% of crude value, close to
  typical recent ratios. With jet below ULSD the LP made no jet at all.

Result after calibration (illustrative assays): gasoline ~42% vs ~46%, distillate ~28%
vs ~30%, jet ~12% vs ~9.5%, residual fuel + asphalt ~9% vs ~5%, LPG ~7% vs ~4%.
Gasoline reads low partly because EIA yields are on total refinery input, which
includes purchased blendstocks (butanes, natural gasoline, unfinished oils) that this
single-crude model does not buy. Residual and LPG read high because the model has no
asphalt unit, petrochemical outlets or LPG used as refinery fuel.
"""

from __future__ import annotations

import polars as pl

from refinerylens.crude.blend import blend
from refinerylens.crude.library import load_crudes
from refinerylens.model.prices import PriceDeck, default_prices
from refinerylens.model.run import run_crude
from refinerylens.refinery.archetypes import archetype_refineries

# APPROXIMATE, verify against EIA (see module docstring). Volume % of refinery input.
EIA_US_YIELDS_PCT: dict[str, float] = {
    "gasoline": 46.0,
    "distillate": 30.0,
    "jet": 9.5,
    "residual_fuel": 5.0,  # residual fuel oil ~2.5 + asphalt and road oil ~2.5
    "lpg": 4.0,
}
EIA_SOURCE = (
    "Approximate US refinery yields, EIA Refinery Yield series 2022-2024 "
    "(PET_PNP_PCT_DC_NUS_PCT_A), entered from memory; verify before use."
)

# Approximate share of US crude capacity by archetype (EIA capacity report, rounded).
US_ARCHETYPE_SHARE: dict[str, float] = {
    "topping": 0.02,
    "hydroskimming": 0.03,
    "fcc": 0.30,
    "fcc_coker": 0.50,
    "hydrocracking": 0.15,
}

# Representative slates (crude: volume share) for each archetype.
REPRESENTATIVE_SLATES: dict[str, dict[str, float]] = {
    "topping": {"WTI Midland": 0.6, "Eagle Ford Light": 0.4},
    "hydroskimming": {"WTI Midland": 0.5, "Bakken": 0.5},
    "fcc": {"WTI Cushing": 0.5, "LLS": 0.3, "Mars": 0.2},
    "fcc_coker": {"WCS": 0.30, "Maya": 0.15, "Mars": 0.25, "WTI Cushing": 0.30},
    "hydrocracking": {"Arab Medium": 0.3, "Mars": 0.3, "WTI Cushing": 0.4},
}

GROUPS = {
    "gasoline": ("gasoline",),
    "distillate": ("ulsd", "hs_gasoil"),
    "jet": ("jet",),
    "residual_fuel": ("hsfo", "vlsfo", "residue"),  # our "residue" pool covers asphalt
    "lpg": ("lpg",),
}


def archetype_yields(prices: PriceDeck | None = None) -> pl.DataFrame:
    """Volume yields (% of crude) of each archetype on its representative slate."""
    prices = prices or default_prices()
    crudes = load_crudes()
    refs = archetype_refineries()
    rows = []
    for arch, slate in REPRESENTATIVE_SLATES.items():
        mix = blend([crudes[n] for n in slate], list(slate.values()), name=f"{arch} slate")
        r = run_crude(mix, refs[f"archetype_{arch}"], prices, enforce_limits=False)
        vol = {p["product"]: p["vol_pct_crude"] for p in r.products.iter_rows(named=True)}
        row = {"archetype": arch}
        for g, prods in GROUPS.items():
            row[g] = sum(vol.get(p, 0.0) for p in prods)
        rows.append(row)
    return pl.DataFrame(rows)


def system_yields(prices: PriceDeck | None = None) -> pl.DataFrame:
    """Capacity-weighted model yields versus EIA, one row per product group."""
    arch = archetype_yields(prices)
    out = []
    for g, eia in EIA_US_YIELDS_PCT.items():
        model = sum(
            US_ARCHETYPE_SHARE[a] * v for a, v in zip(arch["archetype"], arch[g], strict=True)
        )
        out.append({"product": g, "model_pct": model, "eia_pct": eia, "diff_pp": model - eia})
    return pl.DataFrame(out)
