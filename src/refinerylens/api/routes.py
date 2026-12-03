"""HTTP routes. Thin: validation in schemas, logic in service."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

from refinerylens.api import schemas as s
from refinerylens.api.auth import require_api_key
from refinerylens.api.service import Service, crude_out, refinery_out

router = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key)])


def get_service(request: Request) -> Service:
    return request.app.state.service


Svc = Annotated[Service, Depends(get_service)]
Limit = Annotated[int, Query(ge=1, le=500)]


# ------------------------------------------------------------- catalogue
@router.get("/crudes", response_model=s.CrudeList, tags=["catalogue"])
def list_crudes(svc: Svc) -> s.CrudeList:
    items = [crude_out(c) for c in svc.crudes()]
    return s.CrudeList(items=items, total=len(items))


@router.get("/crudes/{crude_id}", response_model=s.CrudeOut, tags=["catalogue"])
def get_crude(crude_id: str, svc: Svc) -> s.CrudeOut:
    return crude_out(svc.crude(crude_id))


@router.get("/refineries", response_model=s.RefineryList, tags=["catalogue"])
def list_refineries(
    svc: Svc,
    archetype: s.Archetype | None = None,
    padd: Annotated[int | None, Query(ge=1, le=5)] = None,
) -> s.RefineryList:
    items = [refinery_out(r) for r in svc._filter_refineries(archetype, padd)]
    return s.RefineryList(items=items, total=len(items))


@router.get("/refineries/{refinery_id}", response_model=s.RefineryOut, tags=["catalogue"])
def get_refinery(refinery_id: str, svc: Svc) -> s.RefineryOut:
    return refinery_out(svc.refinery(refinery_id))


@router.get("/archetypes", response_model=list[str], tags=["catalogue"])
def list_archetypes(svc: Svc) -> list[str]:
    return svc.archetypes()


@router.get("/units", response_model=list[str], tags=["catalogue"])
def list_units(svc: Svc) -> list[str]:
    """Process unit ids, as used for outages and capacities."""
    return svc.units()


@router.get("/prices", response_model=s.PriceDeckOut, tags=["catalogue"])
def get_prices(svc: Svc) -> s.PriceDeckOut:
    return s.PriceDeckOut(prices=svc.prices(), meta=svc.meta)


# --------------------------------------------------------------- runs
@router.post("/runs", response_model=s.RunResponse, tags=["valuation"])
def run_crude(req: s.RunRequest, svc: Svc) -> s.RunResponse:
    """Run one crude at one refinery: yields, netback, value vs benchmark, binding limits."""
    return svc.run(req)


@router.get("/crudes/{crude_id}/best-homes", response_model=s.BestHomesResponse, tags=["valuation"])
def best_homes(
    crude_id: str,
    svc: Svc,
    limit: Limit = 10,
    archetype: s.Archetype | None = None,
    padd: Annotated[int | None, Query(ge=1, le=5)] = None,
) -> s.BestHomesResponse:
    """Refineries ranked by netback for this crude, with the reason."""
    return svc.best_homes(crude_id, limit=limit, archetype=archetype, padd=padd)


@router.get(
    "/refineries/{refinery_id}/best-crudes",
    response_model=s.BestCrudesResponse,
    tags=["valuation"],
)
def best_crudes(refinery_id: str, svc: Svc, limit: Limit = 10) -> s.BestCrudesResponse:
    """Crudes ranked by value vs the benchmark at this refinery, at today's prices."""
    return svc.best_crudes(refinery_id, limit=limit)


class MatrixRequest(s.PriceInputs):
    axis: Literal["refinery", "archetype"] = "archetype"
    metric: Literal["netback", "value_vs_benchmark"] = "value_vs_benchmark"
    crude_ids: list[str] | None = None
    refinery_ids: list[str] | None = None


@router.get("/matrix", response_model=s.MatrixResponse, tags=["valuation"])
def value_matrix(
    svc: Svc,
    axis: Literal["refinery", "archetype"] = "archetype",
    metric: Literal["netback", "value_vs_benchmark"] = "value_vs_benchmark",
    crude_id: Annotated[list[str] | None, Query()] = None,
    refinery_id: Annotated[list[str] | None, Query()] = None,
) -> s.MatrixResponse:
    """Every crude against every refinery or archetype (archetype cells are means)."""
    return svc.matrix(axis, metric, crude_id, refinery_id)


@router.post("/matrix", response_model=s.MatrixResponse, tags=["valuation"])
def value_matrix_post(req: MatrixRequest, svc: Svc) -> s.MatrixResponse:
    """The value matrix under a custom price deck."""
    return svc.matrix(req.axis, req.metric, req.crude_ids, req.refinery_ids, req)


# ----------------------------------------------------------- scenarios
@router.post("/scenarios", response_model=s.ScenarioResponse, tags=["scenarios"])
def run_scenario(req: s.ScenarioRequest, svc: Svc) -> s.ScenarioResponse:
    """Price and unit-outage scenarios: re-solve and show which crudes gain or lose value."""
    return svc.scenario(req)


@router.post("/new-grade", response_model=s.SyntheticResponse, tags=["scenarios"])
def new_grade(req: s.SyntheticRequest, svc: Svc) -> s.SyntheticResponse:
    """Estimate a synthetic assay from API and sulfur and rank its likely buyers."""
    return svc.new_grade(req)
