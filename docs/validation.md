# Validation plan

A crude valuation model is only useful if it agrees with what refineries
actually do. RefineryLens is validated with five checks, each with a target
set in advance and published next to the results, pass or fail.

| # | Check | Method | Starting target |
|---|---|---|---|
| 1 | Balances close | Automated tests on every solve: mass, sulfur, hydrogen | Within 0.5% |
| 2 | Regional yields | Sum modelled refineries per PADD; compare gasoline, distillate and jet yields with EIA | Within ±3 percentage points |
| 3 | Real crude choices | Compare each imported grade's top-10 modelled refineries with actual buyers in EIA-814 | Over half of actual buyers in the model's top 10 |
| 4 | Margin trend | Modelled Gulf Coast margin against the 3-2-1 crack over 3+ years | Same direction and turning points |
| 5 | Expert review | Send results to 3 to 5 refinery planners or process engineers | Corrections logged and fixed |

Check 3 is the headline result. "The model predicted who bought these
crudes" is a claim traders take seriously, so it is specified in detail
below.

## 1. Balance closure

Run on every solve, in the test suite and in production:

\[
\varepsilon_{\text{mass}} =
\frac{\left| (m_{\text{crude}} + H + I) - \sum_{\text{outlets}} m \right|}{m_{\text{crude}}}
\le 0.005,
\]

where \(H\) is hydrogen made and \(I\) isobutane bought, and the outlets are
every pool, the regenerator (FCC coke burned) and vented hydrogen. The same
check applies to sulfur (crude sulfur against product, coke and SRU sulfur)
and hydrogen (crude and purchased hydrogen against products and
consumption). The closures are reported with every run, and the test suite
fails if any exceeds the tolerance.

## 2. Regional yields

1. Run every modelled refinery in a PADD at its EIA capacity, on a crude
   slate matching the PADD's reported crude API and sulfur for the period.
2. Sum product volumes across refineries and divide by total crude input.
3. Compare with EIA monthly refinery yields by PADD for motor gasoline,
   distillate and jet.

**Pass:** each of the three yields within ±3 percentage points in every
PADD with enough modelled capacity. Misses point to base yields that need
calibrating, and calibration is done on a separate period from the test.

## 3. Real crude choices (EIA-814)

### Question

For each imported crude grade, does the model rank the refineries that
actually bought it near the top?

### Data preparation

**Step 1. Load imports.** Load monthly EIA-814 company-level records for the
test window into the `imports` table, keeping crude oil records only.

**Step 2. Match processing facilities to refineries.** Each record names a
processing company and facility (`PCOMP_RNAM`, `PCOMP_SNAM`) with state and
PADD. Match these to refineries in the capacity report by normalised company
name, site name and state. Keep a hand-maintained override table for
ambiguous or renamed sites. Records whose facility is a terminal or trader
rather than a refinery are excluded and counted.

**Step 3. Infer grades.** EIA-814 gives origin country, API and sulfur, not
grade names. Assign each record to a grade in the assay library:

- Candidate grades are those from the same origin country.
- Choose the nearest candidate in (API, sulfur) space, with scaled distance
  \[
  d = \sqrt{\left(\frac{\Delta\text{API}}{2}\right)^2 +
            \left(\frac{\Delta S}{0.3\ \text{wt\%}}\right)^2},
  \]
  and accept the match only if \(d \le 1\) (about ±2 °API and ±0.3 wt% S).
- Records with no acceptable match are kept as **unmatched** and reported.
  If they are common, they are candidates for a synthetic assay.

**Step 4. Choose grades to test.** A grade enters the test if, over the
window, it had at least 3 distinct buying refineries and a minimum total
volume. This avoids scoring single-cargo events.

### Model run

For each tested grade \(c\), run it at every modelled refinery using the
price deck for the month before arrival (cargoes are typically bought one
to two months ahead), and rank refineries by value against WTI,
\(\Delta V_{c,r}\). Refineries where the crude is infeasible are ranked last.

### Metrics

Let \(B_c\) be the set of refineries that bought grade \(c\) in the window,
\(T_c^{(10)}\) the model's top 10, and \(q_{c,r}\) the volume bought.

| Metric | Definition | Reads as |
|---|---|---|
| Buyer recall @10 (headline) | \(\lvert B_c \cap T_c^{(10)} \rvert / \lvert B_c \rvert\) | Share of actual buyers in the model's top 10 |
| Volume recall @10 | \(\sum_{r \in B_c \cap T_c^{(10)}} q_{c,r} \,/\, \sum_{r \in B_c} q_{c,r}\) | Share of imported barrels landing at a top-10 refinery |
| Precision @10 | \(\lvert B_c \cap T_c^{(10)} \rvert / 10\) | How many of the model's top 10 bought |
| Mean rank of buyers | Average model rank of refineries in \(B_c\) | Lower is better |

Each metric is averaged across grades, unweighted and volume-weighted.

**Pass:** mean buyer recall @10 above **50%**.

### Baselines

A top-10 hit rate means little without a comparison. The model must beat
each of these simple rules on the same grades:

| Baseline | Rule |
|---|---|
| Random | 10 refineries drawn at random (expected recall = 10 / number of refineries) |
| Capacity | The 10 largest refineries by CDU capacity |
| Port PADD | The 10 largest refineries in the PADD where the grade usually lands |
| Complexity | Refineries ranked by Nelson complexity for heavy grades, inversely for light grades |

The port-PADD baseline is the hard one: geography explains much of who buys
what. A model that only matches it adds little; the claim to make is that
the model beats it, especially for grades that land in more than one PADD.

### Known biases to report

- **Domestic crude is invisible.** A refinery that values a grade highly
  may run domestic crude of similar quality instead. This lowers precision
  more than recall.
- **Contracts and equity crude.** Some imports follow term contracts,
  integrated supply chains (for example, a refinery owned by the producing
  country's national oil company) or logistics, not monthly economics.
- **Freight.** Without freight, the model overstates the appeal of distant
  refineries. Adding the freight module should improve precision.
- **Grade inference errors.** Mis-assigned grades add noise. Results are
  also reported for the subset of records with \(d \le 0.5\).

### Avoiding overfitting

Base yields and shift vectors are calibrated on one period (for example,
calendar years 2022 and 2023) and the imports check is scored on a later,
held-out period (for example, 2024 onward). Any change to the model after
seeing test results is logged, and the test period is rolled forward.

## 4. Margin trend

Run a representative Gulf Coast `fcc_coker` configuration on a fixed crude
slate with monthly EIA prices for at least three years, and compare the
modelled margin with the Gulf Coast 3-2-1 crack spread:

\[
\text{3-2-1 crack} = \frac{2\,P_{\text{gasoline}} + P_{\text{ULSD}}}{3} - P_{\text{WTI}}
\quad [\$/\text{bbl}].
\]

**Pass:** the two series move in the same direction month to month most of
the time and share turning points. Report the correlation of monthly
changes. Levels are not expected to match, because the model margin
includes fuel oil, coke and opex.

## 5. Expert review

Send a short pack (archetype yields, a value matrix and three worked
examples) to three to five refinery planners or process engineers. Log
every correction with the change made and its effect on the checks above.

## Implementation status

The checks live in `src/refinerylens/model/validation.py` and
`model/run.py`. Some parts of the plan above are built and some are still
to do.

| Item | Status |
|---|---|
| Balance closure (mass, sulfur, hydrogen within 0.5%) | Built: `check_balances` runs on every solve and is covered by tests |
| Regional yields against EIA PADD yields (±3 pp) | Built: `regional_yields` takes an EIA yields frame |
| Buyer recall @10 per grade | Built: `imports_hit_rate` reports actual buyers, hits, hit rate and a per-grade pass (> 50%) |
| Facility-to-refinery matching | Ingest layer (`imports.refinery_id`, nullable) |
| Grade inference from country, API and sulfur | To do: `imports_hit_rate` currently expects a `grade` column that already names a library crude |
| Volume recall, precision @10, mean buyer rank | To do |
| Baselines (random, capacity, port PADD, complexity) | To do |
| Margin trend against the 3-2-1 crack | To do |
| Held-out test period | To do once real EIA data is loaded |

With the illustrative data in the repository, the validation numbers mean
nothing. The checks exist so they run as soon as real EIA tables are loaded.

## Reporting

Each release publishes a validation page with the period, the number of
grades and refineries tested, every metric with its baseline, pass or fail
against each target, and the list of known biases. If a gate fails, the
project stays in that phase until it passes.
