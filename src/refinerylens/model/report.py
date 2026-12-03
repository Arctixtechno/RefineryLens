"""Auto-drafted weekly report (V2): the biggest changes in the value matrix, in words.

The draft is deterministic Markdown built from two value-matrix runs (last week and this
week) and their price decks. It is a starting point for the weekly "where the barrels
should go" note: an analyst edits it before publishing. Every draft carries the
directional-estimate disclaimer and never recommends a trade.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import polars as pl

from refinerylens.model.prices import DEFAULT_DECK, PriceDeck

DISCLAIMER = (
    "_RefineryLens figures are directional model estimates, not market prices. "
    "This note is analysis, not investment or trading advice._"
)
VALUE = "value_vs_benchmark_usd_bbl"


def _price_moves(old: PriceDeck, new: PriceDeck, min_move: float) -> list[str]:
    lines = []
    for key, (unit, _, label) in DEFAULT_DECK.items():
        a, b = old.prices.get(key), new.prices.get(key)
        if a is None or b is None or abs(b - a) < min_move:
            continue
        pct = 100.0 * (b - a) / a if a else 0.0
        lines.append(f"- {label}: {a:,.2f} -> {b:,.2f} USD/{unit} ({b - a:+.2f}, {pct:+.1f}%)")
    return lines


def _changes(old: pl.DataFrame, new: pl.DataFrame) -> pl.DataFrame:
    keep = ["crude", "refinery_id", "refinery", "archetype", VALUE, "feasible"]
    o = old.select([c for c in keep if c in old.columns]).rename({VALUE: "old"})
    n = new.select([c for c in keep if c in new.columns]).rename({VALUE: "new"})
    df = o.join(n.select("crude", "refinery_id", "new"), on=["crude", "refinery_id"])
    return df.with_columns((pl.col("new") - pl.col("old")).alias("change")).drop_nulls("change")


def _best_home(m: pl.DataFrame) -> dict[str, tuple[str, float]]:
    best = (
        m.filter(pl.col("feasible"))
        .sort(VALUE, descending=True, nulls_last=True)
        .group_by("crude", maintain_order=True)
        .first()
    )
    return {r["crude"]: (r["refinery"], r[VALUE]) for r in best.iter_rows(named=True)}


def draft_weekly_report(
    old_matrix: pl.DataFrame,
    new_matrix: pl.DataFrame,
    old_prices: PriceDeck,
    new_prices: PriceDeck,
    week_ending: dt.date | None = None,
    top_n: int = 5,
    min_change: float = 0.25,
) -> str:
    """Markdown draft describing what moved between two value-matrix runs."""
    week_ending = week_ending or dt.date.today()
    ch = _changes(old_matrix, new_matrix)
    by_crude = (
        ch.group_by("crude")
        .agg(pl.col("change").mean().alias("avg"), pl.col("new").max().alias("best_new"))
        .sort("avg", descending=True)
    )
    gainers = by_crude.filter(pl.col("avg") >= min_change).head(top_n)
    losers = by_crude.filter(pl.col("avg") <= -min_change).sort("avg").head(top_n)
    movers = (
        ch.with_columns(pl.col("change").abs().alias("abs"))
        .sort("abs", descending=True)
        .head(top_n)
    )
    by_arch = (
        ch.group_by("archetype")
        .agg(pl.col("change").mean().alias("avg"))
        .sort("avg", descending=True)
    )
    old_best, new_best = _best_home(old_matrix), _best_home(new_matrix)
    new_val = {(r["crude"], r["refinery"]): r[VALUE] for r in new_matrix.iter_rows(named=True)}
    switched = []
    for c, (ref_new, v_new) in new_best.items():
        if c not in old_best or old_best[c][0] == ref_new:
            continue
        v_old_home = new_val.get((c, old_best[c][0]))
        # ignore ties and near-ties between similar plants
        if v_old_home is None or v_new - v_old_home >= min_change:
            switched.append((c, old_best[c][0], ref_new))

    out: list[str] = [
        f"# Where the barrels should go: week ending {week_ending:%d %B %Y}",
        "",
        DISCLAIMER,
        "",
    ]
    # headline
    if movers.height:
        top = movers.row(0, named=True)
        direction = "gained" if top["change"] > 0 else "lost"
        out += [
            "## Headline",
            "",
            f"{top['crude']} {direction} the most value this week: "
            f"{abs(top['change']):.2f} USD/bbl at {top['refinery']} "
            f"(now {top['new']:+.2f} USD/bbl against the benchmark).",
            "",
        ]
    illus = old_prices.illustrative or new_prices.illustrative
    out += ["## What moved in prices", ""]
    moves = _price_moves(old_prices, new_prices, 0.01)
    out += moves or ["- No material price changes."]
    if illus:
        out += ["", "_Prices are from the illustrative deck, not live EIA data._"]
    out += ["", "## Crudes gaining value", ""]
    out += [
        f"- **{r['crude']}**: {r['avg']:+.2f} USD/bbl on average across refineries"
        for r in gainers.iter_rows(named=True)
    ] or [f"- None moved more than {min_change:.2f} USD/bbl."]
    out += ["", "## Crudes losing value", ""]
    out += [
        f"- **{r['crude']}**: {r['avg']:+.2f} USD/bbl on average across refineries"
        for r in losers.iter_rows(named=True)
    ] or [f"- None moved more than {min_change:.2f} USD/bbl."]
    out += [
        "",
        "## Biggest single moves",
        "",
        "| Crude | Refinery | Last week | This week | Change |",
        "|---|---|---:|---:|---:|",
    ]
    out += [
        f"| {r['crude']} | {r['refinery']} | {r['old']:+.2f} | {r['new']:+.2f} | "
        f"{r['change']:+.2f} |"
        for r in movers.iter_rows(named=True)
    ]
    out += ["", "## By refinery type", ""]
    out += [
        f"- {r['archetype']}: {r['avg']:+.2f} USD/bbl average change"
        for r in by_arch.iter_rows(named=True)
    ]
    if switched:
        out += ["", "## Best homes that changed", ""]
        out += [f"- {c}: {a} -> {b}" for c, a, b in switched[:top_n]]
    out += [
        "",
        "## Why it matters",
        "",
        _why(gainers, losers, old_prices, new_prices),
        "",
        "---",
        "Values are each crude's netback minus the benchmark's (WTI Cushing) at the same "
        "refinery, from a linear refinery model with archetype configurations. See the "
        "methodology notes in the repository.",
    ]
    return "\n".join(out) + "\n"


def _why(gainers: pl.DataFrame, losers: pl.DataFrame, old: PriceDeck, new: PriceDeck) -> str:
    """One templated paragraph linking price moves to which crudes gained."""
    deltas = {k: new.prices.get(k, 0) - old.prices.get(k, 0) for k in DEFAULT_DECK}
    biggest = max(deltas, key=lambda k: abs(deltas[k]))
    if abs(deltas[biggest]) < 1e-9:
        return "Prices were flat, so changes come from model or data updates."
    label = DEFAULT_DECK[biggest][2]
    side = "rose" if deltas[biggest] > 0 else "fell"
    g = ", ".join(gainers["crude"].to_list()[:3])
    lo = ", ".join(losers["crude"].to_list()[:3])
    effect = []
    if g:
        effect.append(f"favoured {g}")
    if lo:
        effect.append(f"worked against {lo}")
    if not effect:
        return (
            f"The largest price move was {label}, which {side} "
            f"{abs(deltas[biggest]):.2f} USD/{DEFAULT_DECK[biggest][0]}, but no crude's "
            "value against the benchmark moved materially."
        )
    return (
        f"The largest price move was {label}, which {side} "
        f"{abs(deltas[biggest]):.2f} USD/{DEFAULT_DECK[biggest][0]}. Relative to the "
        f"benchmark, that {' and '.join(effect)}, because their yields of the affected "
        "products differ from WTI's at the same refineries."
    )


def draft_from_db(db_path: str | Path, old_run: str, new_run: str, **kwargs) -> str:
    """Draft from two runs saved with :func:`refinerylens.model.export.save_matrix`."""
    import duckdb

    from refinerylens.model.export import load_matrix

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        decks = {}
        for rid in (old_run, new_run):
            rows = con.execute(
                "select key, price from price_decks where run_id = ?", [rid]
            ).fetchall()
            ill = con.execute(
                "select illustrative from model_runs where run_id = ?", [rid]
            ).fetchone()
            decks[rid] = PriceDeck.from_mapping(dict(rows), illustrative=bool(ill and ill[0]))
    finally:
        con.close()
    return draft_weekly_report(
        load_matrix(db_path, old_run),
        load_matrix(db_path, new_run),
        decks[old_run],
        decks[new_run],
        **kwargs,
    )
