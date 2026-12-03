import numpy as np
import polars as pl
import pytest

from refinerylens.crude.assay import STANDARD_CUT_NAMES
from refinerylens.crude.blend import blend
from refinerylens.crude.correlations import api_to_sg, sg_to_api
from refinerylens.crude.io import assay_from_cut_table
from refinerylens.crude.library import load_crudes
from refinerylens.crude.synthetic import estimate_from_library, generate_assay, synthetic_assay

CRUDES = load_crudes()


@pytest.mark.parametrize("name", list(CRUDES))
def test_library_cut_yields_sum_to_one(name):
    cuts = CRUDES[name].cuts()
    assert cuts["cut"].to_list() == list(STANDARD_CUT_NAMES)
    assert cuts["vol_frac"].sum() == pytest.approx(1.0, abs=1e-9)
    assert cuts["wt_frac"].sum() == pytest.approx(1.0, abs=1e-9)


@pytest.mark.parametrize("api,s", [(45, 0.1), (40, 0.4), (30, 2.0), (21, 3.5), (15, 4.5)])
def test_generate_matches_api_and_sulfur(api, s):
    a = generate_assay(api, s)
    assert a.api == pytest.approx(api, abs=0.05)
    assert a.sulfur_wt == pytest.approx(s, rel=1e-6)


def test_heavier_crude_has_more_residue_and_ccr():
    light, heavy = generate_assay(42, 0.3), generate_assay(20, 3.5)
    lc, hc = light.cuts(), heavy.cuts()
    assert hc["vol_frac"][-1] > 2 * lc["vol_frac"][-1]
    assert heavy.whole_crude()["ccr_wt"] > light.whole_crude()["ccr_wt"]


def test_sulfur_rises_with_boiling_point():
    s = CRUDES["Mars"].cuts()["sulfur_wt"].to_numpy()[1:]
    assert np.all(np.diff(s) > 0)


def test_recut_moves_yield_between_neighbours_only():
    a = CRUDES["Arab Light"]
    base = a.cuts()
    wide = a.recut({"kerosene": 260.0})
    assert wide["vol_frac"].sum() == pytest.approx(1.0)
    kero = base["cut"].to_list().index("kerosene")
    assert wide["vol_frac"][kero] > base["vol_frac"][kero]
    assert wide["vol_frac"][kero + 1] < base["vol_frac"][kero + 1]
    moved = wide["vol_frac"][kero] - base["vol_frac"][kero]
    assert base["vol_frac"][kero + 1] - wide["vol_frac"][kero + 1] == pytest.approx(moved)
    # other cuts untouched
    for i in (0, 1, 2, 5, 6, 7):
        assert wide["vol_frac"][i] == pytest.approx(base["vol_frac"][i])


def test_recut_rejects_bad_points():
    with pytest.raises(ValueError):
        CRUDES["Brent"].recut({"kerosene": 100.0})
    with pytest.raises(KeyError):
        CRUDES["Brent"].recut({"gasoline": 100.0})


def test_cut_off_grid_interpolates():
    a = CRUDES["Brent"]
    whole = a.cut(-1e9, 1e9)["vol_frac"]
    parts = a.cut(-1e9, 233.3)["vol_frac"] + a.cut(233.3, 1e9)["vol_frac"]
    assert whole == pytest.approx(parts)


def test_blend_conserves_mass_props():
    a, b = CRUDES["WTI Cushing"], CRUDES["Maya"]
    mix = blend([a, b], [0.5, 0.5])
    assert mix.sg == pytest.approx(0.5 * a.sg + 0.5 * b.sg)
    expected_s = (a.sg * a.sulfur_wt + b.sg * b.sulfur_wt) / (a.sg + b.sg)
    assert mix.sulfur_wt == pytest.approx(expected_s)
    # cut yields blend linearly by volume
    ya, yb, ym = (x.cuts()["vol_frac"].to_numpy() for x in (a, b, mix))
    assert np.allclose(ym, 0.5 * ya + 0.5 * yb)


def test_blend_weight_basis():
    a, b = CRUDES["WTI Cushing"], CRUDES["Maya"]
    mix = blend([a, b], [0.5, 0.5], basis="wt")
    # equal mass -> mass-avg sulfur is the simple mean
    assert mix.sulfur_wt == pytest.approx(0.5 * (a.sulfur_wt + b.sulfur_wt))


def test_blend_pour_point_index():
    a = generate_assay(30, 1.0, "A", pour_c=-20.0)
    b = generate_assay(30, 1.0, "B", pour_c=30.0)
    mix = blend([a, b], [0.5, 0.5])
    # index blending is pulled towards the waxier crude
    assert mix.meta["pour_c"] > 5.0


def test_cut_table_round_trip():
    src = CRUDES["Arab Light"].cuts()
    table = pl.DataFrame(
        {
            "cut": src["cut"],
            "tbp_start_c": src["t_lo"],
            "tbp_end_c": src["t_hi"],
            "yield_vol": 100 * src["vol_frac"],
            "density": src["sg"] * 1000.0,  # kg/m3 accepted
            "sulfur_wt": src["sulfur_wt"],
            "ccr_wt": src["ccr_wt"],
        }
    )
    rebuilt = assay_from_cut_table(table, "AL rebuilt")
    out = rebuilt.cuts()
    assert np.allclose(out["vol_frac"], src["vol_frac"], atol=1e-6)
    assert np.allclose(out["sg"], src["sg"], atol=1e-6)
    assert np.allclose(out["sulfur_wt"], src["sulfur_wt"], rtol=1e-6, atol=1e-9)
    assert rebuilt.api == pytest.approx(CRUDES["Arab Light"].api, abs=0.01)


def test_library_regression_estimator():
    est = estimate_from_library(CRUDES, 31.0, 1.5, "Test grade")
    assert est.api == pytest.approx(31.0, abs=0.05)
    assert est.sulfur_wt == pytest.approx(1.5, rel=1e-3)
    assert est.cuts()["vol_frac"].sum() == pytest.approx(1.0)


def test_synthetic_assay_flags_illustrative():
    a = synthetic_assay(35, 0.8, "New")
    assert a.meta["synthetic"] and a.meta["illustrative"]


def test_api_sg_roundtrip():
    assert sg_to_api(api_to_sg(31.4)) == pytest.approx(31.4)


def test_cut_table_missing_gas_density_is_filled():
    src = CRUDES["Mars"].cuts()
    dens = src["sg"].to_list()
    dens[0] = None
    table = pl.DataFrame(
        {
            "cut": src["cut"],
            "tbp_start_c": [None, *src["t_lo"].to_list()[1:]],
            "tbp_end_c": [*src["t_hi"].to_list()[:-1], None],
            "yield_vol": 100 * src["vol_frac"],
            "yield_wt": 100 * src["wt_frac"],
            "density": dens,
            "sulfur_wt": src["sulfur_wt"],
        }
    )
    a = assay_from_cut_table(table, "Mars no gas density")
    assert np.isfinite(a.api) and np.isfinite(a.sulfur_wt)
    assert a.api == pytest.approx(CRUDES["Mars"].api, abs=0.05)


def test_cut_table_missing_heavy_density_raises():
    src = CRUDES["Mars"].cuts()
    dens = src["sg"].to_list()
    dens[-1] = None
    table = pl.DataFrame(
        {
            "cut": src["cut"],
            "tbp_start_c": src["t_lo"],
            "tbp_end_c": src["t_hi"],
            "yield_vol": 100 * src["vol_frac"],
            "density": dens,
        }
    )
    with pytest.raises(ValueError, match="no density"):
        assay_from_cut_table(table, "bad")
