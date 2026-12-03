import pytest

from refinerylens.crude.library import load_crudes
from refinerylens.model.prices import default_prices
from refinerylens.model.run import run_crude
from refinerylens.model.slate import crude_prices_from_diffs, incremental_values, optimise_slate
from refinerylens.refinery.library import load_refineries

C = load_crudes()
R = load_refineries()
P = default_prices()
REF = R["ill_tx_coking_a"]


def test_slate_respects_bounds_and_capacity():
    diffs = {"WTI Cushing": 0.0, "Mars": -2.5, "Maya": -8.0, "WCS": -11.0}
    bounds = {"WCS": (0, 80_000), "Maya": (20_000, 100_000)}
    res = optimise_slate(REF, C, crude_prices_from_diffs(diffs, P), P, bounds=bounds)
    rates = dict(zip(res.slate["crude"], res.slate["bpd"], strict=True))
    assert rates["WCS"] <= 80_000 + 1e-3
    assert rates["Maya"] >= 20_000 - 1e-3
    assert sum(rates.values()) <= REF.cdu_bpd + 1e-3
    assert abs(res.run.balances["mass_rel_err"]) < 0.005
    assert abs(res.run.balances["sulfur_rel_err"]) < 0.005


def test_slate_sulfur_limit_binds():
    ref = R["ill_tx_fcc_c"]  # sulfur limit 2.0 wt%
    diffs = {"WTI Cushing": 0.0, "Maya": -15.0}
    res = optimise_slate(ref, C, crude_prices_from_diffs(diffs, P), P)
    rates = dict(zip(res.slate["crude"], res.slate["bpd"], strict=True))
    s = sum(C[n].sulfur_wt * C[n].sg * r for n, r in rates.items()) / sum(
        C[n].sg * r for n, r in rates.items()
    )
    assert s <= ref.sulfur_max + 1e-6


def test_single_crude_slate_matches_single_run():
    """A one-crude slate fixed at capacity reproduces run_crude's margin."""
    from refinerylens.model.lp import solve

    a = C["Mars"]
    single = run_crude(a, REF, P)
    sol = solve([a], REF, P, crude_costs={a.name: 0.0}, fill_cdu=True)
    assert sol.objective / sol.crude_bpd == pytest.approx(single.netback_usd_bbl, abs=1e-6)


def test_incremental_values_columns():
    iv = incremental_values(
        REF,
        {"WTI Cushing": 200_000, "Mars": 200_000},
        candidates={k: C[k] for k in ("Bakken", "Maya")},
        market_prices={"Bakken": 63.0, "Maya": 54.0},
    )
    assert set(iv["crude"]) == {"Bakken", "Maya"}
    assert "advantage_usd_bbl" in iv.columns
