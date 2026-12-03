"""EIA Company Level Imports (Form EIA-814) parser.

Source: https://www.eia.gov/petroleum/imports/companylevel/ (monthly; a few months' lag).
Field layout, from the EIA explanatory notes (cli_note.php):

    SURVEY_ID, RPT_PERIOD (YYMM), R_S_NAME, LINE_NUM, PROD_CODE, PROD_NAME, PORT_CODE,
    PORT_CITY, PORT_STATE, PORT_PADD, GCTRY_CODE, CNTRY_NAME, QUANTITY (thousand bbl),
    SULFUR (%), APIGRAVITY, PCOMP_RNAM, PCOMP_SNAM, PCOMP_STAT, STATE_NAME, PCOMP_PADD

EIA-814 has no crude grade name. ``crude_class`` gives a light/medium/heavy x
sweet/sour label from API and sulfur; the validation step matches grades by
(country, API, sulfur) against the assay library.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import polars as pl

from refinerylens.ingest._util import find_header_row, grid_to_frame, pick, read_grids, to_float

# Older files truncate names differently (PCOMP_RNAME vs PCOMP_RNAM); match by prefix.
COLS = {
    "period": ("RPT_PERIOD", "PERIOD"),
    "company": ("R_S_NAME", "IMPORTER", "COMPANY"),
    "line_num": ("LINE_NUM",),
    "product_code": ("PROD_CODE",),
    "product": ("PROD_NAME", "PRODUCT"),
    "port_code": ("PORT_CODE",),
    "port_city": ("PORT_CITY",),
    "port_state": ("PORT_STATE",),
    "port_padd": ("PORT_PADD",),
    "country_code": ("GCTRY_CODE", "CTRY_CODE"),
    "country": ("CNTRY_NAME", "COUNTRY"),
    "quantity_kbbl": ("QUANTITY", "QTY"),
    "sulfur": ("SULFUR",),
    "api": ("APIGRAVITY", "API_GRAVITY", "API"),
    "processing_company": ("PCOMP_RNAM", "PCOMP_RNAME"),
    "processing_facility": ("PCOMP_SNAM", "PCOMP_SNAME"),
    "processing_state": ("PCOMP_STAT", "PCOMP_STATE"),
    "processing_padd": ("PCOMP_PADD",),
}

_INT_COLS = ("line_num", "port_padd", "processing_padd")
_FLOAT_COLS = ("quantity_kbbl", "sulfur", "api")


def parse_period(v: object) -> date | None:
    """RPT_PERIOD is YYMM in the notes; files also carry YYYYMM, YYYY-MM or Excel dates."""
    if v is None:
        return None
    s = str(v).strip()
    if hasattr(v, "year") and hasattr(v, "month"):
        return date(v.year, v.month, 1)  # type: ignore[attr-defined]
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2}.*)?", s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), 1)
    digits = re.sub(r"\D", "", s.split(".")[0])
    if len(digits) == 6 and digits[:2] in {"19", "20"}:
        return date(int(digits[:4]), int(digits[4:]), 1)
    if len(digits) in (3, 4):
        digits = digits.zfill(4)
        yy, mm = int(digits[:2]), int(digits[2:])
        return date(2000 + yy if yy < 70 else 1900 + yy, mm, 1)
    return None


def crude_class(api: float | None, sulfur: float | None) -> str | None:
    """Industry-style class: light >= 34 API, heavy < 22; sweet < 0.5 wt% S."""
    if api is None or sulfur is None:
        return None
    gravity = "light" if api >= 34 else "heavy" if api < 22 else "medium"
    return f"{gravity}_{'sweet' if sulfur < 0.5 else 'sour'}"


def is_crude(product_code: str | None, product: str | None) -> bool:
    # EIA product code 020 (and 025/026 for some years) is crude oil.
    if product and re.search(r"crude", product, re.I):
        return True
    return bool(product_code) and str(product_code).lstrip("0").split(".")[0] in {"20", "25", "26"}


def parse_imports_file(path: str | Path) -> pl.DataFrame:
    """Parse one EIA-814 company-level imports file into the ``imports`` schema."""
    grids = read_grids(path)
    frames = []
    for grid in grids.values():
        try:
            hdr = find_header_row(grid, [["R_S_NAME"], ["QUANTITY"], ["CNTRY_NAME", "COUNTRY"]])
        except ValueError:
            continue
        frames.append(_frame(grid_to_frame(grid, hdr)))
    if not frames:
        raise ValueError(f"{Path(path).name}: no EIA-814 header (R_S_NAME, QUANTITY) found")
    return pl.concat(frames, how="vertical_relaxed")


def _frame(df: pl.DataFrame) -> pl.DataFrame:
    sel = {k: pick(df.columns, *v) for k, v in COLS.items()}
    rows = []
    for r in df.iter_rows(named=True):
        rec = {k: (r.get(c) if c else None) for k, c in sel.items()}
        rec["period"] = parse_period(rec["period"])
        if rec["period"] is None:
            continue
        for k in _FLOAT_COLS:
            rec[k] = to_float(rec[k])
        for k in _INT_COLS:
            v = to_float(rec[k])
            rec[k] = int(v) if v is not None else None
        for k in ("product_code", "port_code", "country_code"):
            if rec[k] is not None:
                rec[k] = str(rec[k]).split(".")[0].zfill(3 if k == "product_code" else 1)
        for k in ("company", "processing_company", "processing_facility", "port_city", "country"):
            if rec[k] is not None:
                rec[k] = re.sub(r"\s+", " ", str(rec[k])).strip()
        rec["is_crude"] = is_crude(rec["product_code"], rec["product"])
        rec["crude_class"] = crude_class(rec["api"], rec["sulfur"]) if rec["is_crude"] else None
        rec["refinery_id"] = None
        rec["match_score"] = None
        rows.append(rec)
    schema = {
        "period": pl.Date,
        **{k: pl.String for k in COLS if k != "period"},
        "is_crude": pl.Boolean,
        "crude_class": pl.String,
        "refinery_id": pl.String,
        "match_score": pl.Float64,
    }
    for k in _INT_COLS:
        schema[k] = pl.Int32
    for k in _FLOAT_COLS:
        schema[k] = pl.Float64
    return pl.DataFrame(rows, schema=schema, orient="row")
