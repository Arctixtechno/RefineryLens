"""DuckDB connection and idempotent writes for ingest tables."""

from __future__ import annotations

import os
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import duckdb
import polars as pl

from refinerylens.store.schema import DDL

DEFAULT_DB_PATH = Path("data") / "refinerylens.duckdb"


def db_path() -> Path:
    """Database path: $REFINERYLENS_DB, else data/refinerylens.duckdb."""
    return Path(os.environ.get("REFINERYLENS_DB", DEFAULT_DB_PATH))


def connect(
    path: str | Path | None = None, *, read_only: bool = False
) -> duckdb.DuckDBPyConnection:
    """Open (and create if needed) the RefineryLens database, ensuring all tables exist.

    Pass ``":memory:"`` for an in-memory database (tests).
    """
    target = str(path) if path is not None else str(db_path())
    if target != ":memory:" and not read_only:
        Path(target).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(target, read_only=read_only)
    if not read_only:
        init_schema(con)
    return con


def init_schema(con: duckdb.DuckDBPyConnection) -> None:
    for ddl in DDL.values():
        con.execute(ddl)


def table_columns(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ? "
        "ORDER BY ordinal_position",
        [table],
    ).fetchall()
    return [r[0] for r in rows]


def write_frame(
    con: duckdb.DuckDBPyConnection,
    table: str,
    df: pl.DataFrame,
    *,
    replace_on: Sequence[str] | None = None,
) -> int:
    """Insert ``df`` into ``table``, first deleting rows that share the ``replace_on`` keys.

    ``replace_on`` makes re-runs idempotent: e.g. ``replace_on=["year"]`` replaces a
    whole capacity-report year, ``["assay_id"]`` replaces one assay. Columns missing
    from ``df`` are written as NULL; extra columns are dropped.
    """
    cols = table_columns(con, table)
    if not cols:
        raise ValueError(f"unknown table {table!r}")
    if df.height == 0:
        return 0
    missing = [c for c in cols if c not in df.columns]
    df = df.with_columns([pl.lit(None).alias(c) for c in missing]).select(cols)
    con.register("_incoming", df.to_arrow())
    try:
        con.execute("BEGIN")
        if replace_on:
            keys = ", ".join(replace_on)
            con.execute(
                f"DELETE FROM {table} WHERE ({keys}) IN (SELECT DISTINCT {keys} FROM _incoming)"
            )
        con.execute(f"INSERT INTO {table} SELECT * FROM _incoming")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.unregister("_incoming")
    return df.height


def log_run(
    con: duckdb.DuckDBPyConnection,
    dataset: str,
    *,
    source: str | None,
    n_rows: int,
    status: str = "ok",
    message: str | None = None,
) -> None:
    con.execute(
        "INSERT INTO ingest_log VALUES (?, ?, ?, ?, ?, ?)",
        [datetime.now(), dataset, source, n_rows, status, message],
    )


def query_pl(
    con: duckdb.DuckDBPyConnection, sql: str, params: Sequence | None = None
) -> pl.DataFrame:
    """Run a query and return polars, across duckdb 1.x and 2.x result APIs."""
    rel = con.sql(sql, params=list(params) if params else None)
    if hasattr(rel, "pl"):
        return rel.pl()
    for name in ("to_arrow_table", "arrow", "fetch_arrow_table"):
        fn = getattr(rel, name, None)
        if fn is not None:
            return pl.from_arrow(fn())
    raise RuntimeError("duckdb result has no arrow/polars export")


def read_table(con: duckdb.DuckDBPyConnection, table: str) -> pl.DataFrame:
    return query_pl(con, f"SELECT * FROM {table}")
