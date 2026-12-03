"""Petroleum property correlations.

Exact relations (API, Watson K, ASTM D976 cetane index, Refutas VBN) are standard.
Smoke, freeze and cloud point, RON and N+2A use simple linear correlations in
mid-boiling point and Watson K, chosen to give typical values for US crudes. They are
*approximate* and should be replaced by measured assay values where available.
"""

from __future__ import annotations

import numpy as np


def sg_to_api(sg: float | np.ndarray) -> float | np.ndarray:
    return 141.5 / sg - 131.5


def api_to_sg(api: float | np.ndarray) -> float | np.ndarray:
    return 141.5 / (api + 131.5)


def watson_k(tb_c: float | np.ndarray, sg: float | np.ndarray) -> float | np.ndarray:
    """Watson characterisation factor from mean boiling point (degC) and SG."""
    tb_r = (np.asarray(tb_c) + 273.15) * 1.8
    return np.cbrt(tb_r) / np.asarray(sg)


def sg_from_watson_k(tb_c: np.ndarray, kw: float) -> np.ndarray:
    return np.cbrt((np.asarray(tb_c) + 273.15) * 1.8) / kw


def cetane_index_d976(sg: float, mid_bp_c: float) -> float:
    """Two-variable cetane index, ASTM D976 (density g/mL at 15 degC, 50% point degC)."""
    d = sg * 0.999
    b = max(mid_bp_c, 1.0)
    return 454.74 - 1641.416 * d + 774.74 * d * d - 0.554 * b + 97.803 * np.log10(b) ** 2


def smoke_point(mid_bp_c: float, kw: float) -> float:
    """Approximate smoke point (mm). Paraffinic (high Kw) kerosene smokes less."""
    return float(np.clip(24.0 + 12.0 * (kw - 11.8) - 0.04 * (mid_bp_c - 200.0), 5.0, 45.0))


def freeze_point(mid_bp_c: float, kw: float) -> float:
    """Approximate freeze point (degC); rises with boiling point and waxiness."""
    return -47.0 + 0.30 * (mid_bp_c - 200.0) + 8.0 * (kw - 11.8)


def cloud_point(mid_bp_c: float, kw: float) -> float:
    """Approximate cloud point (degC) for middle distillates."""
    return -12.0 + 0.25 * (mid_bp_c - 290.0) + 10.0 * (kw - 11.8)


def ron_estimate(tb_c: np.ndarray, kw: float | np.ndarray) -> np.ndarray:
    """Approximate clear RON of straight-run naphtha slices."""
    return np.clip(
        78.0 - 0.30 * (np.asarray(tb_c) - 40.0) - 25.0 * (np.asarray(kw) - 12.0), 20.0, 95.0
    )


def n2a_estimate(kw: float | np.ndarray) -> np.ndarray:
    """Approximate naphthenes + 2 x aromatics (vol%) of naphtha from Watson K."""
    return np.clip(60.0 - 35.0 * (np.asarray(kw) - 11.8), 15.0, 90.0)


def visc50_estimate(tb_c: np.ndarray, sg: np.ndarray) -> np.ndarray:
    """Approximate kinematic viscosity at 50 degC (cSt) of narrow slices."""
    tb = np.asarray(tb_c, dtype=float)
    log_v = -1.25 + 0.0057 * tb + 2.0 * (np.asarray(sg) - 0.85)
    log_v += 3e-5 * np.clip(tb - 400.0, 0.0, None) ** 2
    return np.clip(10.0**log_v, 0.3, 1e7)


# ------------------------------------------------------------ blending indices
def vbn(visc_cst: float | np.ndarray) -> np.ndarray:
    """Refutas viscosity blending number (blend linearly by mass)."""
    v = np.maximum(np.asarray(visc_cst, dtype=float), 0.21)
    return 14.534 * np.log(np.log(v + 0.8)) + 10.975


def vbn_to_visc(vbn_value: float | np.ndarray) -> np.ndarray:
    return np.exp(np.exp((np.asarray(vbn_value) - 10.975) / 14.534)) - 0.8


def pour_index(pour_c: float | np.ndarray) -> np.ndarray:
    """Pour/cloud/freeze point blending index (blend by volume). Exponent 1/0.08."""
    t_r = (np.asarray(pour_c, dtype=float) + 273.15) * 1.8
    return (t_r / 1000.0) ** 12.5


def pour_from_index(idx: float | np.ndarray) -> np.ndarray:
    return np.asarray(idx) ** (1 / 12.5) * 1000.0 / 1.8 - 273.15


def rvp_index(rvp_psi: float | np.ndarray) -> np.ndarray:
    """Reid vapour pressure blending index (blend by volume)."""
    return np.asarray(rvp_psi, dtype=float) ** 1.25


def rvp_from_index(idx: float | np.ndarray) -> np.ndarray:
    return np.asarray(idx) ** (1 / 1.25)
