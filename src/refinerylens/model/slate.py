"""Crude slates: several crudes in one LP.

* :func:`optimise_slate` lets the LP choose how much of each crude to buy at given
  crude prices (benchmark + differential), within optional min/max rates.
* :func:`incremental_values` answers "which alternative crudes beat our current slate?":
  for each candidate it swaps a small increment into the refinery's current slate
  (displacing the slate pro rata) and reports the candidate's *breakeven price*, the
  most the refinery could pay for it and keep the same margin.

Crudes stay segregated in the network (each crude's cuts are their own streams), so the
slate LP is still linear.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from refinerylens.crude.assay import Assay
from refinerylens.crude.blend import blend
from refinerylens.crude.library import load_crudes
from refinerylens.model.lp import solve
from refinerylens.model.prices import PriceDeck, default_prices
from refinerylens.model.run import RunResult, summarise
from refinerylens.refinery.config import Refinery


@dataclass
class SlateResult:
    run: RunResult
    slate: pl.DataFrame  # crude, bpd, share_pct, price_usd_bbl
    margin_usd_d: float
    margin_usd_bbl: float


def crude_prices_from_diffs(diffs: dict[str, float], prices: PriceDeck) -> dict[str, float]:
    """Crude prices (USD/bbl) from differentials to the benchmark (WTI) price."""
    return {k: prices["wti"] + v for k, v in diffs.items()}


def optimise_slate(
    refinery: Refinery,
    crudes: dict[str, Assay],
    crude_prices: dict[str, float],
    prices: PriceDeck | None = None,
    bounds: dict[str, tuple[float, float]] | None = None,
    fill_cdu: bool = False,
    utilisation: float = 1.0,
) -> SlateResult:
    """Choose the margin-maximising crude slate at given crude prices."""
    prices = prices or default_prices()
    assays = [crudes[n] for n in crude_prices]
    sol = solve(
        assays,
        refinery,
        prices,
        utilisation=utilisation,
        crude_costs=crude_prices,
        bounds=bounds,
        fill_cdu=fill_cdu,
    )
    if sol.status != "optimal":
        raise RuntimeError(f"slate LP not solved: {sol.status}")
    used = {n: r for n, r in sol.crude_rates_bpd.items() if r > 1e-6}
    if used:
        mix = blend([crudes[n] for n in used], list(used.values()), name="Optimal slate")
    else:
        mix = assays[0]
    run = summarise(mix, refinery, prices, sol, 0.0)
    total = sum(used.values()) or 1.0
    slate = pl.DataFrame(
        {
            "crude": list(sol.crude_rates_bpd),
            "bpd": list(sol.crude_rates_bpd.values()),
            "share_pct": [100.0 * v / total for v in sol.crude_rates_bpd.values()],
            "price_usd_bbl": [crude_prices[n] for n in sol.crude_rates_bpd],
        }
    ).sort("bpd", descending=True)
    return SlateResult(
        run=run, slate=slate, margin_usd_d=sol.objective, margin_usd_bbl=sol.objective / total
    )


def _fixed_slate_margin(
    refinery: Refinery, crudes: dict[str, Assay], rates: dict[str, float], prices: PriceDeck
) -> float:
    """Gross margin (no crude cost) of a fixed slate, USD/d."""
    assays = [crudes[n] for n in rates]
    total = sum(rates.values())
    sol = solve(
        assays,
        refinery,
        prices,
        crude_bpd=total,
        crude_costs={n: 0.0 for n in rates},
        bounds={n: (r, r) for n, r in rates.items()},
        enforce_limits=False,
    )
    if sol.status != "optimal":
        return float("nan")
    return sol.objective


def incremental_values(
    refinery: Refinery,
    base_slate: dict[str, float],
    candidates: dict[str, Assay] | None = None,
    prices: PriceDeck | None = None,
    base_prices: dict[str, float] | None = None,
    increment_frac: float = 0.10,
    market_prices: dict[str, float] | None = None,
) -> pl.DataFrame:
    """Breakeven price of each candidate crude against a refinery's current slate.

    ``base_slate``: {crude name: b/d}. ``base_prices``: what the refinery pays for its
    slate crudes (default: WTI price). If ``market_prices`` are given, ``advantage`` is
    breakeven minus market price: positive means the candidate beats the slate.
    """
    prices = prices or default_prices()
    lib = load_crudes()
    candidates = candidates if candidates is not None else lib
    pool = {**lib, **candidates}
    total = sum(base_slate.values())
    if total <= 0:
        raise ValueError("base slate is empty")
    base_prices = base_prices or {n: prices["wti"] for n in base_slate}
    avg_base_price = sum(base_prices[n] * r for n, r in base_slate.items()) / total
    inc = increment_frac * total
    base_margin = _fixed_slate_margin(refinery, pool, base_slate, prices)
    rows = []
    for name, assay in candidates.items():
        rates = {n: r * (1 - increment_frac) for n, r in base_slate.items()}
        rates[name] = rates.get(name, 0.0) + inc
        tan = sum(pool[n].tan * r for n, r in rates.items()) / total
        sul = sum(pool[n].sulfur_wt * r for n, r in rates.items()) / total
        note = ""
        if tan > refinery.tan_max + 1e-9:
            note = f"slate TAN {tan:.2f} above limit"
        elif sul > refinery.sulfur_max + 1e-9:
            note = f"slate sulfur {sul:.2f}% above limit"
        margin = _fixed_slate_margin(refinery, pool, rates, prices)
        breakeven = avg_base_price + (margin - base_margin) / inc
        row = {
            "crude": name,
            "api": round(assay.api, 1),
            "sulfur_wt": round(assay.sulfur_wt, 2),
            "breakeven_usd_bbl": breakeven,
            "breakeven_vs_wti": breakeven - prices["wti"],
            "note": note,
        }
        if market_prices and name in market_prices:
            row["market_usd_bbl"] = market_prices[name]
            row["advantage_usd_bbl"] = breakeven - market_prices[name]
        rows.append(row)
    return pl.DataFrame(rows).sort("breakeven_usd_bbl", descending=True)
