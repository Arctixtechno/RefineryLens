"""Ingest steps that read sources and write DuckDB, plus the weekly refresh and its
change report."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import duckdb
import polars as pl

from refinerylens.ingest import assays as assay_mod
from refinerylens.ingest.eia_api import EIAClient
from refinerylens.ingest.eia_capacity import SOURCE_URL as CAPACITY_URL
from refinerylens.ingest.eia_capacity import parse_capacity_file
from refinerylens.ingest.eia_imports import parse_imports_file
from refinerylens.ingest.eia_prices import fetch_padd_stats, fetch_spot_prices
from refinerylens.ingest.matching import match_imports
from refinerylens.store.db import log_run, query_pl, write_frame

log = logging.getLogger(__name__)
RAW_DIR = Path(os.environ.get("REFINERYLENS_RAW_DIR", "data/raw"))


def download(url: str, dest_dir: Path = RAW_DIR, session=None) -> Path:
    """Download ``url`` into the raw cache (never committed) and return the local path."""
    import requests

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / url.rstrip("/").rsplit("/", 1)[-1]
    sess = session or requests.Session()
    resp = sess.get(url, timeout=120, headers={"User-Agent": "refinerylens-ingest"})
    resp.raise_for_status()
    dest.write_bytes(resp.content)
    return dest


def _local(src: str | Path) -> Path:
    s = str(src)
    return download(s) if s.startswith(("http://", "https://")) else Path(s).expanduser()


# --------------------------------------------------------------------------- steps


def ingest_capacity(
    con: duckdb.DuckDBPyConnection, src: str | Path, year: int | None = None
) -> int:
    path = _local(src)
    refineries, units = parse_capacity_file(path, year)
    write_frame(con, "refineries", refineries, replace_on=["year"])
    write_frame(con, "refinery_units", units, replace_on=["year"])
    log_run(con, "capacity", source=str(src), n_rows=refineries.height)
    return refineries.height


def ingest_imports(con: duckdb.DuckDBPyConnection, src: str | Path) -> int:
    df = parse_imports_file(_local(src))
    df = link_imports(con, df)
    write_frame(con, "imports", df, replace_on=["period"])
    log_run(con, "imports", source=str(src), n_rows=df.height)
    return df.height


def link_imports(con: duckdb.DuckDBPyConnection, imports: pl.DataFrame) -> pl.DataFrame:
    """Match imports to the latest capacity-report year at or before each period."""
    years = [
        r[0] for r in con.execute("SELECT DISTINCT year FROM refineries ORDER BY year").fetchall()
    ]
    if not years or imports.height == 0:
        return imports
    parts = []
    for (yr,), grp in imports.with_columns(_y=pl.col("period").dt.year()).group_by(["_y"]):
        use = max([y for y in years if y <= yr] or [min(years)])
        refs = query_pl(con, "SELECT * FROM refineries WHERE year = ?", [use])
        parts.append(match_imports(grp.drop("_y"), refs))
    return pl.concat(parts, how="vertical_relaxed")


def relink_all_imports(con: duckdb.DuckDBPyConnection) -> int:
    df = query_pl(con, "SELECT * FROM imports")
    if df.height == 0:
        return 0
    df = link_imports(con, df)
    con.execute("DELETE FROM imports")
    write_frame(con, "imports", df)
    return df.height


def ingest_prices(
    con: duckdb.DuckDBPyConnection,
    client: EIAClient,
    start: str | None = None,
    overlap_days: int = 14,
) -> int:
    """Incremental: fetch from (latest stored date - overlap) unless ``start`` is given.
    The overlap picks up EIA's revisions of recent days."""
    if start is None:
        last = con.execute("SELECT max(date) FROM prices").fetchall()[0][0]
        start = (last - timedelta(days=overlap_days)).isoformat() if last else "2015-01-01"
    df = fetch_spot_prices(client, start=start)
    write_frame(con, "prices", df, replace_on=["date", "series_id"])
    log_run(con, "prices", source="eia-api-v2", n_rows=df.height, message=f"start={start}")
    return df.height


def ingest_padd(con: duckdb.DuckDBPyConnection, client: EIAClient, start: str | None = None) -> int:
    if start is None:
        last = con.execute("SELECT max(period) FROM padd_stats").fetchall()[0][0]
        start = (last - timedelta(days=120)).isoformat()[:7] if last else "2015-01"
    total = 0
    for metric, df in fetch_padd_stats(client, start=start).items():
        write_frame(con, "padd_stats", df, replace_on=["period", "frequency", "series_id"])
        log_run(con, f"padd:{metric}", source="eia-api-v2", n_rows=df.height)
        total += df.height
    return total


def ingest_assays(
    con: duckdb.DuckDBPyConnection, directory: str | Path, publisher: str | None = None
):
    parsed, errors = assay_mod.load_dir(directory, publisher)
    n = assay_mod.write(con, parsed)
    log_run(
        con,
        "assays",
        source=str(directory),
        n_rows=n,
        status="ok" if not errors else "partial",
        message="; ".join(errors)[:2000] or None,
    )
    return n, errors


# --------------------------------------------------------------------------- refresh


@dataclass
class RefreshResult:
    steps: dict[str, str] = field(default_factory=dict)
    failed: list[str] = field(default_factory=list)


def refresh(
    con: duckdb.DuckDBPyConnection,
    *,
    capacity: str | None = None,
    imports: list[str] | None = None,
    assays_dir: str | None = None,
    prices: bool = True,
    padd: bool = True,
    client: EIAClient | None = None,
) -> RefreshResult:
    """Run every configured step; one failing source does not stop the others."""
    res = RefreshResult()

    def run(name, fn, *a, **k):
        try:
            out = fn(*a, **k)
            res.steps[name] = f"ok ({out if not isinstance(out, tuple) else out[0]} rows)"
        except Exception as exc:
            log.exception("step %s failed", name)
            res.steps[name] = f"failed: {exc}"
            res.failed.append(name)
            log_run(con, name, source=None, n_rows=0, status="failed", message=str(exc)[:2000])

    if capacity:
        run("capacity", ingest_capacity, con, capacity)
    for src in imports or []:
        run(f"imports:{Path(str(src)).name}", ingest_imports, con, src)
    if assays_dir:
        run("assays", ingest_assays, con, assays_dir)
    if prices or padd:
        if client is None and os.environ.get("EIA_API_KEY"):
            client = EIAClient()
        if client is None:
            res.steps["eia-api"] = "skipped: EIA_API_KEY not set"
        else:
            if prices:
                run("prices", ingest_prices, con, client)
            if padd:
                run("padd", ingest_padd, con, client)
    return res


def default_capacity_url(today: date | None = None) -> str:
    """refcapYY.xlsx is published each June with capacities as of January 1."""
    today = today or date.today()
    yy = today.year % 100 if today.month >= 7 else (today.year - 1) % 100
    return CAPACITY_URL.format(yy=yy)


# --------------------------------------------------------------------------- change report


def price_changes(
    con: duckdb.DuckDBPyConnection, days: int = 7, flag_pct: float = 5.0
) -> pl.DataFrame:
    """Latest value per series vs the value ``days`` earlier; flags moves >= flag_pct."""
    df = query_pl(
        con,
        """
        WITH latest AS (
            SELECT series_id, max(date) AS d FROM prices GROUP BY series_id
        ), now AS (
            SELECT p.series_id, p.product, p.location, p.unit, p.date, p.value
            FROM prices p JOIN latest l ON p.series_id = l.series_id AND p.date = l.d
        ), prev AS (
            SELECT p.series_id, arg_max(p.value, p.date) AS prev_value, max(p.date) AS prev_date
            FROM prices p JOIN latest l ON p.series_id = l.series_id
            WHERE p.date <= l.d - ?::INTEGER
            GROUP BY p.series_id
        )
        SELECT now.*, prev.prev_date, prev.prev_value,
               now.value - prev.prev_value AS change,
               100 * (now.value - prev.prev_value) / nullif(abs(prev.prev_value), 0) AS change_pct
        FROM now LEFT JOIN prev USING (series_id)
        ORDER BY abs(change_pct) DESC NULLS LAST
        """,
        [days],
    )
    return df.with_columns(flagged=pl.col("change_pct").abs() >= flag_pct)


def change_report(
    con: duckdb.DuckDBPyConnection, result: RefreshResult | None = None, flag_pct: float = 5.0
) -> str:
    """Markdown summary for the weekly job (GitHub step summary / issue body)."""
    lines = ["# RefineryLens weekly refresh", ""]
    if result:
        lines += ["## Steps", "", "| Step | Result |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in result.steps.items()]
        lines.append("")
    pc = price_changes(con, flag_pct=flag_pct)
    if pc.height:
        lines += [
            f"## Spot prices, week on week (flag at {flag_pct:g}%)",
            "",
            "| Series | Location | Latest | Value | Prev | Change % | Flag |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in pc.iter_rows(named=True):
            pct = "" if r["change_pct"] is None else f"{r['change_pct']:+.1f}"
            prev = "" if r["prev_value"] is None else f"{r['prev_value']:.3f}"
            lines.append(
                f"| {r['product']} | {r['location']} | {r['date']} | {r['value']:.3f} {r['unit']} "
                f"| {prev} | {pct} | {'⚠️' if r['flagged'] else ''} |"
            )
        lines.append("")
    counts = con.execute(
        """SELECT 'refineries' t, count(*), max(year)::VARCHAR FROM refineries
           UNION ALL SELECT 'imports', count(*), max(period)::VARCHAR FROM imports
           UNION ALL SELECT 'prices', count(*), max(date)::VARCHAR FROM prices
           UNION ALL SELECT 'padd_stats', count(*), max(period)::VARCHAR FROM padd_stats
           UNION ALL SELECT 'assays', count(*), NULL FROM assays"""
    ).fetchall()
    lines += ["## Tables", "", "| Table | Rows | Latest |", "|---|---|---|"]
    lines += [f"| {t} | {n} | {m or ''} |" for t, n, m in counts]
    unmatched = con.execute(
        "SELECT count(*), coalesce(sum(quantity_kbbl), 0) FROM imports "
        "WHERE is_crude AND refinery_id IS NULL"
    ).fetchall()[0]
    if unmatched and unmatched[0]:
        lines += [
            "",
            f"{unmatched[0]} crude import rows ({unmatched[1]:,.0f} kbbl) are not yet "
            "matched to a refinery.",
        ]
    return "\n".join(lines) + "\n"


def model_report(summary: dict, top: int = 15) -> str:
    """Markdown section for a model run on real data."""
    lines = [
        "## Model run",
        "",
        f"Run `{summary['run_id']}`: {summary['n_crudes']} crudes x "
        f"{summary['n_refineries']} refineries, prices: {summary['price_label']}.",
        "Directional estimates. Not investment or trading advice.",
        "",
    ]
    for e in summary.get("assay_errors") or []:
        lines.append(f"- assay skipped: {e}")
    moved = summary.get("moved")
    if moved is None:
        lines.append("First run on this database; nothing to compare yet.")
    elif moved.height == 0:
        lines.append(
            f"No crude x refinery value moved by the threshold since "
            f"`{summary['previous_run_id']}`."
        )
    else:
        lines += [
            f"Biggest moves since `{summary['previous_run_id']}` ($/bbl vs benchmark):",
            "",
            "| Crude | Refinery | Old | New | Change |",
            "|---|---|---|---|---|",
        ]
        for r in moved.head(top).iter_rows(named=True):
            lines.append(
                f"| {r['crude']} | {r['refinery_id']} | {r['old']:.2f} | "
                f"{r['new']:.2f} | {r['change']:+.2f} |"
            )
    return "\n".join(lines) + "\n"
