"""V1 scenario tools: price shocks, unit outages, shadow prices, new-grade estimator."""

from __future__ import annotations

import polars as pl

from refinerylens.crude.assay import Assay
from refinerylens.crude.library import BENCHMARK, load_crudes
from refinerylens.crude.synthetic import synthetic_assay
from refinerylens.model.prices import PriceDeck, default_prices
from refinerylens.model.ranking import FreightFn, best_homes, value_matrix
from refinerylens.model.run import run_crude
from refinerylens.refinery.config import Refinery
from refinerylens.refinery.library import load_refineries

KEY = ["crude", "refinery_id"]


def _compare(base: pl.DataFrame, scen: pl.DataFrame) -> pl.DataFrame:
    b = base.select(
        *KEY,
        "refinery",
        "archetype",
        "feasible",
        pl.col("netback_usd_bbl").alias("base_netback"),
        pl.col("value_vs_benchmark_usd_bbl").alias("base"),
    )
    s = scen.select(
        *KEY,
        pl.col("feasible").alias("scenario_feasible"),
        pl.col("netback_usd_bbl").alias("scenario_netback"),
        pl.col("value_vs_benchmark_usd_bbl").alias("scenario"),
    )
    return (
        b.join(s, on=KEY, how="left")
        .with_columns(
            (pl.col("scenario") - pl.col("base")).alias("delta"),
            (pl.col("scenario_netback") - pl.col("base_netback")).alias("netback_delta"),
        )
        .sort("delta", descending=True, nulls_last=True)
    )


def price_scenario(
    changes: dict[str, float],
    crudes: dict[str, Assay] | None = None,
    refineries: dict[str, Refinery] | None = None,
    prices: PriceDeck | None = None,
    benchmark: str = BENCHMARK,
    freight: FreightFn | None = None,
) -> pl.DataFrame:
    """Re-solve every pair with shocked prices, e.g. ``{"ulsd": +5}``.

    ``delta`` is the change in value versus the benchmark (which crudes *gain relative
    to WTI*); ``netback_delta`` is the absolute change in netback.
    """
    prices = prices or default_prices()
    crudes = crudes if crudes is not None else load_crudes()
    refineries = refineries if refineries is not None else load_refineries()
    base = value_matrix(crudes, refineries, prices, benchmark, freight)
    scen = value_matrix(crudes, refineries, prices.shocked(changes), benchmark, freight)
    return _compare(base, scen)


def unit_outage(
    refinery_id: str,
    unit: str,
    crudes: dict[str, Assay] | None = None,
    refineries: dict[str, Refinery] | None = None,
    prices: PriceDeck | None = None,
    benchmark: str = BENCHMARK,
    freight: FreightFn | None = None,
) -> pl.DataFrame:
    """Take one unit offline at one refinery and see which crudes lose value.

    Values in the outage case are measured against the benchmark run at the *same
    crippled* refinery, so ``delta`` shows the change in relative value; the absolute
    hit is ``netback_delta``.
    """
    prices = prices or default_prices()
    crudes = crudes if crudes is not None else load_crudes()
    refineries = refineries if refineries is not None else load_refineries()
    ref = refineries[refinery_id]
    if ref.capacity(unit) <= 0:
        raise ValueError(f"{ref.name} has no {unit} capacity to take offline")
    base = value_matrix(crudes, {refinery_id: ref}, prices, benchmark, freight)
    out_ref = ref.without(unit)
    scen = value_matrix(crudes, {refinery_id: out_ref}, prices, benchmark, freight)
    return _compare(base, scen)


def shadow_prices(
    refinery_id: str | Refinery,
    crude: str | Assay,
    refineries: dict[str, Refinery] | None = None,
    crudes: dict[str, Assay] | None = None,
    prices: PriceDeck | None = None,
) -> pl.DataFrame:
    """Value of one more barrel per day of each unit's capacity (USD/bbl), with an
    annualised value per 1,000 b/d of extra capacity."""
    refineries = refineries if refineries is not None else load_refineries(True)
    crudes = crudes if crudes is not None else load_crudes()
    ref = refinery_id if isinstance(refinery_id, Refinery) else refineries[refinery_id]
    assay = crude if isinstance(crude, Assay) else crudes[crude]
    r = run_crude(assay, ref, prices or default_prices(), enforce_limits=False)
    if not r.feasible:
        raise ValueError(r.reason_infeasible)
    return r.units.with_columns(
        (pl.col("shadow_usd_per_unit") * 1000 * 365 / 1e6).alias("usd_m_per_year_per_1000")
    ).sort("shadow_usd_per_unit", descending=True)


def new_grade(
    api: float,
    sulfur_wt: float,
    name: str = "New grade",
    tan: float | None = None,
    pour_c: float | None = None,
    use_library: bool = False,
    refineries: dict[str, Refinery] | None = None,
    prices: PriceDeck | None = None,
    benchmark: str = BENCHMARK,
    freight: FreightFn | None = None,
) -> tuple[Assay, pl.DataFrame]:
    """Synthetic assay for a grade with no published assay, and its likely buyers."""
    library = load_crudes() if use_library else None
    assay = synthetic_assay(api, sulfur_wt, name, tan=tan, pour_c=pour_c, library=library)
    homes = best_homes(
        assay, refineries=refineries, prices=prices, benchmark=benchmark, freight=freight
    )
    return assay, homes
