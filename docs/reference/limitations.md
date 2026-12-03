# Limitations and disclaimer

!!! danger "Not investment advice"
    RefineryLens produces model estimates for research and education. Nothing
    in the model, the app, the API or these docs is a recommendation to buy,
    sell or trade any commodity, security or derivative. Do not rely on it
    for trading decisions.

## Directional, not exact

RefineryLens is a simplified planning model. It does not match a
refinery's own planning model, and it does not claim to match commercial
tools such as AspenTech PIMS. Results should be read as **relative** and
**directional**: which refineries value a crude more, and roughly by how
much, under stated assumptions.

## Known simplifications

| Area | Simplification | Likely effect |
|---|---|---|
| Data | Repository data is illustrative until real files are ingested | Absolute numbers are not meaningful on illustrative data |
| Yields | Linear base + shift vectors with literature coefficients, not calibrated per site | Errors of several percent on unit yields |
| Valuation | Full-run single-crude valuation, not marginal on a realistic slate | Overstates the effect of extreme crudes |
| Pooling | No recursion; qualities fixed per run | Exact for single crudes; approximate for blends of crudes |
| Blending | Linear octane; approximate cold-flow indices; 2 to 3 specs per pool | Mis-estimates value of octane and cold properties |
| Prices | Public benchmark prices; no paid crude differentials | Values shown relative to WTI, not as absolute crude prices |
| Freight | Off by default | Overstates appeal of distant refineries |
| Capacities | Nameplate EIA capacity, annual; no outages | Ignores turnarounds and real operating limits |
| Logistics | No pipeline, dock or tankage limits | Some "best homes" cannot physically receive the crude |
| Contracts | Economics only | Term contracts and equity crude are not modelled |
| Scope | US refineries only | – |

## Uncertainty

Synthetic assays (estimated from API and sulfur) carry more uncertainty
than measured assays and are labelled as such. Shadow prices are local and
can be non-unique in degenerate LPs. Validation results, including
failures, are published alongside model outputs so users can judge the
model's reliability for themselves.
