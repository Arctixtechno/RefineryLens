# Refinery archetypes

Before modelling each refinery individually, RefineryLens maps every US
refinery to one of five configurations. Archetypes keep the first value
matrix readable, make results easy to explain, and give a sanity check for
site-level runs: a site should behave roughly like its archetype.

| Archetype (`archetype`) | Units beyond CDU | Typical Nelson complexity | Natural crude diet |
|---|---|---|---|
| `topping` | None (maybe a distillate hydrotreater) | ≈ 1 – 2 | Light sweet, condensate |
| `hydroskimming` | NHT, reformer, distillate hydrotreaters | ≈ 2 – 4 | Light sweet |
| `fcc` | VDU, FCC, alkylation, reformer, hydrotreaters | ≈ 7 – 10 | Light and medium, sweet to moderately sour |
| `fcc_coker` | `fcc` plus delayed coker, larger SRU and H2 | ≈ 10 – 14 | Heavy sour, high-residue |
| `hydrocracking` | VDU, hydrocracker (often with FCC), H2 plant | ≈ 9 – 13 | Medium sour; distillate-oriented |

## Typical yields

The table gives **indicative** product yields as volume % of crude for each
archetype running a crude it suits, drawn from standard refining texts and
the shape of EIA regional yield data. They are a reasonableness check for
model output, not inputs to the LP. The LP's yields come from the unit
models and the crude.

| Product (vol% of crude) | `topping` | `hydroskimming` | `fcc` | `fcc_coker` | `hydrocracking` |
|---|---|---|---|---|---|
| LPG | 1 – 2 | 2 – 4 | 3 – 5 | 3 – 5 | 3 – 5 |
| Gasoline / naphtha | 20 – 30 (naphtha) | 20 – 28 | 45 – 52 | 45 – 52 | 35 – 45 |
| Jet / kerosene | 8 – 12 | 8 – 12 | 7 – 11 | 7 – 11 | 12 – 18 |
| Diesel / distillate | 20 – 28 | 20 – 28 | 25 – 30 | 28 – 34 | 32 – 40 |
| Fuel oil / residue | 35 – 45 | 30 – 40 | 6 – 12 | 0 – 3 | 3 – 8 |
| Petroleum coke | – | – | – | 4 – 8 | 0 – 4 |
| **Processing gain** | ≈ 0 | ≈ −1 to 0 | ≈ +4 to +6 | ≈ +6 to +8 | ≈ +8 to +12 |

For reference, in September 2026 the US refining system as a whole
yielded 44.8% finished motor gasoline, 30.7% distillate, 11.3% jet, 2.0%
residual fuel oil, 4.5% petroleum coke and 2.9% LPG, with a processing
gain of 5.3%
([EIA, U.S. Refinery Yield](https://www.eia.gov/dnav/pet/pet_pnp_pct_dc_nus_pct_m.htm)).
EIA reports yields as a share of crude and net unfinished oil input, and
shows processing gain as a negative number.
Most US crude runs go through `fcc` and `fcc_coker` plants, which is why the
US system makes so little fuel oil.

## What each archetype values

**`topping`.** Only distils. Value comes almost entirely from the
straight-run yield of light products, and residue is sold at a discount. It
prefers the lightest, sweetest crudes and condensates. Heavy crudes are
heavily penalised.

**`hydroskimming`.** Adds octane (reformer) and desulfurisation but no
conversion. It can make on-spec gasoline, jet and ULSD from straight-run
cuts but still sells all residue as fuel oil. Value tracks naphtha and
distillate yield, and the reformer's hydrogen supports the hydrotreaters.

**`fcc`.** Vacuum distillation and catalytic cracking turn VGO into
gasoline and LPG olefins (then alkylate). Value rises with VGO yield and
quality (low CCR, low metals). Vacuum residue remains a weakness: it goes to
fuel oil or asphalt.

**`fcc_coker`.** The coker destroys vacuum residue, so the residue penalty
largely disappears. These plants can buy heavy, sour, discounted crudes
(Canadian heavy, Maya-type grades) and are the natural home for them. They
need large sulfur recovery and hydrotreating capacity, and coke is a
low-value by-product.

**`hydrocracking`.** Hydrogen-based conversion gives high yields of
excellent jet and diesel with large volume gain. These plants value VGO
for distillate, and their margin is sensitive to the diesel crack and the
price of natural gas (hydrogen).

## Classification rules

Archetypes are assigned from EIA unit capacities expressed as a fraction of
CDU capacity. The rules are applied in order, and the first match wins.

| Order | Condition | Archetype |
|---|---|---|
| 1 | coker > 0 and (fcc > 0 or hydrocracker > 0) | `fcc_coker` |
| 2 | hydrocracker ≥ fcc and hydrocracker > 0 | `hydrocracking` |
| 3 | fcc > 0 | `fcc` |
| 4 | reformer > 0 | `hydroskimming` |
| 5 | otherwise | `topping` |

Edge cases to watch:

- **Coker without FCC or hydrocracker.** Rare; treated as `fcc_coker` for
  residue handling, but flagged for review.
- **Small conversion units.** A unit below a few percent of CDU capacity
  (for example a small hydrocracker used as a pretreater) should not change
  the archetype. A minimum ratio threshold is applied; the engine's
  archetype module holds the value.
- **Asphalt plants.** Refineries that sell vacuum residue as asphalt look
  like `hydroskimming` or `topping` here but earn more from residue than the
  model assumes.
- **Specialty and lube refineries.** Out of scope for v1 valuation; they
  are tagged but not ranked.

!!! note
    The engine's archetype module is authoritative for these rules and
    thresholds. If it changes, this page should be updated to match.

## From archetypes to sites

Once archetype results pass the validation gates, each site is modelled
with its own capacities. Two refineries with the same archetype can still
value a crude differently because of the relative size of their units: an
`fcc_coker` site whose coker is small relative to its CDU will run out of
residue capacity on a heavy crude sooner, which shows up as a high coker
shadow price and a lower value for that crude.
