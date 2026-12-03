"""Adapter from the core engine's public functions to ``EngineBackend``.

Built against the interfaces the core engine announced:

* ``crude.library.load_crudes() -> dict[str, Assay]``
* ``crude.synthetic.synthetic_assay(api, sulfur_wt, name=...) -> Assay``
* ``refinery.library.load_refineries() -> dict[str, Refinery]``
* ``model.prices.default_prices() -> PriceDeck`` with ``.prices`` and ``.shocked(changes)``
* ``model.run.run_crude(assay, refinery, prices=None, freight_usd_per_bbl=0.0,
  enforce_limits=True) -> RunResult``

Like ``model.ranking``, the benchmark crude is solved with ``enforce_limits=False``
so it can be valued at every refinery and values vs benchmark stay comparable.

Importing this module raises ``ImportError`` until those modules exist, which
makes :func:`refinerylens.api.engine.get_engine` fall back to the demo engine.
Column and key names that were not pinned down are looked up defensively; if
the core changes shape, fix the ``_pick`` calls here and nothing else.
"""

from __future__ import annotations

import dataclasses
import math
import re
from typing import Any

from refinerylens.api.engine import Constraint, Crude, Refinery, RunOutcome
from refinerylens.crude.library import BENCHMARK, load_crudes  # ImportError => demo engine
from refinerylens.crude.synthetic import synthetic_assay
from refinerylens.model.prices import default_prices
from refinerylens.model.run import run_crude
from refinerylens.refinery.library import load_refineries

BENCHMARK_PRICE_KEY = "wti"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _pick(obj: Any, *names: str, default: Any = None) -> Any:
    for n in names:
        if isinstance(obj, dict) and n in obj:
            return obj[n]
        if not isinstance(obj, dict) and hasattr(obj, n):
            return getattr(obj, n)
    return default


def _num(x: Any) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) else 0.0


def _rows(df: Any) -> list[dict]:
    if df is None:
        return []
    if hasattr(df, "to_dicts"):  # polars
        return df.to_dicts()
    if hasattr(df, "to_dict"):  # pandas
        return df.to_dict("records")
    return list(df)


class CoreAdapter:
    name = "core"

    def __init__(self) -> None:
        self._assays: dict[str, Any] = {}
        self._crudes: list[Crude] = []
        for name, assay in load_crudes().items():
            c = self._to_crude(name, assay)
            self._assays[c.id] = assay
            self._crudes.append(c)
        self._refs: dict[str, Any] = {}
        self._refineries: list[Refinery] = []
        for rid, r in load_refineries().items():
            self._refs[rid] = r
            self._refineries.append(self._to_refinery(rid, r))
        self._deck = default_prices()
        self.benchmark_crude_id = slug(BENCHMARK)
        self.benchmark_price_key = BENCHMARK_PRICE_KEY

    # ------------------------------------------------------------ mapping
    def _to_crude(self, name: str, assay: Any, synthetic: bool = False) -> Crude:
        summ = assay.summary() if hasattr(assay, "summary") else {}
        cuts = {}
        try:
            for row in _rows(assay.cuts()):
                cut = _pick(row, "cut", "name")
                vol = _pick(row, "vol_pct", "yield_vol_pct")
                if vol is None and _pick(row, "vol_frac") is not None:
                    vol = 100 * float(row["vol_frac"])
                if cut is not None and vol is not None:
                    cuts[str(cut)] = float(vol)
        except Exception:  # noqa: BLE001 - cut table is informational only
            cuts = {}
        return Crude(
            id=slug(name),
            name=name,
            api=float(_pick(summ, "api", "API", default=0.0)),
            sulfur_wt=float(_pick(summ, "sulfur_wt", "sulfur", default=0.0)),
            tan=float(_pick(summ, "tan", "TAN", default=0.0)),
            ccr_wt=float(_pick(summ, "ccr_wt", "ccr", default=0.0)),
            origin=str(
                _pick(summ, "origin", default=None)
                or (getattr(assay, "meta", None) or {}).get("origin", "")
            ),
            cuts_vol=cuts,
            synthetic=synthetic,
        )

    @staticmethod
    def _to_refinery(rid: str, r: Any) -> Refinery:
        return Refinery(
            id=rid,
            name=r.name,
            archetype=r.archetype,
            padd=int(r.padd),
            state=r.state,
            capacities_bpd={k: float(v) for k, v in r.units.items()},
            tan_limit=float(r.tan_max),
            sulfur_limit_wt=float(r.sulfur_max),
        )

    # ----------------------------------------------------------- protocol
    def list_crudes(self) -> list[Crude]:
        return list(self._crudes)

    def list_refineries(self) -> list[Refinery]:
        return list(self._refineries)

    def default_prices(self) -> dict[str, float]:
        return {k: float(v) for k, v in self._deck.prices.items()}

    def _deck_for(self, prices: dict[str, float]) -> Any:
        base = self._deck.prices
        changes = {k: v - base[k] for k, v in prices.items() if k in base and v != base[k]}
        return self._deck.shocked(changes) if changes else self._deck

    def synthetic_crude(self, api: float, sulfur_wt: float, name: str | None = None) -> Crude:
        label = name or f"Synthetic {api:g} API {sulfur_wt:g} S"
        assay = synthetic_assay(api, sulfur_wt, name=label)
        crude = self._to_crude(label, assay, synthetic=True)
        crude = dataclasses.replace(crude, id="synthetic-" + crude.id)
        self._assays[crude.id] = assay
        return crude

    def run(
        self,
        crude: Crude,
        refinery: Refinery,
        prices: dict[str, float],
        outages: frozenset[str] = frozenset(),
    ) -> RunOutcome:
        ref = self._refs[refinery.id]
        for unit in sorted(outages):
            ref = ref.without(unit)
        res = run_crude(
            self._assays[crude.id],
            ref,
            prices=self._deck_for(prices),
            enforce_limits=crude.id != self.benchmark_crude_id,
        )

        yields_vol: dict[str, float] = {}
        yields_wt: dict[str, float] = {}
        revenue: dict[str, float] = {}
        for row in _rows(res.products):
            prod = str(row["product"])
            if prod == "burned":
                continue
            vol = float(row.get("vol_pct_crude") or 0.0) / 100
            wt = float(row.get("wt_pct_crude") or 0.0) / 100
            rev = float(row.get("usd_per_bbl_crude") or 0.0)
            if vol > 1e-6:
                yields_vol[prod] = yields_vol.get(prod, 0.0) + round(vol, 4)
            if wt > 1e-6:
                yields_wt[prod] = yields_wt.get(prod, 0.0) + round(wt, 4)
            if abs(rev) > 1e-6:
                revenue[prod] = revenue.get(prod, 0.0) + rev

        shadow = {
            str(row["unit"]): float(row["shadow_usd_per_unit"])
            for row in _rows(res.units)
            if row.get("shadow_usd_per_unit")
        }
        constraints = []
        for cid, label in zip(res.binding_ids, res.binding, strict=False):
            sp = shadow.get(cid[: -len("_capacity")]) if cid.endswith("_capacity") else None
            constraints.append(Constraint(name=cid, detail=label, shadow_price=sp))

        feasible = bool(res.feasible)
        return RunOutcome(
            crude_id=crude.id,
            refinery_id=refinery.id,
            feasible=feasible,
            yields_vol=yields_vol,
            yields_wt=yields_wt,
            product_revenue={k: round(v, 2) for k, v in revenue.items()},
            gross_product_worth=round(_num(res.gpw_usd_bbl), 2),
            opex=round(_num(res.opex_usd_bbl), 2),
            freight=round(_num(res.freight_usd_per_bbl), 2),
            netback=round(_num(res.netback_usd_bbl), 2),
            binding_constraints=constraints,
            infeasible_reason=None if feasible else res.reason_infeasible,
            notes=list(res.reasons or []),
        )


def get_backend() -> CoreAdapter:
    return CoreAdapter()
