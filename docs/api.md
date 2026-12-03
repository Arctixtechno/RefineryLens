# RefineryLens REST API

FastAPI service exposing the engine's results, machine-readable. Interactive docs
are served at `/docs` (Swagger) and `/redoc`; the OpenAPI schema is at `/openapi.json`.

All results are directional model output, not investment advice.

## Run it

```bash
pip install -e ".[api,api-test,dev]"
uvicorn refinerylens.api.main:app --reload          # http://localhost:8000/docs
pytest tests/api
```

With Docker:

```bash
REFINERYLENS_API_KEYS=my-secret docker compose up --build
curl -H "X-API-Key: my-secret" localhost:8000/v1/crudes
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `REFINERYLENS_API_KEYS` | empty | Comma-separated keys accepted in the `X-API-Key` header. Empty means only `dev-key` works (dev mode). |
| `REFINERYLENS_AUTH_DISABLED` | unset | `1` turns auth off entirely (local use only). |
| `REFINERYLENS_ENGINE` | `auto` | `auto` uses the core LP engine if it imports, else the demo engine. `core` fails loudly if the core is missing. `stub` forces the demo engine. |
| `REFINERYLENS_CORS_ORIGINS` | empty | Comma-separated origins allowed for browser clients. |

`GET /health` (no key) reports which engine and auth mode are live.

## Endpoints

All `/v1` routes need `X-API-Key`. Money is $/bbl of crude unless stated.

| Method | Path | What it returns |
|---|---|---|
| GET | `/v1/crudes`, `/v1/crudes/{id}` | Crude library with API, sulfur, TAN, CCR and cut yields |
| GET | `/v1/refineries?archetype=&padd=`, `/v1/refineries/{id}` | Refineries, archetype, unit capacities and metallurgy limits |
| GET | `/v1/archetypes`, `/v1/units` | Archetypes and process unit ids (unit ids are what `outages` take) |
| GET | `/v1/prices` | Default product price deck |
| POST | `/v1/runs` | One crude at one refinery: yields, GPW, opex, freight, netback, value vs benchmark, breakeven price, binding constraints with shadow prices |
| GET | `/v1/crudes/{id}/best-homes?limit=&archetype=&padd=` | Refineries ranked by netback, with the reason, plus infeasible plants and why |
| GET | `/v1/refineries/{id}/best-crudes?limit=` | Crudes ranked by value vs benchmark at that plant |
| GET/POST | `/v1/matrix` | Crude x archetype (or x refinery) grid, ready for a heatmap; POST accepts a custom price deck |
| POST | `/v1/scenarios` | Price shocks and unit outages: per-cell base vs scenario, and crudes ranked by change in value |
| POST | `/v1/new-grade` | Synthetic assay from API + sulfur, with its likely best homes |

### Examples

```bash
H="X-API-Key: dev-key"
curl -H "$H" -X POST localhost:8000/v1/runs -H 'content-type: application/json' \
  -d '{"crude_id":"maya","refinery_id":"ill_tx_coking_a","outages":["coker"]}'

# "What if the diesel crack rises $5/bbl?"
curl -H "$H" -X POST localhost:8000/v1/scenarios -H 'content-type: application/json' \
  -d '{"name":"diesel +5","price_deltas":{"ulsd":5}}'

# Take every deep-conversion coker offline
curl -H "$H" -X POST localhost:8000/v1/scenarios -H 'content-type: application/json' \
  -d '{"outages":[{"unit":"coker","archetype":"fcc_coker"}]}'
```

Price inputs on runs, matrix and scenarios: `price_overrides` sets absolute prices,
`price_deltas` adds to the deck, both in each key's own unit (see `/v1/prices`; most are
$/bbl, fuel oils and coke are $/t). Unknown price keys, unit ids or archetypes return 422.

## How it plugs into the engine

`refinerylens/api/engine.py` defines the small `EngineBackend` protocol the API needs
(catalogue, price deck, `run`, `synthetic_crude`). Rankings, the matrix and scenarios
are composed from `run` in `service.py`, comparing each crude with the benchmark
(WTI Cushing) at the same refinery.

* `core_adapter.py` maps the core engine (`crude.library`, `refinery.library`,
  `model.prices`, `model.run.run_crude`, `crude.synthetic`) onto that protocol. This is
  the default backend. Crude ids are slugs of the library names (`WTI Cushing` ->
  `wti-cushing`); refinery ids are the core's `refinery_id`. Like `model.ranking`, the
  benchmark is solved with `enforce_limits=False` so it has a value at every plant.
  Outages use `Refinery.without(unit)`. Binding constraints come from `binding_ids`,
  with unit shadow prices ($/bbl of extra capacity) from `units.shadow_usd_per_unit`.
  Products priced per tonne (HSFO, coke, sulfur) report revenue and wt fraction; their
  vol fraction is 0. `tests/api/test_api_engine.py` runs the API end to end on it.
* `stub_engine.py` is a rule-based demo engine with 11 crudes and 10 generic "(demo)"
  refineries, used by the fast API tests and as a fallback if the core can't load
  (`REFINERYLENS_ENGINE=stub` forces it). Its numbers are illustrative only.

Solved cases are cached in memory (LRU) per crude, refinery, price deck and outage set.
