# Data ingest

Everything in `src/refinerylens/ingest/` reads a public source, returns polars
frames, and (through `pipeline.py`) writes the DuckDB tables defined in
`src/refinerylens/store/schema.py`. The model layer reads only those tables.

```bash
pip install -e ".[dev,ingest]"
export EIA_API_KEY=...            # free: https://www.eia.gov/opendata/register.php
python -m refinerylens.ingest capacity latest          # or a local refcapYY.xlsx
python -m refinerylens.ingest imports data/raw/<eia814 file>.xlsx
python -m refinerylens.ingest prices --start 2020-01-01
python -m refinerylens.ingest padd
python -m refinerylens.ingest assays ~/assays/          # your local assay downloads
python -m refinerylens.ingest report                    # what is in the database
```

The database lives at `data/refinerylens.duckdb` (override with `REFINERYLENS_DB`).
Downloads are cached in `data/raw/` (override with `REFINERYLENS_RAW_DIR`). Both are
git-ignored.

## Sources

| Source | Module | Table(s) | Notes |
|---|---|---|---|
| [EIA Refinery Capacity Report](https://www.eia.gov/petroleum/refinerycapacity/) (Form EIA-820, annual, `refcapYY.xlsx`) | `eia_capacity.py` | `refineries`, `refinery_units` | Accepts the long layout (one row per refinery x category: `COMPANY_NAME, SITE, STATE_NAME, PADD, PRODUCT, SUPPLY, QUANTITY`, matched loosely) and the wide Table 3/4 layout. Category labels are mapped to unit names by regex (`UNIT_RULES`). |
| [EIA Company Level Imports](https://www.eia.gov/petroleum/imports/companylevel/) (Form EIA-814, monthly) | `eia_imports.py`, `matching.py` | `imports` | Field layout from EIA's notes (`RPT_PERIOD, R_S_NAME, ..., PCOMP_RNAM, PCOMP_SNAM, PCOMP_STAT, PCOMP_PADD`). Each row is matched to a refinery by state + site + company similarity (`refinery_id`, `match_score`). |
| [EIA API v2](https://www.eia.gov/opendata/documentation.php) spot prices, route `petroleum/pri/spt` | `eia_api.py`, `eia_prices.py` | `prices` | WTI, Brent, NYH/USGC/LA gasoline, ULSD, heating oil, USGC jet, Mont Belvieu propane. Stored as published ($/bbl or $/gal); `per_bbl()` and `crack_321()` helpers. Incremental with a 14-day overlap for revisions. |
| EIA API v2 PADD data: `petroleum/pnp/pct` (refinery yields), `petroleum/pnp/wiup` (weekly inputs and utilisation) | `eia_prices.py` | `padd_stats` | For the regional-yield validation and calibration. |
| Equinor, BP, ExxonMobil assay spreadsheets | `assays/` | `assays`, `assay_cuts`, `tbp_curve` | Publisher auto-detected. See below. |

### Units and conventions

* Process-unit capacity: barrels per **calendar** day. EIA publishes most downstream
  units per stream day; we convert with EIA's factor b/cd = 0.95 x b/sd and keep the
  original in `capacity_bpsd`.
* Hydrogen: MMcfd. Sulfur recovery: short tons/day.
* CDU capacity is operable = operating + idle (`cdu_operating_bpcd`, `cdu_idle_bpcd`
  kept separately).
* A refinery without a unit has no row in `refinery_units`; treat it as zero.
* Canonical units: `cdu, vdu, fcc, hydrocracker, coker, reformer, alkylation,
  isomerization, nht, kero_ht, diesel_ht, gasoil_ht, resid_ht, hydrogen, sulfur`.
  Extra units the model may ignore: `fcc_recycle, visbreaker, thermal_other, sda,
  gasoline_ht, other_ht, coke_production, aromatics, asphalt, lubes`.
* Archetype (`topping, hydroskimming, fcc, fcc_coker, hydrocracking`) comes from
  `refinerylens.refinery.archetypes.classify` when available.
* `refinery_id` is a slug of company, site and state, so it is stable across years
  unless EIA renames the owner (refinery sales: see Table 12 of the report).

### Assays

All three publishers lay out one crude per workbook with properties down the rows
and cuts across the columns. The parser:

1. finds the label column and the cut columns (start/end temperature rows, or range
   text such as `65-100`, `C5-65`, `370+`, `Lt. Naphtha C5-165F`);
2. maps property labels to the `assay_cuts` columns by regex, converting deg F, ppm vs
   wt% and kg/m3 vs SG;
3. picks one contiguous partition of cuts from IBP to the residue (publishers also
   list overlapping residues such as 350+ and 370+), so yields sum to ~100%. The sum is
   stored as `assays.yield_closure_wt` for QA;
4. builds a cumulative TBP curve at the cut end points.

`assay_cuts` rows go straight into `refinerylens.crude.io.assay_from_cut_table`.
IBP starts and residue ends are NULL. The C4/C5 boundary is taken as 20 C. `std_cut`
is a nominal label only; the model re-cuts from the TBP curve.

**Licence.** Publishers allow their assays to be used for modelling but not
redistributed. Do not commit raw assay files (`data/raw/` is git-ignored, and test
fixtures are invented numbers generated at test time). Credit the publisher wherever
derived results are shown.

## From ingested data to the model

`refinerylens.ingest.bridge` turns the tables into the core model's objects:

| Function | Returns | Used by |
|---|---|---|
| `refineries_from_db(con, year=None)` | `{refinery_id: Refinery}`, canonical units, missing units = 0, TAN/sulfur ceilings from the archetype template | `model.ranking.value_matrix` |
| `crudes_from_db(con)` | `{name: Assay}` via `crude.io.assay_from_cut_table` | ranking, validation |
| `price_deck_from_db(con, as_of=None, window_days=7)` | `PriceDeck` from EIA spot prices ($/gal x 42); keys without EIA data keep the default value | everything priced |
| `eia_regional_yields(con, months=12)` | `padd, product, yield_pct` | `model.validation.regional_yields` |
| `imports_with_grades(con)` | `grade, refinery_id, quantity_kbbl, ...`: each crude import labelled with the nearest library assay from the same country (API +/-3, S +/-0.5) | `model.validation.imports_hit_rate` |
| `run_model(db_path)` | runs the value matrix on real data, saves it with `model.export.save_matrix`, compares with the previous run | weekly refresh |

```bash
python -m refinerylens.ingest model --max-refineries 30   # value matrix on real data
python -m refinerylens.ingest validate                    # validation inputs
```

## Weekly refresh

`.github/workflows/refresh.yml` runs every Thursday 14:00 UTC (EIA posts weekly spot
prices on Wednesdays) and on demand. It restores the previous run's database artifact,
runs `python -m refinerylens.ingest refresh --model` (ingest, then the value matrix
on real refineries, assays and the EIA price deck), writes a change report to the job summary
(week-on-week price moves, flagged at 5% by default; table counts; unmatched imports;
crude x refinery values that moved by $1/bbl or more since the last run)
and uploads the new database as the `refinerylens-db` artifact (kept 90 days).

Set up once in the GitHub repo:

* Secret `EIA_API_KEY` (prices and PADD steps are skipped without it).
* Optional variable `REFINERYLENS_IMPORTS_SRC`: space-separated EIA-814 file URLs.

One failing source does not stop the others; failures show in the report and in the
`ingest_log` table.

## Caveats

The development sandbox could not reach eia.gov, so the EIA parsers were written
against EIA's documented layouts and tested on hand-made fixtures. The first run on
real files may need a label or column synonym added (`UNIT_RULES` / `_LONG_COLS` in
`eia_capacity.py`, `COLS` in `eia_imports.py`, `PROPS` / `META_LABELS` in
`assays/base.py`). Old `.xls` files need `pip install pandas xlrd`.
