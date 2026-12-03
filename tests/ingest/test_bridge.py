"""Ingested tables -> core model objects (skipped if the core model is absent)."""

import json
from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("refinerylens.model.ranking")

from refinerylens.ingest import bridge, pipeline  # noqa: E402
from refinerylens.ingest.__main__ import main  # noqa: E402
from refinerylens.ingest.eia_api import EIAClient  # noqa: E402
from refinerylens.store.db import connect  # noqa: E402

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def _padd_rows():
    rows = []
    for month in range(1, 13):
        for padd, gas, dist, jet in (("R30", 44.0, 31.0, 9.0), ("R50", 50.0, 25.0, 14.0)):
            for name, v in (
                ("Finished Motor Gasoline", gas),
                ("Distillate Fuel Oil", dist),
                ("Kerosene-Type Jet Fuel", jet),
            ):
                rows.append(
                    {
                        "period": f"2025-{month:02d}",
                        "duoarea": padd,
                        "series": f"{padd}_{name[:4]}",
                        "series-description": f"{padd} Refinery and Blender Net Yield of {name}",
                        "value": v + (1.0 if month == 12 else 0.0),
                        "units": "%",
                    }
                )
    return rows


class _Resp:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


class _Sess:
    def get(self, url, params=None, timeout=None):
        if "pri/spt" in url:
            rows = json.loads((FIX / "eia_v2_spot.json").read_text())["response"]["data"]
        elif "pnp/pct" in url:
            rows = _padd_rows()
        else:
            rows = []
        return _Resp({"response": {"total": len(rows), "data": rows}})


@pytest.fixture
def loaded_db(tmp_path, capacity_xlsx, imports_csv, assay_dir):
    path = tmp_path / "rl.duckdb"
    con = connect(path)
    res = pipeline.refresh(
        con,
        capacity=str(capacity_xlsx),
        imports=[str(imports_csv)],
        assays_dir=str(assay_dir),
        client=EIAClient(key="k", session=_Sess()),
    )
    assert not res.failed, res.steps
    yield path, con
    con.close()


def test_refineries_from_db(loaded_db):
    _, con = loaded_db
    refs = bridge.refineries_from_db(con)
    assert len(refs) == 4  # the idle-only topping plant still has operable CDU
    g = refs["gulfco-refining-lp-port-example-texas"]
    assert g.archetype == "fcc_coker" and g.padd == 3 and g.state == "TX"
    assert g.units["fcc"] == pytest.approx(95000) and g.units["resid_ht"] == 0.0
    assert not g.illustrative
    assert g.sulfur_max > refs["skim-energy-inc-smalltown-pennsylvania"].sulfur_max


def test_crudes_and_prices(loaded_db):
    _, con = loaded_db
    crudes, errors = bridge.crudes_from_db(con)
    assert not errors
    assert set(crudes) == {"Testcrude Light", "Example Blend", "Sample Heavy"}
    assert crudes["Sample Heavy"].api == pytest.approx(30.5, abs=1.5)
    deck = bridge.price_deck_from_db(con)
    assert not deck.illustrative
    assert deck["wti"] == pytest.approx(60.5)  # 7-day window holds only the 1 Dec print
    assert deck["gasoline"] == pytest.approx(1.95 * 42)
    assert deck["ulsd"] == pytest.approx(2.25 * 42)
    wider = bridge.price_deck_from_db(con, as_of=date(2025, 12, 1), window_days=15)
    assert wider["wti"] == pytest.approx((62.0 + 58.0 + 60.5) / 3)


def test_regional_yields_input(loaded_db):
    from refinerylens.model.validation import regional_yields

    _, con = loaded_db
    eia = bridge.eia_regional_yields(con, months=12)
    assert eia.height == 6
    p3 = {r["product"]: r["yield_pct"] for r in eia.filter(eia["padd"] == 3).iter_rows(named=True)}
    assert p3["gasoline"] == pytest.approx(44.0 + 1 / 12)
    last3 = bridge.eia_regional_yields(con, months=1)
    assert last3.filter(last3["padd"] == 5, last3["product"] == "jet")["yield_pct"][0] == 15.0
    # Shape is accepted by the core check.
    import polars as pl

    modelled = pl.DataFrame(
        {
            "refinery_id": ["a"],
            "padd": [3],
            "crude_bpd": [100.0],
            "gasoline_bpd": [45.0],
            "distillate_bpd": [30.0],
            "jet_bpd": [9.0],
        }
    )
    out = regional_yields(modelled, eia)
    assert out.height == 3 and out["pass"].all()


def test_imports_with_grades(loaded_db):
    _, con = loaded_db
    g = bridge.imports_with_grades(con)
    assert g.height == 1
    row = g.row(0, named=True)
    assert row["grade"] == "Example Blend"
    assert row["refinery_id"] == "west-coast-refining-llc-bay-city-california"


def test_run_model_and_cli(loaded_db, capsys):
    path, con = loaded_db
    con.close()
    s1 = bridge.run_model(str(path), include_library=False, max_refineries=2)
    assert s1["n_refineries"] == 2 and s1["n_crudes"] == 3 and s1["moved"] is None
    s2 = bridge.run_model(str(path), include_library=False, max_refineries=2)
    assert s2["previous_run_id"] == s1["run_id"] and s2["moved"].height == 0
    assert "Model run" in pipeline.model_report(s2)
    assert main(["--db", str(path), "validate"]) == 0
    assert "Example Blend" in capsys.readouterr().out


def test_refresh_cli_with_model(loaded_db, tmp_path):
    path, con = loaded_db
    con.close()
    rep = tmp_path / "rep.md"
    args = [
        "--db",
        str(path),
        "refresh",
        "--no-prices",
        "--no-padd",
        "--model",
        "--max-refineries",
        "1",
        "--report",
        str(rep),
        "--strict",
    ]
    assert main(args) == 0
    text = rep.read_text()
    assert "## Model run" in text and "| model | ok" in text
