from datetime import date

import pytest

from refinerylens.ingest.eia_capacity import parse_capacity_file
from refinerylens.ingest.eia_imports import crude_class, parse_imports_file, parse_period
from refinerylens.ingest.matching import actual_buyers, match_imports, state_abbr


def test_parse_imports(imports_csv):
    df = parse_imports_file(imports_csv)
    assert df.height == 7
    assert df["period"].min() == date(2025, 9, 1)
    assert df["period"].max() == date(2025, 10, 1)
    first = df.row(0, named=True)
    assert first["country"] == "GUYANA"
    assert first["quantity_kbbl"] == 1950
    assert first["api"] == pytest.approx(32.1)
    assert first["processing_facility"] == "PORT EXAMPLE"
    assert first["product_code"] == "020"
    assert first["is_crude"] and first["crude_class"] == "medium_sour"
    dist = df.filter(~df["is_crude"])
    assert dist.height == 1 and dist["crude_class"][0] is None
    assert df.filter(df["period"] == date(2025, 10, 1))["quantity_kbbl"][0] == 1000  # "1,000"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("2509", date(2025, 9, 1)),
        ("901", date(2009, 1, 1)),
        ("202403", date(2024, 3, 1)),
        ("2024-03", date(2024, 3, 1)),
        (9912, date(1999, 12, 1)),
        (None, None),
    ],
)
def test_parse_period(raw, expected):
    assert parse_period(raw) == expected


def test_crude_class():
    assert crude_class(40, 0.2) == "light_sweet"
    assert crude_class(20, 3) == "heavy_sour"
    assert crude_class(None, 1) is None


def test_match_to_refineries(imports_csv, capacity_xlsx):
    refs, _ = parse_capacity_file(capacity_xlsx)
    df = match_imports(parse_imports_file(imports_csv), refs)
    ids = dict(zip(df["line_num"].cast(str) + df["company"], df["refinery_id"], strict=True))
    assert ids["1GULFCO TRADING LLC"] == "gulfco-refining-lp-port-example-texas"
    assert ids["1WEST COAST REFINING LLC"] == "west-coast-refining-llc-bay-city-california"
    assert ids["1SKIM ENERGY INC"] == "skim-energy-inc-smalltown-pennsylvania"
    assert ids["1MYSTERY IMPORTS CO"] is None
    assert df.filter(df["refinery_id"].is_not_null())["match_score"].min() >= 0.6


def test_actual_buyers(imports_csv, capacity_xlsx):
    refs, _ = parse_capacity_file(capacity_xlsx)
    buyers = actual_buyers(match_imports(parse_imports_file(imports_csv), refs))
    guy = buyers.filter(buyers["country"] == "GUYANA").row(0, named=True)
    assert guy["quantity_kbbl"] == 2950
    assert guy["avg_api"] == pytest.approx((1950 * 32.1 + 1000 * 31.9) / 2950)


def test_state_abbr():
    assert state_abbr("Texas") == "TX"
    assert state_abbr("tx") == "TX"
    assert state_abbr("New Mexico") == "NM"
    assert state_abbr(None) is None


def test_missing_header_raises(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="EIA-814"):
        parse_imports_file(p)
