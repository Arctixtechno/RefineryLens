# RefineryLens

**What is a crude oil worth to each refinery, and so where should every barrel go?**

RefineryLens combines crude assays, refinery configurations and product prices with a
simplified refinery optimisation model (a delta-base linear program solved with HiGHS)
to estimate the netback of any crude at any refinery configuration, rank refineries for
a crude and crudes for a refinery, and show the whole crude x refinery value matrix.

> **Status: working MVP on illustrative data.** Every number the repo produces today
> comes from synthetic assays, fictional refineries and an illustrative price deck, so
> it is *directional only*. Results are model estimates, **not investment or trading
> advice**. See [Data](#data-what-is-real-and-what-is-illustrative).

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate     # Python 3.12+
pip install -e ".[dev]"
pytest                                                # ~140 tests, ~10 s
streamlit run app/streamlit_app.py                    # the demo
```

Command line:

```bash
python -m refinerylens list                         # crudes and refineries
python -m refinerylens run Mars ill_tx_coking_a     # one crude at one refinery
python -m refinerylens homes WCS                    # best homes for a crude
python -m refinerylens crudes ill_pa_fcc_j          # best crudes for a refinery
python -m refinerylens matrix --archetypes --db refinerylens.duckdb
python -m refinerylens scenario ulsd 5              # diesel +$5/bbl: who gains?
python -m refinerylens outage ill_tx_coking_a coker # coker offline: who loses?
python -m refinerylens report --out weekly.md       # weekly note draft (demo shock)
```

Python:

```python
from refinerylens.crude.library import load_crudes
from refinerylens.refinery.library import load_refineries
from refinerylens.model.run import run_crude
from refinerylens.model.ranking import best_homes, value_matrix

crudes, refs = load_crudes(), load_refineries()
r = run_crude(crudes["Maya"], refs["ill_tx_coking_a"])
r.netback_usd_bbl, r.products, r.units, r.binding, r.reasons
best_homes("WCS")  # polars DataFrame, ranked
```

## What works

| Feature (spec stage) | Where | Status |
|---|---|---|
| Assay schema: TBP pseudo-components, standard cuts, properties per cut | `crude/assay.py` | done |
| Re-cut at any cut point (TBP interpolation) | `Assay.cut`, `Assay.recut` | done |
| Crude blending by volume or weight, blending indices (pour, RVP, viscosity) | `crude/blend.py` | done |
| Build assays from publisher cut tables (PCHIP TBP, exact cut properties) | `crude/io.py` | done |
| Synthetic assays from API + sulfur (correlation, or regression on library) | `crude/synthetic.py` | done |
| 5 refinery archetypes + rule to classify real EIA refineries | `refinery/archetypes.py` | done |
| Delta-base unit models (NHT, reformer, isom, KHT, DHT, FCC, HCK, coker, alky, H2 plant, SRU) | `refinery/units.py` | done |
| LP: capacities, FCC/HCK feed limits, H2 balance, SRU limit, product specs | `model/lp.py` | done |
| Crude x refinery run: slate, netback, GPW, binding constraints, reasons (MVP) | `model/run.py` | done |
| Best homes / best crudes / value matrix (MVP) | `model/ranking.py` | done |
| Streamlit demo (MVP) | `app/streamlit_app.py` | done |
| Price scenarios, unit outages, shadow-price explorer, new-grade estimator (V1) | `model/scenarios.py` | done |
| Multi-crude slate optimiser and breakeven prices vs a current slate | `model/slate.py` | done |
| Auto-drafted weekly report from value-matrix changes (V2) | `model/report.py` | done |
| Results store in DuckDB with run-to-run change flags (V1 weekly refresh) | `model/export.py` | done |
| Validation checks: PADD yields vs EIA, imports hit rate (ready for real data) | `model/validation.py` | done |
| Mass / sulfur / hydrogen balance closure tested on every crude x archetype | `tests/test_model.py` | done |

Work in parallel pull requests (not yet merged into `main`): real-data ingest for EIA
capacity, imports, prices and Equinor/BP/ExxonMobil assays plus CI and the weekly
refresh workflow (#4); a FastAPI REST API (#3); methodology docs (#2); a freight
module (#1). The engine on `main` already exposes the hooks they use
(`assay_from_cut_table`, `classify`, `run_crude(..., freight_usd_per_bbl=...)`,
`freight=` on the ranking functions).

## How the model works

**Crude characterisation.** An assay is held as ~75 narrow TBP slices
("pseudo-components"), each with volume, SG, sulfur, nitrogen, TAN, Ni+V, CCR, RON,
N+2A and viscosity. Any cut is the sum of the slices in its range (slices straddling a
cut point are split by linear TBP interpolation), and a blend is the volume-weighted
sum of slices on a common grid, so re-cutting and blending are exact. SG/RON blend by
volume; sulfur, nitrogen, TAN, metals and CCR by mass; viscosity through the Refutas
VBN. Cetane index uses ASTM D976; smoke, freeze and cloud point use approximate
correlations in mid-boiling point and Watson K.

Standard cuts (TBP, degC): LPG <20, light naphtha 20-80, heavy naphtha 80-165,
kerosene 165-235, diesel 235-325, atmospheric gasoil 325-370, VGO 370-565,
vacuum residue 565+.

**Refinery representation.** Each unit has a base yield vector plus shift vectors in
feed quality (FCC conversion falls with CCR and metals and rises with Watson K; coker
coke = 1.6 x CCR, Gary & Handwerk; reformate and hydrogen yield rise with N+2A;
hydrotreater hydrogen use rises with sulfur and aromaticity). Because a run fixes the
crude, every stream's quality is known before the LP is built, so the shifted yields
are constants and products are kept segregated by feed. The LP is therefore linear
with no pooling. Every unit closes its own mass and sulfur balance by construction.

**Optimisation.** Pyomo + HiGHS maximise product revenue minus variable opex, natural
gas for the hydrogen plant and purchased isobutane, with the crude rate fixed at CDU
capacity. Constraints: unit capacities (b/d), FCC and hydrocracker feed CCR/metals
limits, hydrogen balance, sulfur recovery capacity (all H2S must be recovered), and
product specs: gasoline RON >= 91.5, RVP <= 9 psi, S <= 10 ppm; jet S, smoke >= 20 mm,
freeze <= -40 C; ULSD S <= 15 ppm, cetane index >= 40, cloud <= -5 C; VLSFO/HSFO
sulfur and viscosity. Metallurgy limits (TAN ceiling, design sulfur ceiling) exclude a
crude from a refinery before solving.

**Economics.** Netback (USD/bbl) = (product revenue - variable cost) / crude barrels
- freight. A crude's value at a refinery is its netback minus the netback of the
benchmark (WTI Cushing) at the same refinery: its breakeven differential to WTI.
Shadow prices give the value of one more b/d of each unit's capacity.

## Data: what is real and what is illustrative

This sandbox could not reach eia.gov or the assay publishers, so `main` ships with
clearly labelled stand-ins:

| Data | In the repo today | To replace it |
|---|---|---|
| Crude assays | 16 crudes. Whole-crude API/sulfur/TAN are rough public typical values; **all cut data is synthetic** (`crude/library.py`) | Parse Equinor/BP/ExxonMobil/TotalEnergies files (ingest PR #4) and call `crude.io.assay_from_cut_table`. Don't redistribute raw publisher files. |
| Refineries | 13 **fictional** plants built from archetypes, plus one 100 kb/d plant per archetype (`refinery/library.py`) | EIA Refinery Capacity Report (ingest PR #4) mapped with `refinery.archetypes.classify` |
| Prices | Illustrative round-number deck near recent USGC levels (`model/prices.py`) | EIA spot prices via the free EIA API key (ingest PR #4), `PriceDeck.from_mapping` |
| Uganda Lake Albert | Fully estimated waxy grade (API 32, S 0.15%, pour 40 C); no public assay | Swap in the assay when published |

## Known limitations and calibration to-dos

* Unit yields and shift vectors are textbook values, not calibrated. Next step:
  calibrate against EIA PADD yields with `model/validation.regional_yields`.
* Low-sulfur heavy crudes (Tupi, the Uganda estimate) look strong at simple plants
  because their residue sells as VLSFO at the illustrative price; check against real
  VLSFO/HSFO spreads.
* The slate optimiser is linear, so with free rates it picks corner solutions (one
  cheap crude fills the plant). Set realistic min/max rates per crude.
* Product sulfur in FCC gasoline assumes a post-treater; no explicit FCC pretreater,
  resid hydrotreater, visbreaker, solvent deasphalting, lubes or asphalt units.
* Single gasoline grade (regular); no premium/CARBOB split, no seasonal RVP.
* Delta-base shifts are linear and fixed per stream; successive LP for pooling is a
  later phase, as in the spec.

## Next steps

1. Merge the ingest PR and run the engine on real EIA capacity and assay data.
2. Calibrate yields to EIA PADD data (target within +/-3 pp) and run the imports check
   (target: over half of actual buyers in the model's top 10).
3. Premium/CARBOB gasoline grades and seasonal RVP; logistics limits for slates.
4. Wire the weekly refresh to `model/export.save_matrix` and `compare_runs` for change
   flags; publish the weekly "where the barrels should go" note.

## Repository layout

```
src/refinerylens/
  crude/      assay.py, io.py, blend.py, synthetic.py, correlations.py, library.py
  refinery/   config.py, archetypes.py, units.py, streams.py, library.py
  model/      lp.py, run.py, pools.py, prices.py, ranking.py, scenarios.py,
              slate.py, validation.py, export.py
  __main__.py command line
app/          streamlit_app.py
tests/        test_crude.py, test_model.py, test_slate.py, test_validation_export.py
```

## Disclaimer

RefineryLens produces directional model estimates for research and education. It
does not match commercial planning software, is not calibrated on proprietary data,
and is **not investment, trading or financial advice**. Do not trade on it.
