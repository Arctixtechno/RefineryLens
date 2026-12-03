"""Crude assay ingest: Equinor, BP and ExxonMobil spreadsheet formats.

Usage::

    from refinerylens.ingest import assays
    parsed = assays.load("~/assays/johan_sverdrup.xlsx")   # publisher auto-detected
    parsed.assay, parsed.cuts, parsed.tbp                   # dict, polars frames

``parsed.cuts`` has exactly the ``assay_cuts`` columns, which is what
``refinerylens.crude.io.assay_from_cut_table`` takes.

Licence: publishers allow use of their assays for modelling but not redistribution.
Keep raw files outside the repo (``data/raw/`` is git-ignored); only derived numbers go
into DuckDB.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import polars as pl

from refinerylens.ingest._util import norm, read_grids
from refinerylens.ingest.assays.base import ParsedAssay, Profile, parse_file, parse_grid

EQUINOR = Profile(
    source="equinor",
    temp_unit="C",
    sheet_hint=("summary", "crude", "assay"),
)
BP = Profile(
    source="bp",
    temp_unit="C",
    sheet_hint=("assay", "summary"),
)
EXXON = Profile(
    source="exxonmobil",
    temp_unit="F",  # ExxonMobil cut tables are in deg F
    sheet_hint=("summary", "assay"),
)
GENERIC = Profile(source="other", temp_unit="C")

PROFILES = {"equinor": EQUINOR, "bp": BP, "exxonmobil": EXXON, "exxon": EXXON, "other": GENERIC}


def detect_publisher(path: str | Path) -> str:
    """Guess the publisher from workbook text (falls back to the file name)."""
    text = " ".join(
        norm(c) for g in read_grids(path).values() for r in g[:60] for c in r if c is not None
    )
    text += " " + norm(Path(path).name)
    if "equinor" in text or "statoil" in text:
        return "equinor"
    if "exxonmobil" in text or "exxon" in text or "esso" in text:
        return "exxonmobil"
    if "bp oil" in text or "bp p.l.c" in text or "bp crude" in text or text.startswith("bp "):
        return "bp"
    if " bp " in f" {text} ":
        return "bp"
    return "other"


def load(path: str | Path, publisher: str | None = None) -> ParsedAssay:
    pub = publisher or detect_publisher(path)
    return parse_file(path, PROFILES[pub])


def load_dir(
    directory: str | Path, publisher: str | None = None
) -> tuple[list[ParsedAssay], list[str]]:
    """Parse every spreadsheet under ``directory``. Returns (parsed, error messages)."""
    parsed, errors = [], []
    for p in sorted(Path(directory).rglob("*")):
        if p.suffix.lower() not in {".xlsx", ".xlsm", ".xls", ".csv"} or p.name.startswith("~$"):
            continue
        try:
            parsed.append(load(p, publisher))
        except Exception as exc:  # keep going; report at the end
            errors.append(f"{p.name}: {exc}")
    return parsed, errors


def write(con: duckdb.DuckDBPyConnection, parsed: list[ParsedAssay]) -> int:
    from refinerylens.store.db import write_frame

    if not parsed:
        return 0
    write_frame(con, "assays", pl.DataFrame([p.assay for p in parsed]), replace_on=["assay_id"])
    cuts = pl.concat([p.cuts for p in parsed], how="vertical_relaxed")
    ids = pl.DataFrame({"assay_id": [p.assay_id for p in parsed]})
    # Replace every cut / TBP row of these assays, even ones a re-parse no longer emits.
    con.register("_ids", ids.to_arrow())
    con.execute("DELETE FROM assay_cuts WHERE assay_id IN (SELECT assay_id FROM _ids)")
    con.execute("DELETE FROM tbp_curve WHERE assay_id IN (SELECT assay_id FROM _ids)")
    con.unregister("_ids")
    write_frame(con, "assay_cuts", cuts)
    tbp = pl.concat([p.tbp for p in parsed], how="vertical_relaxed").unique(["assay_id", "temp_c"])
    write_frame(con, "tbp_curve", tbp)
    return len(parsed)


__all__ = [
    "BP",
    "EQUINOR",
    "EXXON",
    "ParsedAssay",
    "Profile",
    "detect_publisher",
    "load",
    "load_dir",
    "parse_grid",
    "write",
]
