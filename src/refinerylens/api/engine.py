"""Engine boundary for the REST API.

The API only needs a small surface from the core engine:

* a catalogue of crudes and refineries,
* a default product/crude price deck,
* ``run(crude, refinery, prices, outages)`` returning one solved case.

Rankings, the value matrix and scenarios are composed from ``run`` in
:mod:`refinerylens.api.service`, so the core engine does not have to expose
them separately.

``get_engine()`` picks the backend. It uses the real core engine (through
:mod:`refinerylens.api.core_adapter`) when the core modules import, and
otherwise falls back to the deterministic demo engine in
:mod:`refinerylens.api.stub_engine`. Set ``REFINERYLENS_ENGINE=stub`` to force
the demo engine (the tests do this).
"""

from __future__ import annotations

import importlib
import logging
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol, runtime_checkable

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Crude:
    id: str
    name: str
    api: float
    sulfur_wt: float
    tan: float
    ccr_wt: float
    origin: str = ""
    # Cut yields, vol% of crude, keyed by standard cut name. Should sum to ~100.
    cuts_vol: dict[str, float] = field(default_factory=dict)
    synthetic: bool = False


@dataclass(frozen=True)
class Refinery:
    id: str
    name: str
    archetype: str
    padd: int
    state: str
    # Unit capacities in bbl/calendar day. Missing unit means capacity zero.
    capacities_bpd: dict[str, float] = field(default_factory=dict)
    tan_limit: float = 0.5
    sulfur_limit_wt: float = 2.0

    @property
    def crude_capacity_bpd(self) -> float:
        return self.capacities_bpd.get("cdu", 0.0)


@dataclass
class Constraint:
    name: str
    detail: str
    shadow_price: float | None = None  # $/bbl of extra capacity, when known


@dataclass
class RunOutcome:
    crude_id: str
    refinery_id: str
    feasible: bool
    # Product yields as vol fraction of crude feed (sum ~ 1 minus loss/gain).
    yields_vol: dict[str, float] = field(default_factory=dict)
    gross_product_worth: float = 0.0  # $/bbl crude
    opex: float = 0.0  # $/bbl crude
    freight: float = 0.0  # $/bbl crude
    netback: float = 0.0  # $/bbl crude
    binding_constraints: list[Constraint] = field(default_factory=list)
    infeasible_reason: str | None = None
    notes: list[str] = field(default_factory=list)
    # Realised $/bbl per product where it differs from the deck (e.g. sulfur discounts).
    realised_prices: dict[str, float] = field(default_factory=dict)
    # $/bbl of crude earned by each product, when the engine reports it directly
    # (needed for products priced per tonne).
    product_revenue: dict[str, float] = field(default_factory=dict)
    # Product yields as wt fraction of crude, when known.
    yields_wt: dict[str, float] = field(default_factory=dict)


@runtime_checkable
class EngineBackend(Protocol):
    name: str
    benchmark_crude_id: str
    benchmark_price_key: str  # key of the benchmark crude's price in default_prices()

    def list_crudes(self) -> list[Crude]: ...

    def list_refineries(self) -> list[Refinery]: ...

    def default_prices(self) -> dict[str, float]:
        """$/bbl keyed by product id, plus crude ids for crude prices."""
        ...

    def run(
        self,
        crude: Crude,
        refinery: Refinery,
        prices: dict[str, float],
        outages: frozenset[str] = frozenset(),
    ) -> RunOutcome:
        """Solve one crude at one refinery. ``outages`` are unit ids forced to zero."""
        ...

    def synthetic_crude(self, api: float, sulfur_wt: float, name: str | None = None) -> Crude:
        """Estimate a full crude from API and sulfur (new-grade estimator)."""
        ...


CORE_BACKEND_MODULE = "refinerylens.api.core_adapter"


def _load_core(strict: bool) -> EngineBackend | None:
    try:
        mod = importlib.import_module(CORE_BACKEND_MODULE)
    except ImportError as exc:
        if strict:
            raise RuntimeError(f"Core engine not importable: {exc}") from exc
        log.info("Core engine not available (%s); using the demo engine.", exc)
        return None
    try:
        backend = mod.get_backend()
    except Exception:
        if strict:
            raise
        log.exception("Core engine failed to start; using the demo engine.")
        return None
    if not isinstance(backend, EngineBackend):
        raise TypeError(f"{CORE_BACKEND_MODULE}.get_backend() does not satisfy EngineBackend")
    return backend


@lru_cache(maxsize=1)
def get_engine() -> EngineBackend:
    """Backend chosen by ``REFINERYLENS_ENGINE``: ``auto`` (default), ``core`` or ``stub``."""
    choice = os.environ.get("REFINERYLENS_ENGINE", "auto").lower()
    if choice != "stub":
        core = _load_core(strict=choice == "core")
        if core is not None:
            return core
    from refinerylens.api.stub_engine import StubEngine

    return StubEngine()
