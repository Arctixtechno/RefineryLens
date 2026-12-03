"""Best homes for a crude, best crudes for a refinery, and the value matrix.

The value of a crude at a refinery is its netback minus the netback of the benchmark
crude (WTI Cushing by default) run at the same refinery. A positive value means the
refinery could pay more than the benchmark price for it and still earn the same
margin: that is the crude's breakeven differential to the benchmark.

All outputs are directional model estimates on illustrative data, not trading advice.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import polars as pl

from refinerylens.crude.assay import Assay
from refinerylens.crude.library import BENCHMARK, load_crudes
from refinerylens.model.prices import PriceDeck, default_prices
from refinerylens.model.run import RunResult, run_crude
from refinerylens.refinery.config import Refinery
from refinerylens.refinery.library import load_refineries

FreightFn = Callable[[Assay, Refinery], float]


def _defaults(crudes, refineries, prices):
    return (
        crudes if crudes is not None else load_crudes(),
        refineries if refineries is not None else load_refineries(),
        prices or default_prices(),
    )


def run_pairs(
    pairs: list[tuple[Assay, Refinery]],
    prices: PriceDeck,
    freight: FreightFn | None = None,
    max_workers: int = 1,
) -> list[RunResult]:
    def one(pair: tuple[Assay, Refinery]) -> RunResult:
        a, r = pair
        fr = float(freight(a, r)) if freight else 0.0
        return run_crude(a, r, prices, freight_usd_per_bbl=fr)

    if max_workers > 1:
        with ThreadPoolExecutor(max_workers) as ex:
            return list(ex.map(one, pairs))
    return [one(p) for p in pairs]


def _benchmark_netbacks(
    refineries: dict[str, Refinery],
    crudes: dict[str, Assay],
    benchmark: str,
    prices: PriceDeck,
    freight: FreightFn | None,
) -> dict[str, float]:
    bench = crudes[benchmark] if benchmark in crudes else load_crudes()[benchmark]
    out = {}
    for rid, r in refineries.items():
        fr = float(freight(bench, r)) if freight else 0.0
        # the benchmark is valued even where it breaks a limit, so values stay comparable
        out[rid] = run_crude(
            bench, r, prices, freight_usd_per_bbl=fr, enforce_limits=False
        ).netback_usd_bbl
    return out


def value_matrix(
    crudes: dict[str, Assay] | None = None,
    refineries: dict[str, Refinery] | None = None,
    prices: PriceDeck | None = None,
    benchmark: str = BENCHMARK,
    freight: FreightFn | None = None,
) -> pl.DataFrame:
    """Long table: one row per crude x refinery."""
    crudes, refineries, prices = _defaults(crudes, refineries, prices)
    bench = _benchmark_netbacks(refineries, crudes, benchmark, prices, freight)
    pairs = [(a, r) for a in crudes.values() for r in refineries.values()]
    results = run_pairs(pairs, prices, freight)
    rows = []
    for res, (a, r) in zip(results, pairs, strict=True):
        rows.append(
            {
                "crude": a.name,
                "api": round(a.api, 1),
                "sulfur_wt": round(a.sulfur_wt, 2),
                "refinery_id": r.refinery_id,
                "refinery": r.name,
                "archetype": r.archetype,
                "padd": r.padd,
                "feasible": res.feasible,
                "netback_usd_bbl": res.netback_usd_bbl if res.feasible else None,
                "value_vs_benchmark_usd_bbl": res.netback_usd_bbl - bench[r.refinery_id]
                if res.feasible
                else None,
                "gpw_usd_bbl": res.gpw_usd_bbl if res.feasible else None,
                "freight_usd_per_bbl": res.freight_usd_per_bbl,
                "reason": "; ".join(res.reasons[:2]) if res.feasible else res.reason_infeasible,
            }
        )
    return pl.DataFrame(rows)


def best_homes(
    crude: str | Assay,
    crudes: dict[str, Assay] | None = None,
    refineries: dict[str, Refinery] | None = None,
    prices: PriceDeck | None = None,
    benchmark: str = BENCHMARK,
    freight: FreightFn | None = None,
) -> pl.DataFrame:
    """Refineries ranked by what this crude is worth to them."""
    crudes, refineries, prices = _defaults(crudes, refineries, prices)
    assay = crude if isinstance(crude, Assay) else crudes[crude]
    m = value_matrix({assay.name: assay}, refineries, prices, benchmark, freight)
    return _rank(m.drop("crude", "api", "sulfur_wt"))


def best_crudes(
    refinery_id: str | Refinery,
    crudes: dict[str, Assay] | None = None,
    refineries: dict[str, Refinery] | None = None,
    prices: PriceDeck | None = None,
    benchmark: str = BENCHMARK,
    freight: FreightFn | None = None,
) -> pl.DataFrame:
    """Crudes ranked by value at one refinery."""
    crudes, refineries, prices = _defaults(crudes, refineries, prices)
    ref = refinery_id if isinstance(refinery_id, Refinery) else refineries[refinery_id]
    m = value_matrix(crudes, {ref.refinery_id: ref}, prices, benchmark, freight)
    return _rank(m.drop("refinery_id", "refinery", "archetype", "padd"))


def _rank(df: pl.DataFrame) -> pl.DataFrame:
    df = df.sort(
        ["feasible", "value_vs_benchmark_usd_bbl"], descending=[True, True], nulls_last=True
    )
    return df.with_columns(
        pl.when(pl.col("feasible"))
        .then(pl.int_range(1, pl.len() + 1))
        .otherwise(None)
        .alias("rank")
    ).select("rank", pl.all().exclude("rank"))
