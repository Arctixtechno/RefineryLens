# RefineryLens

RefineryLens estimates what a crude oil is worth to each US refinery, and so
where each barrel is most valuable. It combines free public data (unit-by-unit
refinery capacities from the EIA, published crude assays and spot product
prices) with a simplified refinery linear program built on the **delta-base**
method that refinery planners use in commercial tools.

The core question:

> If refinery *r* ran crude *c* this month, what products would it make, and
> what would that crude be worth there, relative to a benchmark?

Asked across every crude and every refinery, the answers form a **value
matrix**: who should value which grade most, why differentials move, and where
new grades are likely to find a home.

!!! warning "Directional, not exact"
    RefineryLens is a simplified planning model. Results are **directional**
    estimates for analysis and education. They are not a substitute for a
    refinery's own planning model, and they are **not investment or trading
    advice**. All data shipped in the repository today is **illustrative**;
    see [Data sources](data-sources.md) and
    [Limitations](reference/limitations.md).

## How it works, in four steps

1. **[Crude characterisation](methodology/crude-characterisation.md).** Each
   assay is turned into a set of TBP pseudo-components, from which any cut,
   blend or property can be computed.
2. **[Refinery representation](methodology/unit-yields.md).** Each refinery is
   a network of process units with capacities from the EIA Refinery Capacity
   Report. Unit yields follow a base vector plus shift vectors that respond to
   feed quality.
3. **[Product blending](methodology/blending.md).** Intermediate streams are
   blended into saleable products subject to the specifications that bind
   (sulfur, octane, RVP, cetane, cold properties).
4. **[Optimisation and economics](methodology/economics.md).** A linear
   program, solved with HiGHS, maximises margin. Outputs are gross product
   worth, netback, value against a benchmark crude, breakeven price and shadow
   prices on unit capacity.

The LP itself is described in [Delta-base LP](methodology/delta-base-lp.md).

## What the model produces

| Output | Meaning |
|---|---|
| Crude × refinery run | Yields, product slate, netback and binding constraints for one crude at one refinery |
| Best homes for a crude | Refineries ranked by the crude's value against the benchmark |
| Best crudes for a refinery | Crudes ranked by value at one refinery |
| Value matrix | Every crude against every refinery archetype |
| Shadow prices | Marginal value of one more barrel per day of each unit's capacity |

## Building these docs

```bash
pip install -r docs/requirements.txt
mkdocs serve      # live preview at http://127.0.0.1:8000
mkdocs build      # static site in site/
```
