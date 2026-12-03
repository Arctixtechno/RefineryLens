"""Turn ingested DuckDB tables into the core model's objects.

* :func:`refineries_from_db`  -> ``{refinery_id: Refinery}`` from the capacity report
* :func:`crudes_from_db`      -> ``{name: Assay}`` from parsed publisher assays
* :func:`price_deck_from_db`  -> ``PriceDeck`` from EIA spot prices
* :func:`eia_regional_yields` -> input for ``model.validation.regional_yields``
* :func:`imports_with_grades` -> input for ``model.validation.imports_hit_rate``
* :func:`run_model`           -> value matrix on real data, saved with ``model.export``

The model modules are imported lazily so the ingest layer stays usable on its own.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

import duckdb
import polars as pl

from refinerylens.ingest._util import norm
from refinerylens.ingest.eia_prices import GAL_PER_BBL
from refinerylens.ingest.matching import state_abbr
from refinerylens.store.db import query_pl
from refinerylens.store.schema import CANONICAL_UNITS

# Price deck key -> (EIA series, $/gal?) in order of preference.
DECK_SERIES: dict[str, list[tuple[str, bool]]] = {
    "wti": [("RWTC", False)],
    "gasoline": [("EER_EPMRU_PF4_RGC_DPG", True), ("EER_EPMRU_PF4_Y35NY_DPG", True)],
    "jet": [("EER_EPJK_PF4_RGC_DPG", True)],
    "ulsd": [("EER_EPD2DXL0_PF4_RGC_DPG", True), ("EER_EPD2DXL0_PF4_Y35NY_DPG", True)],
    "hs_gasoil": [("EER_EPD2F_PF4_Y35NY_DPG", True)],
    "lpg": [("EER_EPLLPA_PF4_Y44MB_DPG", True)],
}

PADD_CODES = {"R10": 1, "R20": 2, "R30": 3, "R40": 4, "R50": 5}

# EIA refinery-yield product names -> validation product groups.
YIELD_PRODUCTS = {
    "gasoline": re.compile(r"finished motor gasoline"),
    "distillate": re.compile(r"distillate fuel oil"),
    "jet": re.compile(r"kerosene.type jet"),
}


# --------------------------------------------------------------------------- refineries


def latest_capacity_year(con: duckdb.DuckDBPyConnection) -> int | None:
    return con.execute("SELECT max(year) FROM refineries").fetchall()[0][0]


def refineries_from_db(
    con: duckdb.DuckDBPyConnection,
    year: int | None = None,
    *,
    min_cdu_bpcd: float = 1.0,
) -> dict:
    """Real refineries for the model. Units missing from the report get capacity zero.

    TAN and sulfur ceilings come from the archetype template, so the core rule for
    metallurgy limits stays in one place.
    """
    from refinerylens.refinery.archetypes import ARCHETYPES
    from refinerylens.refinery.config import Refinery

    year = year or latest_capacity_year(con)
    if year is None:
        return {}
    refs = query_pl(con, "SELECT * FROM refineries WHERE year = ?", [year])
    units = query_pl(
        con, "SELECT refinery_id, unit, capacity FROM refinery_units WHERE year = ?", [year]
    )
    caps: dict[str, dict[str, float]] = {}
    for rid, unit, cap in units.iter_rows():
        if unit in CANONICAL_UNITS and cap is not None:
            caps.setdefault(rid, {})[unit] = float(cap)
    out = {}
    for r in refs.iter_rows(named=True):
        u = {k: caps.get(r["refinery_id"], {}).get(k, 0.0) for k in CANONICAL_UNITS}
        if u["cdu"] < min_cdu_bpcd:
            continue
        tpl = ARCHETYPES.get(r["archetype"], {})
        out[r["refinery_id"]] = Refinery(
            refinery_id=r["refinery_id"],
            name=f"{r['company']} {r['site']}".strip(),
            padd=int(r["padd"] or 0),
            state=state_abbr(r["state"]) or (r["state"] or ""),
            archetype=r["archetype"],
            units=u,
            tan_max=tpl.get("tan_max", 0.5),
            sulfur_max=tpl.get("sulfur_max", 2.0),
            illustrative=False,
        )
    return out


# --------------------------------------------------------------------------- crudes


def crudes_from_db(con: duckdb.DuckDBPyConnection) -> tuple[dict, list[str]]:
    """Assays rebuilt as pseudo-components. Returns (crudes, error messages)."""
    from refinerylens.crude.io import assay_from_cut_table

    meta = query_pl(con, "SELECT * FROM assays")
    cuts = query_pl(con, "SELECT * FROM assay_cuts")
    out, errors = {}, []
    for m in meta.iter_rows(named=True):
        c = cuts.filter(pl.col("assay_id") == m["assay_id"])
        if c.height == 0:
            continue
        name = m["name"] if m["name"] not in out else f"{m['name']} ({m['source']})"
        try:
            out[name] = assay_from_cut_table(
                c, name, meta={**m, "illustrative": False}, tan=m.get("tan")
            )
        except Exception as exc:  # one bad assay should not stop the run
            errors.append(f"{m['assay_id']}: {exc}")
    return out, errors


# --------------------------------------------------------------------------- prices


def price_deck_from_db(
    con: duckdb.DuckDBPyConnection, as_of: date | None = None, window_days: int = 7
):
    """Average of each deck price over the ``window_days`` up to ``as_of`` (default: the
    latest WTI date). Keys without EIA data keep the default deck value."""
    from refinerylens.model.prices import PriceDeck

    if as_of is None:
        as_of = con.execute("SELECT max(date) FROM prices WHERE series_id = 'RWTC'").fetchall()[0][
            0
        ]
    if as_of is None:
        raise ValueError("no WTI prices in the database; run the prices step first")
    start = as_of - timedelta(days=window_days - 1)
    avg = dict(
        con.execute(
            "SELECT series_id, avg(value) FROM prices WHERE date BETWEEN ? AND ? GROUP BY 1",
            [start, as_of],
        ).fetchall()
    )
    deck = {}
    for key, options in DECK_SERIES.items():
        for sid, per_gal in options:
            if avg.get(sid) is not None:
                deck[key] = float(avg[sid]) * (GAL_PER_BBL if per_gal else 1.0)
                break
    return PriceDeck.from_mapping(
        deck, label=f"EIA spot, {window_days}-day average to {as_of}", illustrative=False
    )


# --------------------------------------------------------------------------- validation


def eia_regional_yields(
    con: duckdb.DuckDBPyConnection, months: int = 12, end: date | None = None
) -> pl.DataFrame:
    """PADD refinery yields (% of input) averaged over the last ``months`` months.

    Columns: padd (int), product (gasoline | distillate | jet), yield_pct.
    """
    df = query_pl(
        con,
        "SELECT period, padd, metric, value FROM padd_stats "
        "WHERE frequency = 'monthly' AND padd IN ('R10','R20','R30','R40','R50')",
    )
    if df.height == 0:
        return pl.DataFrame(
            schema={"padd": pl.Int64, "product": pl.String, "yield_pct": pl.Float64}
        )
    end = end or df["period"].max()
    idx = end.year * 12 + end.month - 1 - months
    start = date(idx // 12, idx % 12 + 1, 1)
    rows = []
    for r in df.filter(pl.col("period") > start, pl.col("period") <= end).iter_rows(named=True):
        m = norm(r["metric"])
        for product, pat in YIELD_PRODUCTS.items():
            if pat.search(m):
                rows.append(
                    {"padd": PADD_CODES[r["padd"]], "product": product, "value": r["value"]}
                )
                break
    if not rows:
        return pl.DataFrame(
            schema={"padd": pl.Int64, "product": pl.String, "yield_pct": pl.Float64}
        )
    return (
        pl.DataFrame(rows)
        .group_by("padd", "product")
        .agg(pl.col("value").mean().alias("yield_pct"))
        .sort("padd", "product")
    )


def _country_key(s: str | None) -> str:
    n = norm(s)
    return {
        "united kingdom": "uk",
        "u.k.": "uk",
        "great britain": "uk",
        "united states": "usa",
    }.get(n, n)


def imports_with_grades(
    con: duckdb.DuckDBPyConnection,
    *,
    api_tol: float = 3.0,
    sulfur_tol: float = 0.5,
    since: date | None = None,
) -> pl.DataFrame:
    """Crude imports labelled with the closest library assay from the same country.

    EIA-814 carries country, API and sulfur but no grade name, so a row gets the assay
    from that origin whose (API, sulfur) is nearest, within the tolerances. Columns:
    grade, refinery_id, quantity_kbbl (plus period, country, api, sulfur, distance).
    """
    assays = query_pl(con, "SELECT name, origin_country, api, sulfur_wt FROM assays")
    imp = query_pl(
        con,
        "SELECT period, country, api, sulfur, refinery_id, quantity_kbbl FROM imports "
        "WHERE is_crude AND refinery_id IS NOT NULL" + (" AND period >= ?" if since else ""),
        [since] if since else None,
    )
    by_country: dict[str, list[tuple[str, float, float]]] = {}
    for name, origin, api, s in assays.iter_rows():
        if api is not None and s is not None:
            by_country.setdefault(_country_key(origin), []).append((name, api, s))
    grades, dists = [], []
    for country, api, s in imp.select("country", "api", "sulfur").iter_rows():
        best, best_d = None, None
        if api is not None and s is not None:
            for name, a_api, a_s in by_country.get(_country_key(country), []):
                if abs(a_api - api) <= api_tol and abs(a_s - s) <= sulfur_tol:
                    d = ((a_api - api) / api_tol) ** 2 + ((a_s - s) / sulfur_tol) ** 2
                    if best_d is None or d < best_d:
                        best, best_d = name, d
        grades.append(best)
        dists.append(best_d)
    return imp.with_columns(
        grade=pl.Series(grades, dtype=pl.String), distance=pl.Series(dists, dtype=pl.Float64)
    ).filter(pl.col("grade").is_not_null())


# --------------------------------------------------------------------------- model run


def run_model(
    db_path: str,
    *,
    include_library: bool = True,
    max_refineries: int | None = None,
    change_threshold: float = 1.0,
) -> dict:
    """Value matrix on real refineries, real assays (plus the core library) and the EIA
    price deck, saved via ``model.export.save_matrix`` into the same database. Returns a
    summary with the run id and the pairs that moved more than ``change_threshold``
    $/bbl since the previous run."""
    from refinerylens.crude.library import load_crudes
    from refinerylens.model.export import compare_runs, save_matrix
    from refinerylens.model.ranking import value_matrix

    con = duckdb.connect(str(db_path))
    try:
        refineries = refineries_from_db(con)
        if not refineries:
            raise ValueError("no refineries in the database; run the capacity step first")
        if max_refineries:
            top = sorted(refineries.values(), key=lambda r: -r.cdu_bpd)[:max_refineries]
            refineries = {r.refinery_id: r for r in top}
        crudes, errors = crudes_from_db(con)
        if include_library:
            crudes = {**load_crudes(), **crudes}
        prices = price_deck_from_db(con)
        try:
            rows = con.execute(
                "SELECT run_id FROM model_runs ORDER BY created_at DESC LIMIT 1"
            ).fetchall()
            prev = rows[0][0] if rows else None
        except duckdb.Error:
            prev = None
    finally:
        con.close()
    matrix = value_matrix(crudes=crudes, refineries=refineries, prices=prices)
    run_id = save_matrix(matrix, prices, db_path)
    moved = compare_runs(db_path, prev, run_id, change_threshold) if prev else None
    return {
        "run_id": run_id,
        "previous_run_id": prev,
        "n_crudes": len(crudes),
        "n_refineries": len(refineries),
        "n_feasible": int(matrix["feasible"].sum()) if matrix.height else 0,
        "assay_errors": errors,
        "moved": moved,
        "price_label": prices.label,
    }
