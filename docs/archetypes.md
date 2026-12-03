# Refinery archetypes

Before modelling each refinery individually, RefineryLens maps every US
refinery to one of five configurations (`src/refinerylens/refinery/archetypes.py`).
Archetypes keep the first value matrix readable, make results easy to
explain, and give a sanity check for site-level runs, since a site should
behave roughly like its archetype.

| Archetype (`archetype`) | What it has | Typical Nelson complexity | Natural crude diet |
|---|---|---|---|
| `topping` | Crude distillation only; sells straight-run cuts. Condensate splitters belong here | ≈ 1 – 2 | Light sweet, condensate |
| `hydroskimming` | Distillation plus naphtha reforming and distillate hydrotreating; no conversion of the heavy end | ≈ 2 – 4 | Light sweet |
| `fcc` | VGO is cracked in an FCC; residue is sold as fuel oil | ≈ 7 – 10 | Light to medium, sweet to moderately sour |
| `fcc_coker` | FCC plus delayed coker: vacuum residue is destroyed, so heavy sour crude is welcome | ≈ 10 – 14 | Heavy sour, high residue |
| `hydrocracking` | Hydrocracker (with coker) makes jet and ULSD from gasoil; a distillate-heavy slate | ≈ 9 – 13 | Medium sour; distillate-oriented |

## Template configurations

Each archetype is a template of unit capacities, expressed as fractions of
CDU capacity. Hydrogen plant capacity is in MMcf/d, and sulfur recovery in
short tons per day, per 100,000 b/d of crude. The value matrix uses one
100,000 b/d refinery per archetype.

| Unit | `topping` | `hydroskimming` | `fcc` | `fcc_coker` | `hydrocracking` |
|---|---|---|---|---|---|
| `cdu` | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| `vdu` | – | – | 0.45 | 0.62 | 0.50 |
| `nht` | – | 0.22 | 0.28 | 0.30 | 0.30 |
| `reformer` | – | 0.18 | 0.20 | 0.20 | 0.22 |
| `isomerization` | – | 0.04 | 0.05 | 0.05 | 0.05 |
| `kero_ht` | – | 0.10 | 0.10 | 0.12 | 0.10 |
| `diesel_ht` | – | 0.25 | 0.32 | 0.38 | 0.25 |
| `fcc` | – | – | 0.33 | 0.32 | – |
| `hydrocracker` | – | – | – | – | 0.30 |
| `coker` | – | – | – | 0.28 | 0.18 |
| `alkylation` (product) | – | – | 0.07 | 0.07 | – |
| `hydrogen` (MMcf/d per 100 kb/d) | – | – | 15 | 60 | 120 |
| `sulfur` (st/d per 100 kb/d) | – | 40 | 250 | 700 | 550 |
| **Crude TAN limit** (mg KOH/g) | 0.5 | 0.5 | 0.6 | 1.0 | 1.0 |
| **Crude sulfur limit** (wt%) | 1.0 | 1.2 | 2.0 | 3.8 | 3.0 |

The TAN limit stands for crude unit metallurgy. The sulfur limit stands for
the design sourness of the whole plant (hydrotreating, sulfur recovery and
amine systems). A crude above either limit is reported as **infeasible** at
that refinery, with the reason, and is ranked last.

## Model yields on WTI Cushing

The table shows what the engine produces for each archetype running WTI
Cushing (40.0 °API, 0.40 wt% S) on the illustrative price deck, in **wt%
of crude**. These come from the code as it stands, before calibration.
Rerun them after any change to the unit models.

| Product (wt% of crude) | `topping` | `hydroskimming` | `fcc` | `fcc_coker` | `hydrocracking` |
|---|---|---|---|---|---|
| LPG | 3.2 | 4.5 | 5.9 | 7.0 | 6.9 |
| Gasoline | – | 16.6 | 34.7 | 40.9 | 24.0 |
| Naphtha (sold) | 21.1 | 1.8 | – | – | 2.3 |
| Jet | 12.0 | – | – | – | 3.0 |
| ULSD | – | 34.1 | 34.0 | 43.8 | 49.4 |
| High-sulfur gasoil | 22.6 | – | – | – | 2.0 |
| VGO (sold) | – | – | – | – | 6.0 |
| HSFO | 41.2 | 41.2 | 23.9 | 2.7 | – |
| Petroleum coke | – | – | – | 2.7 | 2.7 |
| Fuel gas, FCC coke, sulfur | – | 1.5 | 3.8 | 5.9 | 4.0 |
| **Netback** ($/bbl) | 66.9 | 71.2 | 75.8 | 79.4 | 79.4 |

Totals can exceed 100% because hydrogen and purchased isobutane add mass.
Two results are on the calibration list:

- The model sends kerosene to ULSD rather than jet whenever ULSD pays
  more, which it does on the illustrative deck (ULSD $92, jet $88). That is
  why jet output is small.
- On WTI, `fcc_coker` makes more ULSD than gasoline. The US system as a
  whole leans the other way (see below), so FCC and diesel routing
  coefficients will need tuning against EIA PADD yields.

On heavier and sourer crudes, the sulfur limits do their job. Arab Medium
(30.5 °API, 2.55 wt% S) is feasible only at `fcc_coker` and
`hydrocracking`. Maya (21.5 °API, 3.40 wt% S) is feasible only at
`fcc_coker`.

## Typical industry yields

For comparison, these are **indicative** volume yields from standard
refining texts for each configuration running a crude that suits it. They
are a reasonableness check, not model inputs.

| Product (vol% of crude) | `topping` | `hydroskimming` | `fcc` | `fcc_coker` | `hydrocracking` |
|---|---|---|---|---|---|
| LPG | 1 – 2 | 2 – 4 | 3 – 5 | 3 – 5 | 3 – 5 |
| Gasoline / naphtha | 20 – 30 (naphtha) | 20 – 28 | 45 – 52 | 45 – 52 | 35 – 45 |
| Jet / kerosene | 8 – 12 | 8 – 12 | 7 – 11 | 7 – 11 | 12 – 18 |
| Diesel / distillate | 20 – 28 | 20 – 28 | 25 – 30 | 28 – 34 | 32 – 40 |
| Fuel oil / residue | 35 – 45 | 30 – 40 | 6 – 12 | 0 – 3 | 3 – 8 |
| Petroleum coke | – | – | – | 4 – 8 | 0 – 4 |
| **Processing gain** | ≈ 0 | ≈ −1 to 0 | ≈ +4 to +6 | ≈ +6 to +8 | ≈ +8 to +12 |

In September 2026 the US refining system as a whole yielded 44.8% finished
motor gasoline, 30.7% distillate, 11.3% jet, 2.0% residual fuel oil, 4.5%
petroleum coke and 2.9% LPG, with a processing gain of 5.3%
([EIA, U.S. Refinery Yield](https://www.eia.gov/dnav/pet/pet_pnp_pct_dc_nus_pct_m.htm)).
EIA reports yields as a share of crude and net unfinished oil input, and
shows processing gain as a negative number. Most US crude runs go through
`fcc` and `fcc_coker` plants, which is why the US system makes so little
fuel oil.

## What each archetype values

**`topping`.** Only distils. Value comes almost entirely from the
straight-run yield of light products, and residue is sold at a discount. It
prefers the lightest, sweetest crudes and condensates, and heavy crudes are
heavily penalised.

**`hydroskimming`.** Adds octane (reformer) and desulfurisation, but no
conversion. It can make on-spec gasoline, jet and ULSD from straight-run
cuts, but still sells all residue as fuel oil. Value tracks naphtha and
distillate yield, and the reformer's hydrogen supports the hydrotreaters.

**`fcc`.** Vacuum distillation and catalytic cracking turn VGO into
gasoline and LPG olefins, and then alkylate. Value rises with VGO yield and
quality: paraffinic, low CCR and low metals, within the FCC feed limits of
CCR ≤ 2.5 wt% and Ni+V ≤ 10 ppm. Vacuum residue is still a weakness, since
it goes to fuel oil.

**`fcc_coker`.** The coker destroys vacuum residue, so the residue penalty
largely disappears. These plants can buy heavy, sour, discounted crudes
(Canadian heavy, Maya-type grades) and are the natural home for them. They
need large sulfur recovery and hydrotreating capacity, and coke is a
low-value by-product.

**`hydrocracking`.** Hydrogen-based conversion gives high yields of
excellent jet and diesel, with large volume gain. These plants value VGO
for distillate, and their margin is sensitive to the diesel crack and to
the natural gas price (through hydrogen).

## Classification rules

A real refinery is mapped to an archetype from its EIA unit capacities as
fractions of CDU capacity. The rules are applied in order, and the first
match wins (`classify()`):

| Order | Condition (fractions of CDU) | Archetype |
|---|---|---|
| 1 | hydrocracker > 0.05 and hydrocracker ≥ fcc | `hydrocracking` |
| 2 | coker > 0.03 and fcc > 0.05 | `fcc_coker` |
| 3 | fcc > 0.05 | `fcc` |
| 4 | coker > 0.03 or hydrocracker > 0.05 | `fcc_coker` |
| 5 | reformer > 0.03 | `hydroskimming` |
| 6 | otherwise | `topping` |

The thresholds keep small units from changing the archetype. For example,
a hydrocracker of 2% of CDU used as a pretreater does not count. Rule 4
catches conversion plants that have a coker but no FCC.

Edge cases to watch:

- **Asphalt plants.** Refineries that sell vacuum residue as asphalt look
  like `hydroskimming` or `topping` here, but earn more from residue than
  the model assumes.
- **Specialty and lube refineries** do not fit any archetype well and
  should be reviewed by hand.
- **Plants with both an FCC and a hydrocracker** are classed by whichever
  is bigger. A plant classed as `hydrocracking` may also have an FCC (and
  vice versa) once it is modelled at site level.

## From archetypes to sites

Once archetype results pass the validation gates, each site is modelled
with its own capacities. Two refineries with the same archetype can still
value a crude differently because of the relative size of their units. An
`fcc_coker` site whose coker is small relative to its CDU will run out of
residue capacity sooner on a heavy crude. That shows up as a high coker
shadow price and a lower value for that crude.
