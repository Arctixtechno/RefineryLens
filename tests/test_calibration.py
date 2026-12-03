from refinerylens.model.calibration import EIA_US_YIELDS_PCT, archetype_yields, system_yields


def test_system_yields_near_eia():
    df = system_yields()
    diffs = dict(zip(df["product"], df["diff_pp"], strict=True))
    assert set(diffs) == set(EIA_US_YIELDS_PCT)
    for product in ("gasoline", "distillate", "jet"):
        assert abs(diffs[product]) <= 6.0, (product, diffs[product])


def test_conversion_ordering():
    y = {r["archetype"]: r for r in archetype_yields().iter_rows(named=True)}
    assert y["fcc_coker"]["residual_fuel"] < y["fcc"]["residual_fuel"]
    assert y["fcc"]["residual_fuel"] < y["hydroskimming"]["residual_fuel"]
    assert y["hydrocracking"]["jet"] + y["hydrocracking"]["distillate"] > (
        y["fcc"]["jet"] + y["fcc"]["distillate"]
    )
