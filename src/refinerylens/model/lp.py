"""Refinery LP: network build and solve (Pyomo + HiGHS).

The network starts from the crude cuts, follows ``ROUTES`` through the units the
refinery actually has, and ends in product pools. Decision variables are the mass
flows (t/d) on every arc. Constraints:

* disposition: everything made goes somewhere;
* unit capacity (b/d of feed; alkylation on product; hydrogen plant and SRU in t/d);
* unit feed-quality limits (FCC and hydrocracker CCR and metals), linear because every
  stream's quality is a constant;
* hydrogen balance: reformer + hydrogen plant >= consumption, surplus to fuel;
* sulfur recovery: all H2S must go to the SRU (so SRU size caps sour processing);
* product pool specs (linear by volume or mass, via blending indices where needed);
* crude rate fixed at CDU capacity x utilisation.

Objective: product revenue - variable opex - purchased natural gas and isobutane.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pyomo.environ as pyo

from refinerylens.crude.assay import Assay
from refinerylens.model.pools import POOLS
from refinerylens.model.prices import PriceDeck
from refinerylens.refinery.config import Refinery
from refinerylens.refinery.streams import BBL_M3, ROUTES, Stream
from refinerylens.refinery.units import (
    CDU_OPEX_USD_BBL,
    FUEL_GAS_MMBTU_PER_T,
    H2_PLANT_MMBTU_PER_T,
    H2S_S_FRAC,
    HYDROGEN_PLANT_OPEX_USD_T,
    SRU_OPEX_USD_T,
    T_PER_MMCF_H2,
    T_PER_SHORT_TON,
    UNITS,
    Product,
    UnitOutput,
)

MAX_DEPTH = 6
ISOBUTANE_SG = 0.563
CRUDE_CUTS = (
    ("lpg", -1e9, 20.0),
    ("light_naphtha", 20.0, 80.0),
    ("heavy_naphtha", 80.0, 165.0),
    ("kerosene", 165.0, 235.0),
    ("diesel", 235.0, 325.0),
    ("atm_gasoil", 325.0, 370.0),
    ("atm_residue", 370.0, 1e9),
)
VDU_SPLIT_C = 565.0
STREAM_PROPS = (
    "sg",
    "sulfur_wt",
    "ron",
    "cetane_index",
    "smoke_mm",
    "freeze_c",
    "cloud_c",
    "visc50",
    "ccr_wt",
    "nive_ppm",
    "nitrogen_ppm",
    "kw",
    "n2a",
    "tan",
)


@dataclass
class Network:
    streams: dict[str, Stream] = field(default_factory=dict)
    root_frac: dict[str, float] = field(default_factory=dict)  # t per t of its crude
    root_crude: dict[str, str] = field(default_factory=dict)  # root sid -> crude name
    arcs: list[tuple[str, str]] = field(default_factory=list)
    # (feed sid, unit) -> UnitOutput and the child sids in product order
    unit_arcs: dict[tuple[str, str], tuple[UnitOutput, list[str]]] = field(default_factory=dict)
    parent: dict[str, tuple[str, str, float]] = field(default_factory=dict)  # child -> arc,y


def _cut_props(assay: Assay, t_lo: float, t_hi: float, kind: str) -> dict[str, float]:
    c = assay.cut(t_lo, t_hi)
    props = {k: c[k] for k in STREAM_PROPS if k in c}
    if kind == "lpg":
        props.update({"ron": 95.0, "rvp_psi": 60.0})
    elif kind == "light_naphtha":
        props["rvp_psi"] = 12.0
    elif kind == "heavy_naphtha":
        props["rvp_psi"] = 1.5
    return props


def _has(refinery: Refinery, dest: str) -> bool:
    if dest.startswith("pool:"):
        return True
    if dest == "sru":
        return refinery.capacity("sulfur") > 0
    return refinery.capacity(dest) > 0


def _has_outlet(refinery: Refinery, kind: str) -> bool:
    return any(_has(refinery, d) for d in ROUTES.get(kind, ()))


def build_network(assays: Assay | list[Assay], refinery: Refinery) -> Network:
    """Stream network for one crude, or several crudes kept segregated (a slate)."""
    if isinstance(assays, Assay):
        assays = [assays]
    multi = len(assays) > 1
    net = Network()
    queue: list[Stream] = []
    vdu_split: dict[str, tuple[Assay, float, float]] = {}
    for assay in assays:
        prefix = f"{assay.name}|" if multi else ""
        for kind, lo, hi in CRUDE_CUTS:
            c = assay.cut(lo, hi)
            if c["wt_frac"] <= 1e-9:
                continue
            s = Stream(prefix + kind, kind, _cut_props(assay, lo, hi, kind), ())
            net.streams[s.sid] = s
            net.root_frac[s.sid] = c["wt_frac"]
            net.root_crude[s.sid] = assay.name
            queue.append(s)
        vgo_wt = assay.cut(370.0, VDU_SPLIT_C)["wt_frac"]
        vr_wt = assay.cut(VDU_SPLIT_C, 1e9)["wt_frac"]
        vdu_split[prefix + "atm_residue"] = (assay, vgo_wt, vr_wt)

    while queue:
        s = queue.pop(0)
        for dest in ROUTES.get(s.kind, ()):
            if not _has(refinery, dest):
                continue
            if dest.startswith("pool:"):
                net.arcs.append((s.sid, dest))
                continue
            if dest in s.lineage or len(s.lineage) >= MAX_DEPTH:
                continue
            if dest == "sru":
                net.arcs.append((s.sid, dest))
                continue
            if dest == "vdu":
                assay, vgo_wt, vr_wt = vdu_split[s.sid]
                out = UnitOutput(
                    products=[
                        Product(
                            "vgo",
                            vgo_wt / (vgo_wt + vr_wt),
                            _cut_props(assay, 370.0, VDU_SPLIT_C, "vgo"),
                        ),
                        Product(
                            "vacuum_residue",
                            vr_wt / (vgo_wt + vr_wt),
                            _cut_props(assay, VDU_SPLIT_C, 1e9, "vacuum_residue"),
                        ),
                    ]
                )
            else:
                out = UNITS[dest].process(s)
            if any(
                p.mass_yield > 1e-12 and not _has_outlet(refinery, p.kind) for p in out.products
            ):
                continue  # e.g. no SRU for the H2S this unit would make
            net.arcs.append((s.sid, dest))
            child_ids = []
            for prod in out.products:
                if prod.mass_yield <= 0:
                    child_ids.append("")
                    continue
                cid = f"{prod.kind}<{dest}<{s.sid}"
                child = Stream(cid, prod.kind, prod.props, (*s.lineage, dest))
                net.streams[cid] = child
                net.parent[cid] = (s.sid, dest, prod.mass_yield)
                child_ids.append(cid)
                queue.append(child)
            net.unit_arcs[(s.sid, dest)] = (out, child_ids)
    return net


@dataclass
class LPSolution:
    status: str
    objective: float
    flows: dict[tuple[str, str], float]
    mass: dict[str, float]
    crude_t: float
    crude_bpd: float
    h2_make_t: float
    h2_vent_t: float
    isobutane_t: float
    sulfur_t: float
    revenue: dict[str, float]
    opex: dict[str, float]
    duals: dict[str, float]
    unit_feed_bpd: dict[str, float]
    network: Network
    crude_rates_bpd: dict[str, float] = field(default_factory=dict)
    crude_cost_usd: float = 0.0
    sulfur_in_t: float = 0.0


def solve(
    assay: Assay | list[Assay],
    refinery: Refinery,
    prices: PriceDeck,
    utilisation: float = 1.0,
    crude_bpd: float | None = None,
    crude_costs: dict[str, float] | None = None,
    bounds: dict[str, tuple[float, float]] | None = None,
    fill_cdu: bool = False,
    enforce_limits: bool = True,
) -> LPSolution:
    """Solve the refinery LP.

    One assay: the crude rate is fixed (CDU capacity x utilisation, or ``crude_bpd``)
    and no crude cost is charged, so the objective is the crude's gross margin.

    Several assays (slate mode): each crude's rate is a variable within ``bounds``
    (b/d), total crude <= CDU capacity x utilisation (== if ``fill_cdu``), crude cost
    ``crude_costs`` (USD/bbl) is charged, and the slate's TAN and sulfur must stay under
    the refinery's limits when ``enforce_limits``.
    """
    assays = assay if isinstance(assay, list) else [assay]
    slate = isinstance(assay, list)
    net = build_network(assays, refinery)
    total_bpd = crude_bpd if crude_bpd is not None else refinery.cdu_bpd * utilisation
    ng = prices["natural_gas"]
    fuel_gas_usd_t = ng * FUEL_GAS_MMBTU_PER_T

    m = pyo.ConcreteModel()
    arc_idx = list(range(len(net.arcs)))
    m.f = pyo.Var(arc_idx, domain=pyo.NonNegativeReals)
    m.h2_make = pyo.Var(
        domain=pyo.NonNegativeReals, bounds=(0, refinery.capacity("hydrogen") * T_PER_MMCF_H2)
    )
    m.h2_vent = pyo.Var(domain=pyo.NonNegativeReals)
    arc_pos = {a: i for i, a in enumerate(net.arcs)}
    by_name = {a.name: a for a in assays}
    t_per_bbl = {a.name: BBL_M3 * a.sg for a in assays}
    if slate:
        if len(by_name) != len(assays):
            raise ValueError("crude names in a slate must be unique")
        bounds = bounds or {}
        m.x = pyo.Var(list(by_name), domain=pyo.NonNegativeReals)
        for n in by_name:
            lo, hi = bounds.get(n, (0.0, total_bpd))
            m.x[n].setlb(lo)
            m.x[n].setub(min(hi, total_bpd))
        tot = sum(m.x[n] for n in by_name)
        m.cdu = pyo.Constraint(expr=(tot == total_bpd) if fill_cdu else (tot <= total_bpd))
        crude_t_of = {n: t_per_bbl[n] * m.x[n] for n in by_name}
        if enforce_limits:
            m.tan_lim = pyo.Constraint(
                expr=sum(crude_t_of[n] * (by_name[n].tan - refinery.tan_max) for n in by_name) <= 0
            )
            m.s_lim = pyo.Constraint(
                expr=sum(
                    crude_t_of[n] * (by_name[n].sulfur_wt - refinery.sulfur_max) for n in by_name
                )
                <= 0
            )
    else:
        crude_t_of = {assays[0].name: t_per_bbl[assays[0].name] * total_bpd}
    crude_bpd_expr = sum(m.x[n] for n in by_name) if slate else total_bpd

    def mass_expr(sid: str):
        if sid in net.root_frac:
            return crude_t_of[net.root_crude[sid]] * net.root_frac[sid]
        psid, unit, y = net.parent[sid]
        return y * m.f[arc_pos[(psid, unit)]]

    out_arcs: dict[str, list[int]] = {}
    for i, (sid, _dest) in enumerate(net.arcs):
        out_arcs.setdefault(sid, []).append(i)

    # disposition
    m.disp = pyo.ConstraintList()
    for sid in net.streams:
        arcs = out_arcs.get(sid, [])
        if not arcs:
            raise RuntimeError(f"stream {sid} has no outlet")
        m.disp.add(sum(m.f[i] for i in arcs) == mass_expr(sid))

    # unit capacity and feed limits
    unit_in: dict[str, list[int]] = {}
    for i, (_sid, dest) in enumerate(net.arcs):
        if not dest.startswith("pool:") and dest != "sru":
            unit_in.setdefault(dest, []).append(i)
    m.cap = pyo.ConstraintList()
    cap_con: dict[str, int] = {}
    for unit, arcs in unit_in.items():
        cap = refinery.capacity(unit)
        if unit == "alkylation":
            expr = 0
            for i in arcs:
                out, kids = net.unit_arcs[net.arcs[i]]
                for prod, kid in zip(out.products, kids, strict=True):
                    if prod.kind == "alkylate" and kid:
                        expr += prod.mass_yield * net.streams[kid].bbl_per_t() * m.f[i]
        else:
            expr = sum(net.streams[net.arcs[i][0]].bbl_per_t() * m.f[i] for i in arcs)
        m.cap.add(expr <= cap)
        cap_con[unit] = len(m.cap)
    m.qual = pyo.ConstraintList()
    for unit, arcs in unit_in.items():
        model = UNITS.get(unit)
        if model is None:
            continue
        for prop, qmax in model.feed_limits.items():
            m.qual.add(
                sum((net.streams[net.arcs[i][0]].p(prop) - qmax) * m.f[i] for i in arcs) <= 0
            )

    # hydrogen balance
    h2_terms = []
    ic4_terms = []
    for (sid, unit), (out, _kids) in net.unit_arcs.items():
        i = arc_pos[(sid, unit)]
        if out.h2_consumed:
            h2_terms.append(out.h2_consumed * m.f[i])
        if out.purchased.get("isobutane"):
            ic4_terms.append(out.purchased["isobutane"] * m.f[i])
    m.h2bal = pyo.Constraint(expr=sum(h2_terms) + m.h2_vent == m.h2_make)

    # sulfur recovery
    sru_arcs = [i for i, (_s, d) in enumerate(net.arcs) if d == "sru"]
    sulfur_expr = sum(H2S_S_FRAC * m.f[i] for i in sru_arcs) if sru_arcs else 0
    if sru_arcs:
        m.sru = pyo.Constraint(expr=sulfur_expr <= refinery.capacity("sulfur") * T_PER_SHORT_TON)

    # pool specs
    pool_in: dict[str, list[int]] = {}
    for i, (_sid, dest) in enumerate(net.arcs):
        if dest.startswith("pool:"):
            pool_in.setdefault(dest[5:], []).append(i)
    m.spec = pyo.ConstraintList()
    spec_con: dict[str, int] = {}
    for pname, arcs in pool_in.items():
        for sp in POOLS[pname].specs:
            lim = sp.transform(sp.limit)
            terms = []
            for i in arcs:
                s = net.streams[net.arcs[i][0]]
                w = s.bbl_per_t() if sp.basis == "vol" else 1.0
                terms.append(w * (sp.transform(s.p(sp.prop)) - lim) * m.f[i])
            if sp.sense == ">=":
                m.spec.add(sum(terms) >= 0)
            else:
                m.spec.add(sum(terms) <= 0)
            spec_con[f"{pname}: {sp.label}"] = len(m.spec)

    # objective
    rev_terms = []
    for pname, arcs in pool_in.items():
        pool = POOLS[pname]
        for i in arcs:
            s = net.streams[net.arcs[i][0]]
            price_t = fuel_gas_usd_t if pname == "fuel_gas" else pool.price_per_t(prices, s)
            rev_terms.append(price_t * m.f[i])
    sulfur_rev = prices["sulfur"] - SRU_OPEX_USD_T
    opex_terms = []
    for unit, arcs in unit_in.items():
        model = UNITS[unit]
        if unit == "alkylation":
            continue  # charged on product below
        for i in arcs:
            opex_terms.append(model.opex_usd_bbl * net.streams[net.arcs[i][0]].bbl_per_t() * m.f[i])
    alky_opex = 0
    if "alkylation" in unit_in:
        alky_opex = UNITS["alkylation"].opex_usd_bbl * m.cap[cap_con["alkylation"]].body
    h2_cost_t = H2_PLANT_MMBTU_PER_T * ng + HYDROGEN_PLANT_OPEX_USD_T
    ic4_cost_t = prices["isobutane"] / (ISOBUTANE_SG * BBL_M3)
    cdu_opex = CDU_OPEX_USD_BBL * crude_bpd_expr
    crude_cost = (
        sum((crude_costs or {}).get(n, prices["wti"]) * m.x[n] for n in by_name) if slate else 0.0
    )
    m.obj = pyo.Objective(
        expr=sum(rev_terms)
        + sulfur_rev * sulfur_expr
        + fuel_gas_usd_t * m.h2_vent
        - sum(opex_terms)
        - alky_opex
        - h2_cost_t * m.h2_make
        - ic4_cost_t * sum(ic4_terms)
        - cdu_opex
        - crude_cost,
        sense=pyo.maximize,
    )
    m.dual = pyo.Suffix(direction=pyo.Suffix.IMPORT)
    solver = pyo.SolverFactory("appsi_highs")
    res = solver.solve(m, load_solutions=False)
    term = str(res.solver.termination_condition)
    if "optimal" not in term.lower():
        return LPSolution(term, float("nan"), {}, {}, 0, 0, 0, 0, 0, 0, {}, {}, {}, {}, net)
    m.solutions.load_from(res)
    rates = {n: (float(pyo.value(m.x[n])) if slate else total_bpd) for n in by_name}
    crude_t = sum(rates[n] * t_per_bbl[n] for n in by_name)
    crude_bpd = sum(rates.values())
    sulfur_in = sum(rates[n] * t_per_bbl[n] * by_name[n].sulfur_wt / 100 for n in by_name)
    cost_paid = float(pyo.value(crude_cost)) if slate else 0.0

    flows = {a: max(pyo.value(m.f[i]), 0.0) for a, i in arc_pos.items()}
    mass = {sid: float(pyo.value(mass_expr(sid))) for sid in net.streams}
    revenue: dict[str, float] = {}
    for pname, arcs in pool_in.items():
        pool = POOLS[pname]
        tot = 0.0
        for i in arcs:
            s = net.streams[net.arcs[i][0]]
            f = flows[net.arcs[i]]
            tot += (fuel_gas_usd_t if pname == "fuel_gas" else pool.price_per_t(prices, s)) * f
        revenue[pname] = tot
    sulfur_t = float(pyo.value(sulfur_expr)) if sru_arcs else 0.0
    h2_make = float(pyo.value(m.h2_make))
    h2_vent = float(pyo.value(m.h2_vent))
    revenue["sulfur"] = revenue.get("sulfur", 0.0) + prices["sulfur"] * sulfur_t
    revenue["fuel_gas"] = revenue.get("fuel_gas", 0.0) + fuel_gas_usd_t * h2_vent
    ic4_t = float(sum(pyo.value(t) for t in ic4_terms)) if ic4_terms else 0.0
    unit_feed_bpd = {u: float(pyo.value(m.cap[cap_con[u]].body)) for u in unit_in}
    opex = {"cdu": float(pyo.value(cdu_opex))}
    for u, bpd in unit_feed_bpd.items():
        opex[u] = UNITS[u].opex_usd_bbl * bpd
    opex["hydrogen_plant"] = h2_cost_t * h2_make
    opex["isobutane"] = ic4_cost_t * ic4_t
    opex["sru"] = SRU_OPEX_USD_T * sulfur_t

    duals: dict[str, float] = {}
    for u, k in cap_con.items():
        duals[f"cap:{u}"] = float(m.dual.get(m.cap[k], 0.0))
    if sru_arcs:
        duals["cap:sulfur"] = float(m.dual.get(m.sru, 0.0)) * T_PER_SHORT_TON
    if refinery.capacity("hydrogen") > 0:
        # value of hydrogen at the margin = dual of the H2 balance (USD/t)
        duals["h2_value_usd_t"] = float(m.dual.get(m.h2bal, 0.0))
    for name, k in spec_con.items():
        duals[f"spec:{name}"] = float(m.dual.get(m.spec[k], 0.0))

    return LPSolution(
        status="optimal",
        objective=float(pyo.value(m.obj)),
        flows=flows,
        mass=mass,
        crude_t=crude_t,
        crude_bpd=crude_bpd,
        h2_make_t=h2_make,
        h2_vent_t=h2_vent,
        isobutane_t=ic4_t,
        sulfur_t=sulfur_t,
        revenue=revenue,
        opex=opex,
        duals=duals,
        unit_feed_bpd=unit_feed_bpd,
        network=net,
        crude_rates_bpd=rates,
        crude_cost_usd=cost_paid,
        sulfur_in_t=sulfur_in,
    )
