"""Illustrative US refinery set.

IMPORTANT: these are fictional plants built from the archetype templates with varied
sizes and unit mixes so the demo has something realistic to rank. They are NOT real
refineries. Load the EIA Refinery Capacity Report through the ingest layer and map each
plant with :func:`refinerylens.refinery.archetypes.classify` to replace them.
"""

from __future__ import annotations

from functools import cache

from refinerylens.refinery.archetypes import archetype_refineries, from_archetype
from refinerylens.refinery.config import Refinery

# id, name, archetype, cdu b/d, padd, state, freight destination, unit scaling, overrides
_PLANTS: list[tuple] = [
    (
        "ill_tx_coking_a",
        "Gulf Coast Coking A",
        "fcc_coker",
        400_000,
        3,
        "TX",
        "padd3_houston",
        {"coker": 1.15},
        {},
    ),
    (
        "ill_la_coking_b",
        "Louisiana Coking B (acid-capable)",
        "fcc_coker",
        250_000,
        3,
        "LA",
        "padd3_louisiana",
        {},
        {"tan_max": 2.5},
    ),
    ("ill_tx_fcc_c", "Texas FCC C", "fcc", 120_000, 3, "TX", "padd3_corpus", {}, {}),
    (
        "ill_la_hcrk_d",
        "Louisiana Hydrocracking D",
        "hydrocracking",
        300_000,
        3,
        "LA",
        "padd3_louisiana",
        {},
        {},
    ),
    (
        "ill_tx_split_e",
        "Texas Condensate Splitter E",
        "topping",
        50_000,
        3,
        "TX",
        "padd3_corpus",
        {},
        {"sulfur_max": 0.5},
    ),
    (
        "ill_il_coking_f",
        "Midwest Coking F (heavy Canadian)",
        "fcc_coker",
        220_000,
        2,
        "IL",
        "padd2_chicago",
        {"coker": 1.25, "fcc": 0.9},
        {"tan_max": 1.2},
    ),
    ("ill_ok_fcc_g", "Mid-Continent FCC G", "fcc", 90_000, 2, "OK", "padd2_chicago", {}, {}),
    ("ill_nd_topping_h", "Northern Plains Topping H", "topping", 30_000, 2, "ND", None, {}, {}),
    ("ill_wy_skim_i", "Rockies Hydroskimmer I", "hydroskimming", 45_000, 4, "WY", None, {}, {}),
    (
        "ill_pa_fcc_j",
        "East Coast FCC J (sweet)",
        "fcc",
        180_000,
        1,
        "PA",
        "padd1_philadelphia",
        {"vdu": 1.1},
        {"tan_max": 0.5, "sulfur_max": 1.0},
    ),
    (
        "ill_nj_skim_k",
        "East Coast Hydroskimmer K",
        "hydroskimming",
        70_000,
        1,
        "NJ",
        "padd1_ny_harbor",
        {},
        {},
    ),
    (
        "ill_ca_hcrk_l",
        "California Hydrocracking L",
        "hydrocracking",
        250_000,
        5,
        "CA",
        "padd5_la",
        {"coker": 1.2},
        {"tan_max": 1.5},
    ),
    (
        "ill_wa_fcc_m",
        "Pacific Northwest FCC M",
        "fcc",
        130_000,
        5,
        "WA",
        "padd5_puget",
        {"diesel_ht": 1.1},
        {},
    ),
]


@cache
def _load() -> dict[str, Refinery]:
    out = {}
    for rid, name, arch, cdu, padd, state, dest, scale, ovr in _PLANTS:
        out[rid] = from_archetype(
            arch,
            cdu,
            refinery_id=rid,
            name=f"{name} (illustrative)",
            padd=padd,
            state=state,
            scale=scale,
            freight_destination=dest,
            illustrative=True,
            **ovr,
        )
    return out


def load_refineries(include_archetypes: bool = False) -> dict[str, Refinery]:
    """Illustrative refineries as {refinery_id: Refinery}."""
    out = dict(_load())
    if include_archetypes:
        out.update(archetype_refineries())
    return out
