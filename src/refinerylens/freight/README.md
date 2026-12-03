# Freight module (V2)

Delivered crude freight, in USD/bbl, from loading points to US refinery regions. It plugs
into the netback formula as the last term:

    Netback(c, r) = sum_p y_p(c, r) * P_p  -  OPEX_r(c)  -  Freight(c -> r)

> **All default rates are illustrative.** TCE hire, bunker price, port costs, canal tolls,
> lightering and pipeline tariffs are rounded, order-of-magnitude assumptions for
> directional modelling. They are not market assessments or published tolls. Every quote
> carries `rates_label` so outputs say which rate card produced them.

## Quick use

```python
from refinerylens.freight import quote, freight_usd_per_bbl, make_freight_fn

print(quote("guyana_liza", "padd1_ny_harbor").describe())
# guyana_liza -> padd1_ny_harbor: $1.31/bbl (Suezmax ... 2,309 nm $1.31/bbl)

freight_usd_per_bbl("saudi_ras_tanura", "padd3_houston")          # cheapest class
freight_usd_per_bbl("saudi_ras_tanura", "padd3_houston", vessel="Suezmax")

# Engine hooks
run_crude(assay, refinery, freight_usd_per_bbl=freight_usd_per_bbl("nigeria_bonny", "padd3_louisiana"))
best_homes(assay, refineries, freight=make_freight_fn())
```

Command line:

    python -m refinerylens.freight list
    python -m refinerylens.freight quote brazil_santos padd5_la
    python -m refinerylens.freight quote saudi_ras_tanura padd1_ny_harbor --avoid-suez
    python -m refinerylens.freight table --csv > freight.csv

## What is modelled

| Piece | How |
|---|---|
| Loading points | Guyana (Stabroek FPSOs), Brazil (Santos pre-salt), Nigeria (Bonny), Angola (deepwater), Saudi Arabia (Ras Tanura), Iraq (Basrah), Canada (Hardisty by pipeline, Westridge by tanker after Trans Mountain), US Gulf (Houston, Corpus Christi, Port Arthur, LOOP) and Cushing |
| Destinations | NY Harbor, Delaware River, Houston, Corpus Christi, Port Arthur/Beaumont, LOOP/Louisiana, Los Angeles, SF Bay, Puget Sound, Hawaii, Mid-Continent, Chicago, Rockies |
| Sea distances | `data/sea_distances.csv`, generated with the `searoute` package by `scripts/build_sea_distances.py`. Three routes per pair: canals open, Suez closed, all canals closed |
| Vessel classes | VLCC (2.0 M bbl), Suezmax (1.0 M bbl), Aframax (0.7 M bbl), plus a Jones Act tanker (0.33 M bbl) for US-to-US sea legs |
| Voyage cost | Round trip: TCE x (laden + ballast + port + canal days) + bunkers + two port calls + canal tolls + lightering, divided by cargo barrels |
| Port access | Largest class that berths directly, and largest class accepted with lightering (e.g. VLCCs discharge directly only at LOOP) |
| Canals | VLCCs can't transit Suez laden or Panama; `RouteOptions(avoid_suez=True)` closes Suez/Red Sea for all classes |
| Multimodal | Cheapest chain of sea and pipeline legs (Dijkstra), so Canadian crude reaches California via TMX + Aframax and imports reach Chicago via a Gulf port + pipelines |

## Engine adapter

`make_freight_fn()` returns `freight(assay, refinery) -> float`, reading objects duck-typed:

* refinery: `freight_destination` if set; otherwise city/name hints (Corpus Christi, Port
  Arthur, Martinez, Anacortes, Linden...), then `state`, then `padd`
  (`destination_for_padd`).
* assay: `meta["load_port"]` (an origin id) if set; otherwise `meta["origin"]` (country),
  taking the cheapest of that country's loading points.

Unknown origins or destinations return 0.0 and log a warning by default
(`on_unknown="raise"` or `"nan"` to change).

## Using your own rates

```python
from dataclasses import replace
from refinerylens.freight import DEFAULT_RATES, quote

mine = replace(DEFAULT_RATES.with_tce(VLCC=62_000), bunker_usd_t=640, label="desk-2026-12-03")
quote("nigeria_bonny", "padd3_louisiana", rates=mine)
```

## Limitations

Round-trip costing with a full cargo; no Worldscale flat rates, demurrage, part cargoes,
draft-restricted loading, weather, ice, insurance or war-risk premiums. Pipeline tariffs
are notional and ignore apportionment. Distances come from `searoute`'s global network and
are within a few percent of commercial distance tables.
