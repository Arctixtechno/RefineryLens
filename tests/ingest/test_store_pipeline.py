import json
from pathlib import Path

import polars as pl
import pytest

from refinerylens.ingest import pipeline
from refinerylens.ingest.__main__ import main
from refinerylens.ingest.eia_api import EIAClient
from refinerylens.store.db import connect, read_table, write_frame
from refinerylens.store.schema import DDL

FIX = Path(__file__).resolve().parents[1] / "fixtures"


class _Resp:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


class _Sess:
    def __init__(self):
        self.spot = json.loads((FIX / "eia_v2_spot.json").read_text())["response"]["data"]

    def get(self, url, params=None, timeout=None):
        rows = (
            self.spot
            if "pri/spt" in url
            else [
                {
                    "period": "2025-08",
                    "duoarea": "R30",
                    "series": "MGFRYP32",
                    "value": 44.0,
                    "units": "%",
                }
            ]
        )
        return _Resp({"response": {"total": len(rows), "data": rows}})


@pytest.fixture
def con():
    c = connect(":memory:")
    yield c
    c.close()


def test_schema_creates_all_tables(con):
    tables = {
        r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()
    }
    assert set(DDL) <= tables


def test_write_frame_idempotent(con):
    df = pl.DataFrame(
        {"date": ["2025-01-02"], "series_id": ["RWTC"], "value": [70.0]}
    ).with_columns(pl.col("date").str.to_date())
    write_frame(con, "prices", df, replace_on=["date", "series_id"])
    write_frame(
        con, "prices", df.with_columns(value=pl.lit(71.0)), replace_on=["date", "series_id"]
    )
    out = read_table(con, "prices")
    assert out.height == 1 and out["value"][0] == 71.0 and out["unit"][0] is None


def test_file_db_created(tmp_path, monkeypatch):
    monkeypatch.setenv("REFINERYLENS_DB", str(tmp_path / "sub" / "x.duckdb"))
    connect().close()
    assert (tmp_path / "sub" / "x.duckdb").exists()


def test_full_refresh_and_report(con, capacity_xlsx, imports_csv, assay_dir):
    client = EIAClient(key="k", session=_Sess())
    res = pipeline.refresh(
        con,
        capacity=str(capacity_xlsx),
        imports=[str(imports_csv)],
        assays_dir=str(assay_dir),
        client=client,
    )
    assert not res.failed, res.steps
    assert con.execute("SELECT count(*) FROM refineries").fetchall()[0][0] == 4
    assert con.execute("SELECT count(*) FROM refinery_units WHERE unit='fcc'").fetchall()[0][0] == 2
    matched = con.execute("SELECT count(*) FROM imports WHERE refinery_id IS NOT NULL").fetchall()[
        0
    ][0]
    assert matched == 5
    assert con.execute("SELECT count(*) FROM prices").fetchall()[0][0] == 9
    assert (
        con.execute("SELECT count(*) FROM padd_stats").fetchall()[0][0] == 2
    )  # same fake row, two datasets
    assert con.execute("SELECT count(*) FROM assays").fetchall()[0][0] == 3

    # Re-running must not duplicate anything.
    pipeline.refresh(con, capacity=str(capacity_xlsx), imports=[str(imports_csv)], client=client)
    assert con.execute("SELECT count(*) FROM imports").fetchall()[0][0] == 7
    assert con.execute("SELECT count(*) FROM refinery_units").fetchall()[0][0] > 0

    pc = pipeline.price_changes(con, flag_pct=5)
    wti = pc.filter(pl.col("series_id") == "RWTC").row(0, named=True)
    assert wti["prev_value"] == 58.0
    assert wti["change_pct"] == pytest.approx(100 * 2.5 / 58)
    report = pipeline.change_report(con, res)
    assert "weekly refresh" in report and "| wti |" in report
    assert "not yet matched" in report  # the mystery importer


def test_refresh_isolates_failures(con, tmp_path, monkeypatch):
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    res = pipeline.refresh(con, capacity=str(tmp_path / "missing.xlsx"))
    assert res.failed == ["capacity"]
    assert res.steps["eia-api"].startswith("skipped")
    status = con.execute("SELECT status FROM ingest_log WHERE dataset='capacity'").fetchall()[0][0]
    assert status == "failed"


def test_incremental_price_start(con):
    calls = []

    class S(_Sess):
        def get(self, url, params=None, timeout=None):
            calls.append(dict(params).get("start"))
            return super().get(url, params, timeout)

    client = EIAClient(key="k", session=S())
    pipeline.ingest_prices(con, client)
    pipeline.ingest_prices(con, client)
    assert calls == ["2015-01-01", "2025-11-17"]


def test_default_capacity_url():
    from datetime import date

    assert pipeline.default_capacity_url(date(2026, 12, 3)).endswith("refcap26.xlsx")
    assert pipeline.default_capacity_url(date(2026, 3, 1)).endswith("refcap25.xlsx")


def test_cli(tmp_path, capacity_xlsx, imports_csv, monkeypatch, capsys):
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    db = str(tmp_path / "cli.duckdb")
    assert main(["--db", db, "capacity", str(capacity_xlsx)]) == 0
    assert main(["--db", db, "imports", str(imports_csv)]) == 0
    assert main(["--db", db, "link"]) == 0
    rep = tmp_path / "r.md"
    assert main(["--db", db, "refresh", "--report", str(rep), "--strict"]) == 0
    assert "| refineries | 4 |" in rep.read_text()
    assert "refineries: 4" in capsys.readouterr().out
