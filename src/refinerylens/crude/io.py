"""Build assays from published cut tables.

Publishers (Equinor, BP, ExxonMobil, TotalEnergies) give an assay as a table of cuts:
start/end TBP temperature, yield and properties. The ingest layer maps each format to
the tidy ``assay_cuts`` schema below, and :func:`assay_from_cut_table` turns it into
pseudo-components:

1. cumulative volume at each cut end point defines the TBP curve, interpolated onto
   the pseudo-component grid with a monotone (PCHIP) spline;
2. a correlation-based synthetic assay of the same API and sulfur supplies the shape
   of each property inside a cut;
3. every measured cut property is then enforced exactly by rescaling the slices of
   that cut, so re-cutting at the published cut points returns the published values.

Expected columns (only ``tbp_start_c``, ``tbp_end_c``, ``yield_vol`` and ``density``
or ``api`` are required): cut, tbp_start_c, tbp_end_c, yield_vol (%), yield_wt (%),
density (SG, g/cc or kg/m3), api, sulfur_wt, tan, nitrogen_ppm, ni_ppm, v_ppm,
ccr_wt, ron, viscosity_cst.
"""

from __future__ import annotations

import numpy as np
import polars as pl
from scipy.interpolate import PchipInterpolator

from refinerylens.crude import correlations as cor
from refinerylens.crude.assay import DEFAULT_EDGES, MASS_PROPS, PC_COLUMNS, Assay
from refinerylens.crude.synthetic import generate_assay

RESIDUE_END_C = 900.0
LPG_START_C = -50.0


def _col(df: pl.DataFrame, name: str) -> np.ndarray | None:
    if name not in df.columns:
        return None
    arr = df[name].cast(pl.Float64, strict=False).to_numpy()
    return None if np.all(np.isnan(arr)) else arr


def _densities(df: pl.DataFrame) -> np.ndarray:
    d = _col(df, "density")
    if d is not None:
        d = np.where(d > 2.0, d / 1000.0, d)  # kg/m3 -> SG
    api = _col(df, "api")
    if d is None and api is None:
        raise ValueError("cut table needs a density or api column")
    if d is None:
        return cor.api_to_sg(api)
    if api is not None:
        d = np.where(np.isnan(d), cor.api_to_sg(api), d)
    return d


def _fill_missing_density(df: pl.DataFrame, sg: np.ndarray, ends: np.ndarray) -> np.ndarray:
    """Fill NaN cut densities: from wt%/vol% and the crude SG implied by the other cuts,
    else 0.56 for a gas/LPG cut; otherwise raise a clear error."""
    missing = np.isnan(sg)
    if not missing.any():
        return sg
    sg = sg.copy()
    yv, yw = _col(df, "yield_vol"), _col(df, "yield_wt")
    crude_sg = float("nan")
    yv = yv if yv is not None else np.full(len(sg), np.nan)
    yw = yw if yw is not None else np.full(len(sg), np.nan)
    if np.isfinite(yv).any() and np.isfinite(yw).any():
        ok = ~missing & (yw > 0) & (yv > 0)
        if ok.any():
            # wt_i / vol_i = sg_i / sg_crude for every cut
            crude_sg = float(np.median(sg[ok] * yv[ok] / yw[ok]))
    for j in np.where(missing)[0]:
        if np.isfinite(crude_sg) and yv[j] > 0 and np.isfinite(yw[j]):
            sg[j] = crude_sg * yw[j] / yv[j]
        elif ends[j] <= 40.0:
            sg[j] = 0.56
        else:
            name = df["cut"][int(j)] if "cut" in df.columns else int(j)
            raise ValueError(f"cut {name!r} has no density, api or wt%/vol% yields")
    return sg


def assay_from_cut_table(
    cuts: pl.DataFrame,
    name: str,
    meta: dict | None = None,
    *,
    tan: float | None = None,
) -> Assay:
    df = cuts.sort("tbp_start_c")
    starts = df["tbp_start_c"].cast(pl.Float64, strict=False).to_numpy().copy()
    ends = df["tbp_end_c"].cast(pl.Float64, strict=False).to_numpy().copy()
    starts[0] = min(starts[0], LPG_START_C) if np.isfinite(starts[0]) else LPG_START_C
    if not np.isfinite(ends[-1]) or ends[-1] > RESIDUE_END_C:
        ends[-1] = RESIDUE_END_C
    if np.any(np.abs(starts[1:] - ends[:-1]) > 1e-6):
        raise ValueError("cuts must be contiguous (each start equals the previous end)")
    yv = _col(df, "yield_vol")
    sg = _fill_missing_density(df, _densities(df), ends)
    if yv is None:
        yw = _col(df, "yield_wt")
        if yw is None:
            raise ValueError("cut table needs yield_vol or yield_wt")
        yv = yw / sg
    yv = yv / yv.sum()

    # whole-crude API and sulfur from the cut table
    crude_sg = float(np.sum(yv * sg))
    s = _col(df, "sulfur_wt")
    mass = yv * sg
    crude_s = float(np.nansum(mass * s) / mass.sum()) if s is not None else 0.5
    crude_api = float(cor.sg_to_api(crude_sg))

    cut_edges = np.concatenate([starts[:1], ends])
    grid = np.unique(np.concatenate([DEFAULT_EDGES, cut_edges]))
    grid = grid[(grid >= cut_edges[0]) & (grid <= cut_edges[-1])]

    # 1. TBP curve
    cum = np.concatenate([[0.0], np.cumsum(yv)])
    tbp = PchipInterpolator(cut_edges, cum)
    cum_grid = np.clip(tbp(grid), 0.0, 1.0)
    cum_grid = np.maximum.accumulate(cum_grid)
    vol = np.diff(cum_grid)

    # 2. shapes from a synthetic assay of the same API/S on the same grid
    base_tan = (
        tan
        if tan is not None
        else float(
            np.nan_to_num(
                np.nansum(mass * _col(df, "tan")) / mass.sum()
                if _col(df, "tan") is not None
                else 0.1
            )
        )
    )
    base = generate_assay(crude_api, crude_s, name, tan=base_tan, edges=grid).arrays
    tb = 0.5 * (grid[:-1] + grid[1:])
    tb[-1] = grid[-2] + 50.0
    cut_idx = np.searchsorted(cut_edges, tb, side="right") - 1
    cut_idx = np.clip(cut_idx, 0, len(df) - 1)

    out = {c: base[c].copy() for c in PC_COLUMNS}
    out["t_lo"], out["t_hi"], out["vol"] = grid[:-1], grid[1:], vol

    # SG: constant Watson K inside each cut, scaled to the measured cut SG
    for j in range(len(df)):
        m = cut_idx == j
        if not m.any() or vol[m].sum() <= 0:
            continue
        mid = 0.5 * (starts[j] + ends[j]) if j < len(df) - 1 else starts[j] + 100.0
        if ends[j] <= 20.0:
            shape = np.ones(m.sum())
        else:
            shape = cor.sg_from_watson_k(tb[m], float(cor.watson_k(mid, sg[j])))
        out["sg"][m] = shape * sg[j] / (np.sum(vol[m] * shape) / vol[m].sum())

    # 3. enforce measured mass-weighted properties per cut
    measured = {p: _col(df, p) for p in MASS_PROPS}
    ni, v = _col(df, "ni_ppm"), _col(df, "v_ppm")
    if ni is not None or v is not None:
        measured["nive_ppm"] = np.nan_to_num(ni if ni is not None else 0.0) + np.nan_to_num(
            v if v is not None else 0.0
        )
    slice_mass = vol * out["sg"]
    for p, values in measured.items():
        if values is None:
            continue
        for j in range(len(df)):
            m = cut_idx == j
            if not m.any() or np.isnan(values[j]):
                continue
            mm = slice_mass[m]
            shape = out[p][m]
            if np.sum(mm * shape) <= 0:
                shape = np.ones_like(shape)
            out[p][m] = shape * values[j] * mm.sum() / np.sum(mm * shape)

    ron = _col(df, "ron")
    if ron is not None:
        for j in range(len(df)):
            m = cut_idx == j
            if m.any() and not np.isnan(ron[j]) and vol[m].sum() > 0:
                shape = np.where(out["ron"][m] > 0, out["ron"][m], 1.0)
                out["ron"][m] = shape * ron[j] / (np.sum(vol[m] * shape) / vol[m].sum())
    out["visc50"] = cor.visc50_estimate(tb, out["sg"])
    md = {"method": "cut_table", **(meta or {})}
    return Assay(name, pl.DataFrame(out), md)
