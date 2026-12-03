"""Crude x refinery run: the main entry point of the engine."""

from __future__ import annotations

from dataclasses import dataclass, field

import polars as pl

from refinerylens.crude.assay import Assay
from refinerylens.model.lp import LPSolution, solve
from refinerylens.model.pools import POOLS
from refinerylens.model.prices import PriceDeck, default_prices
from refinerylens.refinery.config import Refinery
from refinerylens.refinery.streams import BBL_M3
from refinerylens.refinery.units import H2S_S_FRAC, T_PER_MMCF_H2, T_PER_SHORT_TON, UNIT_LABELS

BALANCE_TOL = 0.005  # 0.5 %, the spec's validation target


@dataclass
class RunResult:
    crude: str
    refinery_id: str
    refinery_name: str
    archetype: str
    feasible: bool
    reason_infeasible: str | None = None
    crude_bpd: float = 0.0
    netback_usd_bbl: float = float("nan")
    gpw_usd_bbl: float = float("nan")
    opex_usd_bbl: float = float("nan")
    freight_usd_per_bbl: float = 0.0
    products: pl.DataFrame = field(default_factory=pl.DataFrame)
    units: pl.DataFrame = field(default_factory=pl.DataFrame)
    binding: list[str] = field(default_factory=list)
    binding_ids: list[str] = field(default_factory=list)  # e.g. "fcc_capacity"
    shadow_prices: dict[str, float] = field(default_factory=dict)
    balances: dict[str, float] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    stats: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["products"] = self.products.to_dicts()
        d["units"] = self.units.to_dicts()
        return d


def _infeasible(assay: Assay, refinery: Refinery, why: str, freight: float) -> RunResult:
    return RunResult(
        assay.name,
        refinery.refinery_id,
        refinery.name,
        refinery.archetype,
        False,
        why,
        freight_usd_per_bbl=freight,
    )


def check_metallurgy(assay: Assay, refinery: Refinery) -> str | None:
    """Hard crude-quality ceilings for a refinery (TAN for metallurgy, sulfur for
    the plant's desulfurisation design). Returns the reason if the crude is excluded."""
    if assay.tan > refinery.tan_max + 1e-9:
        return (
            f"TAN {assay.tan:.2f} mg KOH/g exceeds this refinery's metallurgy limit "
            f"({refinery.tan_max:.2f})"
        )
    if assay.sulfur_wt > refinery.sulfur_max + 1e-9:
        return (
            f"Sulfur {assay.sulfur_wt:.2f} wt% exceeds this refinery's design limit "
            f"({refinery.sulfur_max:.2f} wt%)"
        )
    return None


def run_crude(
    assay: Assay,
    refinery: Refinery,
    prices: PriceDeck | None = None,
    freight_usd_per_bbl: float = 0.0,
    utilisation: float = 1.0,
    enforce_limits: bool = True,
) -> RunResult:
    """Optimise one crude at one refinery and report yields, netback and constraints.

    Netback (USD/bbl of crude) = (product revenue - variable opex - purchased natural
    gas and isobutane) / crude barrels - freight.
    """
    prices = prices or default_prices()
    if refinery.cdu_bpd <= 0:
        return _infeasible(
            assay, refinery, "refinery has no crude unit capacity", freight_usd_per_bbl
        )
    if enforce_limits:
        why = check_metallurgy(assay, refinery)
        if why:
            return _infeasible(assay, refinery, why, freight_usd_per_bbl)
    sol = solve(assay, refinery, prices, utilisation=utilisation)
    if sol.status != "optimal":
        return _infeasible(assay, refinery, f"LP not solved: {sol.status}", freight_usd_per_bbl)
    return summarise(assay, refinery, prices, sol, freight_usd_per_bbl)


def summarise(
    assay: Assay, refinery: Refinery, prices: PriceDeck, sol: LPSolution, freight: float
) -> RunResult:
    net = sol.network
    bpd = sol.crude_bpd
    revenue = sum(sol.revenue.values())
    opex = sum(sol.opex.values())

    # ---- product slate
    rows: dict[str, dict] = {}
    for (sid, dest), f in sol.flows.items():
        if not dest.startswith("pool:") or f <= 1e-9:
            continue
        pname = dest[5:]
        s = net.streams[sid]
        r = rows.setdefault(pname, {"t_d": 0.0, "bpd": 0.0, "sulfur_t": 0.0})
        r["t_d"] += f
        r["bpd"] += f * s.bbl_per_t()
        r["sulfur_t"] += f * s.p("sulfur_wt") / 100.0
    if sol.sulfur_t > 0:
        r = rows.setdefault("sulfur", {"t_d": 0.0, "bpd": 0.0, "sulfur_t": 0.0})
        r["t_d"] += sol.sulfur_t
        r["sulfur_t"] += sol.sulfur_t
    prod_rows = []
    for pname, r in rows.items():
        pool = POOLS[pname]
        is_liquid = pool.price_key is not None and prices.unit(pool.price_key) == "bbl"
        prod_rows.append(
            {
                "product": pname,
                "label": pool.label,
                "group": pool.group,
                "t_d": r["t_d"],
                "bpd": r["bpd"] if is_liquid else 0.0,
                "wt_pct_crude": 100.0 * r["t_d"] / sol.crude_t,
                "vol_pct_crude": 100.0 * r["bpd"] / bpd if is_liquid else 0.0,
                "revenue_usd_d": sol.revenue.get(pname, 0.0),
                "usd_per_bbl_crude": sol.revenue.get(pname, 0.0) / bpd,
                "sulfur_wt": 100.0 * r["sulfur_t"] / r["t_d"] if r["t_d"] else 0.0,
            }
        )
    products = pl.DataFrame(prod_rows).sort("revenue_usd_d", descending=True)

    # ---- unit utilisation and shadow prices
    unit_rows = [
        {
            "unit": "cdu",
            "label": UNIT_LABELS["cdu"],
            "feed_bpd": bpd,
            "capacity": refinery.cdu_bpd,
            "capacity_uom": "b/d",
            "utilisation": bpd / refinery.cdu_bpd,
            "shadow_usd_per_unit": 0.0,
        }
    ]
    for u, feed in sol.unit_feed_bpd.items():
        cap = refinery.capacity(u)
        unit_rows.append(
            {
                "unit": u,
                "label": UNIT_LABELS.get(u, u),
                "feed_bpd": feed,
                "capacity": cap,
                "capacity_uom": "b/d",
                "utilisation": feed / cap if cap else 0.0,
                "shadow_usd_per_unit": sol.duals.get(f"cap:{u}", 0.0),
            }
        )
    if refinery.capacity("hydrogen") > 0:
        cap_t = refinery.capacity("hydrogen") * T_PER_MMCF_H2
        unit_rows.append(
            {
                "unit": "hydrogen",
                "label": UNIT_LABELS["hydrogen"],
                "feed_bpd": sol.h2_make_t / T_PER_MMCF_H2,
                "capacity": refinery.capacity("hydrogen"),
                "capacity_uom": "MMcf/d",
                "utilisation": sol.h2_make_t / cap_t if cap_t else 0.0,
                "shadow_usd_per_unit": 0.0,
            }
        )
    if refinery.capacity("sulfur") > 0:
        cap_t = refinery.capacity("sulfur") * T_PER_SHORT_TON
        unit_rows.append(
            {
                "unit": "sulfur",
                "label": UNIT_LABELS["sulfur"],
                "feed_bpd": sol.sulfur_t / T_PER_SHORT_TON,
                "capacity": refinery.capacity("sulfur"),
                "capacity_uom": "st/d",
                "utilisation": sol.sulfur_t / cap_t,
                "shadow_usd_per_unit": sol.duals.get("cap:sulfur", 0.0),
            }
        )
    units = pl.DataFrame(unit_rows)

    shadow = {k: v for k, v in sol.duals.items() if abs(v) > 1e-6}
    binding, binding_ids = [], []
    for k, v in sorted(shadow.items(), key=lambda kv: -abs(kv[1])):
        if k.startswith(("cap:", "spec:")):
            binding_ids.append(
                f"{k[4:]}_capacity"
                if k.startswith("cap:")
                else "spec_" + k[5:].split(":")[0] + "_" + k[5:].split(":")[1].split()[0].lower()
            )
        if k.startswith("cap:"):
            u = k[4:]
            uom = "st/d" if u == "sulfur" else "b/d"
            binding.append(f"{UNIT_LABELS.get(u, u)} capacity (+1 {uom} worth ${v:,.2f}/d)")
        elif k.startswith("spec:"):
            binding.append(f"Spec {k[5:]}")

    balances = check_balances(assay, sol)
    stats = _stats(sol)
    netback = (revenue - opex) / bpd - freight
    result = RunResult(
        crude=assay.name,
        refinery_id=refinery.refinery_id,
        refinery_name=refinery.name,
        archetype=refinery.archetype,
        feasible=True,
        crude_bpd=bpd,
        netback_usd_bbl=netback,
        gpw_usd_bbl=revenue / bpd,
        opex_usd_bbl=opex / bpd,
        freight_usd_per_bbl=freight,
        products=products,
        units=units,
        binding=binding,
        binding_ids=binding_ids,
        shadow_prices=shadow,
        balances=balances,
        stats=stats,
    )
    result.reasons = explain(assay, refinery, result)
    return result


def check_balances(assay: Assay, sol: LPSolution) -> dict[str, float]:
    """Relative closure errors of the mass, sulfur and hydrogen balances."""
    net = sol.network
    mass_in = sol.crude_t + sol.h2_make_t + sol.isobutane_t
    pools_out = sum(f for (_s, d), f in sol.flows.items() if d.startswith("pool:"))
    h2s_out = sum(f for (_s, d), f in sol.flows.items() if d == "sru")
    mass_out = pools_out + h2s_out + sol.h2_vent_t
    s_in = sol.crude_t * assay.sulfur_wt / 100.0
    s_out = sum(
        f * net.streams[s].p("sulfur_wt") / 100.0
        for (s, d), f in sol.flows.items()
        if d.startswith("pool:")
    )
    s_out += h2s_out * H2S_S_FRAC
    h2_produced = sol.h2_make_t
    h2_consumed = 0.0
    for (sid, unit), (out, _k) in net.unit_arcs.items():
        f = sol.flows[(sid, unit)]
        if out.h2_consumed < 0:
            h2_produced += -out.h2_consumed * f
        else:
            h2_consumed += out.h2_consumed * f
    h2_err = (h2_produced - h2_consumed - sol.h2_vent_t) / max(h2_produced, 1e-9)
    return {
        "mass_in_t": mass_in,
        "mass_out_t": mass_out,
        "mass_rel_err": (mass_out - mass_in) / mass_in,
        "sulfur_in_t": s_in,
        "sulfur_out_t": s_out,
        "sulfur_rel_err": (s_out - s_in) / max(s_in, 1e-9),
        "h2_produced_t": h2_produced,
        "h2_consumed_t": h2_consumed,
        "h2_rel_err": h2_err if h2_produced > 1e-9 else 0.0,
        "closes": float(
            abs((mass_out - mass_in) / mass_in) < BALANCE_TOL
            and abs((s_out - s_in) / max(s_in, 1e-9)) < BALANCE_TOL
        ),
    }


def _stats(sol: LPSolution) -> dict[str, float]:
    net = sol.network
    root_t = {sid: sol.crude_t * fr for sid, fr in net.root_frac.items()}
    vr_t = sum(sol.mass.get(s, 0.0) for s, st in net.streams.items() if st.kind == "vacuum_residue")
    vr_coked = sum(
        f
        for (s, d), f in sol.flows.items()
        if d == "coker" and net.streams[s].kind == "vacuum_residue"
    )
    gasoil_kinds = {"vgo", "atm_gasoil", "coker_hgo", "hck_uco"}
    gasoil_t = sum(
        sol.mass.get(s, 0.0) for s, st in net.streams.items() if st.kind in {"vgo", "atm_gasoil"}
    )
    gasoil_cracked = sum(
        f
        for (s, d), f in sol.flows.items()
        if d in ("fcc", "hydrocracker") and net.streams[s].kind in gasoil_kinds
    )
    heavy_sold = sum(
        f
        for (s, d), f in sol.flows.items()
        if d in ("pool:hsfo", "pool:vlsfo", "pool:residue", "pool:vgo")
    )
    atres = root_t.get("atm_residue", 0.0)
    return {
        "atm_residue_wt_pct": 100.0 * atres / sol.crude_t,
        "vac_residue_wt_pct": 100.0 * vr_t / sol.crude_t if vr_t else 0.0,
        "vr_coked_pct": 100.0 * vr_coked / vr_t if vr_t else 0.0,
        "gasoil_cracked_pct": 100.0 * gasoil_cracked / gasoil_t if gasoil_t else 0.0,
        "heavy_sold_wt_pct": 100.0 * heavy_sold / sol.crude_t,
        "crude_m3_d": sol.crude_bpd * BBL_M3,
    }


def explain(assay: Assay, refinery: Refinery, r: RunResult) -> list[str]:
    """Short, plain-English reasons behind a netback."""
    out: list[str] = []
    st = r.stats
    cuts = assay.cuts()
    light = (
        float(
            cuts.filter(pl.col("cut").is_in(["lpg", "light_naphtha", "heavy_naphtha"]))[
                "vol_frac"
            ].sum()
        )
        * 100
    )
    middle = (
        float(
            cuts.filter(pl.col("cut").is_in(["kerosene", "diesel", "atm_gasoil"]))["vol_frac"].sum()
        )
        * 100
    )
    if st.get("vr_coked_pct", 0) > 50:
        out.append(
            f"Coker upgrades {st['vr_coked_pct']:.0f}% of the vacuum residue "
            f"({st['vac_residue_wt_pct']:.0f} wt% of the crude) into lighter products"
        )
    elif st.get("vac_residue_wt_pct", 0) > 20 and refinery.capacity("coker") <= 0:
        out.append(
            f"No coker: {st['vac_residue_wt_pct']:.0f} wt% vacuum residue must be sold "
            "as fuel oil or residue"
        )
    if st.get("gasoil_cracked_pct", 0) > 50:
        out.append(
            f"{st['gasoil_cracked_pct']:.0f}% of the gasoil is cracked into gasoline "
            "and distillates"
        )
    if st.get("heavy_sold_wt_pct", 0) > 25:
        out.append(
            f"{st['heavy_sold_wt_pct']:.0f} wt% of the barrel leaves as low-value heavy product"
        )
    if light > 30:
        out.append(f"Light crude: {light:.0f} vol% naphtha and lighter")
    if middle > 35:
        out.append(f"Distillate-rich: {middle:.0f} vol% kerosene to gasoil")
    if assay.sulfur_wt > 1.5:
        out.append(
            f"Sour ({assay.sulfur_wt:.1f} wt% S): needs hydrotreating and sulfur recovery capacity"
        )
    for b in r.binding[:2]:
        out.append(f"Binding: {b}")
    return out
