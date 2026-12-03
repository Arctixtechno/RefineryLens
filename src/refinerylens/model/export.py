"""Persist model results to DuckDB (and Parquet) so runs can be compared over time.

Tables (all append-only, keyed by ``run_id``):
* ``model_runs(run_id, created_at, price_label, illustrative, benchmark)``
* ``value_matrix(run_id, crude, refinery_id, ..., value_vs_benchmark_usd_bbl)``
* ``price_decks(run_id, key, price)``
"""

from __future__ import annotations

import datetime as dt
import uuid
from pathlib import Path

import duckdb
import polars as pl

from refinerylens.crude.library import BENCHMARK
from refinerylens.model.prices import PriceDeck


def save_matrix(
    matrix: pl.DataFrame,
    prices: PriceDeck,
    db_path: str | Path = "refinerylens.duckdb",
    benchmark: str = BENCHMARK,
    run_id: str | None = None,
) -> str:
    run_id = run_id or uuid.uuid4().hex[:12]
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    runs = pl.DataFrame(
        {
            "run_id": [run_id],
            "created_at": [now],
            "price_label": [prices.label],
            "illustrative": [prices.illustrative],
            "benchmark": [benchmark],
        }
    )
    mat = matrix.with_columns(pl.lit(run_id).alias("run_id"))
    deck = pl.DataFrame(
        {"run_id": run_id, "key": list(prices.prices), "price": list(prices.prices.values())}
    )
    con = duckdb.connect(str(db_path))
    try:
        for name, df in (("model_runs", runs), ("value_matrix", mat), ("price_decks", deck)):
            con.register("df_view", df.to_arrow())
            exists = con.execute(
                "select count(*) from information_schema.tables where table_name = ?", [name]
            ).fetchone()[0]
            if exists:
                con.execute(f"insert into {name} by name select * from df_view")
            else:
                con.execute(f"create table {name} as select * from df_view")
            con.unregister("df_view")
    finally:
        con.close()
    return run_id


def load_matrix(
    db_path: str | Path = "refinerylens.duckdb", run_id: str | None = None
) -> pl.DataFrame:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        if run_id is None:
            run_id = con.execute(
                "select run_id from model_runs order by created_at desc limit 1"
            ).fetchone()[0]
        return con.sql("select * from value_matrix where run_id = ?", params=[run_id]).pl()
    finally:
        con.close()


def compare_runs(
    db_path: str | Path, old_run: str, new_run: str, threshold: float = 1.0
) -> pl.DataFrame:
    """Pairs whose value moved more than ``threshold`` USD/bbl between two runs."""
    old = load_matrix(db_path, old_run).select(
        "crude", "refinery_id", pl.col("value_vs_benchmark_usd_bbl").alias("old")
    )
    new = load_matrix(db_path, new_run).select(
        "crude", "refinery_id", pl.col("value_vs_benchmark_usd_bbl").alias("new")
    )
    return (
        old.join(new, on=["crude", "refinery_id"])
        .with_columns((pl.col("new") - pl.col("old")).alias("change"))
        .filter(pl.col("change").abs() >= threshold)
        .sort(pl.col("change").abs(), descending=True)
    )
