import polars as pl

from refinerylens.__main__ import main
from refinerylens.crude.library import load_crudes
from refinerylens.model.export import compare_runs, load_matrix, save_matrix
from refinerylens.model.prices import default_prices
from refinerylens.model.ranking import value_matrix
from refinerylens.model.validation import imports_hit_rate, modelled_yields, regional_yields
from refinerylens.refinery.library import load_refineries

CRUDES = load_crudes()
REFS = load_refineries()


def test_regional_yields_check():
    slates = {rid: CRUDES["WTI Cushing"] for rid in REFS}
    mod = modelled_yields(slates, REFS)
    eia = pl.DataFrame(
        {
            "padd": [3, 3, 3],
            "product": ["gasoline", "distillate", "jet"],
            "yield_pct": [45.0, 32.0, 10.0],
        }
    )
    out = regional_yields(mod, eia)
    assert out.height == 3
    assert {"model_pct", "eia_pct", "diff_pp", "pass"} <= set(out.columns)


def test_imports_hit_rate():
    imports = pl.DataFrame(
        {
            "grade": ["Maya", "Maya", "Mars"],
            "refinery_id": ["ill_tx_coking_a", "ill_tx_split_e", "ill_la_hcrk_d"],
            "quantity_kbbl": [500.0, 100.0, 300.0],
        }
    )
    out = imports_hit_rate(imports, CRUDES, REFS, top_n=3)
    maya = out.filter(pl.col("grade") == "Maya").row(0, named=True)
    assert maya["actual_buyers"] == 2 and maya["in_model_top_n"] == 1


def test_duckdb_roundtrip(tmp_path):
    db = tmp_path / "rl.duckdb"
    crudes = {k: CRUDES[k] for k in ("WTI Cushing", "Mars")}
    p = default_prices()
    m1 = value_matrix(crudes, REFS, p)
    r1 = save_matrix(m1, p, db)
    p2 = p.shocked({"hsfo": 100.0})
    r2 = save_matrix(value_matrix(crudes, REFS, p2), p2, db)
    back = load_matrix(db, r1)
    assert back.height == m1.height
    moved = compare_runs(db, r1, r2, threshold=0.5)
    assert moved.height > 0  # dearer fuel oil helps sour Mars relative to WTI


def test_cli_smoke(capsys):
    assert main(["run", "Mars", "ill_tx_coking_a"]) == 0
    assert "netback" in capsys.readouterr().out
    assert main(["homes", "WCS"]) == 0
