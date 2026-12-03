"""Crude assay representation.

An assay is stored as a table of *pseudo-components*: narrow true-boiling-point (TBP)
slices, each with a volume fraction and a set of properties. Every cut, re-cut and
blend in RefineryLens is computed from this table, which keeps the maths simple and
exact:

* a cut between any two temperatures is the sum of the slices in that range (slices
  that straddle a cut point are split by linear interpolation of the TBP curve);
* a blend of crudes is the volume-weighted sum of their slices on a common grid.

Property blending rules
-----------------------
* volume-weighted: specific gravity (``sg``), research octane (``ron``), N+2A (``n2a``)
* mass-weighted: sulfur (wt%), nitrogen (ppm), TAN (mg KOH/g), Ni+V (ppm), CCR (wt%)
* viscosity: Refutas viscosity blending number (VBN), mass-weighted
* derived per cut from aggregate SG and mid-boiling point: API, Watson K, cetane
  index (ASTM D976), smoke point, freeze point, cloud point (approximate correlations)
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import polars as pl

from refinerylens.crude import correlations as cor

VOL_PROPS = ("sg", "ron", "n2a")
MASS_PROPS = ("sulfur_wt", "nitrogen_ppm", "tan", "nive_ppm", "ccr_wt")
PC_COLUMNS = ("t_lo", "t_hi", "vol", *VOL_PROPS, *MASS_PROPS, "visc50")

# Default pseudo-component grid edges, degC. First slice (< 20 degC) is LPG (C1-C4);
# the last slice is the 800+ degC tail.
DEFAULT_EDGES = np.array(
    [-50.0, 20.0, *np.arange(30.0, 701.0, 10.0), 750.0, 800.0, 900.0], dtype=float
)


@dataclass(frozen=True)
class CutDef:
    name: str
    t_lo: float
    t_hi: float


# Standard cuts (TBP degC). Boundaries are typical US-refinery values and can be
# overridden in any re-cut.
STANDARD_CUTS: tuple[CutDef, ...] = (
    CutDef("lpg", -50.0, 20.0),
    CutDef("light_naphtha", 20.0, 80.0),
    CutDef("heavy_naphtha", 80.0, 165.0),
    CutDef("kerosene", 165.0, 235.0),
    CutDef("diesel", 235.0, 325.0),
    CutDef("atm_gasoil", 325.0, 370.0),
    CutDef("vgo", 370.0, 565.0),
    CutDef("vacuum_residue", 565.0, 900.0),
)
STANDARD_CUT_NAMES = tuple(c.name for c in STANDARD_CUTS)


@dataclass
class Assay:
    """A crude assay held as pseudo-components.

    ``pc`` must contain the columns in :data:`PC_COLUMNS`; ``vol`` fractions sum to 1.
    ``meta`` carries descriptive data (origin, source, whether it is illustrative,
    measured whole-crude cold properties such as pour point).
    """

    name: str
    pc: pl.DataFrame
    meta: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        missing = [c for c in PC_COLUMNS if c not in self.pc.columns]
        if missing:
            raise ValueError(f"pseudo-component table missing columns: {missing}")
        self.pc = self.pc.select(PC_COLUMNS).sort("t_lo")
        total = float(self.pc["vol"].sum())
        if not np.isclose(total, 1.0, atol=1e-6):
            self.pc = self.pc.with_columns(pl.col("vol") / total)

    # ------------------------------------------------------------------ basics
    @property
    def arrays(self) -> dict[str, np.ndarray]:
        return {c: self.pc[c].to_numpy() for c in PC_COLUMNS}

    @property
    def sg(self) -> float:
        a = self.arrays
        return float(np.sum(a["vol"] * a["sg"]))

    @property
    def api(self) -> float:
        return cor.sg_to_api(self.sg)

    @property
    def sulfur_wt(self) -> float:
        return self.whole_crude()["sulfur_wt"]

    @property
    def tan(self) -> float:
        return self.whole_crude()["tan"]

    def whole_crude(self) -> dict[str, float]:
        out = self.cut(-1e9, 1e9)
        out.pop("t_lo", None)
        out.pop("t_hi", None)
        if "pour_c" in self.meta:
            out["pour_c"] = float(self.meta["pour_c"])
        return out

    # ------------------------------------------------------------------ cutting
    def _slice_weights(self, t_lo: float, t_hi: float) -> np.ndarray:
        """Fraction of each pseudo-component that lies in [t_lo, t_hi]."""
        lo = self.pc["t_lo"].to_numpy()
        hi = self.pc["t_hi"].to_numpy()
        width = hi - lo
        overlap = np.clip(np.minimum(hi, t_hi) - np.maximum(lo, t_lo), 0.0, None)
        return np.where(width > 0, overlap / width, 0.0)

    def cut(self, t_lo: float, t_hi: float) -> dict[str, float]:
        """Yield and properties of the cut between two TBP temperatures (degC)."""
        a = self.arrays
        w = self._slice_weights(t_lo, t_hi)
        vol = a["vol"] * w
        return aggregate(vol, a, t_lo=max(t_lo, a["t_lo"][0]), t_hi=min(t_hi, a["t_hi"][-1]))

    def cuts(self, cutdefs: tuple[CutDef, ...] | list[CutDef] = STANDARD_CUTS) -> pl.DataFrame:
        """Cut table for a sequence of contiguous cuts."""
        rows = []
        for c in cutdefs:
            row = {"cut": c.name, **self.cut(c.t_lo, c.t_hi)}
            rows.append(row)
        return pl.DataFrame(rows)

    def recut(self, cutpoints: dict[str, float]) -> pl.DataFrame:
        """Re-cut using overridden end points, e.g. ``{"kerosene": 250}``.

        Each key is a standard cut name and the value its new *end* temperature;
        the next cut starts there, so yields always add up to 100%.
        """
        ends = {c.name: c.t_hi for c in STANDARD_CUTS}
        unknown = set(cutpoints) - set(ends)
        if unknown:
            raise KeyError(f"unknown cuts: {sorted(unknown)}")
        ends.update(cutpoints)
        defs, lo = [], STANDARD_CUTS[0].t_lo
        for c in STANDARD_CUTS:
            hi = ends[c.name] if c is not STANDARD_CUTS[-1] else STANDARD_CUTS[-1].t_hi
            if hi < lo:
                raise ValueError(f"cut point for {c.name} ({hi}) is below its start ({lo})")
            defs.append(CutDef(c.name, lo, hi))
            lo = hi
        return self.cuts(defs)

    def tbp_curve(self) -> pl.DataFrame:
        """Cumulative volume % distilled against temperature."""
        a = self.arrays
        return pl.DataFrame(
            {
                "temp_c": np.concatenate([[a["t_lo"][0]], a["t_hi"]]),
                "cum_vol_pct": 100.0 * np.concatenate([[0.0], np.cumsum(a["vol"])]),
            }
        )

    def regrid(self, edges: np.ndarray) -> Assay:
        """Return the same crude on a finer grid (edges must include current edges)."""
        return Assay(self.name, regrid(self.pc, edges), dict(self.meta))

    def summary(self) -> dict[str, float | str]:
        wc = self.whole_crude()
        return {
            "name": self.name,
            "api": round(self.api, 1),
            "sulfur_wt": round(wc["sulfur_wt"], 3),
            "tan": round(wc["tan"], 2),
            "ccr_wt": round(wc["ccr_wt"], 2),
            "nive_ppm": round(wc["nive_ppm"], 1),
            "illustrative": bool(self.meta.get("illustrative", False)),
        }


# ---------------------------------------------------------------------- helpers
def aggregate(vol: np.ndarray, a: dict[str, np.ndarray], t_lo: float, t_hi: float) -> dict:
    """Aggregate a (partial) set of pseudo-components into one cut."""
    v = float(vol.sum())
    out: dict[str, float] = {"t_lo": float(t_lo), "t_hi": float(t_hi), "vol_frac": v}
    crude_mass = float(np.sum(a["vol"] * a["sg"]))
    if v <= 1e-12:
        out.update({"wt_frac": 0.0, **{p: float("nan") for p in (*VOL_PROPS, *MASS_PROPS)}})
        out.update(
            {
                k: float("nan")
                for k in (
                    "api",
                    "kw",
                    "visc50",
                    "cetane_index",
                    "smoke_mm",
                    "freeze_c",
                    "cloud_c",
                    "mid_bp_c",
                )
            }
        )
        return out
    mass = vol * a["sg"]
    m = float(mass.sum())
    out["wt_frac"] = m / crude_mass
    for p in VOL_PROPS:
        out[p] = float(np.sum(vol * a[p]) / v)
    for p in MASS_PROPS:
        out[p] = float(np.sum(mass * a[p]) / m)
    vbn = cor.vbn(a["visc50"])
    out["visc50"] = float(cor.vbn_to_visc(np.sum(mass * vbn) / m))
    # mid-boiling point: temperature at 50% of the cut's volume
    cum = np.cumsum(vol) / v
    mids = 0.5 * (a["t_lo"] + a["t_hi"])
    mid_bp = float(np.interp(0.5, cum - vol / v / 2, mids))
    out["mid_bp_c"] = mid_bp
    out["api"] = cor.sg_to_api(out["sg"])
    out["kw"] = float(cor.watson_k(mid_bp, out["sg"]))
    nan = float("nan")
    # cold-flow / ignition correlations only mean something for middle distillates
    is_jet_range = 130.0 <= mid_bp <= 300.0
    is_diesel_range = 170.0 <= mid_bp <= 400.0
    out["cetane_index"] = (
        float(cor.cetane_index_d976(out["sg"], mid_bp)) if is_diesel_range else nan
    )
    out["smoke_mm"] = float(cor.smoke_point(mid_bp, out["kw"])) if is_jet_range else nan
    out["freeze_c"] = float(cor.freeze_point(mid_bp, out["kw"])) if is_jet_range else nan
    out["cloud_c"] = float(cor.cloud_point(mid_bp, out["kw"])) if is_diesel_range else nan
    return out


def regrid(pc: pl.DataFrame, edges: np.ndarray) -> pl.DataFrame:
    """Split pseudo-components onto a finer grid. Intensive properties are copied;
    volume is split in proportion to temperature width (linear TBP within a slice)."""
    edges = np.unique(np.asarray(edges, dtype=float))
    lo = pc["t_lo"].to_numpy()
    hi = pc["t_hi"].to_numpy()
    edges = edges[(edges >= lo[0]) & (edges <= hi[-1])]
    edges = np.unique(np.concatenate([edges, lo, hi[-1:]]))
    rows: dict[str, list] = {c: [] for c in PC_COLUMNS}
    cols = {c: pc[c].to_numpy() for c in PC_COLUMNS}
    for e0, e1 in zip(edges[:-1], edges[1:], strict=True):
        i = int(np.searchsorted(hi, e1 - 1e-9))
        i = min(i, len(lo) - 1)
        frac = (e1 - e0) / (hi[i] - lo[i]) if hi[i] > lo[i] else 0.0
        rows["t_lo"].append(e0)
        rows["t_hi"].append(e1)
        rows["vol"].append(cols["vol"][i] * frac)
        for c in PC_COLUMNS[3:]:
            rows[c].append(cols[c][i])
    return pl.DataFrame(rows)
