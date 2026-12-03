"""Adapter from the core engine's public functions to ``EngineBackend``.

Built against the interfaces the core engine announced:

* ``crude.library.load_crudes() -> dict[str, Assay]``
* ``crude.synthetic.synthetic_assay(api, sulfur_wt, name=...) -> Assay``
* ``refinery.library.load_refineries() -> dict[str, Refinery]``
* ``model.prices.default_prices() -> PriceDeck`` with ``.prices`` and ``.shocked(changes)``
* ``model.run.run_crude(assay, refinery, prices=None, freight_usd_per_bbl=0.0) -> RunResult``

Importing this module raises ``ImportError`` until those modules exist, which
makes :func:`refinerylens.api.engine.get_engine` fall back to the demo engine.
Column and key names that were not pinned down are looked up defensively; if
the core changes shape, fix the ``_pick`` calls here and nothing else.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Any

from refinerylens.api.engine import Constraint, Crude, Refinery, RunOutcome
from refinerylens.crude.library import load_crudes  # ImportError here => demo engine
from refinerylens.crude.synthetic import synthetic_assay
from refinerylens.model.prices import default_prices
from refinerylens.model.run import run_crude
from refinerylens.refinery.library import load_refineries

BENCHMARK_NAME = "WTI Cushing"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _pick(obj: Any, *names: str, default: Any = None) -> Any:
    for n in names:
        if isinstance(obj, dict) and n in obj:
            return obj[n]
        if not isinstance(obj, dict) and hasattr(obj, n):
            return getattr(obj, n)
    return default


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
        self.benchmark_crude_id = slug(BENCHMARK_NAME)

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
        prices = {k: float(v) for k, v in self._deck.prices.items()}
        bench = prices.get(BENCHMARK_NAME)
        if bench is not None:
            prices.setdefault(f"crude:{self.benchmark_crude_id}", bench)
        return prices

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
        if outages:
            units = {k: (0.0 if k in outages else v) for k, v in ref.units.items()}
            ref = dataclasses.replace(ref, units=units)
        res = run_crude(self._assays[crude.id], ref, prices=self._deck_for(prices))

        yields = {}
        for row in _rows(_pick(res, "products")):
            prod = _pick(row, "product", "name")
            frac = _pick(row, "vol_frac", "yield_vol_frac")
            if frac is None:
                pct = _pick(row, "vol_pct", "yield_vol_pct")
                frac = pct / 100 if pct is not None else None
            if prod is not None and frac is not None:
                yields[str(prod)] = round(float(frac), 4)

        constraints = []
        shadow = {}
        for row in _rows(_pick(res, "units")):
            sp = _pick(row, "shadow_usd_per_bbl")
            if sp:
                shadow[str(row.get("unit"))] = float(sp)
        for b in _pick(res, "binding", default=[]) or []:
            unit = str(b).replace("_capacity", "")
            constraints.append(
                Constraint(name=str(b), detail=str(b), shadow_price=shadow.get(unit))
            )

        feasible = bool(res.feasible)
        return RunOutcome(
            crude_id=crude.id,
            refinery_id=refinery.id,
            feasible=feasible,
            yields_vol=yields,
            gross_product_worth=round(float(_pick(res, "gpw_usd_bbl", default=0.0) or 0.0), 2),
            opex=round(float(_pick(res, "opex_usd_bbl", default=0.0) or 0.0), 2),
            freight=round(float(_pick(res, "freight_usd_bbl", default=0.0) or 0.0), 2),
            netback=round(float(_pick(res, "netback_usd_bbl", default=0.0) or 0.0), 2),
            binding_constraints=constraints,
            infeasible_reason=None if feasible else _pick(res, "reason_infeasible"),
            notes=list(_pick(res, "reasons", default=[]) or []),
        )


def get_backend() -> CoreAdapter:
    return CoreAdapter()
