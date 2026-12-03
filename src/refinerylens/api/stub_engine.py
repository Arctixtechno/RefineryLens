"""Deterministic demo engine used until the core LP engine lands.

This is a rule-based stand-in for the delta-base LP: it routes each crude cut
through whatever units the refinery has, up to each unit's capacity, and
prices the products. It reproduces the qualitative behaviour (heavy crudes are
worth more at cokers, high-TAN crudes are infeasible at most plants, capacity
limits bind and carry shadow prices) so the API, its tests and the front end
can be built against realistic shapes. All numbers are illustrative only.
"""

from __future__ import annotations

from dataclasses import replace

from refinerylens.api.engine import Constraint, Crude, Refinery, RunOutcome

CUTS = (
    "lpg",
    "light_naphtha",
    "heavy_naphtha",
    "kerosene",
    "diesel",
    "ago",
    "vgo",
    "vacuum_residue",
)

PRODUCTS = (
    "lpg",
    "naphtha",
    "gasoline",
    "jet",
    "ulsd",
    "hs_gasoil",
    "vgo",
    "fuel_oil",
    "coke",
)


def _crude(cid, name, api, s, tan, ccr, origin, cuts):
    total = sum(cuts)
    return Crude(
        id=cid,
        name=name,
        api=api,
        sulfur_wt=s,
        tan=tan,
        ccr_wt=ccr,
        origin=origin,
        cuts_vol={k: round(v * 100 / total, 3) for k, v in zip(CUTS, cuts, strict=True)},
    )


# Approximate public properties; cut splits are illustrative.
DEMO_CRUDES = [
    _crude(
        "wti-cushing", "WTI Cushing", 41.0, 0.40, 0.10, 1.5, "US", [3, 9, 16, 14, 16, 8, 22, 12]
    ),
    _crude("brent", "Brent", 38.0, 0.40, 0.10, 2.5, "North Sea", [2.5, 8, 15, 13, 16, 9, 24, 12.5]),
    _crude("bakken", "Bakken", 42.0, 0.15, 0.05, 1.0, "US", [4, 11, 17, 14, 16, 8, 20, 10]),
    _crude("eagle-ford", "Eagle Ford", 46.0, 0.10, 0.05, 0.8, "US", [5, 14, 20, 14, 15, 7, 17, 8]),
    _crude("mars", "Mars", 29.0, 1.90, 0.30, 5.5, "US", [2, 5, 10, 11, 13, 8, 28, 23]),
    _crude(
        "arab-light",
        "Arab Light",
        33.0,
        1.90,
        0.05,
        3.5,
        "Middle East",
        [2, 6, 13, 13, 14, 9, 25, 18],
    ),
    _crude(
        "basrah-medium",
        "Basrah Medium",
        29.0,
        2.90,
        0.15,
        6.0,
        "Middle East",
        [2, 5, 11, 12, 13, 8, 24, 25],
    ),
    _crude("maya", "Maya", 21.5, 3.40, 0.30, 11.5, "Latin America", [1, 4, 8, 9, 11, 7, 24, 36]),
    _crude(
        "wcs",
        "Western Canadian Select",
        20.5,
        3.50,
        0.90,
        10.0,
        "Canada",
        [1.5, 9, 6, 7, 10, 7, 24, 35.5],
    ),
    _crude("doba", "Doba", 20.0, 0.10, 4.70, 6.0, "West Africa", [0.5, 2, 6, 10, 15, 10, 30, 26.5]),
    _crude(
        "liza",
        "Liza (Guyana)",
        32.0,
        0.60,
        0.40,
        4.0,
        "Latin America",
        [2, 7, 13, 12, 14, 9, 26, 17],
    ),
]


def _ref(rid, name, archetype, padd, state, tan, s, **caps):
    return Refinery(
        id=rid,
        name=name,
        archetype=archetype,
        padd=padd,
        state=state,
        capacities_bpd={k: float(v) * 1000 for k, v in caps.items()},
        tan_limit=tan,
        sulfur_limit_wt=s,
    )


DEMO_REFINERIES = [
    _ref(
        "gc-deep-a",
        "Gulf Coast Deep Conversion A (demo)",
        "fcc_coker",
        3,
        "TX",
        1.0,
        4.0,
        cdu=400,
        vdu=220,
        nht=90,
        reformer=80,
        isomerization=20,
        kero_ht=50,
        diesel_ht=130,
        fcc=130,
        coker=90,
        alkylation=30,
        hydrogen=1,
        sulfur=1,
    ),
    _ref(
        "gc-hydrocrack-a",
        "Gulf Coast Hydrocracker A (demo)",
        "hydrocracking",
        3,
        "LA",
        0.6,
        3.5,
        cdu=250,
        vdu=130,
        nht=60,
        reformer=50,
        isomerization=15,
        kero_ht=40,
        diesel_ht=80,
        hydrocracker=70,
        coker=45,
        hydrogen=1,
        sulfur=1,
    ),
    _ref(
        "gc-fcc-a",
        "Gulf Coast Cracking A (demo)",
        "fcc",
        3,
        "TX",
        0.5,
        2.0,
        cdu=150,
        vdu=70,
        nht=40,
        reformer=35,
        isomerization=8,
        kero_ht=20,
        diesel_ht=45,
        fcc=55,
        alkylation=12,
        sulfur=1,
    ),
    _ref(
        "mw-deep-a",
        "Midwest Deep Conversion A (demo)",
        "fcc_coker",
        2,
        "IL",
        1.2,
        3.8,
        cdu=300,
        vdu=170,
        nht=70,
        reformer=60,
        isomerization=12,
        kero_ht=30,
        diesel_ht=100,
        fcc=90,
        coker=75,
        alkylation=20,
        hydrogen=1,
        sulfur=1,
    ),
    _ref(
        "mw-fcc-a",
        "Midcontinent Cracking A (demo)",
        "fcc",
        2,
        "OK",
        0.4,
        1.0,
        cdu=120,
        vdu=55,
        nht=35,
        reformer=30,
        kero_ht=15,
        diesel_ht=40,
        fcc=45,
        alkylation=10,
        sulfur=1,
    ),
    _ref(
        "ec-fcc-a",
        "East Coast Cracking A (demo)",
        "fcc",
        1,
        "PA",
        0.3,
        1.0,
        cdu=180,
        vdu=80,
        nht=45,
        reformer=40,
        isomerization=10,
        kero_ht=25,
        diesel_ht=50,
        fcc=70,
        alkylation=14,
        sulfur=1,
    ),
    _ref(
        "rm-hydroskim-a",
        "Rocky Mountain Hydroskimmer A (demo)",
        "hydroskimming",
        4,
        "WY",
        0.3,
        0.8,
        cdu=30,
        nht=8,
        reformer=7,
        kero_ht=5,
        diesel_ht=9,
    ),
    _ref(
        "wc-deep-a",
        "West Coast Deep Conversion A (demo)",
        "fcc_coker",
        5,
        "CA",
        2.5,
        3.0,
        cdu=250,
        vdu=140,
        nht=60,
        reformer=50,
        isomerization=10,
        kero_ht=45,
        diesel_ht=70,
        fcc=70,
        hydrocracker=30,
        coker=60,
        alkylation=12,
        hydrogen=1,
        sulfur=1,
    ),
    _ref("ak-topping-a", "Alaska Topping A (demo)", "topping", 5, "AK", 0.3, 1.0, cdu=20),
    _ref(
        "wc-hydrocrack-a",
        "Pacific Northwest Hydrocracker A (demo)",
        "hydrocracking",
        5,
        "WA",
        0.5,
        2.0,
        cdu=150,
        vdu=70,
        nht=35,
        reformer=30,
        kero_ht=30,
        diesel_ht=40,
        hydrocracker=45,
        hydrogen=1,
        sulfur=1,
    ),
]

DEFAULT_PRICES = {
    "lpg": 38.0,
    "naphtha": 62.0,
    "gasoline": 92.0,
    "jet": 98.0,
    "ulsd": 104.0,
    "hs_gasoil": 86.0,
    "vgo": 74.0,
    "fuel_oil": 60.0,
    "coke": 10.0,
    "wti": 74.0,
}

# $/bbl of crude, by (origin, PADD). Unlisted pairs use FREIGHT_DEFAULT.
FREIGHT = {
    ("US", 1): 3.0,
    ("US", 2): 1.0,
    ("US", 3): 1.0,
    ("US", 4): 2.0,
    ("US", 5): 4.0,
    ("Canada", 2): 2.5,
    ("Canada", 3): 5.0,
    ("Canada", 4): 2.0,
    ("Canada", 5): 4.5,
    ("North Sea", 1): 2.0,
    ("North Sea", 3): 2.5,
    ("Latin America", 3): 1.5,
    ("Latin America", 5): 3.0,
    ("Middle East", 5): 3.0,
}
FREIGHT_DEFAULT = 4.0

UNIT_OPEX = {  # $/bbl of unit feed
    "vdu": 0.5,
    "reformer": 2.5,
    "isomerization": 1.5,
    "kero_ht": 1.0,
    "diesel_ht": 1.5,
    "fcc": 3.0,
    "hydrocracker": 5.0,
    "coker": 2.5,
}


class StubEngine:
    name = "stub"
    benchmark_crude_id = "wti-cushing"
    benchmark_price_key = "wti"

    def __init__(self) -> None:
        self._crudes = list(DEMO_CRUDES)
        self._refineries = list(DEMO_REFINERIES)

    def list_crudes(self) -> list[Crude]:
        return list(self._crudes)

    def list_refineries(self) -> list[Refinery]:
        return list(self._refineries)

    def default_prices(self) -> dict[str, float]:
        return dict(DEFAULT_PRICES)

    def synthetic_crude(self, api: float, sulfur_wt: float, name: str | None = None) -> Crude:
        # Interpolate cut yields between the lightest and heaviest library crude by API.
        lib = sorted(DEMO_CRUDES, key=lambda c: c.api)
        lo, hi = lib[0], lib[-1]
        t = min(1.0, max(0.0, (api - lo.api) / (hi.api - lo.api)))
        cuts = [lo.cuts_vol[k] + t * (hi.cuts_vol[k] - lo.cuts_vol[k]) for k in CUTS]
        ccr = max(0.3, 0.75 * (45 - api) + 1.0) * 0.6
        label = name or f"Synthetic {api:g} API / {sulfur_wt:g}% S"
        cid = "synthetic-" + label.lower().replace(" ", "-").replace("/", "").replace("%", "")
        crude = _crude(cid, label, api, sulfur_wt, 0.2, round(ccr, 2), "Unknown", cuts)
        return replace(crude, synthetic=True)

    # ------------------------------------------------------------------ run
    def run(
        self,
        crude: Crude,
        ref: Refinery,
        prices: dict[str, float],
        outages: frozenset[str] = frozenset(),
    ) -> RunOutcome:
        out = RunOutcome(crude_id=crude.id, refinery_id=ref.id, feasible=True)
        crude_rate = ref.crude_capacity_bpd

        if "cdu" in outages or crude_rate <= 0:
            return self._infeasible(out, "Crude unit is offline.")
        if crude.tan > ref.tan_limit:
            return self._infeasible(
                out, f"TAN {crude.tan:g} exceeds metallurgy limit {ref.tan_limit:g} mg KOH/g."
            )
        if crude.sulfur_wt > ref.sulfur_limit_wt:
            return self._infeasible(
                out,
                f"Sulfur {crude.sulfur_wt:g} wt% exceeds the plant's treating limit "
                f"{ref.sulfur_limit_wt:g} wt%.",
            )

        def frac(unit: str) -> float:
            if unit in outages:
                return 0.0
            return ref.capacities_bpd.get(unit, 0.0) / crude_rate

        cut = {k: crude.cuts_vol.get(k, 0.0) / 100 for k in CUTS}
        y = dict.fromkeys(PRODUCTS, 0.0)
        feed = {}
        # Fuel oil is discounted for sulfur, which is what makes deep conversion pay.
        fo = prices["fuel_oil"] - 4.5 * max(0.0, crude.sulfur_wt - 0.5)
        vgo_price = prices["vgo"] - 2.0 * max(0.0, crude.sulfur_wt - 0.5)
        p = {**prices, "fuel_oil": fo, "vgo": vgo_price}

        def bind(unit: str, excess: float, value_through: float, value_bypass: float, what: str):
            if excess > 1e-6:
                out.binding_constraints.append(
                    Constraint(
                        name=f"{unit}_capacity",
                        detail=f"{what}: {excess * 100:.1f}% of crude bypasses the {unit}.",
                        shadow_price=round(value_through - value_bypass, 2),
                    )
                )

        y["lpg"] += cut["lpg"]

        # Light naphtha: isomerise, else blend partly to gasoline if there is a reformer.
        ln = cut["light_naphtha"]
        isom = min(ln, frac("isomerization"))
        feed["isomerization"] = isom
        y["gasoline"] += 0.97 * isom
        y["lpg"] += 0.02 * isom
        rest = ln - isom
        if frac("reformer") > 0:
            y["gasoline"] += 0.5 * rest
            y["naphtha"] += 0.5 * rest
        else:
            y["naphtha"] += rest

        # Heavy naphtha: reformer needs the naphtha hydrotreater.
        hn = cut["heavy_naphtha"]
        ref_cap = min(frac("reformer"), frac("nht"))
        reformed = min(hn, ref_cap)
        feed["reformer"] = reformed
        y["gasoline"] += 0.85 * reformed
        y["lpg"] += 0.05 * reformed
        y["naphtha"] += hn - reformed
        bind(
            "reformer",
            hn - reformed,
            0.85 * p["gasoline"] + 0.05 * p["lpg"] - 2.5,
            p["naphtha"],
            "Heavy naphtha sold unreformed",
        )

        # Distillates share the diesel hydrotreater.
        dht_room = frac("diesel_ht")
        kero = cut["kerosene"]
        jet = min(kero, frac("kero_ht"))
        feed["kero_ht"] = jet
        y["jet"] += jet
        kero_rest = kero - jet

        untreated = 0.0

        def to_ulsd(vol: float) -> None:
            nonlocal dht_room, untreated
            treated = min(vol, dht_room)
            dht_room -= treated
            feed["diesel_ht"] = feed.get("diesel_ht", 0.0) + treated
            y["ulsd"] += 0.98 * treated
            y["hs_gasoil"] += vol - treated
            untreated += vol - treated

        to_ulsd(kero_rest)
        to_ulsd(cut["diesel"] + cut["ago"])

        # Vacuum section. Without a VDU the atmospheric residue goes to fuel oil.
        atm_resid = cut["vgo"] + cut["vacuum_residue"]
        vac = min(atm_resid, frac("vdu"))
        feed["vdu"] = vac
        vgo = cut["vgo"] * (vac / atm_resid if atm_resid else 0)
        resid = cut["vacuum_residue"] * (vac / atm_resid if atm_resid else 0)
        y["fuel_oil"] += atm_resid - vac

        # Coker first, so its gasoil can join the VGO conversion units.
        resid_ccr = min(30.0, crude.ccr_wt / max(cut["vacuum_residue"], 0.05) * 0.85)
        coked = min(resid, frac("coker"))
        feed["coker"] = coked
        coke = min(0.35, 1.6 * resid_ccr / 100 * 0.7)  # coke wt% ~ 1.6 x CCR, as vol
        y["coke"] += coke * coked
        y["naphtha"] += 0.15 * coked
        y["lpg"] += 0.05 * coked
        coker_liquids = max(0.0, 1 - coke - 0.20) * coked
        to_ulsd(0.5 * coker_liquids)  # light coker gasoil to the diesel pool
        coker_gasoil = 0.5 * coker_liquids  # heavy coker gasoil joins VGO
        y["fuel_oil"] += resid - coked
        coker_value = (
            coke * p["coke"]
            + 0.15 * p["naphtha"]
            + 0.05 * p["lpg"]
            + (1 - coke - 0.20) * 0.5 * (p["ulsd"] + p["vgo"])
            - 2.5
        )
        bind("coker", resid - coked, coker_value, p["fuel_oil"], "Vacuum residue sold as fuel oil")

        gasoil = vgo + coker_gasoil
        hc = min(gasoil, frac("hydrocracker"))
        feed["hydrocracker"] = hc
        y["jet"] += 0.25 * hc
        y["ulsd"] += 0.55 * hc
        y["gasoline"] += 0.22 * hc
        y["lpg"] += 0.04 * hc
        gasoil -= hc

        fcc = min(gasoil, frac("fcc"))
        feed["fcc"] = fcc
        # Delta-base style shift: conversion falls as feed CCR rises above 3 wt%.
        conv = max(0.6, 1 - 0.03 * max(0.0, crude.ccr_wt - 3))
        alky = 0.12 if frac("alkylation") > 0 else 0.0
        y["gasoline"] += (0.58 * conv + alky) * fcc
        y["lpg"] += (0.20 * conv - alky) * fcc
        to_ulsd(0.18 * fcc)
        y["fuel_oil"] += (0.06 + (1 - conv) * 0.6) * fcc
        gasoil -= fcc
        fcc_value = (
            (0.58 * conv + alky) * p["gasoline"]
            + (0.2 * conv - alky) * p["lpg"]
            + 0.18 * p["hs_gasoil"]
            + 0.06 * p["fuel_oil"]
            - 3.0
        )
        if frac("fcc") > 0:
            bind("fcc", gasoil, fcc_value, p["vgo"], "Surplus gasoil sold as VGO")
        y["vgo"] += gasoil
        if frac("diesel_ht") > 0:
            bind(
                "diesel_ht",
                untreated,
                0.98 * p["ulsd"] - 1.5,
                p["hs_gasoil"],
                "Distillate sold as high-sulfur gasoil",
            )

        # Economics.
        out.yields_vol = {k: round(v, 4) for k, v in y.items() if v > 1e-6}
        out.realised_prices = {k: round(p[k], 2) for k in ("fuel_oil", "vgo")}
        out.gross_product_worth = round(sum(v * p[k] for k, v in y.items()), 2)
        opex = 1.5 + 0.4 * crude.sulfur_wt + sum(UNIT_OPEX.get(u, 0) * f for u, f in feed.items())
        out.opex = round(opex, 2)
        out.freight = FREIGHT.get((crude.origin, ref.padd), FREIGHT_DEFAULT)
        out.netback = round(out.gross_product_worth - out.opex - out.freight, 2)
        out.binding_constraints.sort(key=lambda c: -(c.shadow_price or 0))
        out.notes = self._reasons(crude, ref, feed, cut, outages)
        return out

    @staticmethod
    def _infeasible(out: RunOutcome, reason: str) -> RunOutcome:
        out.feasible = False
        out.infeasible_reason = reason
        out.binding_constraints.append(Constraint(name="feasibility", detail=reason))
        return out

    @staticmethod
    def _reasons(crude, ref, feed, cut, outages) -> list[str]:
        notes = []
        heavy = cut["vacuum_residue"]
        if feed.get("coker", 0) > 0.05:
            notes.append("Coker makes use of the heavy residue.")
        elif heavy > 0.2:
            notes.append("No coking capacity: heavy residue is sold as low-value fuel oil.")
        if feed.get("hydrocracker", 0) > 0.05:
            notes.append("Hydrocracker turns gasoil into jet and diesel.")
        if feed.get("fcc", 0) > 0.1:
            notes.append("FCC upgrades VGO to gasoline.")
        if crude.api >= 40 and ref.archetype in ("topping", "hydroskimming"):
            notes.append("Light crude suits a simple plant with little conversion.")
        if crude.sulfur_wt > 1.5:
            notes.append("Sour crude: hydrotreating cost and fuel oil sulfur penalty apply.")
        if outages:
            notes.append("Offline: " + ", ".join(sorted(outages)) + ".")
        return notes
