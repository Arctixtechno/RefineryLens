"""Pydantic request and response models for the REST API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Unit and archetype ids are validated against the live engine in the service layer,
# so the API follows whatever the engine's refinery data defines.
Unit = str
Archetype = str

DISCLAIMER = (
    "Directional model output for analysis only. Not investment advice; "
    "do not use as a trading signal."
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Meta(_Model):
    engine: str = Field(description="Backend that produced the numbers: 'core' or 'stub'.")
    benchmark_crude_id: str
    currency: str = "USD"
    units: str = "$/bbl of crude unless stated"
    disclaimer: str = DISCLAIMER


# ----------------------------------------------------------------- catalogue
class CrudeOut(_Model):
    id: str
    name: str
    api: float
    sulfur_wt: float
    tan: float
    ccr_wt: float
    origin: str
    synthetic: bool = False
    cuts_vol: dict[str, float] = Field(description="Cut yields, vol% of crude.")


class RefineryOut(_Model):
    id: str
    name: str
    archetype: str
    padd: int
    state: str
    crude_capacity_bpd: float
    capacities_bpd: dict[str, float]
    tan_limit: float
    sulfur_limit_wt: float


class CrudeList(_Model):
    items: list[CrudeOut]
    total: int


class RefineryList(_Model):
    items: list[RefineryOut]
    total: int


class PriceDeckOut(_Model):
    prices: dict[str, float]
    meta: Meta


# ------------------------------------------------------------- price inputs
class PriceInputs(_Model):
    price_overrides: dict[str, float] = Field(
        default_factory=dict, description="Absolute $/bbl, replacing the default deck."
    )
    price_deltas: dict[str, float] = Field(
        default_factory=dict, description="$/bbl added after overrides, e.g. {'ulsd': 5}."
    )


class OutageSpec(_Model):
    unit: Unit
    refinery_id: str | None = Field(None, description="Limit the outage to one refinery.")
    archetype: Archetype | None = Field(None, description="Limit the outage to an archetype.")

    @model_validator(mode="after")
    def _one_scope(self) -> OutageSpec:
        if self.refinery_id and self.archetype:
            raise ValueError("Give refinery_id or archetype, not both.")
        return self


# ---------------------------------------------------------------------- run
class RunRequest(PriceInputs):
    crude_id: str
    refinery_id: str
    outages: list[Unit] = Field(default_factory=list, description="Units forced offline.")


class ProductYield(_Model):
    product: str
    vol_frac: float
    wt_frac: float | None = None
    bpd: float
    price: float
    revenue_per_bbl_crude: float


class ConstraintOut(_Model):
    name: str
    detail: str
    shadow_price: float | None = Field(None, description="$/bbl of extra capacity, if known.")


class RunResponse(_Model):
    crude_id: str
    crude_name: str
    refinery_id: str
    refinery_name: str
    feasible: bool
    infeasible_reason: str | None = None
    crude_rate_bpd: float
    yields: list[ProductYield]
    gross_product_worth: float
    opex: float
    freight: float
    netback: float
    benchmark_netback: float | None = None
    value_vs_benchmark: float | None = Field(
        None, description="Netback minus the benchmark crude's netback at the same refinery."
    )
    breakeven_price: float | None = Field(
        None, description="Benchmark price plus value_vs_benchmark: the most the plant could pay."
    )
    binding_constraints: list[ConstraintOut]
    notes: list[str]
    meta: Meta


# ----------------------------------------------------------------- rankings
class InfeasibleEntry(_Model):
    id: str
    name: str
    reason: str


class RankedHome(_Model):
    rank: int
    refinery_id: str
    name: str
    archetype: str
    padd: int
    netback: float
    value_vs_benchmark: float | None
    breakeven_price: float | None
    reason: str


class BestHomesResponse(_Model):
    crude: CrudeOut
    items: list[RankedHome]
    infeasible: list[InfeasibleEntry]
    meta: Meta


class RankedCrude(_Model):
    rank: int
    crude_id: str
    name: str
    api: float
    sulfur_wt: float
    netback: float
    value_vs_benchmark: float | None
    breakeven_price: float | None
    reason: str


class BestCrudesResponse(_Model):
    refinery: RefineryOut
    items: list[RankedCrude]
    infeasible: list[InfeasibleEntry]
    meta: Meta


# ------------------------------------------------------------------- matrix
class MatrixCell(_Model):
    crude_id: str
    column_id: str
    feasible: bool
    netback: float | None
    value_vs_benchmark: float | None


class MatrixResponse(_Model):
    axis: Literal["refinery", "archetype"]
    metric: Literal["netback", "value_vs_benchmark"]
    rows: list[str] = Field(description="Crude ids, in row order.")
    columns: list[str] = Field(description="Refinery ids or archetype names, in column order.")
    values: list[list[float | None]] = Field(
        description="rows x columns grid of the chosen metric; null where infeasible."
    )
    cells: list[MatrixCell]
    meta: Meta


# ---------------------------------------------------------------- scenarios
class ScenarioRequest(PriceInputs):
    name: str = "scenario"
    outages: list[OutageSpec] = Field(default_factory=list)
    crude_ids: list[str] | None = Field(None, description="Default: every crude.")
    refinery_ids: list[str] | None = Field(None, description="Default: every refinery.")


class ScenarioCell(_Model):
    crude_id: str
    refinery_id: str
    base_feasible: bool
    scenario_feasible: bool
    base_netback: float | None
    scenario_netback: float | None
    delta: float | None
    base_value_vs_benchmark: float | None
    scenario_value_vs_benchmark: float | None
    delta_value_vs_benchmark: float | None


class CrudeScenarioSummary(_Model):
    crude_id: str
    name: str
    mean_delta_netback: float | None
    mean_delta_value_vs_benchmark: float | None
    best_home_base: str | None
    best_home_scenario: str | None


class ScenarioResponse(_Model):
    name: str
    crude_summary: list[CrudeScenarioSummary] = Field(
        description="Crudes sorted by mean change in value vs benchmark, biggest gainers first."
    )
    cells: list[ScenarioCell]
    meta: Meta


# ------------------------------------------------------------ new-grade est.
class SyntheticRequest(_Model):
    api: float = Field(ge=5, le=70)
    sulfur_wt: float = Field(ge=0, le=7)
    name: str | None = None
    limit: int = Field(10, ge=1, le=200)


class SyntheticResponse(BestHomesResponse):
    pass


class Health(_Model):
    status: Literal["ok"] = "ok"
    engine: str
    auth: Literal["enabled", "dev", "disabled"]
    version: str
