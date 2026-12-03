"""Price deck.

The default deck is ILLUSTRATIVE: round numbers near recent US Gulf Coast levels so the
model produces sensible spreads. Load real EIA spot prices through the ingest layer and
build a deck with :meth:`PriceDeck.from_mapping`. Liquid products are USD/bbl, solids
and fuel oils USD/t, natural gas USD/MMBtu.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

# product -> (unit, default price, label)
DEFAULT_DECK: dict[str, tuple[str, float, str]] = {
    "wti": ("bbl", 62.0, "WTI Cushing (benchmark crude)"),
    "gasoline": ("bbl", 82.0, "Gasoline, USGC (CBOB-like, 87 AKI)"),
    "jet": ("bbl", 92.5, "Jet/kerosene, USGC"),
    "ulsd": ("bbl", 92.0, "ULSD, USGC"),
    "hs_gasoil": ("bbl", 84.0, "High-sulfur gasoil / heating oil (export)"),
    "naphtha": ("bbl", 60.0, "Naphtha (petrochemical / blendstock)"),
    "lpg": ("bbl", 32.0, "LPG (propane/butane mix)"),
    "isobutane": ("bbl", 42.0, "Isobutane (alkylation feed, purchased)"),
    "vgo": ("bbl", 70.0, "Vacuum gasoil (sold as cracker feed)"),
    "vlsfo": ("t", 450.0, "VLSFO 0.5% S"),
    "hsfo": ("t", 345.0, "HSFO 3.5% S"),
    "residue": ("t", 290.0, "Residue / asphalt (no spec; less $15/t per wt% S)"),
    "coke": ("t", 60.0, "Petroleum coke, fuel grade"),
    "sulfur": ("t", 120.0, "Sulfur"),
    "natural_gas": ("mmbtu", 3.5, "Natural gas, Henry Hub"),
}


@dataclass(frozen=True)
class PriceDeck:
    prices: dict[str, float] = field(
        default_factory=lambda: {k: v[1] for k, v in DEFAULT_DECK.items()}
    )
    label: str = "Illustrative deck"
    illustrative: bool = True

    def __getitem__(self, key: str) -> float:
        return float(self.prices[key])

    def unit(self, key: str) -> str:
        return DEFAULT_DECK[key][0]

    def shocked(self, changes: dict[str, float], label: str | None = None) -> PriceDeck:
        """New deck with additive changes, e.g. ``{"ulsd": +5}`` (USD in each unit)."""
        unknown = set(changes) - set(self.prices)
        if unknown:
            raise KeyError(f"unknown price keys: {sorted(unknown)}")
        p = dict(self.prices)
        for k, dv in changes.items():
            p[k] = p[k] + dv
        desc = ", ".join(f"{k} {v:+g}" for k, v in changes.items())
        return replace(self, prices=p, label=label or f"{self.label} [{desc}]")

    @classmethod
    def from_mapping(
        cls, prices: dict[str, float], label: str = "Custom deck", illustrative: bool = False
    ) -> PriceDeck:
        base = {k: v[1] for k, v in DEFAULT_DECK.items()}
        base.update(prices)
        return cls(prices=base, label=label, illustrative=illustrative)

    def table(self) -> list[dict]:
        return [
            {
                "key": k,
                "label": DEFAULT_DECK[k][2],
                "unit": DEFAULT_DECK[k][0],
                "price": self.prices[k],
            }
            for k in DEFAULT_DECK
        ]


def default_prices() -> PriceDeck:
    return PriceDeck()
