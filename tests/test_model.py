import math

import pytest

from refinerylens.crude.library import load_crudes
from refinerylens.crude.synthetic import generate_assay
from refinerylens.model.prices import default_prices
from refinerylens.model.ranking import best_crudes, best_homes, value_matrix
from refinerylens.model.run import run_crude
from refinerylens.refinery.archetypes import ARCHETYPES, archetype_refineries, classify
from refinerylens.refinery.library import load_refineries

CRUDES = load_crudes()
ARCH = archetype_refineries()
PRICES = default_prices()


@pytest.mark.parametrize("crude", list(CRUDES))
@pytest.mark.parametrize("rid", list(ARCH))
def test_balances_close_on_every_solve(crude, rid):
    r = run_crude(CRUDES[crude], ARCH[rid], PRICES, enforce_limits=False)
    assert r.feasible, r.reason_infeasible
    b = r.balances
    assert abs(b["mass_rel_err"]) < 0.005
    assert abs(b["sulfur_rel_err"]) < 0.005
    assert abs(b["h2_rel_err"]) < 0.005
    assert math.isfinite(r.netback_usd_bbl)


@pytest.mark.parametrize("rid", list(ARCH))
def test_units_within_capacity(rid):
    r = run_crude(CRUDES["Mars"], ARCH[rid], PRICES, enforce_limits=False)
    for row in r.units.iter_rows(named=True):
        assert row["feed_bpd"] <= row["capacity"] * (1 + 1e-6) + 1e-6, row


def test_product_specs_met():
    from refinerylens.model.lp import solve
    from refinerylens.model.pools import POOLS

    sol = solve(CRUDES["Arab Medium"], ARCH["archetype_fcc_coker"], PRICES)
    net = sol.network
    for pname, pool in POOLS.items():
        arcs = [(s, f) for (s, d), f in sol.flows.items() if d == f"pool:{pname}" and f > 1e-6]
        if not arcs:
            continue
        for sp in pool.specs:
            num = den = 0.0
            for sid, f in arcs:
                st = net.streams[sid]
                w = f * (st.bbl_per_t() if sp.basis == "vol" else 1.0)
                num += w * sp.transform(st.p(sp.prop))
                den += w
            val, lim = num / den, sp.transform(sp.limit)
            if sp.sense == ">=":
                assert val >= lim - 1e-6 * abs(lim), (pname, sp.label)
            else:
                assert val <= lim + 1e-6 * abs(lim), (pname, sp.label)


def test_deep_conversion_values_heavy_sour_best():
    """Directional sanity: heavy sour crude loses least at a coking refinery."""
    m = value_matrix({k: CRUDES[k] for k in ("WTI Cushing", "Maya")}, ARCH, PRICES)
    maya = {
        r["archetype"]: r["value_vs_benchmark_usd_bbl"]
        for r in m.filter(m["crude"] == "Maya").iter_rows(named=True)
    }
    assert maya["fcc_coker"] is not None
    # topping/hydroskimming exclude Maya by sulfur; among the rest the coker wins
    candidates = {k: v for k, v in maya.items() if v is not None}
    assert max(candidates, key=candidates.get) == "fcc_coker"


def test_complexity_raises_benchmark_netback():
    nb = {
        rid: run_crude(CRUDES["WTI Cushing"], r, PRICES).netback_usd_bbl for rid, r in ARCH.items()
    }
    assert nb["archetype_topping"] < nb["archetype_hydroskimming"] < nb["archetype_fcc"]
    assert nb["archetype_fcc"] < nb["archetype_fcc_coker"]


def test_tan_limit_excludes_crude():
    r = run_crude(CRUDES["Doba"], ARCH["archetype_fcc"], PRICES)
    assert not r.feasible and "TAN" in r.reason_infeasible


def test_sulfur_limit_excludes_crude():
    r = run_crude(CRUDES["Maya"], ARCH["archetype_hydroskimming"], PRICES)
    assert not r.feasible and "Sulfur" in r.reason_infeasible


def test_freight_reduces_netback_one_for_one():
    a, r = CRUDES["Liza"], ARCH["archetype_fcc"]
    base = run_crude(a, r, PRICES).netback_usd_bbl
    with_fr = run_crude(a, r, PRICES, freight_usd_per_bbl=2.5).netback_usd_bbl
    assert base - with_fr == pytest.approx(2.5)


def test_diesel_price_rise_raises_netback():
    a, r = CRUDES["WTI Cushing"], ARCH["archetype_hydrocracking"]
    base = run_crude(a, r, PRICES).netback_usd_bbl
    up = run_crude(a, r, PRICES.shocked({"ulsd": 5.0})).netback_usd_bbl
    assert up > base + 1.0  # roughly 5 x ULSD yield


def test_outage_cannot_increase_netback():
    a, r = CRUDES["Mars"], ARCH["archetype_fcc_coker"]
    base = run_crude(a, r, PRICES).netback_usd_bbl
    for unit in ("fcc", "coker", "reformer"):
        assert run_crude(a, r.without(unit), PRICES).netback_usd_bbl <= base + 1e-6


def test_synthetic_crude_runs():
    a = generate_assay(27.0, 1.2, "New grade")
    r = run_crude(a, ARCH["archetype_fcc_coker"], PRICES)
    assert r.feasible and r.balances["closes"] == 1.0


def test_rankings_shape():
    homes = best_homes("Mars")
    assert homes["rank"].drop_nulls().to_list() == list(range(1, homes["rank"].count() + 1))
    vals = homes["value_vs_benchmark_usd_bbl"].drop_nulls().to_list()
    assert vals == sorted(vals, reverse=True)
    crudes = best_crudes("ill_tx_coking_a")
    assert crudes.height == len(CRUDES)


def test_classify_archetypes():
    for name, tpl in ARCHETYPES.items():
        units = {k: v * 1000 for k, v in tpl["units"].items()}
        assert classify(units) == name
    assert classify({"cdu": 100, "fcc": 30, "coker": 20, "hydrocracker": 10}) == "fcc_coker"


def test_illustrative_refineries_map_to_own_archetype():
    for r in load_refineries().values():
        assert classify(r.units) == r.archetype


def test_price_scenario_diesel_crack():
    from refinerylens.model.scenarios import price_scenario

    crudes = {k: CRUDES[k] for k in ("WTI Cushing", "Eagle Ford Light", "Mars")}
    df = price_scenario({"ulsd": 5.0}, crudes=crudes, refineries=ARCH)
    assert df.height == len(crudes) * len(ARCH)
    bench = df.filter(df["crude"] == "WTI Cushing")
    assert all(abs(v) < 1e-6 for v in bench["delta"].to_list())
    deltas = df["netback_delta"].drop_nulls().to_list()
    assert all(v >= -1e-6 for v in deltas)  # topping makes no ULSD, so no gain there
    assert sum(v > 0.5 for v in deltas) >= len(crudes) * 3


def test_unit_outage_hits_netback():
    from refinerylens.model.scenarios import unit_outage

    df = unit_outage("ill_tx_coking_a", "coker", crudes={k: CRUDES[k] for k in ("Maya", "LLS")})
    maya = df.filter(df["crude"] == "Maya").row(0, named=True)
    lls = df.filter(df["crude"] == "LLS").row(0, named=True)
    assert maya["netback_delta"] < lls["netback_delta"] <= 1e-6


def test_shadow_prices_table():
    from refinerylens.model.scenarios import shadow_prices

    df = shadow_prices("archetype_fcc_coker", "Maya")
    assert {"unit", "shadow_usd_per_unit", "usd_m_per_year_per_1000"} <= set(df.columns)
    assert df["shadow_usd_per_unit"].min() >= -1e-6


def test_new_grade_estimator():
    from refinerylens.model.scenarios import new_grade

    assay, homes = new_grade(32.0, 0.15, "Test waxy", pour_c=40.0)
    assert assay.meta["synthetic"]
    assert homes["rank"].max() >= 1
