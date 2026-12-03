"""Crude blending.

Blends are exact on pseudo-components: all assays are put on a common grid and their
slices are summed by volume. Within each slice, SG/RON/N+2A blend by volume, sulfur,
nitrogen, TAN, metals and CCR by mass and viscosity through the Refutas VBN.

Measured whole-crude properties that do not blend linearly (pour point, RVP,
viscosity) are blended through their indices when every component reports them.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import polars as pl

from refinerylens.crude import correlations as cor
from refinerylens.crude.assay import MASS_PROPS, PC_COLUMNS, VOL_PROPS, Assay, regrid


def blend(
    assays: Sequence[Assay],
    fractions: Sequence[float],
    basis: str = "vol",
    name: str | None = None,
) -> Assay:
    if len(assays) != len(fractions) or not assays:
        raise ValueError("need one fraction per assay")
    f = np.asarray(fractions, dtype=float)
    if np.any(f < 0) or f.sum() <= 0:
        raise ValueError("fractions must be non-negative and not all zero")
    f = f / f.sum()
    if basis == "wt":
        f = f / np.array([a.sg for a in assays])
        f = f / f.sum()
    elif basis != "vol":
        raise ValueError("basis must be 'vol' or 'wt'")

    edges = np.unique(
        np.concatenate(
            [np.concatenate([a.pc["t_lo"].to_numpy(), a.pc["t_hi"].to_numpy()]) for a in assays]
        )
    )
    grids = [regrid(a.pc, edges) for a in assays]
    n = len(grids[0])
    vol = np.zeros(n)
    acc = {p: np.zeros(n) for p in (*VOL_PROPS, *MASS_PROPS)}
    mass = np.zeros(n)
    vbn_acc = np.zeros(n)
    for fi, g in zip(f, grids, strict=True):
        v = fi * g["vol"].to_numpy()
        sg = g["sg"].to_numpy()
        vol += v
        mass += v * sg
        for p in VOL_PROPS:
            acc[p] += v * g[p].to_numpy()
        for p in MASS_PROPS:
            acc[p] += v * sg * g[p].to_numpy()
        vbn_acc += v * sg * cor.vbn(g["visc50"].to_numpy())
    safe_v = np.where(vol > 0, vol, 1.0)
    safe_m = np.where(mass > 0, mass, 1.0)
    out = {
        "t_lo": grids[0]["t_lo"].to_numpy(),
        "t_hi": grids[0]["t_hi"].to_numpy(),
        "vol": vol,
    }
    for p in VOL_PROPS:
        out[p] = acc[p] / safe_v
    for p in MASS_PROPS:
        out[p] = acc[p] / safe_m
    out["visc50"] = cor.vbn_to_visc(vbn_acc / safe_m)
    meta: dict = {
        "method": "blend",
        "components": {a.name: round(float(x), 6) for a, x in zip(assays, f, strict=True)},
        "illustrative": any(a.meta.get("illustrative", False) for a in assays),
    }
    if all("pour_c" in a.meta for a in assays):
        meta["pour_c"] = float(
            cor.pour_from_index(np.sum(f * cor.pour_index([a.meta["pour_c"] for a in assays])))
        )
    if all("rvp_psi" in a.meta for a in assays):
        meta["rvp_psi"] = float(
            cor.rvp_from_index(np.sum(f * cor.rvp_index([a.meta["rvp_psi"] for a in assays])))
        )
    pc = pl.DataFrame({c: out[c] for c in PC_COLUMNS})
    label = name or " + ".join(f"{x:.0%} {a.name}" for a, x in zip(assays, f, strict=True))
    return Assay(label, pc, meta)
