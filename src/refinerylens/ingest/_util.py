"""Shared helpers: reading spreadsheets as raw cell grids, header detection, cleaning."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import polars as pl

Grid = list[list[Any]]


def read_grids(path: str | Path, sheets: Sequence[str] | None = None) -> dict[str, Grid]:
    """Read every sheet of a .xlsx/.xlsm/.xls/.csv file as a raw grid of cell values.

    No header interpretation happens here; parsers decide where headers are.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".csv", ".txt"}:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        return {path.stem: [list(r) for r in csv.reader(io.StringIO(text))]}
    if suffix in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        out: dict[str, Grid] = {}
        for ws in wb.worksheets:
            if sheets and ws.title not in sheets:
                continue
            out[ws.title] = [list(row) for row in ws.iter_rows(values_only=True)]
        wb.close()
        return out
    if suffix == ".xls":
        try:
            import pandas as pd
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise ImportError(
                "reading .xls needs pandas and xlrd: pip install pandas xlrd"
            ) from exc
        frames = pd.read_excel(path, sheet_name=None, header=None)
        return {
            name: [[None if _isnan(v) else v for v in row] for row in f.itertuples(index=False)]
            for name, f in frames.items()
            if not sheets or name in sheets
        }
    raise ValueError(f"unsupported file type: {path.name}")


def _isnan(v: Any) -> bool:
    return isinstance(v, float) and v != v


def norm(text: Any) -> str:
    """Lower-case, strip accents and punctuation, collapse whitespace."""
    if text is None:
        return ""
    s = unicodedata.normalize("NFKD", str(text))
    s = s.replace("°", " deg ").replace("º", " deg ")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9%+\-./<> ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def to_float(v: Any) -> float | None:
    """Parse numbers like '1,234', '<0.1', '12.5 %', '-' and 'n/a'. Censored values
    ('<0.1') return the bound itself, which is what modelling wants."""
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return None if _isnan(v) else float(v)
    s = str(v).strip().replace(",", "").replace("−", "-")
    if not s or s.lower() in {"-", "--", "n/a", "na", "nd", "n.d.", "w", "nm", "*", "."}:
        return None
    m = re.search(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", s)
    return float(m.group()) if m else None


def find_header_row(grid: Grid, required: Iterable[Iterable[str]], max_scan: int = 40) -> int:
    """Index of the first row that contains a match for every group in ``required``.

    Each group is a set of acceptable normalised header names.
    """
    groups = [{norm(x) for x in g} for g in required]
    for i, row in enumerate(grid[:max_scan]):
        cells = {norm(c) for c in row if c is not None}
        if all(cells & g for g in groups):
            return i
    raise ValueError(f"no header row found with columns {[sorted(g) for g in groups]}")


def grid_to_frame(grid: Grid, header_row: int) -> pl.DataFrame:
    """Turn grid rows below ``header_row`` into a string DataFrame keyed by upper-case,
    underscore-separated header names."""
    raw = grid[header_row]
    headers: list[str] = []
    for j, h in enumerate(raw):
        name = re.sub(r"[^A-Z0-9]+", "_", str(h).strip().upper()).strip("_") if h else f"COL{j}"
        while name in headers:
            name += "_"
        headers.append(name)
    rows = []
    for r in grid[header_row + 1 :]:
        if r is None or all(c is None or str(c).strip() == "" for c in r):
            continue
        r = list(r) + [None] * (len(headers) - len(r))
        rows.append([None if c is None else str(c).strip() for c in r[: len(headers)]])
    return (
        pl.DataFrame(rows, schema=headers, orient="row")
        if rows
        else pl.DataFrame(schema=dict.fromkeys(headers, pl.String))
    )


def pick(columns: Sequence[str], *candidates: str) -> str | None:
    """First column in ``columns`` matching any candidate (exact, then prefix)."""
    upper = {c.upper(): c for c in columns}
    for cand in candidates:
        if cand.upper() in upper:
            return upper[cand.upper()]
    for cand in candidates:
        for cu, c in upper.items():
            if cu.startswith(cand.upper()):
                return c
    return None


def slug(*parts: Any) -> str:
    s = "-".join(norm(p) for p in parts if p)
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


def f_to_c(f: float | None) -> float | None:
    return None if f is None else (f - 32.0) * 5.0 / 9.0


def api_from_sg(sg: float | None) -> float | None:
    if sg is None or sg <= 0:
        return None
    return 141.5 / sg - 131.5


def sg_from_api(api: float | None) -> float | None:
    if api is None:
        return None
    return 141.5 / (api + 131.5)


def normalise_sg(d: float | None) -> float | None:
    """Accept density as specific gravity, g/cc or kg/m3 and return SG (g/cc at 15 C)."""
    if d is None:
        return None
    return d / 1000.0 if d > 10 else d
