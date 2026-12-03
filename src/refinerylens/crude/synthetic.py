"""Synthetic assays.

Two estimators:

``generate_assay`` (correlation method)
    Builds a full pseudo-component assay from API gravity and sulfur alone, using
    a Weibull-shaped TBP curve whose 50% point falls as API rises, a constant Watson
    K solved so the whole crude matches the given API, and distribution shapes that
    put sulfur, nitrogen, metals, CCR and acids where they are found in real crudes
    (sulfur and nitrogen rise with boiling point; metals and CCR sit in the vacuum
    residue; naphthenic acids peak in the diesel/VGO range).

``estimate_from_library`` (regression method)
    Regresses standard-cut yields, densities and sulfur distribution on API and
    sulfur across an assay library, then rebuilds a full assay from the predicted
    cut table. With real publisher assays loaded this is the spec's
    "synthetic assay by regression on the library".

Both are approximations for grades with no published assay. Label results built on
them as indicative.
"""

from __future__ import annotations

import numpy as np
import polars as pl

from refinerylens.crude import correlations as cor
from refinerylens.crude.assay import DEFAULT_EDGES, STANDARD_CUTS, Assay

LPG_SG = 0.56
LPG_RON = 95.0
WEIBULL_BETA = 1.6
T0_C = -40.0


def _tbp_vols(edges: np.ndarray, t50: float) -> np.ndarray:
    eta = (t50 - T0_C) / np.log(2.0) ** (1.0 / WEIBULL_BETA)
    x = np.clip(edges - T0_C, 0.0, None)
    cum = 1.0 - np.exp(-((x / eta) ** WEIBULL_BETA))
    cum[0] = 0.0
    cum[-1] = 1.0  # the last slice holds the whole tail
    return np.diff(cum)


def _distribute(target: float, mass: np.ndarray, shape: np.ndarray) -> np.ndarray:
    """Scale ``shape`` so the mass-weighted average equals ``target``."""
    denom = float(np.sum(mass * shape))
    if target <= 0 or denom <= 0:
        return np.zeros_like(shape)
    return shape * target * float(mass.sum()) / denom


def default_t50(api: float) -> float:
    """TBP 50 vol% point (degC) typical of a crude of this API gravity."""
    return float(np.clip(580.0 - 7.5 * api, 200.0, 620.0))


def default_ccr(api: float) -> float:
    return float(max(0.1, 0.47 * (45.0 - api) - 0.5))


def default_nive(api: float, sulfur_wt: float) -> float:
    return float(2.0 * np.exp(0.17 * (40.0 - api)) * (1.0 + sulfur_wt))


def default_nitrogen(api: float) -> float:
    return float(max(100.0, 800.0 + 120.0 * (40.0 - api)))


def generate_assay(
    api: float,
    sulfur_wt: float,
    name: str = "Synthetic crude",
    *,
    tan: float = 0.1,
    kw: float | None = None,
    ccr_wt: float | None = None,
    nive_ppm: float | None = None,
    nitrogen_ppm: float | None = None,
    pour_c: float | None = None,
    edges: np.ndarray = DEFAULT_EDGES,
    meta: dict | None = None,
) -> Assay:
    """Full pseudo-component assay from API and sulfur (plus optional extras).

    If ``kw`` (Watson K) is given, the distillation curve is shifted so the crude
    still matches ``api``: a waxy, paraffinic crude (high Kw) of a given API boils
    heavier than a naphthenic one.
    """
    edges = np.asarray(edges, dtype=float)
    target_sg = float(cor.api_to_sg(api))
    tb = 0.5 * (edges[:-1] + edges[1:])
    tb[-1] = edges[-2] + 50.0  # representative boiling point of the tail
    is_lpg = edges[1:] <= 20.0 + 1e-9

    def build(t50: float, k: float) -> tuple[np.ndarray, np.ndarray]:
        vol = _tbp_vols(edges, t50)
        sg = np.where(is_lpg, LPG_SG, cor.sg_from_watson_k(tb, k))
        return vol, sg

    def solve_k(t50: float) -> float:
        lo, hi = 9.0, 14.5
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            vol, sg = build(t50, mid)
            if np.sum(vol * sg) > target_sg:
                lo = mid  # too dense -> raise K
            else:
                hi = mid
        return 0.5 * (lo + hi)

    if kw is None:
        t50 = default_t50(api)
        kw = solve_k(t50)
    else:
        lo, hi = 150.0, 700.0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            vol, sg = build(mid, kw)
            if np.sum(vol * sg) > target_sg:
                hi = mid  # too dense -> lighter curve
            else:
                lo = mid
        t50 = 0.5 * (lo + hi)

    vol, sg = build(t50, kw)
    mass = vol * sg
    tk = tb + 273.15

    s_shape = np.where(is_lpg, 0.0, (tk / 700.0) ** 4)
    n_shape = np.where(tb > 150.0, (tk / 700.0) ** 7, 0.0)
    m_shape = np.clip((tb - 450.0) / 200.0, 0.0, None) ** 2.5
    c_shape = np.clip((tb - 380.0) / 200.0, 0.0, None) ** 2
    a_shape = np.where(tb > 100.0, np.exp(-(((tb - 380.0) / 150.0) ** 2)), 0.0)

    ron = np.where(is_lpg, LPG_RON, np.where(tb < 220.0, cor.ron_estimate(tb, kw), 0.0))
    n2a = np.where(tb < 220.0, cor.n2a_estimate(kw), 0.0)

    pc = pl.DataFrame(
        {
            "t_lo": edges[:-1],
            "t_hi": edges[1:],
            "vol": vol,
            "sg": sg,
            "ron": ron,
            "n2a": n2a,
            "sulfur_wt": _distribute(sulfur_wt, mass, s_shape),
            "nitrogen_ppm": _distribute(
                nitrogen_ppm if nitrogen_ppm is not None else default_nitrogen(api), mass, n_shape
            ),
            "tan": _distribute(tan, mass, a_shape),
            "nive_ppm": _distribute(
                nive_ppm if nive_ppm is not None else default_nive(api, sulfur_wt), mass, m_shape
            ),
            "ccr_wt": _distribute(
                ccr_wt if ccr_wt is not None else default_ccr(api), mass, c_shape
            ),
            "visc50": cor.visc50_estimate(tb, sg),
        }
    )
    md = {"method": "correlation", "kw": round(float(kw), 3), "tbp_t50_c": round(t50, 1)}
    if pour_c is not None:
        md["pour_c"] = pour_c
    md.update(meta or {})
    return Assay(name, pc, md)


def synthetic_assay(
    api: float,
    sulfur_wt: float,
    name: str = "New grade",
    tan: float | None = None,
    pour_c: float | None = None,
    library: dict[str, Assay] | None = None,
    **kwargs,
) -> Assay:
    """Synthetic assay for a new grade.

    With a ``library`` of at least five assays, uses the regression method blended
    with the correlation method's detail; otherwise the correlation method alone.
    """
    meta = {"illustrative": True, "synthetic": True, "origin": kwargs.pop("origin", "unknown")}
    if library is not None and len(library) >= 5:
        return estimate_from_library(
            library, api, sulfur_wt, name=name, tan=tan or 0.1, pour_c=pour_c, meta=meta
        )
    return generate_assay(
        api,
        sulfur_wt,
        name,
        tan=tan if tan is not None else 0.1,
        pour_c=pour_c,
        meta=meta,
        **kwargs,
    )


def estimate_from_library(
    library: dict[str, Assay],
    api: float,
    sulfur_wt: float,
    name: str = "New grade",
    *,
    tan: float = 0.1,
    pour_c: float | None = None,
    meta: dict | None = None,
) -> Assay:
    """Regression of standard-cut yields, SG and sulfur shares on [1, API, S]."""
    from refinerylens.crude.io import assay_from_cut_table

    assays = list(library.values())
    x = np.array([[1.0, a.api, a.sulfur_wt] for a in assays])
    tables = [a.cuts() for a in assays]
    n_cuts = len(STANDARD_CUTS)
    y_vol = np.array([t["vol_frac"].to_numpy() for t in tables])
    y_sg = np.array([t["sg"].to_numpy() for t in tables])
    y_srel = np.array(
        [
            t["sulfur_wt"].to_numpy() / max(a.sulfur_wt, 1e-6)
            for t, a in zip(tables, assays, strict=True)
        ]
    )
    y_vol, y_sg, y_srel = (np.nan_to_num(y, nan=0.0) for y in (y_vol, y_sg, y_srel))
    ridge = 1e-6 * np.eye(3)

    def fit(y: np.ndarray) -> np.ndarray:
        beta = np.linalg.solve(x.T @ x + ridge, x.T @ y)
        return np.array([1.0, api, sulfur_wt]) @ beta

    vol = np.clip(fit(y_vol), 1e-4, None)
    vol = vol / vol.sum()
    sg = np.clip(fit(y_sg), 0.45, 1.2)
    srel = np.clip(fit(y_srel), 0.0, None)
    # rescale sulfur so the crude total matches exactly
    mass = vol * sg
    s_cut = srel * sulfur_wt
    s_cut *= sulfur_wt * mass.sum() / max(np.sum(mass * s_cut), 1e-12)
    # rescale SG so the crude API matches exactly
    sg *= cor.api_to_sg(api) / np.sum(vol * sg)
    cuts = pl.DataFrame(
        {
            "cut": [c.name for c in STANDARD_CUTS],
            "tbp_start_c": [c.t_lo for c in STANDARD_CUTS],
            "tbp_end_c": [c.t_hi for c in STANDARD_CUTS],
            "yield_vol": 100.0 * vol,
            "density": sg,
            "sulfur_wt": s_cut,
        }
    )
    assert len(cuts) == n_cuts
    md = {"method": "library_regression", "library_size": len(assays), **(meta or {})}
    if pour_c is not None:
        md["pour_c"] = pour_c
    return assay_from_cut_table(cuts, name, md, tan=tan)
