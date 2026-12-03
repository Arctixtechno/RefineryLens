import math

import polars as pl
import pytest

from refinerylens.ingest import assays
from refinerylens.ingest.assays.base import (
    parse_cut_header,
    select_partition,
    std_cut_for,
)
from refinerylens.store.schema import ASSAY_CUT_COLUMNS, STANDARD_CUTS


def test_equinor(equinor_xlsx):
    assert assays.detect_publisher(equinor_xlsx) == "equinor"
    p = assays.load(equinor_xlsx)
    a = p.assay
    assert a["assay_id"] == "equinor-testcrude2025"
    assert a["name"] == "Testcrude Light"
    assert a["origin_country"] == "Norway"
    assert a["ref_date"] == "2025-03-01"
    assert a["sulfur_wt"] == pytest.approx(0.30)
    assert a["api"] == pytest.approx(141.5 / 0.835 - 131.5)
    assert a["ni_ppm"] == 4.0 and a["ccr_wt"] == 2.5
    # Overlapping residues (350+, 370+) are dropped from the partition.
    assert p.all_cuts.height == 14
    assert p.cuts.height == 12
    assert p.cuts["yield_wt"].sum() == pytest.approx(100.0)
    assert a["yield_closure_wt"] == pytest.approx(100.0)
    assert list(p.cuts.columns) == list(ASSAY_CUT_COLUMNS)
    first, last = p.cuts.row(0, named=True), p.cuts.row(-1, named=True)
    assert first["tbp_start_c"] is None and first["tbp_end_c"] == 20.0
    assert last["cut"] == "550+" and last["tbp_end_c"] is None
    assert last["std_cut"] == "vacuum_residue"
    kero = p.cuts.filter(pl.col("cut") == "200-250").row(0, named=True)
    assert kero["smoke_point_mm"] == 24 and kero["freeze_point_c"] == -52
    assert kero["std_cut"] == "kerosene"
    vr = p.cuts.filter(pl.col("cut") == "550+").row(0, named=True)
    assert vr["v_ppm"] == 33.0 and vr["nitrogen_ppm"] == 3000 and vr["ccr_wt"] == 14.0
    assert p.cuts.filter(pl.col("cut") == "65-100")["ron"][0] == 65


def test_equinor_tbp(equinor_xlsx):
    tbp = assays.load(equinor_xlsx).tbp
    assert tbp["temp_c"].to_list() == [20, 65, 100, 150, 200, 250, 300, 350, 370, 450, 550]
    assert tbp["pct_off_wt"][-1] == pytest.approx(82.0)
    assert tbp["pct_off_vol"].is_sorted()


def test_bp(bp_xlsx):
    assert assays.detect_publisher(bp_xlsx) == "bp"
    p = assays.load(bp_xlsx)
    assert p.assay["assay_id"] == "bp-exbl24"
    assert p.assay["name"] == "Example Blend"
    assert p.assay["origin_country"] == "Brazil"
    assert p.assay["api"] == 29.5 and p.assay["tan"] == 0.9
    assert p.cuts.height == 8
    assert p.cuts["yield_wt"].sum() == pytest.approx(100.0)
    assert p.cuts["cut"].to_list() == [
        "ibp-20",
        "20-95",
        "95-175",
        "175-235",
        "235-350",
        "350-370",
        "370-550",
        "550+",
    ]
    vr = p.cuts.row(-1, named=True)
    assert vr["ccr_wt"] == 25.0 and vr["density"] == pytest.approx(141.5 / (9 + 131.5))


def test_exxon_fahrenheit(exxon_xlsx):
    assert assays.detect_publisher(exxon_xlsx) == "exxonmobil"
    p = assays.load(exxon_xlsx)
    a = p.assay
    assert a["source"] == "exxonmobil" and a["name"] == "Sample Heavy"
    assert a["pour_point_c"] == pytest.approx(-20.0)
    assert a["sulfur_wt"] == 3.2
    c = p.cuts
    assert c.height == 7
    assert c["tbp_end_c"].to_list()[:-1] == pytest.approx(
        [
            20.0,
            (165 - 32) / 1.8,
            (330 - 32) / 1.8,
            (480 - 32) / 1.8,
            (650 - 32) / 1.8,
            (1000 - 32) / 1.8,
        ]
    )
    kero = c.filter(pl.col("std_cut") == "kerosene").row(0, named=True)
    assert kero["freeze_point_c"] == pytest.approx(-50.0)
    assert c.row(-1, named=True)["std_cut"] == "vacuum_residue"
    assert set(c["std_cut"]) <= set(STANDARD_CUTS)


def test_load_dir_and_write(assay_dir):
    from refinerylens.store.db import connect

    parsed, errors = assays.load_dir(assay_dir)
    assert len(parsed) == 3 and len(errors) == 1 and "broken.xlsx" in errors[0]
    con = connect(":memory:")
    assays.write(con, parsed)
    assays.write(con, parsed)  # idempotent
    assert con.execute("SELECT count(*) FROM assays").fetchall()[0][0] == 3
    assert con.execute("SELECT count(*) FROM assay_cuts").fetchall()[0][0] == 12 + 8 + 7
    sums = con.execute("SELECT assay_id, sum(yield_wt) FROM assay_cuts GROUP BY 1").fetchall()
    assert all(abs(s - 100) < 1e-6 for _, s in sums)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("65-100", (65.0, 100.0)),
        ("IBP - C5", (None, 20.0)),
        ("C5-65 °C", (20.0, 65.0)),
        ("370+", (370.0, None)),
        ("> 550", (550.0, None)),
        ("Vacuum Residue 1000F+", (pytest.approx(537.78, abs=0.01), None)),
        ("Butane and Lighter", (None, 20.0)),
        ("Whole crude", None),
        ("Notes", None),
    ],
)
def test_parse_cut_header(text, expected):
    assert parse_cut_header(text, "C") == expected


def test_partition_prefers_finest_chain():
    rows = [
        ("ibp-150", None, 150.0, 20.0),
        ("ibp-80", None, 80.0, 10.0),
        ("80-150", 80.0, 150.0, 10.0),
        ("150+", 150.0, None, 80.0),
        ("150-350", 150.0, 350.0, 40.0),
        ("350+", 350.0, None, 40.0),
    ]
    df = pl.DataFrame(
        [dict(cut=c, tbp_start_c=s, tbp_end_c=e, yield_wt=y) for c, s, e, y in rows],
        schema={
            "cut": pl.String,
            "tbp_start_c": pl.Float64,
            "tbp_end_c": pl.Float64,
            "yield_wt": pl.Float64,
        },
    )
    assert select_partition(df)["cut"].to_list() == ["ibp-80", "80-150", "150-350", "350+"]


def test_std_cut_for():
    assert std_cut_for(None, 20) == "lpg"
    assert std_cut_for(370, 550) == "vgo"
    assert std_cut_for(550, None) == "vacuum_residue"


def test_no_table_raises(tmp_path):
    p = tmp_path / "empty.csv"
    p.write_text("hello,world\n")
    with pytest.raises(ValueError):
        assays.load(p, "other")


@pytest.mark.parametrize("fixture", ["equinor_xlsx", "bp_xlsx", "exxon_xlsx"])
def test_cuts_feed_core_assay_builder(fixture, request):
    """Parsed cut tables must be accepted by the core crude module unchanged."""
    io = pytest.importorskip("refinerylens.crude.io")
    p = assays.load(request.getfixturevalue(fixture))
    a = io.assay_from_cut_table(p.cuts, p.assay["name"], meta=p.assay)
    # Gas cuts without a published density must not turn the whole assay into NaN.
    # (Fixture numbers are invented, so only finiteness and plausibility are checked.)
    assert math.isfinite(a.api) and 10 < a.api < 60
    assert math.isfinite(a.sulfur_wt) and a.sulfur_wt > 0
