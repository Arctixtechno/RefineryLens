"""Validation checks from the spec, ready for real EIA data.

* :func:`regional_yields` sums modelled refineries per PADD and compares gasoline,
  distillate and jet yields with EIA's reported regional yields (target +/- 3 pp).
* :func:`imports_hit_rate` compares the model's top-N refineries for each imported
  grade with the refineries that actually bought it (EIA Company Level Imports;
  target: over half of actual buyers in the model's top 10).

Both take plain polars frames so they work with whatever the ingest layer produces.
With the illustrative data in this repo the numbers mean nothing; they exist so the
checks run the moment real EIA tables are loaded.
"""

from __future__ import annotations

import polars as pl

from refinerylens.crude.assay import Assay
from refinerylens.model.prices import PriceDeck, default_prices
from refinerylens.model.ranking import best_homes
from refinerylens.model.run import run_crude
from refinerylens.refinery.config import Refinery

YIELD_GROUPS = {
    "gasoline": ("gasoline",),
    "distillate": ("ulsd", "hs_gasoil"),
    "jet": ("jet",),
}


def modelled_yields(
    slates: dict[str, Assay],
    refineries: dict[str, Refinery],
    prices: PriceDeck | None = None,
) -> pl.DataFrame:
    """Volume yields (% of crude) per refinery, running each refinery on its slate.

    ``slates`` maps refinery_id -> assay (a blend for a multi-crude slate).
    """
    prices = prices or default_prices()
    rows = []
    for rid, ref in refineries.items():
        if rid not in slates:
            continue
        r = run_crude(slates[rid], ref, prices, enforce_limits=False)
        if not r.feasible:
            continue
        vols = {p["product"]: p["bpd"] for p in r.products.iter_rows(named=True)}
        row = {"refinery_id": rid, "padd": ref.padd, "crude_bpd": r.crude_bpd}
        for group, prods in YIELD_GROUPS.items():
            row[f"{group}_bpd"] = sum(vols.get(p, 0.0) for p in prods)
        rows.append(row)
    return pl.DataFrame(rows)


def regional_yields(
    modelled: pl.DataFrame, eia: pl.DataFrame, tolerance_pp: float = 3.0
) -> pl.DataFrame:
    """Compare modelled PADD yields with EIA's.

    ``eia`` columns: padd, product (gasoline | distillate | jet), yield_pct.
    """
    agg = modelled.group_by("padd").agg(
        pl.col("crude_bpd").sum(),
        *[pl.col(f"{g}_bpd").sum() for g in YIELD_GROUPS],
    )
    long = agg.unpivot(
        index=["padd", "crude_bpd"],
        on=[f"{g}_bpd" for g in YIELD_GROUPS],
        variable_name="product",
        value_name="bpd",
    ).with_columns(
        pl.col("product").str.replace("_bpd", ""),
        (100.0 * pl.col("bpd") / pl.col("crude_bpd")).alias("model_pct"),
    )
    out = long.join(
        eia.select("padd", "product", pl.col("yield_pct").alias("eia_pct")),
        on=["padd", "product"],
        how="inner",
    )
    return (
        out.with_columns(
            (pl.col("model_pct") - pl.col("eia_pct")).alias("diff_pp"),
        )
        .with_columns((pl.col("diff_pp").abs() <= tolerance_pp).alias("pass"))
        .sort("padd", "product")
    )


def imports_hit_rate(
    imports: pl.DataFrame,
    crudes: dict[str, Assay],
    refineries: dict[str, Refinery],
    prices: PriceDeck | None = None,
    top_n: int = 10,
) -> pl.DataFrame:
    """For each grade, share of actual buyers that are in the model's top N homes.

    ``imports`` columns: grade (matching a crude name), refinery_id, quantity_kbbl.
    """
    rows = []
    for grade, grp in imports.group_by("grade"):
        g = grade[0] if isinstance(grade, tuple) else grade
        if g not in crudes:
            continue
        buyers = set(grp.filter(pl.col("quantity_kbbl") > 0)["refinery_id"].drop_nulls())
        buyers &= set(refineries)
        if not buyers:
            continue
        homes = best_homes(crudes[g], crudes=crudes, refineries=refineries, prices=prices)
        top = set(homes.filter(pl.col("rank") <= top_n)["refinery_id"])
        hits = len(buyers & top)
        rows.append(
            {
                "grade": g,
                "actual_buyers": len(buyers),
                "in_model_top_n": hits,
                "hit_rate": hits / len(buyers),
                "pass": hits / len(buyers) > 0.5,
            }
        )
    return pl.DataFrame(
        rows,
        schema={
            "grade": pl.Utf8,
            "actual_buyers": pl.Int64,
            "in_model_top_n": pl.Int64,
            "hit_rate": pl.Float64,
            "pass": pl.Boolean,
        },
    )
