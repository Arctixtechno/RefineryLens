"""EIA Refinery Capacity Report (Form EIA-820) parser.

Source: https://www.eia.gov/petroleum/refinerycapacity/ -> "Refinery Capacity Data by
individual refinery" (refcapYY.xlsx, published each June, capacities as of January 1).

The parser is written against the documented content of Tables 3 and 4 (distillation,
downstream charge capacity, production capacity) and accepts the two shapes EIA has used:

* **long**: one row per refinery x capacity category, with columns such as
  ``CORPORATION, COMPANY_NAME, SITE, STATE_NAME, PADD, RDIST_LABEL, PRODUCT, SUPPLY,
  QUANTITY`` (column names are matched loosely; see ``_LONG_COLS``).
* **wide**: one row per refinery with one column per category (Table 3/4 style).

Output tables: ``refineries`` and ``refinery_units`` (see store/schema.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from refinerylens.ingest._util import (
    find_header_row,
    grid_to_frame,
    norm,
    pick,
    read_grids,
    slug,
    to_float,
)

SOURCE_URL = "https://www.eia.gov/petroleum/refinerycapacity/refcap{yy:02d}.xlsx"
STREAM_TO_CALENDAR = 0.95  # EIA: b/cd = 0.95 x b/sd (820 explanatory notes)


@dataclass(frozen=True)
class UnitRule:
    pattern: str
    unit: str
    uom: str = "b/cd"  # target uom for this unit


# Order matters: first match wins. Patterns run against the normalised label.
UNIT_RULES: tuple[UnitRule, ...] = (
    UnitRule(r"atmospheric.*distillation|crude.*distillation", "cdu"),
    UnitRule(r"vacuum.*distillation", "vdu"),
    UnitRule(r"delayed coking|fluid coking|flexicoking|\bcoking\b", "coker"),
    UnitRule(r"visbreaking", "visbreaker"),
    UnitRule(r"thermal cracking.*(other|gas ?oil)|other.*thermal", "thermal_other"),
    UnitRule(r"recycl", "fcc_recycle"),
    UnitRule(r"catalytic cracking|cat cracking|\bfcc\b|fresh feed", "fcc"),
    UnitRule(r"hydrocracking", "hydrocracker"),
    UnitRule(r"reforming|reformer(?!.*feed)", "reformer"),
    UnitRule(r"deasphalting", "sda"),
    UnitRule(r"naphtha|reformer feed", "nht"),
    UnitRule(r"desulfurization.*gasoline|hydrotreating.*gasoline|^gasoline", "gasoline_ht"),
    UnitRule(r"kerosene|jet", "kero_ht"),
    UnitRule(r"diesel|other distillate", "diesel_ht"),
    UnitRule(r"heavy gas ?oil", "gasoil_ht"),
    UnitRule(r"residual|resid", "resid_ht"),
    UnitRule(r"desulfurization.*other|hydrotreating.*other", "other_ht"),
    UnitRule(r"alkylat", "alkylation"),
    UnitRule(r"isomer|isomeriz", "isomerization"),
    UnitRule(r"hydrogen", "hydrogen", "MMcfd"),
    UnitRule(r"sulfur", "sulfur", "short tons/d"),
    UnitRule(r"petroleum coke|marketable coke|\bcoke\b", "coke_production"),
    UnitRule(r"aromatic", "aromatics"),
    UnitRule(r"asphalt", "asphalt"),
    UnitRule(r"lubricant", "lubes"),
)

# Labels that are subtotals/headers in some layouts; never treated as units.
_SKIP = re.compile(r"^total$|total operable refineries|number of|^state$|refiner|location")

_LONG_COLS = {
    "company": ("COMPANY_NAME", "COMPANY", "REFINER", "REFINER_NAME"),
    "corporation": ("CORPORATION", "CORP_NAME", "PARENT"),
    "site": ("SITE", "LOCATION", "CITY", "SITE_NAME"),
    "state": ("STATE_NAME", "STATE", "STATE_ABBR"),
    "padd": ("PADD", "PAD_DISTRICT", "PADD_ID"),
    "district": ("RDIST_LABEL", "REFINING_DISTRICT", "RDIST"),
    "label": ("PRODUCT", "PRODUCT_NAME", "CAPACITY_TYPE", "CATEGORY", "DESCRIPTION", "UNIT_TYPE"),
    "supply": ("SUPPLY", "SUPPLY_TYPE", "STATUS", "CAPACITY_STATUS", "MEASURE"),
    "uom": ("UOM", "UNITS", "UNIT", "UNIT_OF_MEASURE"),
    "quantity": ("QUANTITY", "CAPACITY", "VALUE", "QTY"),
    "year": ("PERIOD", "YEAR", "SURVEY_YEAR", "REPORT_YEAR"),
}


def map_unit(label: str) -> UnitRule | None:
    n = norm(label)
    if not n or _SKIP.search(n):
        return None
    for rule in UNIT_RULES:
        if re.search(rule.pattern, n):
            return rule
    return None


def _status(text: str) -> str:
    n = norm(text)
    if "idle" in n:
        return "idle"
    if "operating" in n:
        return "operating"
    return "operable"


def _basis(text: str) -> str:
    n = norm(text)
    if "stream" in n or re.search(r"\bb ?/? ?sd\b|bpsd", n):
        return "b/sd"
    if "mmcf" in n or "million cubic" in n:
        return "MMcfd"
    if "short ton" in n or "tons" in n:
        return "short tons/d"
    return "b/cd"


# --------------------------------------------------------------------------- parsing


def parse_capacity_file(
    path: str | Path, year: int | None = None
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Parse a refcap file into (refineries, refinery_units) frames."""
    grids = read_grids(path)
    records: list[dict] = []
    for _name, grid in grids.items():
        try:
            records.extend(_parse_long(grid))
            continue
        except ValueError:
            pass
        try:
            records.extend(_parse_wide(grid))
        except ValueError:
            continue
    if not records:
        raise ValueError(f"{Path(path).name}: no refinery capacity rows recognised")
    if year is None:
        year = _infer_year(path, records)
    return _assemble(records, year)


def _parse_long(grid) -> list[dict]:
    hdr = find_header_row(
        grid,
        [
            [*_LONG_COLS["site"]],
            [*_LONG_COLS["label"]],
            [*_LONG_COLS["quantity"]],
        ],
    )
    df = grid_to_frame(grid, hdr)
    c = {k: pick(df.columns, *v) for k, v in _LONG_COLS.items()}
    out = []
    for row in df.iter_rows(named=True):
        label = row.get(c["label"]) or ""
        rule = map_unit(label)
        qty = to_float(row.get(c["quantity"]))
        if rule is None or qty is None or not row.get(c["site"]):
            continue
        supply = " ".join(str(row.get(c[k]) or "") for k in ("supply", "uom") if c[k])
        out.append(
            dict(
                corporation=row.get(c["corporation"]) if c["corporation"] else None,
                company=row.get(c["company"]) if c["company"] else None,
                site=row.get(c["site"]),
                state=row.get(c["state"]) if c["state"] else None,
                padd=to_float(row.get(c["padd"])) if c["padd"] else None,
                district=row.get(c["district"]) if c["district"] else None,
                label=label,
                unit=rule.unit,
                status=_status(supply),
                basis=_basis(f"{supply} {label}") if rule.uom == "b/cd" else rule.uom,
                quantity=qty,
                year=to_float(row.get(c["year"])) if c["year"] else None,
            )
        )
    if not out:
        raise ValueError("long layout matched headers but no rows")
    return out


def _parse_wide(grid) -> list[dict]:
    hdr = find_header_row(grid, [[*_LONG_COLS["site"]], [*_LONG_COLS["company"]]])
    df = grid_to_frame(grid, hdr)
    c = {k: pick(df.columns, *v) for k, v in _LONG_COLS.items()}
    id_cols = {v for v in c.values() if v}
    value_cols = [
        (col, map_unit(col.replace("_", " "))) for col in df.columns if col not in id_cols
    ]
    value_cols = [(col, r) for col, r in value_cols if r is not None]
    if not value_cols:
        raise ValueError("wide layout has no recognised capacity columns")
    out = []
    for row in df.iter_rows(named=True):
        if not row.get(c["site"]):
            continue
        for col, rule in value_cols:
            qty = to_float(row.get(col))
            if qty is None:
                continue
            label = col.replace("_", " ")
            out.append(
                dict(
                    corporation=row.get(c["corporation"]) if c["corporation"] else None,
                    company=row.get(c["company"]),
                    site=row.get(c["site"]),
                    state=row.get(c["state"]) if c["state"] else None,
                    padd=to_float(row.get(c["padd"])) if c["padd"] else None,
                    district=row.get(c["district"]) if c["district"] else None,
                    label=label,
                    unit=rule.unit,
                    status=_status(label),
                    basis=_basis(label) if rule.uom == "b/cd" else rule.uom,
                    quantity=qty,
                    year=None,
                )
            )
    return out


def _infer_year(path, records) -> int:
    years = {int(r["year"]) for r in records if r.get("year") and r["year"] > 1900}
    if len(years) == 1:
        return years.pop()
    m = re.search(r"refcap(\d{2,4})", Path(path).name.lower())
    if m:
        y = int(m.group(1))
        return y + 2000 if y < 100 else y
    raise ValueError("cannot infer report year; pass year=")


def refinery_id(company: str | None, site: str | None, state: str | None) -> str:
    return slug(company, site, state)


def _assemble(records: list[dict], year: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    raw = pl.DataFrame(records, infer_schema_length=None).with_columns(
        refinery_id=pl.struct("company", "site", "state").map_elements(
            lambda s: refinery_id(s["company"], s["site"], s["state"]), return_dtype=pl.String
        )
    )
    # 1) Reduce each (refinery, unit, basis) to one operable figure.
    #    Prefer an explicit operable total; otherwise operating + idle.
    by_status = raw.group_by(["refinery_id", "unit", "basis", "status"]).agg(
        pl.col("quantity").sum(), pl.col("label").first()
    )
    piv = by_status.pivot(on="status", index=["refinery_id", "unit", "basis"], values="quantity")
    for col in ("operable", "operating", "idle"):
        if col not in piv.columns:
            piv = piv.with_columns(pl.lit(None, dtype=pl.Float64).alias(col))
    piv = piv.with_columns(
        total=pl.coalesce(
            "operable", pl.col("operating").fill_null(0) + pl.col("idle").fill_null(0)
        )
    )
    labels = by_status.group_by(["refinery_id", "unit"]).agg(
        pl.col("label").unique().sort().str.join("; ").alias("source_label")
    )

    # 2) One row per (refinery, unit): b/cd preferred, else 0.95 x b/sd.
    wide = piv.pivot(on="basis", index=["refinery_id", "unit"], values="total")
    for col in ("b/cd", "b/sd", "MMcfd", "short tons/d"):
        if col not in wide.columns:
            wide = wide.with_columns(pl.lit(None, dtype=pl.Float64).alias(col))
    units = (
        wide.with_columns(
            capacity=pl.coalesce(
                "b/cd", pl.col("b/sd") * STREAM_TO_CALENDAR, "MMcfd", "short tons/d"
            ),
            capacity_uom=pl.when(pl.col("MMcfd").is_not_null())
            .then(pl.lit("MMcfd"))
            .when(pl.col("short tons/d").is_not_null())
            .then(pl.lit("short tons/d"))
            .otherwise(pl.lit("b/cd")),
            capacity_bpsd=pl.coalesce("b/sd", pl.col("b/cd") / STREAM_TO_CALENDAR),
        )
        .with_columns(capacity_bpsd=pl.when(pl.col("capacity_uom") == "b/cd").then("capacity_bpsd"))
        .join(labels, on=["refinery_id", "unit"], how="left")
        .with_columns(year=pl.lit(year, dtype=pl.Int32))
        .select(
            "refinery_id",
            "year",
            "unit",
            "capacity",
            "capacity_uom",
            "capacity_bpsd",
            "source_label",
        )
        .sort("refinery_id", "unit")
    )

    # 3) Refinery attributes and CDU detail.
    attrs = raw.group_by("refinery_id").agg(
        pl.col("corporation").drop_nulls().first(),
        pl.col("company").drop_nulls().first(),
        pl.col("site").drop_nulls().first(),
        pl.col("state").drop_nulls().first(),
        pl.col("padd").drop_nulls().first().cast(pl.Int32),
        pl.col("district").drop_nulls().first().alias("refining_district"),
    )
    cdu = piv.filter((pl.col("unit") == "cdu") & (pl.col("basis") == "b/cd")).select(
        "refinery_id",
        pl.col("total").alias("cdu_bpcd"),
        pl.col("operating").alias("cdu_operating_bpcd"),
        pl.col("idle").alias("cdu_idle_bpcd"),
    )
    cap_map = {
        rid: dict(zip(g["unit"], g["capacity"], strict=True))
        for (rid,), g in units.group_by(["refinery_id"])
    }
    refineries = (
        attrs.join(cdu, on="refinery_id", how="left")
        .with_columns(
            year=pl.lit(year, dtype=pl.Int32),
            archetype=pl.col("refinery_id").map_elements(
                lambda r: classify_units(cap_map.get(r, {})), return_dtype=pl.String
            ),
        )
        .select(
            "refinery_id",
            "year",
            "corporation",
            "company",
            "site",
            "state",
            "padd",
            "refining_district",
            "cdu_bpcd",
            "cdu_operating_bpcd",
            "cdu_idle_bpcd",
            "archetype",
        )
        .sort("refinery_id")
    )
    return refineries, units


# --------------------------------------------------------------------------- archetypes


def classify_units(units: dict[str, float]) -> str:
    """Map unit capacities to an archetype.

    Delegates to ``refinerylens.refinery.archetypes.classify`` (owned by the core model)
    when it exists, so there is one rule. The fallback here is only used until then.
    """
    clean = {k: float(v or 0.0) for k, v in units.items()}
    try:
        from refinerylens.refinery.archetypes import classify  # type: ignore[import-not-found]
    except ImportError:
        return _fallback_classify(clean)
    return classify(clean)


def _fallback_classify(u: dict[str, float]) -> str:
    cdu = u.get("cdu", 0.0)
    fcc, hc, coker, ref = (u.get(k, 0.0) for k in ("fcc", "hydrocracker", "coker", "reformer"))
    if cdu <= 0:
        return "topping"
    if coker > 0.05 * cdu and (fcc > 0 or hc > 0):
        return "fcc_coker"
    if hc > 0 and hc >= fcc:
        return "hydrocracking"
    if fcc > 0:
        return "fcc"
    if coker > 0:
        return "fcc_coker"
    if ref > 0:
        return "hydroskimming"
    return "topping"


def units_wide(units: pl.DataFrame) -> pl.DataFrame:
    """Convenience: one row per refinery-year, one column per unit (zeros where absent)."""
    return units.pivot(on="unit", index=["refinery_id", "year"], values="capacity").fill_null(0.0)
