"""Link EIA-814 import rows to refineries from the capacity report.

EIA-814 names the processing company (PCOMP_RNAM), facility (PCOMP_SNAM, usually the
city) and state. The capacity report names company, site (city) and state. We match
within the same state on site similarity first, company similarity second.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

import polars as pl

from refinerylens.ingest._util import norm

STATES = {
    "AL": "alabama",
    "AK": "alaska",
    "AZ": "arizona",
    "AR": "arkansas",
    "CA": "california",
    "CO": "colorado",
    "CT": "connecticut",
    "DE": "delaware",
    "FL": "florida",
    "GA": "georgia",
    "HI": "hawaii",
    "ID": "idaho",
    "IL": "illinois",
    "IN": "indiana",
    "IA": "iowa",
    "KS": "kansas",
    "KY": "kentucky",
    "LA": "louisiana",
    "ME": "maine",
    "MD": "maryland",
    "MA": "massachusetts",
    "MI": "michigan",
    "MN": "minnesota",
    "MS": "mississippi",
    "MO": "missouri",
    "MT": "montana",
    "NE": "nebraska",
    "NV": "nevada",
    "NH": "new hampshire",
    "NJ": "new jersey",
    "NM": "new mexico",
    "NY": "new york",
    "NC": "north carolina",
    "ND": "north dakota",
    "OH": "ohio",
    "OK": "oklahoma",
    "OR": "oregon",
    "PA": "pennsylvania",
    "RI": "rhode island",
    "SC": "south carolina",
    "SD": "south dakota",
    "TN": "tennessee",
    "TX": "texas",
    "UT": "utah",
    "VT": "vermont",
    "VA": "virginia",
    "WA": "washington",
    "WV": "west virginia",
    "WI": "wisconsin",
    "WY": "wyoming",
    "PR": "puerto rico",
    "VI": "virgin islands",
    "GU": "guam",
}
_NAME_TO_ABBR = {v: k for k, v in STATES.items()}

_CORP_NOISE = re.compile(
    r"\b(inc|llc|lp|l p|co|corp|corporation|company|ltd|the|refining|refinery|refiner|"
    r"petroleum|oil|usa|us|u s|of|and|&|marketing|supply|products|holdings|operating)\b"
)


def state_abbr(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip()
    if len(s) == 2:
        return s.upper()
    return _NAME_TO_ABBR.get(norm(s))


def _clean_company(s: str | None) -> str:
    return re.sub(r"\s+", " ", _CORP_NOISE.sub(" ", norm(s))).strip()


def _clean_site(s: str | None) -> str:
    n = norm(s)
    n = re.sub(r",.*$", "", n)  # "Baytown, TX" -> "baytown"
    n = re.sub(r"\b(refinery|plant|facility|works)\b", "", n)
    n = n.replace("saint ", "st ").replace("st. ", "st ").replace("ft ", "fort ")
    return re.sub(r"\s+", " ", n).strip()


def _sim(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.9
    return SequenceMatcher(None, a, b).ratio()


def match_imports(
    imports: pl.DataFrame, refineries: pl.DataFrame, min_score: float = 0.6
) -> pl.DataFrame:
    """Fill ``refinery_id`` and ``match_score`` on import rows.

    ``refineries`` should hold a single report year (use the latest year at or before
    the import period). Score = 0.7 x site similarity + 0.3 x company similarity.
    """
    cands: dict[str, list[tuple[str, str, str]]] = {}
    for r in refineries.iter_rows(named=True):
        st = state_abbr(r["state"])
        if st:
            cands.setdefault(st, []).append(
                (r["refinery_id"], _clean_site(r["site"]), _clean_company(r["company"]))
            )

    cache: dict[tuple, tuple[str | None, float | None]] = {}

    def best(state, facility, company):
        key = (state, facility, company)
        if key in cache:
            return cache[key]
        st = state_abbr(state)
        site, comp = _clean_site(facility), _clean_company(company)
        result: tuple[str | None, float | None] = (None, None)
        top = 0.0
        for rid, csite, ccomp in cands.get(st or "", []):
            score = 0.7 * _sim(site, csite) + 0.3 * _sim(comp, ccomp)
            if score > top:
                top, result = score, (rid, round(score, 3))
        if top < min_score:
            result = (None, round(top, 3) if top else None)
        cache[key] = result
        return result

    ids, scores = [], []
    for r in imports.select(
        "processing_state", "processing_facility", "processing_company"
    ).iter_rows():
        rid, sc = best(*r)
        ids.append(rid)
        scores.append(sc)
    return imports.with_columns(
        refinery_id=pl.Series(ids, dtype=pl.String),
        match_score=pl.Series(scores, dtype=pl.Float64),
    )


def actual_buyers(imports: pl.DataFrame, min_kbbl: float = 0.0) -> pl.DataFrame:
    """Validation helper: crude volumes per (country, crude_class, refinery), largest first.

    This feeds the spec's "real crude choices" check (actual buyers vs model top-10).
    """
    return (
        imports.filter(pl.col("is_crude") & pl.col("refinery_id").is_not_null())
        .group_by("country", "crude_class", "refinery_id")
        .agg(
            pl.col("quantity_kbbl").sum(),
            (pl.col("api") * pl.col("quantity_kbbl")).sum().alias("_api_w"),
            (pl.col("sulfur") * pl.col("quantity_kbbl")).sum().alias("_s_w"),
            pl.col("period").min().alias("first_period"),
            pl.col("period").max().alias("last_period"),
        )
        .with_columns(
            avg_api=pl.col("_api_w") / pl.col("quantity_kbbl"),
            avg_sulfur=pl.col("_s_w") / pl.col("quantity_kbbl"),
        )
        .drop("_api_w", "_s_w")
        .filter(pl.col("quantity_kbbl") > min_kbbl)
        .sort(["country", "crude_class", "quantity_kbbl"], descending=[False, False, True])
    )
