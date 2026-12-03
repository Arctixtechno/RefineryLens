"""Generic parser for publisher assay spreadsheets.

Equinor, BP and ExxonMobil all publish one crude per workbook with the same overall
shape: a few metadata rows (crude name, origin, reference, date), then a cut table
where **properties run down the rows and cuts run across the columns**. Cuts are
defined either by explicit start/end temperature rows or by a header text such as
``"65-100"``, ``"C5-65"``, ``"370+"`` or ``"Lt. Naphtha C5-165F"``. A "whole crude"
column holds whole-crude properties.

What differs per publisher (temperature unit, metadata labels, cut naming) is handled
by :class:`Profile`. Raw publisher files are never committed or redistributed; the
parser reads a local copy and writes only derived numbers.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import polars as pl

from refinerylens.ingest._util import (
    Grid,
    api_from_sg,
    f_to_c,
    norm,
    normalise_sg,
    read_grids,
    sg_from_api,
    slug,
    to_float,
)
from refinerylens.store.schema import ASSAY_COLUMNS, ASSAY_CUT_COLUMNS, STANDARD_CUTS

# Nominal temperature (C) used for the C4/C5 boundary when a cut is labelled "C5" etc.
C_NUMBER_BP_C = {"c1": -162.0, "c2": -89.0, "c3": -42.0, "c4": 20.0, "c5": 20.0, "c6": 69.0}

# Nominal standard-cut buckets (C) used only for the ``std_cut`` convenience label.
# The model re-cuts from the TBP curve, so these do not constrain anything.
STD_CUT_BOUNDS: tuple[tuple[str, float], ...] = (
    ("lpg", 20.0),
    ("light_naphtha", 80.0),
    ("heavy_naphtha", 180.0),
    ("kerosene", 240.0),
    ("diesel", 350.0),
    ("atm_gasoil", 370.0),
    ("vgo", 550.0),
    ("vacuum_residue", float("inf")),
)
assert tuple(c for c, _ in STD_CUT_BOUNDS) == STANDARD_CUTS

TEMP_FIELDS = {"freeze_point_c", "cloud_point_c", "pour_point_c"}


@dataclass(frozen=True)
class Prop:
    field: str
    include: str
    exclude: str | None = None


# First match wins; run against the normalised row label.
PROPS: tuple[Prop, ...] = (
    Prop("yield_wt", r"yield|on crude", r"cumul|vol|lv\b|liquid volume"),
    Prop("yield_vol", r"yield|on crude", r"cumul"),
    Prop("api", r"\bapi\b"),
    Prop("density", r"density|specific gravity|^sg\b|^s\.g\.?"),
    Prop("sulfur_wt", r"sul(ph|f)ur", r"mercaptan|h2s|hydrogen sul"),
    Prop("tan", r"acid|\btan\b|neutrali[sz]ation"),
    Prop("nitrogen_ppm", r"nitrogen", r"basic"),
    Prop("ni_ppm", r"nickel|^ni\b"),
    Prop("v_ppm", r"vanadium|^v\b"),
    Prop("ccr_wt", r"conradson|\bccr\b|carbon residue|micro ?carbon|\bmcr(t)?\b"),
    Prop("ron", r"research octane|\bron\b"),
    Prop("smoke_point_mm", r"smoke"),
    Prop("freeze_point_c", r"freez"),
    Prop("cetane_index", r"cetane"),
    Prop("cloud_point_c", r"cloud"),
    Prop("pour_point_c", r"pour"),
    Prop("viscosity_cst", r"visc"),
)

META_LABELS = {
    "name": r"^(crude( oil)?( name)?|name|assay name|grade|crude grade)$",
    "origin_country": r"^(origin|country|country of origin|source country|location)$",
    "reference": r"^(reference|assay ref(erence)?|ref(erence)? no|assay (code|id|number))$",
    "ref_date": r"^(date|sample date|assay date|sampling date|date sampled|issue date)$",
}

_START_ROW = r"^(cut )?(start|from|initial|lower|ibp|begin)\b|^start temp|^cut start"
_END_ROW = r"^(cut )?(end|to|final|upper|fbp)\b|^end temp|^cut end"
_NAME_ROW = r"^(cut|cuts|fraction|cut name|fraction name|product)$"
_WHOLE = re.compile(r"whole crude|^crude$|total crude|full range|crude oil")


@dataclass
class Profile:
    source: str
    temp_unit: str = "C"  # default when a label does not say
    sheet_hint: Sequence[str] = ()
    extra_meta: dict[str, str] = field(default_factory=dict)


@dataclass
class ParsedAssay:
    assay: dict[str, Any]
    cuts: pl.DataFrame  # partition of the crude (yields sum to ~100)
    all_cuts: pl.DataFrame  # every cut column in the file, incl. overlapping ones
    tbp: pl.DataFrame

    @property
    def assay_id(self) -> str:
        return self.assay["assay_id"]


# --------------------------------------------------------------------------- helpers


def _label_temp_unit(label: str, default: str) -> str:
    n = norm(label)
    if re.search(r"deg ?f\b|\bf$|\(f\)|fahrenheit", n):
        return "F"
    if re.search(r"deg ?c\b|\bc$|celsius", n):
        return "C"
    return default


def parse_temp_token(tok: str, unit: str) -> float | None:
    """'IBP'/'FBP' -> None, 'C5' -> 20, '165' -> 165 (converted if F)."""
    t = norm(tok).replace(" ", "")
    if t in {"ibp", "fbp", "", "+", "end"}:
        return None
    if t in C_NUMBER_BP_C:
        return C_NUMBER_BP_C[t]
    if t == "h2s":
        return C_NUMBER_BP_C["c1"]
    v = to_float(t)
    if v is None:
        return None
    return f_to_c(v) if unit == "F" else v


_RANGE = re.compile(
    r"(ibp|h2s|c\d|-?\d+(?:\.\d+)?)\s*(?:deg ?[cf])?\s*(?:-|to|/)\s*(fbp|c\d|\d+(?:\.\d+)?)"
)
_PLUS = re.compile(r"(?:>\s*(\d+(?:\.\d+)?))|(\d+(?:\.\d+)?)\s*(?:deg ?[cf])?\s*\+")
_LIGHT_ENDS = re.compile(r"butanes? (and|&) lighter|^lpg$|^gas$|light ends|c4 ?-|^c1 ?- ?c4|^c4$")


def parse_cut_header(text: Any, default_unit: str) -> tuple[float | None, float | None] | None:
    """Cut range from a header cell. Returns (start_c, end_c), None for open ends, or
    None when the cell is not a cut header."""
    if text is None:
        return None
    raw = str(text)
    n = norm(raw)
    if not n or _WHOLE.search(n):
        return None
    unit = _label_temp_unit(n, default_unit)
    if re.search(r"\d\s*f\b|deg f", n):
        unit = "F"
    n2 = re.sub(r"(\d)\s*(f|c)\b", r"\1", n)
    m = _RANGE.search(n2)
    if m:
        a, b = m.group(1), m.group(2)
        return parse_temp_token(a, unit), parse_temp_token(b, unit)
    m = _PLUS.search(n2)
    if m:
        v = float(m.group(1) or m.group(2))
        return (f_to_c(v) if unit == "F" else v), None
    if _LIGHT_ENDS.search(n):
        return None, C_NUMBER_BP_C["c4"]
    return None


def _match_prop(label: str) -> Prop | None:
    n = norm(label)
    if not n:
        return None
    for p in PROPS:
        if re.search(p.include, n) and not (p.exclude and re.search(p.exclude, n)):
            if p.field == "yield_vol" and not re.search(r"vol|lv\b|liquid volume", n):
                continue
            return p
    return None


def _convert(field_name: str, label: str, value: float | None, default_unit: str) -> float | None:
    if value is None:
        return None
    n = norm(label)
    if field_name in TEMP_FIELDS and _label_temp_unit(n, default_unit) == "F":
        return f_to_c(value)
    if field_name == "sulfur_wt" and "ppm" in n:
        return value / 10000.0
    if field_name in {"nitrogen_ppm", "ni_ppm", "v_ppm"} and re.search(r"wt ?%|% ?wt|mass ?%", n):
        return value * 10000.0
    if field_name == "density":
        return normalise_sg(value)
    return value


# --------------------------------------------------------------------------- core parse


@dataclass
class _Col:
    j: int
    start: float | None
    end: float | None
    name: str | None
    whole: bool = False


def _label_column(grid: Grid) -> int:
    width = max((len(r) for r in grid), default=0)
    best, best_j = -1, 0
    for j in range(min(width, 6)):
        hits = sum(1 for r in grid if j < len(r) and _match_prop(r[j]) is not None)
        if hits > best:
            best, best_j = hits, j
    return best_j


def _find_cut_columns(grid: Grid, lc: int, default_unit: str) -> tuple[list[_Col], int]:
    """Locate cut columns. Returns (columns, index of first data row)."""
    start_row = end_row = name_row = None
    header_rows: list[int] = []
    first_prop = None
    for i, r in enumerate(grid):
        lab = norm(r[lc]) if lc < len(r) else ""
        if start_row is None and re.search(_START_ROW, lab):
            start_row = i
        elif end_row is None and re.search(_END_ROW, lab):
            end_row = i
        elif name_row is None and re.search(_NAME_ROW, lab):
            name_row = i
        if first_prop is None and _match_prop(r[lc] if lc < len(r) else None):
            first_prop = i
        if first_prop is None:
            header_rows.append(i)
    if first_prop is None:
        raise ValueError("no property rows found")

    width = max(len(r) for r in grid)
    cols: list[_Col] = []
    if start_row is not None and end_row is not None:
        su = _label_temp_unit(grid[start_row][lc], default_unit)
        eu = _label_temp_unit(grid[end_row][lc], default_unit)
        for j in range(lc + 1, width):
            s = grid[start_row][j] if j < len(grid[start_row]) else None
            e = grid[end_row][j] if j < len(grid[end_row]) else None
            names = [
                str(grid[h][j])
                for h in header_rows
                if j < len(grid[h]) and grid[h][j] is not None and h not in (start_row, end_row)
            ]
            nm = " ".join(names).strip() or None
            if nm and _WHOLE.search(norm(nm)):
                cols.append(_Col(j, None, None, nm, whole=True))
                continue
            if s is None and e is None:
                continue
            cols.append(
                _Col(j, parse_temp_token(str(s or ""), su), parse_temp_token(str(e or ""), eu), nm)
            )
    else:
        # Cut ranges written in header text, anywhere in the rows above the properties.
        for j in range(lc + 1, width):
            texts = [grid[h][j] for h in header_rows if j < len(grid[h]) and grid[h][j] is not None]
            if any(_WHOLE.search(norm(t)) for t in texts):
                cols.append(_Col(j, None, None, " ".join(map(str, texts)), whole=True))
                continue
            for t in reversed(texts):
                rng = parse_cut_header(t, default_unit)
                if rng is not None:
                    cols.append(_Col(j, rng[0], rng[1], " ".join(map(str, texts))))
                    break
    if not [c for c in cols if not c.whole]:
        raise ValueError("no cut columns found")
    return cols, first_prop


def _metadata(grid: Grid, stop: int, profile: Profile) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    patterns = {**META_LABELS, **profile.extra_meta}
    for r in grid[: max(stop, 1) + 1]:
        cells = [c for c in r if c is not None and str(c).strip() != ""]
        for k, c in enumerate(cells):
            lab = norm(str(c)).rstrip(":").strip()
            # "Crude: Johan Sverdrup" in one cell
            if ":" in str(c) and k == 0:
                left, _, right = str(c).partition(":")
                for key, pat in patterns.items():
                    if key not in meta and re.search(pat, norm(left)) and right.strip():
                        meta[key] = right.strip()
            for key, pat in patterns.items():
                if key not in meta and re.search(pat, lab) and k + 1 < len(cells):
                    meta[key] = str(cells[k + 1]).strip()
    return meta


def parse_grid(grid: Grid, profile: Profile, *, source_file: str | None = None) -> ParsedAssay:
    grid = [list(r) for r in grid if r is not None]
    lc = _label_column(grid)
    cols, first_prop = _find_cut_columns(grid, lc, profile.temp_unit)
    meta = _metadata(grid, first_prop, profile)

    values: dict[int, dict[str, float]] = {c.j: {} for c in cols}
    for r in grid[first_prop:]:
        label = r[lc] if lc < len(r) else None
        p = _match_prop(label)
        if p is None:
            continue
        for c in cols:
            if c.j >= len(r) or p.field in values[c.j]:
                continue  # keep the first row for a field (e.g. first viscosity)
            v = _convert(p.field, str(label), to_float(r[c.j]), profile.temp_unit)
            if v is not None:
                values[c.j][p.field] = v

    name = meta.get("name") or (Path(source_file).stem if source_file else "unknown")
    assay_id = slug(profile.source, meta.get("reference") or name)

    whole = next((values[c.j] for c in cols if c.whole), {})
    cut_rows = []
    for c in cols:
        if c.whole:
            continue
        v = values[c.j]
        _fill_gravity(v)
        cut_rows.append(
            {
                "assay_id": assay_id,
                "cut": _cut_label(c),
                "std_cut": std_cut_for(c.start, c.end),
                "tbp_start_c": c.start,
                "tbp_end_c": c.end,
                **{k: v.get(k) for k in ASSAY_CUT_COLUMNS if k not in _CUT_KEYS},
            }
        )
    _fill_gravity(whole)
    _fill_cut_density(cut_rows, whole.get("density"))
    all_cuts = _cuts_frame(cut_rows)
    part = select_partition(all_cuts)
    closure = part["yield_wt"].sum() if part.height and part["yield_wt"].null_count() == 0 else None
    assay = {
        "assay_id": assay_id,
        "name": name,
        "source": profile.source,
        "origin_country": meta.get("origin_country"),
        "api": whole.get("api"),
        "density": whole.get("density"),
        "sulfur_wt": whole.get("sulfur_wt"),
        "tan": whole.get("tan"),
        "pour_point_c": whole.get("pour_point_c"),
        "nitrogen_ppm": whole.get("nitrogen_ppm"),
        "ni_ppm": whole.get("ni_ppm"),
        "v_ppm": whole.get("v_ppm"),
        "ccr_wt": whole.get("ccr_wt"),
        "ref_date": meta.get("ref_date"),
        "source_file": Path(source_file).name if source_file else None,
        "yield_closure_wt": float(closure) if closure is not None else None,
    }
    assert set(assay) == set(ASSAY_COLUMNS)
    return ParsedAssay(assay=assay, cuts=part, all_cuts=all_cuts, tbp=tbp_from_cuts(part))


_CUT_KEYS = {"assay_id", "cut", "std_cut", "tbp_start_c", "tbp_end_c"}


def _fill_gravity(v: dict[str, float]) -> None:
    if "api" not in v and "density" in v:
        v["api"] = api_from_sg(v["density"])
    if "density" not in v and "api" in v:
        v["density"] = sg_from_api(v["api"])


LIGHT_ENDS_SG = 0.57  # nominal C1-C4 liquid SG, used only when a gas cut has no density


def _fill_cut_density(rows: list[dict], crude_sg: float | None) -> None:
    """Publishers often leave density blank for the gas cut. Recover it from the wt/vol
    yield ratio (SG_cut = SG_crude x wt% / vol%), else a nominal light-ends value."""
    for r in rows:
        if r["density"] is not None:
            continue
        if crude_sg and r["yield_wt"] and r["yield_vol"]:
            r["density"] = crude_sg * r["yield_wt"] / r["yield_vol"]
        elif r["tbp_end_c"] is not None and r["tbp_end_c"] <= C_NUMBER_BP_C["c4"]:
            r["density"] = LIGHT_ENDS_SG
        else:
            continue
        r["api"] = api_from_sg(r["density"])


def _fmt(t: float | None, lo: bool) -> str:
    if t is None:
        return "ibp" if lo else "fbp"
    return f"{t:g}"


def _cut_label(c: _Col) -> str:
    if c.end is None and c.start is not None:
        return f"{c.start:g}+"
    return f"{_fmt(c.start, True)}-{_fmt(c.end, False)}"


def std_cut_for(start: float | None, end: float | None) -> str | None:
    lo = -200.0 if start is None else start
    hi = 800.0 if end is None else end
    mid = (lo + hi) / 2
    for name, bound in STD_CUT_BOUNDS:
        if mid <= bound:
            return name
    return None


def _cuts_frame(rows: list[dict]) -> pl.DataFrame:
    schema = {k: pl.Float64 for k in ASSAY_CUT_COLUMNS}
    schema.update(assay_id=pl.String, cut=pl.String, std_cut=pl.String)
    return pl.DataFrame(rows, schema=schema, orient="row").unique(
        "cut", keep="first", maintain_order=True
    )


def select_partition(cuts: pl.DataFrame, tol: float = 1.0) -> pl.DataFrame:
    """Pick a contiguous, non-overlapping chain of cuts from IBP to FBP.

    Publishers list overlapping cuts (e.g. 350+, 370+ and 550+ residues). We search for
    the chain with the most cuts (finest resolution) that runs from the lowest start
    to an open-ended residue (or the highest end).
    """
    rows = cuts.to_dicts()
    if not rows:
        return cuts

    def key(t):
        return -1e9 if t is None else t

    first = min(key(r["tbp_start_c"]) for r in rows)
    last_end = max((1e9 if r["tbp_end_c"] is None else r["tbp_end_c"]) for r in rows)

    def same(a, b):
        return abs(key(a) - key(b)) <= tol

    best: list[dict] = []

    def dfs(chain: list[dict], at: float | None) -> None:
        nonlocal best
        if chain and chain[-1]["tbp_end_c"] is None:  # open-ended residue ends the chain
            if len(chain) > len(best):
                best = list(chain)
            return
        nxt = [
            r
            for r in rows
            if same(r["tbp_start_c"], at)
            and r not in chain
            and (r["tbp_end_c"] is None or key(r["tbp_end_c"]) > key(at))
        ]
        if not nxt:
            end = chain[-1]["tbp_end_c"] if chain else None
            if chain and (end is None or abs(end - last_end) <= tol) and len(chain) > len(best):
                best = list(chain)
            return
        for r in nxt:
            dfs([*chain, r], r["tbp_end_c"])

    dfs([], None if first == -1e9 else first)
    if not best:
        return cuts.head(0)
    return pl.DataFrame(best, schema=cuts.schema).sort(pl.col("tbp_start_c").fill_null(-1e9))


def tbp_from_cuts(part: pl.DataFrame) -> pl.DataFrame:
    """Cumulative %-off curve at each cut end point (the residue end is omitted)."""
    pts = []
    cum_v = cum_w = 0.0
    have_v = part.height > 0 and part["yield_vol"].null_count() == 0
    have_w = part.height > 0 and part["yield_wt"].null_count() == 0
    for r in part.iter_rows(named=True):
        cum_v += r["yield_vol"] or 0.0
        cum_w += r["yield_wt"] or 0.0
        if r["tbp_end_c"] is not None:
            pts.append(
                {
                    "assay_id": r["assay_id"],
                    "pct_off_vol": round(cum_v, 4) if have_v else None,
                    "pct_off_wt": round(cum_w, 4) if have_w else None,
                    "temp_c": r["tbp_end_c"],
                }
            )
    schema = {
        "assay_id": pl.String,
        "pct_off_vol": pl.Float64,
        "pct_off_wt": pl.Float64,
        "temp_c": pl.Float64,
    }
    return pl.DataFrame(pts, schema=schema, orient="row")


def parse_file(path: str | Path, profile: Profile) -> ParsedAssay:
    grids = read_grids(path)
    order = sorted(grids, key=lambda s: not any(h.lower() in s.lower() for h in profile.sheet_hint))
    errors = []
    for name in order:
        try:
            return parse_grid(grids[name], profile, source_file=str(path))
        except ValueError as exc:
            errors.append(f"{name}: {exc}")
    raise ValueError(f"{Path(path).name}: no assay table found ({'; '.join(errors)})")
