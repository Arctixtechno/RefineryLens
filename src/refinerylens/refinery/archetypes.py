"""The five refinery archetypes and the rule that maps a real refinery to one.

Unit capacities are fractions of crude (CDU) capacity, typical of US plants of each
type. Hydrogen is MMcf/d and sulfur short tons/d per 100,000 b/d of crude.
"""

from __future__ import annotations

from refinerylens.refinery.config import Refinery

ARCHETYPES: dict[str, dict] = {
    "topping": {
        "label": "Topping",
        "description": "Crude and (sometimes) vacuum distillation only; sells straight-run "
        "cuts. Condensate splitters belong here.",
        "units": {"cdu": 1.0},
        "tan_max": 0.5,
        "sulfur_max": 1.0,
    },
    "hydroskimming": {
        "label": "Hydroskimming",
        "description": "Distillation plus naphtha reforming and distillate hydrotreating; "
        "no conversion of the heavy end.",
        "units": {
            "cdu": 1.0,
            "nht": 0.22,
            "reformer": 0.18,
            "isomerization": 0.04,
            "kero_ht": 0.10,
            "diesel_ht": 0.25,
            "sulfur": 40.0,
        },
        "tan_max": 0.5,
        "sulfur_max": 1.2,
    },
    "fcc": {
        "label": "FCC cracking",
        "description": "Vacuum gasoil is cracked in an FCC; residue is sold as fuel oil.",
        "units": {
            "cdu": 1.0,
            "vdu": 0.45,
            "nht": 0.28,
            "reformer": 0.20,
            "isomerization": 0.05,
            "kero_ht": 0.10,
            "diesel_ht": 0.32,
            "fcc": 0.33,
            "alkylation": 0.07,
            "hydrogen": 15.0,
            "sulfur": 250.0,
        },
        "tan_max": 0.6,
        "sulfur_max": 2.0,
    },
    "fcc_coker": {
        "label": "FCC + coker (deep conversion)",
        "description": "FCC plus delayed coker: vacuum residue is destroyed, so heavy sour "
        "crude is welcome.",
        "units": {
            "cdu": 1.0,
            "vdu": 0.62,
            "nht": 0.30,
            "reformer": 0.20,
            "isomerization": 0.05,
            "kero_ht": 0.12,
            "diesel_ht": 0.38,
            "fcc": 0.32,
            "coker": 0.28,
            "alkylation": 0.07,
            "hydrogen": 60.0,
            "sulfur": 700.0,
        },
        "tan_max": 1.0,
        "sulfur_max": 3.8,
    },
    "hydrocracking": {
        "label": "Hydrocracking",
        "description": "Hydrocracker (with coker and a smaller FCC) makes jet and ULSD "
        "from gasoil; a distillate-heavy slate.",
        "units": {
            "cdu": 1.0,
            "vdu": 0.50,
            "nht": 0.30,
            "reformer": 0.22,
            "isomerization": 0.05,
            "kero_ht": 0.10,
            "diesel_ht": 0.25,
            "hydrocracker": 0.25,
            "fcc": 0.15,
            "alkylation": 0.04,
            "coker": 0.18,
            "hydrogen": 110.0,
            "sulfur": 550.0,
        },
        "tan_max": 1.0,
        "sulfur_max": 3.0,
    },
}
ARCHETYPE_NAMES = tuple(ARCHETYPES)
PER_100KBD_UNITS = ("hydrogen", "sulfur")


def classify(units: dict[str, float]) -> str:
    """Map unit capacities (canonical names) to one of the five archetypes."""
    cdu = float(units.get("cdu", 0.0)) or 1.0

    def frac(u: str) -> float:
        return float(units.get(u, 0.0) or 0.0) / cdu

    if frac("hydrocracker") > 0.05 and frac("hydrocracker") >= frac("fcc"):
        return "hydrocracking"
    if frac("coker") > 0.03 and frac("fcc") > 0.05:
        return "fcc_coker"
    if frac("fcc") > 0.05:
        return "fcc"
    if frac("coker") > 0.03 or frac("hydrocracker") > 0.05:
        return "fcc_coker"
    if frac("reformer") > 0.03:
        return "hydroskimming"
    return "topping"


def from_archetype(
    archetype: str,
    cdu_bpd: float,
    refinery_id: str | None = None,
    name: str | None = None,
    padd: int = 3,
    state: str = "TX",
    scale: dict[str, float] | None = None,
    **overrides,
) -> Refinery:
    """Build a refinery from an archetype template at a given crude capacity."""
    tpl = ARCHETYPES[archetype]
    units = {}
    for unit, f in tpl["units"].items():
        mult = (scale or {}).get(unit, 1.0)
        if unit in PER_100KBD_UNITS:
            units[unit] = f * cdu_bpd / 100_000.0 * mult
        else:
            units[unit] = f * cdu_bpd * mult
    return Refinery(
        refinery_id=refinery_id or f"archetype_{archetype}",
        name=name or f"{tpl['label']} archetype",
        padd=padd,
        state=state,
        archetype=archetype,
        units=units,
        tan_max=overrides.pop("tan_max", tpl["tan_max"]),
        sulfur_max=overrides.pop("sulfur_max", tpl["sulfur_max"]),
        **overrides,
    )


def archetype_refineries(cdu_bpd: float = 100_000.0) -> dict[str, Refinery]:
    """One 100 kb/d refinery per archetype (the value-matrix columns)."""
    return {f"archetype_{a}": from_archetype(a, cdu_bpd, illustrative=True) for a in ARCHETYPES}
