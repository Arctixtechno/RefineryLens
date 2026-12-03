# Methodology overview

RefineryLens follows the same structure as an industrial refinery planning
model, cut down to what public data can support. This page maps the pieces
together; each subsequent page gives the equations.

## Scope of version 1

| In scope | Out of scope for v1 |
|---|---|
| US refineries (EIA capacity data) | Europe and Asia refineries |
| Five refinery archetypes, then per-site capacities | Unit-by-unit kinetic models |
| Linear delta-base yields; single crudes and segregated slates | Nonlinear pooling, successive LP (SLP) recursion |
| Free benchmark prices (EIA spot) | Paid crude differentials (Argus, Platts) |
| 2 to 3 binding specs per product pool | Full specification sets |
| Static monthly snapshot | Live outage feeds, scheduling |

## Model chain

```text
assay file ──► pseudo-components ──► standard cuts + properties
                                            │
EIA capacity ──► refinery units + archetype │
                                            ▼
                         delta-base LP (Pyomo + HiGHS)
                     mass, sulfur, hydrogen balances
                     unit capacities, metallurgy limits
                     product blending specs
                                            │
EIA spot prices ──► product price deck ─────┤
                                            ▼
          GPW, netback, value vs WTI Cushing, breakeven, shadow prices
                                            │
                                            ▼
              rankings ── value matrix ── validation vs EIA-814
```

## Modelling conventions

These conventions match the engine. Where the engine is authoritative, the
docs follow it; if the two ever disagree, treat the code as correct and raise
an issue.

| Convention | Value |
|---|---|
| Material balance basis | Mass, tonnes per day (t/d) |
| Capacity basis | Barrels per day (b/d) of feed, converted with each stream's own density; H2 plant in MMcf/d, SRU in short tons/d |
| Crude rate | CDU capacity × utilisation (default 1.0) |
| Prices | US dollars per barrel ($/bbl) of product; per tonne for coke and sulfur |
| Crude valuation basis | $/bbl of crude processed |
| Benchmark crude | WTI Cushing, run at the same refinery |
| Sulfur | wt% (crudes, heavy cuts) or ppm wt (finished fuels) |
| Temperatures | °C (TBP cut points) |
| Density | Specific gravity at 60/60 °F, and API gravity |
| Solver | HiGHS via Pyomo (`appsi_highs`) |
| Price deck | Illustrative USGC-like deck by default (`model/prices.py`); real EIA prices through the ingest layer |
| Balance tolerance | Mass, sulfur and hydrogen close within 0.5% on every solve |

## Why a linear program?

A refinery chooses how to route each intermediate stream (for example, send
VGO to the FCC or the hydrocracker, or blend kerosene into jet or diesel)
subject to unit capacities and product specifications. With fixed stream
qualities, every one of those relationships is linear in the flow variables,
so the problem is an LP. LPs are solved to global optimality quickly, and they
come with **dual values** (shadow prices) that explain *why* a crude is worth
what it is: which unit or specification limits margin, and by how much.

The [Delta-base LP](delta-base-lp.md) page shows why single-crude runs keep
the problem linear, and where that stops being true.
