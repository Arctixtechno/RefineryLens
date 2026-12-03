"""API use cases composed from the engine's ``run``.

Everything here is engine-agnostic: rankings, the value matrix and scenarios
are built by solving crude x refinery cases and comparing each crude with the
benchmark crude at the same refinery.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
from statistics import mean

from refinerylens.api import schemas as s
from refinerylens.api.engine import Crude, EngineBackend, Refinery, RunOutcome


class NotFound(LookupError):
    pass


class BadInput(ValueError):
    pass


class _LRU(OrderedDict):
    def __init__(self, maxsize: int = 4096):
        super().__init__()
        self.maxsize = maxsize

    def get_or(self, key, fn):
        if key in self:
            self.move_to_end(key)
            return self[key]
        val = fn()
        self[key] = val
        if len(self) > self.maxsize:
            self.popitem(last=False)
        return val


class Service:
    def __init__(self, engine: EngineBackend):
        self.engine = engine
        self._cache = _LRU()
        self._extra_crudes: dict[str, Crude] = {}

    # ------------------------------------------------------------ catalogue
    @property
    def meta(self) -> s.Meta:
        return s.Meta(engine=self.engine.name, benchmark_crude_id=self.engine.benchmark_crude_id)

    def crudes(self) -> list[Crude]:
        return self.engine.list_crudes()

    def refineries(self) -> list[Refinery]:
        return self.engine.list_refineries()

    def crude(self, crude_id: str) -> Crude:
        if crude_id in self._extra_crudes:
            return self._extra_crudes[crude_id]
        for c in self.crudes():
            if c.id == crude_id:
                return c
        raise NotFound(f"Unknown crude '{crude_id}'.")

    def refinery(self, refinery_id: str) -> Refinery:
        for r in self.refineries():
            if r.id == refinery_id:
                return r
        raise NotFound(f"Unknown refinery '{refinery_id}'.")

    def units(self) -> list[str]:
        seen: dict[str, None] = {}
        for r in self.refineries():
            seen.update(dict.fromkeys(r.capacities_bpd))
        return list(seen)

    def archetypes(self) -> list[str]:
        return list(dict.fromkeys(r.archetype for r in self.refineries()))

    def _check_units(self, units) -> None:
        known = set(self.units())
        bad = sorted(set(units) - known)
        if bad:
            raise BadInput(f"Unknown unit(s) {bad}. Known units: {sorted(known)}.")

    def _check_archetype(self, archetype: str | None) -> None:
        if archetype and archetype not in self.archetypes():
            raise BadInput(f"Unknown archetype '{archetype}'. Known: {self.archetypes()}.")

    def prices(self, inputs: s.PriceInputs | None = None) -> dict[str, float]:
        deck = self.engine.default_prices()
        if inputs is None:
            return deck
        for key in (*inputs.price_overrides, *inputs.price_deltas):
            if key not in deck:
                raise BadInput(f"Unknown price key '{key}'. Known keys: {sorted(deck)}.")
        deck.update(inputs.price_overrides)
        for k, d in inputs.price_deltas.items():
            deck[k] += d
        return deck

    # ------------------------------------------------------------------ run
    def _run(
        self, crude: Crude, ref: Refinery, prices: dict[str, float], outages: frozenset[str]
    ) -> RunOutcome:
        key = (
            crude.id,
            crude.api,
            crude.sulfur_wt,
            crude.tan,
            crude.ccr_wt,
            ref.id,
            tuple(sorted(prices.items())),
            outages,
        )
        return self._cache.get_or(key, lambda: self.engine.run(crude, ref, prices, outages))

    def _benchmark(
        self, ref: Refinery, prices: dict[str, float], outages: frozenset[str]
    ) -> RunOutcome | None:
        try:
            bench = self.crude(self.engine.benchmark_crude_id)
        except NotFound:
            return None
        out = self._run(bench, ref, prices, outages)
        return out if out.feasible else None

    def _valued(self, crude, ref, prices, outages):
        """Run a case and return (outcome, value_vs_benchmark, breakeven)."""
        out = self._run(crude, ref, prices, outages)
        if not out.feasible:
            return out, None, None
        bench = self._benchmark(ref, prices, outages)
        if bench is None:
            return out, None, None
        vvb = round(out.netback - bench.netback, 2)
        bench_price = prices.get(self.engine.benchmark_price_key)
        breakeven = round(bench_price + vvb, 2) if bench_price is not None else None
        return out, vvb, breakeven

    def run(self, req: s.RunRequest) -> s.RunResponse:
        crude, ref = self.crude(req.crude_id), self.refinery(req.refinery_id)
        prices = self.prices(req)
        self._check_units(req.outages)
        outages = frozenset(req.outages)
        out, vvb, breakeven = self._valued(crude, ref, prices, outages)
        bench = self._benchmark(ref, prices, outages) if out.feasible else None
        rate = ref.crude_capacity_bpd
        realised = {**prices, **out.realised_prices}
        products = sorted(
            set(out.yields_vol) | set(out.product_revenue),
            key=lambda p: (
                -out.product_revenue.get(p, out.yields_vol.get(p, 0) * realised.get(p, 0))
            ),
        )
        yields = []
        for p in products:
            v = out.yields_vol.get(p, 0.0)
            rev = out.product_revenue.get(p, v * realised.get(p, 0.0))
            yields.append(
                s.ProductYield(
                    product=p,
                    vol_frac=v,
                    wt_frac=out.yields_wt.get(p),
                    bpd=round(v * rate, 1),
                    # realised $/bbl of product; deck price where volume isn't tracked
                    price=round(rev / v, 2) if v > 1e-6 else realised.get(p, 0.0),
                    revenue_per_bbl_crude=round(rev, 2),
                )
            )
        return s.RunResponse(
            crude_id=crude.id,
            crude_name=crude.name,
            refinery_id=ref.id,
            refinery_name=ref.name,
            feasible=out.feasible,
            infeasible_reason=out.infeasible_reason,
            crude_rate_bpd=rate,
            yields=yields,
            gross_product_worth=out.gross_product_worth,
            opex=out.opex,
            freight=out.freight,
            netback=out.netback,
            benchmark_netback=bench.netback if bench else None,
            value_vs_benchmark=vvb,
            breakeven_price=breakeven,
            binding_constraints=[s.ConstraintOut(**vars(c)) for c in out.binding_constraints],
            notes=out.notes,
            meta=self.meta,
        )

    # ------------------------------------------------------------- rankings
    def _filter_refineries(self, archetype=None, padd=None, ids=None) -> list[Refinery]:
        self._check_archetype(archetype)
        refs = self.refineries()
        if ids is not None:
            refs = [self.refinery(i) for i in ids]
        if archetype:
            refs = [r for r in refs if r.archetype == archetype]
        if padd:
            refs = [r for r in refs if r.padd == padd]
        return refs

    def best_homes(
        self,
        crude_id: str,
        limit: int = 10,
        archetype: str | None = None,
        padd: int | None = None,
        inputs: s.PriceInputs | None = None,
    ) -> s.BestHomesResponse:
        return self._best_homes_for(self.crude(crude_id), limit, archetype, padd, inputs)

    def _best_homes_for(self, crude, limit, archetype=None, padd=None, inputs=None):
        prices = self.prices(inputs)
        ranked, infeasible = [], []
        for ref in self._filter_refineries(archetype, padd):
            out, vvb, be = self._valued(crude, ref, prices, frozenset())
            if not out.feasible:
                infeasible.append(
                    s.InfeasibleEntry(id=ref.id, name=ref.name, reason=out.infeasible_reason or "")
                )
                continue
            ranked.append((out, ref, vvb, be))
        ranked.sort(key=lambda t: -t[0].netback)
        items = [
            s.RankedHome(
                rank=i + 1,
                refinery_id=ref.id,
                name=ref.name,
                archetype=ref.archetype,
                padd=ref.padd,
                netback=out.netback,
                value_vs_benchmark=vvb,
                breakeven_price=be,
                reason=" ".join(out.notes) or "No binding limits.",
            )
            for i, (out, ref, vvb, be) in enumerate(ranked[:limit])
        ]
        return s.BestHomesResponse(
            crude=crude_out(crude), items=items, infeasible=infeasible, meta=self.meta
        )

    def best_crudes(
        self, refinery_id: str, limit: int = 10, inputs: s.PriceInputs | None = None
    ) -> s.BestCrudesResponse:
        ref = self.refinery(refinery_id)
        prices = self.prices(inputs)
        ranked, infeasible = [], []
        for crude in self.crudes():
            out, vvb, be = self._valued(crude, ref, prices, frozenset())
            if not out.feasible:
                infeasible.append(
                    s.InfeasibleEntry(
                        id=crude.id, name=crude.name, reason=out.infeasible_reason or ""
                    )
                )
                continue
            ranked.append((out, crude, vvb, be))
        # Rank on value vs benchmark (freight-inclusive netback) so slates compare fairly.
        ranked.sort(key=lambda t: -(t[2] if t[2] is not None else t[0].netback))
        items = [
            s.RankedCrude(
                rank=i + 1,
                crude_id=c.id,
                name=c.name,
                api=c.api,
                sulfur_wt=c.sulfur_wt,
                netback=out.netback,
                value_vs_benchmark=vvb,
                breakeven_price=be,
                reason=" ".join(out.notes) or "No binding limits.",
            )
            for i, (out, c, vvb, be) in enumerate(ranked[:limit])
        ]
        return s.BestCrudesResponse(
            refinery=refinery_out(ref), items=items, infeasible=infeasible, meta=self.meta
        )

    # --------------------------------------------------------------- matrix
    def matrix(
        self,
        axis: str = "archetype",
        metric: str = "value_vs_benchmark",
        crude_ids: list[str] | None = None,
        refinery_ids: list[str] | None = None,
        inputs: s.PriceInputs | None = None,
    ) -> s.MatrixResponse:
        crudes = [self.crude(c) for c in crude_ids] if crude_ids else self.crudes()
        refs = self._filter_refineries(ids=refinery_ids)
        prices = self.prices(inputs)

        # column id -> refineries in it
        if axis == "refinery":
            groups = {r.id: [r] for r in refs}
        else:
            groups: dict[str, list[Refinery]] = {}
            for r in refs:
                groups.setdefault(r.archetype, []).append(r)

        cells, grid = [], []
        for crude in crudes:
            row = []
            for col, members in groups.items():
                vals = [self._valued(crude, r, prices, frozenset()) for r in members]
                ok = [(o, v) for o, v, _ in vals if o.feasible]
                nb = round(mean(o.netback for o, _ in ok), 2) if ok else None
                vv = [v for _, v in ok if v is not None]
                vvb = round(mean(vv), 2) if vv else None
                cells.append(
                    s.MatrixCell(
                        crude_id=crude.id,
                        column_id=col,
                        feasible=bool(ok),
                        netback=nb,
                        value_vs_benchmark=vvb,
                    )
                )
                row.append(nb if metric == "netback" else vvb)
            grid.append(row)
        return s.MatrixResponse(
            axis=axis,
            metric=metric,
            rows=[c.id for c in crudes],
            columns=list(groups),
            values=grid,
            cells=cells,
            meta=self.meta,
        )

    # ------------------------------------------------------------ scenarios
    def scenario(self, req: s.ScenarioRequest) -> s.ScenarioResponse:
        crudes = [self.crude(c) for c in req.crude_ids] if req.crude_ids else self.crudes()
        refs = self._filter_refineries(ids=req.refinery_ids)
        base_prices = self.prices()
        scen_prices = self.prices(req)
        self._check_units([o.unit for o in req.outages])
        for o in req.outages:
            if o.refinery_id:
                self.refinery(o.refinery_id)  # 404 on unknown ids
            self._check_archetype(o.archetype)

        def outages_for(ref: Refinery) -> frozenset[str]:
            return frozenset(
                o.unit
                for o in req.outages
                if (o.refinery_id in (None, ref.id)) and (o.archetype in (None, ref.archetype))
            )

        def diff(a, b):
            return round(b - a, 2) if a is not None and b is not None else None

        cells = []
        by_crude: dict[str, list[tuple[Refinery, s.ScenarioCell]]] = {}
        for crude in crudes:
            for ref in refs:
                b, bv, _ = self._valued(crude, ref, base_prices, frozenset())
                x, xv, _ = self._valued(crude, ref, scen_prices, outages_for(ref))
                cell = s.ScenarioCell(
                    crude_id=crude.id,
                    refinery_id=ref.id,
                    base_feasible=b.feasible,
                    scenario_feasible=x.feasible,
                    base_netback=b.netback if b.feasible else None,
                    scenario_netback=x.netback if x.feasible else None,
                    delta=diff(
                        b.netback if b.feasible else None, x.netback if x.feasible else None
                    ),
                    base_value_vs_benchmark=bv,
                    scenario_value_vs_benchmark=xv,
                    delta_value_vs_benchmark=diff(bv, xv),
                )
                cells.append(cell)
                by_crude.setdefault(crude.id, []).append((ref, cell))

        def best(pairs, attr):
            ok = [(r, getattr(c, attr)) for r, c in pairs if getattr(c, attr) is not None]
            return max(ok, key=lambda t: t[1])[0].id if ok else None

        summary = []
        for crude in crudes:
            pairs = by_crude.get(crude.id, [])
            d = [c.delta for _, c in pairs if c.delta is not None]
            dv = [
                c.delta_value_vs_benchmark
                for _, c in pairs
                if c.delta_value_vs_benchmark is not None
            ]
            summary.append(
                s.CrudeScenarioSummary(
                    crude_id=crude.id,
                    name=crude.name,
                    mean_delta_netback=round(mean(d), 2) if d else None,
                    mean_delta_value_vs_benchmark=round(mean(dv), 2) if dv else None,
                    best_home_base=best(pairs, "base_netback"),
                    best_home_scenario=best(pairs, "scenario_netback"),
                )
            )
        summary.sort(
            key=lambda c: (
                -(
                    c.mean_delta_value_vs_benchmark
                    if c.mean_delta_value_vs_benchmark is not None
                    else float("-inf")
                )
            )
        )
        return s.ScenarioResponse(name=req.name, crude_summary=summary, cells=cells, meta=self.meta)

    # -------------------------------------------------- new-grade estimator
    def new_grade(self, req: s.SyntheticRequest) -> s.SyntheticResponse:
        crude = self.engine.synthetic_crude(req.api, req.sulfur_wt, req.name)
        crude = replace(crude, synthetic=True)
        homes = self._best_homes_for(crude, req.limit)
        return s.SyntheticResponse(**homes.model_dump())


def crude_out(c: Crude) -> s.CrudeOut:
    return s.CrudeOut(
        id=c.id,
        name=c.name,
        api=c.api,
        sulfur_wt=c.sulfur_wt,
        tan=c.tan,
        ccr_wt=c.ccr_wt,
        origin=c.origin,
        synthetic=c.synthetic,
        cuts_vol=dict(c.cuts_vol),
    )


def refinery_out(r: Refinery) -> s.RefineryOut:
    return s.RefineryOut(
        id=r.id,
        name=r.name,
        archetype=r.archetype,
        padd=r.padd,
        state=r.state,
        crude_capacity_bpd=r.crude_capacity_bpd,
        capacities_bpd=dict(r.capacities_bpd),
        tan_limit=r.tan_limit,
        sulfur_limit_wt=r.sulfur_limit_wt,
    )
