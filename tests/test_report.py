import datetime as dt

from refinerylens.__main__ import main
from refinerylens.crude.library import load_crudes
from refinerylens.model.export import save_matrix
from refinerylens.model.prices import default_prices
from refinerylens.model.ranking import value_matrix
from refinerylens.model.report import DISCLAIMER, draft_from_db, draft_weekly_report
from refinerylens.refinery.archetypes import archetype_refineries

CRUDES = {
    k: v for k, v in load_crudes().items() if k in ("WTI Cushing", "Maya", "Bakken", "Mars", "Tupi")
}
REFS = archetype_refineries()


def _pair():
    p0 = default_prices()
    p1 = p0.shocked({"hsfo": 60.0, "vlsfo": 60.0})
    return p0, p1, value_matrix(CRUDES, REFS, p0), value_matrix(CRUDES, REFS, p1)


def test_report_sections_and_disclaimer():
    p0, p1, m0, m1 = _pair()
    text = draft_weekly_report(m0, m1, p0, p1, week_ending=dt.date(2026, 12, 3))
    assert text.startswith("# Where the barrels should go: week ending 03 December 2026")
    assert DISCLAIMER in text
    for section in (
        "## What moved in prices",
        "## Crudes gaining value",
        "## Biggest single moves",
        "## Why it matters",
    ):
        assert section in text
    assert "HSFO" in text
    # dearer fuel oil should help heavy, high-residue crudes relative to WTI
    gain = text.split("## Crudes gaining value")[1].split("##")[0]
    assert "Maya" in gain or "Tupi" in gain or "Mars" in gain
    for word in ("buy", "sell", "should trade"):
        assert f" {word} " not in text.lower()


def test_report_from_db(tmp_path):
    p0, p1, m0, m1 = _pair()
    db = tmp_path / "r.duckdb"
    r0 = save_matrix(m0, p0, db)
    r1 = save_matrix(m1, p1, db)
    text = draft_from_db(db, r0, r1)
    assert "## Biggest single moves" in text


def test_cli_report(tmp_path, capsys):
    out = tmp_path / "report.md"
    assert main(["report", "--out", str(out)]) == 0
    assert out.read_text().startswith("# Where the barrels should go")
