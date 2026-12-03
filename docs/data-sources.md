# Data sources and licences

Every source used in version 1 is free to access. Free does not always mean
free to republish, so each source below lists what it is used for, its
known limitations and its licence position.

!!! warning "Illustrative data in the repository"
    The crude library, refinery set and price deck shipped in the
    repository today are **illustrative**: hand-built to be realistic in
    shape, but not taken from any publisher. They let the engine, tests and
    demo run anywhere. The ingest code loads the real files listed below on
    a machine with internet access. Results shown from illustrative data
    must say so.

## Summary

| Source | What it gives | Used for | Licence position |
|---|---|---|---|
| EIA Refinery Capacity Report | Every US refinery's CDU and downstream unit capacities | Refinery configurations and archetypes | US government work, public domain; cite EIA |
| EIA Company Level Imports (Form EIA-814) | Monthly crude imports by importer, origin, port and processing facility | Validation of predicted buyers | Public domain; cite EIA |
| EIA PADD refinery data (weekly and monthly) | Refinery inputs, utilisation, product yields by region | Calibrating yields | Public domain; cite EIA |
| EIA spot prices and API | Daily WTI, Brent, Gulf Coast and NY Harbor products | Price deck | Public domain; cite EIA |
| Equinor crude assays | Full assays (xlsx) | Crude library | "For guidance only"; check site terms; do not republish raw files |
| bp crude assays | Full assays (xls) | Crude library | "Informational only", no warranty; see legal notice; do not republish raw files |
| ExxonMobil crude assays | Assays (pdf, some xlsx) | Crude library | See site terms; do not republish raw files |
| TotalEnergies crude assays | Assays (xlsx, pdf) | Crude library | Copyright; own or employer's use only; no redistribution or sale of the data or derived data; credit "Source TotalEnergies" |
| EPA rules, ASTM D4814 / D975 / D1655 summaries | Fuel specifications | Blending constraints | Regulations are public; ASTM standards are copyrighted, so only cite limits, never reproduce the standards |

## US Energy Information Administration (EIA)

EIA publications are US government works and are not subject to copyright.
EIA asks users to acknowledge the source with the publication date, for
example "Source: U.S. Energy Information Administration (Sep 2026)". Some
third-party content and photographs on EIA's site are excluded
([EIA copyrights and reuse](https://www.eia.gov/about/copyrights_reuse.php)).

### Refinery Capacity Report (annual)

[eia.gov/petroleum/refinerycapacity](https://www.eia.gov/petroleum/refinerycapacity/)

- Atmospheric distillation capacity (b/cd and b/sd) and downstream charge
  capacities: vacuum distillation, catalytic cracking (fresh feed),
  hydrocracking, delayed and fluid coking, catalytic reforming,
  alkylation, isomerisation, desulfurisation by feed type, hydrogen
  (MMcf/d) and sulfur (short or long tons per day).
- **Caveats:** capacities only, with no yields or operating data; published
  once a year as of 1 January; capacity is nameplate, not achievable rate;
  ownership changes and closures lag.
- **Maps to:** the `refineries` and `refinery_units` tables, one row per
  refinery and unit, with canonical unit names (see
  [Unit yields](methodology/unit-yields.md)).

### Company Level Imports, Form EIA-814 (monthly)

[eia.gov/petroleum/imports/companylevel](https://www.eia.gov/petroleum/imports/companylevel)

Each record is one import line reported by the importer of record. Fields
include report period, importing company, product, port of entry (city,
state, PADD), country of origin, quantity (thousand barrels), sulfur (%),
API gravity, and the processing company and facility with its state and
PADD ([EIA file notes](https://www.eia.gov/petroleum/imports/companylevel/cli_note.php)).

- **Caveats:**
    - Imports only. Domestic crude (Permian, Bakken, Gulf of Mexico) does
      not appear, so refineries running mostly domestic crude are invisible.
    - Grades are not named. A record gives origin country, API and sulfur;
      grades must be inferred (see [Validation plan](validation.md)).
    - Some imports are not correctly reported on EIA-814. EIA estimates
      them for aggregate statistics but does not add them to this file, so
      PADD totals from the file do not match EIA's aggregate imports.
    - Published with a lag of a couple of months.
    - The processing facility is not always a refinery; it can be a
      terminal or trading company.
- **Maps to:** the `imports` table, with a nullable `refinery_id` once the
  processing facility has been matched to a refinery.

### PADD-level refinery data (weekly and monthly)

- Gross inputs, utilisation, crude quality (API and sulfur of crude input)
  and refinery yields by PADD.
- **Caveats:** regional only, never per refinery.
- **Used for:** the regional yield check and for calibrating base yields.

### Spot prices and the EIA API

[eia.gov/opendata](https://www.eia.gov/opendata/) (free API key)

- Daily spot prices for WTI Cushing, Brent, and products at the Gulf Coast
  and New York Harbor: conventional and RBOB gasoline, ULSD, jet fuel,
  propane, and (monthly) residual fuel oil.
- **Caveats:** very few crude grades and no crude differentials. Coke,
  sulfur, isobutane and natural gas prices come from separate series or
  are user inputs.
- **Maps to:** the `prices` table (`date`, `series_id`, `product`,
  `location`, `value`, `unit`).

## Crude assay publishers

Assays are the single most important input and the most restricted. The
rule for RefineryLens is:

1. **Model with assays; do not republish them.** Raw assay files are never
   committed to the repository or served by the app or API. They are
   downloaded by the user to a local directory that git ignores.
2. **Publish only derived results** (netbacks, rankings, value matrix), and
   credit the source of each assay used.
3. **Read each publisher's terms before use**, and again before any
   commercial use. Terms can change.

| Publisher | What the site says | Practical consequence |
|---|---|---|
| [Equinor](https://www.equinor.com/energy/crude-oil-assays) | Assays are "for guidance only"; Equinor accepts no liability for losses or errors; general site terms apply | Use for modelling; credit Equinor; don't redistribute files |
| [bp](https://www.bp.com/en/global/bp-trading-and-shipping/documents-and-downloads/technical-downloads/crudes-assays.html) | "Provided for informational purposes only"; no warranty of accuracy; not an offer or advice; legal notice applies | Use for modelling; credit bp; don't redistribute files |
| [ExxonMobil](https://corporate.exxonmobil.com/crude-oils/crude-trading) | Assay library with site-wide terms | Use for modelling; credit ExxonMobil; don't redistribute files |
| [TotalEnergies](https://trading.totalenergies.com/en/business-customers/oil/crude-assays/) | Data is copyright; use limited to own or employer's needs; **no redistribution or sale, direct or derived, for commercial gain**; credit "Source TotalEnergies" | Fine for personal research. **Exclude TotalEnergies assays from any paid tier, API or data licence** unless written permission is obtained |

!!! danger "Commercial use"
    The paid tier, bespoke studies and data licence in the roadmap are
    commercial uses. Before launching any of them, review each publisher's
    terms (ideally with legal advice) and remove any assay whose terms
    forbid derived commercial use. TotalEnergies' terms explicitly forbid
    selling derived data.

### Assay quality caveats

- Assays are snapshots. Crude quality drifts as fields age and blends
  change; check the assay date (`ref_date`).
- Publishers use different cut points and report different properties.
  The pseudo-component approach re-cuts every assay onto the standard cuts,
  but properties a publisher does not report must be estimated and are
  flagged.
- Blended grades (for example WCS, Mars) vary month to month.

## Product specifications

Fuel specifications are simplified from public EPA rules (Tier 3 gasoline
sulfur, ULSD, RVP) and from published summaries of ASTM D4814 (gasoline),
D975 (diesel) and D1655 (jet). ASTM standards are copyrighted documents; the
model uses only the numerical limits, which are widely published, and does
not reproduce the standards.

## Attribution text

Suggested footer for any published chart or note:

> Source: RefineryLens model estimates (directional, not investment
> advice). Refinery capacities and imports: U.S. Energy Information
> Administration. Prices: EIA. Crude assays: [publishers used]. All
> results are model outputs, not observed data.
