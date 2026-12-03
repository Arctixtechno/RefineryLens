"""Refinery configuration."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

# Canonical unit names (shared with the ingest layer). Capacities: b/d of feed for
# process units (alkylation: b/d of alkylate), MMcf/d for hydrogen, short tons/d for
# sulfur recovery.
UNIT_NAMES: tuple[str, ...] = (
    "cdu",
    "vdu",
    "nht",
    "reformer",
    "isomerization",
    "kero_ht",
    "diesel_ht",
    "gasoil_ht",
    "fcc",
    "hydrocracker",
    "coker",
    "alkylation",
    "resid_ht",
    "hydrogen",
    "sulfur",
)
MODELLED_UNITS: tuple[str, ...] = (
    "cdu",
    "vdu",
    "nht",
    "reformer",
    "isomerization",
    "kero_ht",
    "diesel_ht",
    "fcc",
    "hydrocracker",
    "coker",
    "alkylation",
    "hydrogen",
    "sulfur",
)


@dataclass(frozen=True)
class Refinery:
    refinery_id: str
    name: str
    padd: int
    state: str
    archetype: str
    units: dict[str, float] = field(default_factory=dict)
    tan_max: float = 0.5
    sulfur_max: float = 2.0
    illustrative: bool = True
    freight_destination: str | None = None

    def capacity(self, unit: str) -> float:
        return float(self.units.get(unit, 0.0))

    @property
    def cdu_bpd(self) -> float:
        return self.capacity("cdu")

    def without(self, unit: str) -> Refinery:
        """Copy of this refinery with one unit offline (capacity zero)."""
        units = dict(self.units)
        units[unit] = 0.0
        return replace(self, units=units, name=f"{self.name} ({unit} offline)")

    def with_capacity(self, unit: str, capacity: float) -> Refinery:
        units = dict(self.units)
        units[unit] = capacity
        return replace(self, units=units)

    def to_dict(self) -> dict:
        return {
            "refinery_id": self.refinery_id,
            "name": self.name,
            "padd": self.padd,
            "state": self.state,
            "archetype": self.archetype,
            "units": dict(self.units),
            "tan_max": self.tan_max,
            "sulfur_max": self.sulfur_max,
            "illustrative": self.illustrative,
            "freight_destination": self.freight_destination,
        }
