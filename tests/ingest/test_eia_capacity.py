import pytest

from refinerylens.ingest.eia_capacity import (
    _fallback_classify,
    map_unit,
    parse_capacity_file,
    units_wide,
)


def test_long_layout_refineries(capacity_xlsx):
    refs, units = parse_capacity_file(capacity_xlsx)
    assert refs.height == 4
    assert set(refs["year"]) == {2026}
    g = refs.filter(refs["site"] == "Port Example").row(0, named=True)
    assert g["refinery_id"] == "gulfco-refining-lp-port-example-texas"
    assert g["cdu_bpcd"] == 310000  # operating + idle
    assert g["cdu_operating_bpcd"] == 300000
    assert g["cdu_idle_bpcd"] == 10000
    assert g["padd"] == 3
    assert g["refining_district"] == "Texas Gulf Coast"


def test_long_layout_units(capacity_xlsx):
    _, units = parse_capacity_file(capacity_xlsx)
    w = units_wide(units)
    g = w.filter(w["refinery_id"].str.contains("gulfco")).row(0, named=True)
    # b/cd preferred for CDU; downstream b/sd converted with 0.95.
    assert g["cdu"] == 310000
    assert g["fcc"] == pytest.approx(95000)
    assert g["fcc_recycle"] == pytest.approx(4750)
    assert g["coker"] == pytest.approx(76000)
    assert g["diesel_ht"] == pytest.approx(70000 * 0.95)  # diesel + other distillate
    assert g["nht"] == pytest.approx(45000 * 0.95)
    assert g["hydrogen"] == 90
    assert g["sulfur"] == 900
    uoms = dict(
        units.filter(units["refinery_id"].str.contains("gulfco"))
        .select("unit", "capacity_uom")
        .iter_rows()
    )
    assert uoms["hydrogen"] == "MMcfd" and uoms["sulfur"] == "short tons/d"
    assert uoms["fcc"] == "b/cd"
    # A refinery without a unit has no row (the model treats that as zero).
    skim = units.filter(units["refinery_id"].str.contains("skim"))
    assert set(skim["unit"]) == {"cdu", "reformer", "nht"}


def test_archetypes(capacity_xlsx):
    refs, _ = parse_capacity_file(capacity_xlsx)
    arch = dict(refs.select("company", "archetype").iter_rows())
    assert arch["Gulfco Refining LP"] == "fcc_coker"
    assert arch["Skim Energy Inc"] == "hydroskimming"
    assert arch["North Topping Co"] == "topping"
    assert arch["West Coast Refining LLC"] == "hydrocracking"


def test_wide_layout(capacity_wide_csv):
    refs, units = parse_capacity_file(capacity_wide_csv, year=2025)
    assert refs.height == 2
    w = units_wide(units)
    hunt = w.filter(w["refinery_id"].str.contains("hunt")).row(0, named=True)
    assert hunt["cdu"] == 50000
    assert hunt["vdu"] == pytest.approx(23750)
    assert hunt["coker"] == pytest.approx(38000)
    assert hunt["reformer"] == pytest.approx(18050)


@pytest.mark.parametrize(
    "label,unit",
    [
        ("Atmospheric Crude Distillation Capacity", "cdu"),
        ("Thermal Cracking, Fluid Coking", "coker"),
        ("Thermal Cracking, Visbreaking", "visbreaker"),
        ("Catalytic Hydrocracking, Residual", "hydrocracker"),
        ("Desulfurization, Naphtha/Reformer Feed", "nht"),
        ("Desulfurization, Gasoline", "gasoline_ht"),
        ("Desulfurization, Residual", "resid_ht"),
        ("Desulfurization, Heavy Gas Oil", "gasoil_ht"),
        ("Fuels Solvent Deasphalting", "sda"),
        ("Isomers (Isobutane)", "isomerization"),
        ("Marketable Petroleum Coke (short tons/day)", "coke_production"),
        ("Total", None),
    ],
)
def test_map_unit(label, unit):
    r = map_unit(label)
    assert (r.unit if r else None) == unit


def test_fallback_classify_edge_cases():
    assert _fallback_classify({}) == "topping"
    assert _fallback_classify({"cdu": 100, "coker": 30}) == "fcc_coker"
    assert _fallback_classify({"cdu": 100, "fcc": 30, "hydrocracker": 10}) == "fcc"


def test_year_inferred_from_filename(tmp_path, capacity_wide_csv):
    p = tmp_path / "refcap24.csv"
    p.write_text(capacity_wide_csv.read_text())
    refs, _ = parse_capacity_file(p)
    assert set(refs["year"]) == {2024}


def test_unrecognised_file_raises(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        parse_capacity_file(p, year=2026)
