"""Illustrative crude library.

IMPORTANT: these are NOT publisher assays. Whole-crude API, sulfur and TAN are rough,
publicly quoted typical values; every cut yield and property is synthesised with
:func:`refinerylens.crude.synthetic.generate_assay`. They exist so the engine and
demo run end to end. Replace them with parsed Equinor/BP/ExxonMobil/TotalEnergies
assays (via ``refinerylens.crude.io.assay_from_cut_table``) before drawing any
conclusion.
"""

from __future__ import annotations

from functools import cache

from refinerylens.crude.assay import Assay
from refinerylens.crude.synthetic import generate_assay

BENCHMARK = "WTI Cushing"

# name: (api, sulfur wt%, TAN, extra kwargs, meta)
_CRUDES: dict[str, tuple[float, float, float, dict, dict]] = {
    "WTI Cushing": (
        40.0,
        0.40,
        0.10,
        {},
        {"origin": "United States", "region": "US inland", "load_port": "usgc_houston"},
    ),
    "WTI Midland": (
        42.0,
        0.20,
        0.05,
        {},
        {"origin": "United States", "region": "US Permian", "load_port": "usgc_houston"},
    ),
    "Bakken": (
        42.0,
        0.15,
        0.05,
        {},
        {"origin": "United States", "region": "US Williston", "load_port": "usgc_houston"},
    ),
    "Eagle Ford Light": (
        45.0,
        0.10,
        0.05,
        {},
        {"origin": "United States", "region": "US Texas", "load_port": "usgc_corpus"},
    ),
    "LLS": (
        36.5,
        0.40,
        0.35,
        {},
        {"origin": "United States", "region": "US Gulf Coast", "load_port": "usgc_st_james"},
    ),
    "Mars": (
        29.0,
        1.95,
        0.40,
        {},
        {"origin": "United States", "region": "US Gulf of Mexico", "load_port": "usgc_louisiana"},
    ),
    "WCS": (
        20.5,
        3.50,
        0.95,
        {"nive_ppm": 210.0},
        {"origin": "Canada", "region": "Alberta", "load_port": "canada_hardisty"},
    ),
    "Maya": (
        21.5,
        3.40,
        0.30,
        {"nive_ppm": 350.0},
        {"origin": "Mexico", "region": "Mexico", "load_port": "mexico_dos_bocas"},
    ),
    "Arab Light": (
        33.0,
        1.95,
        0.05,
        {},
        {"origin": "Saudi Arabia", "region": "Middle East", "load_port": "saudi_ras_tanura"},
    ),
    "Arab Medium": (
        30.5,
        2.55,
        0.10,
        {},
        {"origin": "Saudi Arabia", "region": "Middle East", "load_port": "saudi_ras_tanura"},
    ),
    "Basrah Medium": (
        29.0,
        2.90,
        0.15,
        {},
        {"origin": "Iraq", "region": "Middle East", "load_port": "iraq_basrah"},
    ),
    "Brent": (
        38.0,
        0.40,
        0.10,
        {},
        {"origin": "United Kingdom", "region": "North Sea", "load_port": "uk_sullom_voe"},
    ),
    "Liza": (
        32.0,
        0.55,
        0.40,
        {},
        {"origin": "Guyana", "region": "South America", "load_port": "guyana_liza"},
    ),
    "Tupi": (
        29.0,
        0.35,
        0.40,
        {},
        {"origin": "Brazil", "region": "Brazil pre-salt", "load_port": "brazil_santos"},
    ),
    "Doba": (
        21.0,
        0.10,
        4.00,
        {},
        {"origin": "Chad", "region": "West Africa", "load_port": "cameroon_kribi"},
    ),
    "Uganda Lake Albert (est.)": (
        32.0,
        0.15,
        0.15,
        {"kw": 12.6, "pour_c": 40.0},
        {
            "origin": "Uganda",
            "region": "East Africa",
            "load_port": "tanzania_tanga",
            "note": "Waxy; no public assay yet. Fully estimated.",
        },
    ),
}


@cache
def _load() -> dict[str, Assay]:
    out = {}
    for name, (api, s, tan, kw, meta) in _CRUDES.items():
        md = {"illustrative": True, "source": "illustrative (synthetic from API/S/TAN)", **meta}
        out[name] = generate_assay(api, s, name, tan=tan, meta=md, **kw)
    return out


def load_crudes() -> dict[str, Assay]:
    """Return the crude library as {name: Assay} (a fresh dict each call)."""
    return dict(_load())
