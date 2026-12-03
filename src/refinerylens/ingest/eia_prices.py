"""EIA spot prices (API v2 route ``petroleum/pri/spt``) and PADD refinery statistics.

Spot series used for product prices in the LP. Values are stored as published
($/bbl for crude, $/gal for products); ``per_bbl`` converts gallons to barrels.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

import polars as pl

from refinerylens.ingest.eia_api import EIAClient

GAL_PER_BBL = 42.0


@dataclass(frozen=True)
class SpotSeries:
    series_id: str
    product: str
    location: str
    unit: str


SPOT_SERIES: tuple[SpotSeries, ...] = (
    SpotSeries("RWTC", "wti", "cushing", "$/bbl"),
    SpotSeries("RBRTE", "brent", "europe", "$/bbl"),
    SpotSeries("EER_EPMRU_PF4_Y35NY_DPG", "gasoline_conventional", "nyh", "$/gal"),
    SpotSeries("EER_EPMRU_PF4_RGC_DPG", "gasoline_conventional", "usgc", "$/gal"),
    SpotSeries("EER_EPMRR_PF4_Y05LA_DPG", "gasoline_rbob", "los_angeles", "$/gal"),
    SpotSeries("EER_EPD2DXL0_PF4_Y35NY_DPG", "ulsd", "nyh", "$/gal"),
    SpotSeries("EER_EPD2DXL0_PF4_RGC_DPG", "ulsd", "usgc", "$/gal"),
    SpotSeries("EER_EPD2DXL0_PF4_Y05LA_DPG", "ulsd", "los_angeles", "$/gal"),
    SpotSeries("EER_EPD2F_PF4_Y35NY_DPG", "heating_oil", "nyh", "$/gal"),
    SpotSeries("EER_EPJK_PF4_RGC_DPG", "jet", "usgc", "$/gal"),
    SpotSeries("EER_EPLLPA_PF4_Y44MB_DPG", "propane", "mont_belvieu", "$/gal"),
)
SPOT_ROUTE = "petroleum/pri/spt"


def _to_date(period: str) -> date:
    s = str(period)
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(s[: len(fmt) + 2], fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised period {period!r}")


def _f(v) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def spot_rows_to_frame(rows: list[dict], catalog=SPOT_SERIES) -> pl.DataFrame:
    meta = {s.series_id: s for s in catalog}
    out = []
    for r in rows:
        sid = r.get("series")
        m = meta.get(sid)
        out.append(
            dict(
                date=_to_date(r["period"]),
                series_id=sid,
                product=m.product if m else r.get("product-name"),
                location=m.location if m else r.get("area-name"),
                value=_f(r.get("value")),
                unit=m.unit if m else (r.get("units") or r.get("value-units")),
            )
        )
    schema = {
        "date": pl.Date,
        "series_id": pl.String,
        "product": pl.String,
        "location": pl.String,
        "value": pl.Float64,
        "unit": pl.String,
    }
    df = pl.DataFrame(out, schema=schema, orient="row")
    return df.filter(pl.col("value").is_not_null()).unique(["date", "series_id"], keep="last")


def fetch_spot_prices(
    client: EIAClient,
    start: str | None = None,
    end: str | None = None,
    catalog=SPOT_SERIES,
) -> pl.DataFrame:
    rows = list(
        client.iter_data(
            SPOT_ROUTE,
            frequency="daily",
            facets={"series": [s.series_id for s in catalog]},
            start=start,
            end=end,
        )
    )
    return spot_rows_to_frame(rows, catalog)


def per_bbl(prices: pl.DataFrame) -> pl.DataFrame:
    """Add ``value_per_bbl`` (gallon prices x 42)."""
    return prices.with_columns(
        value_per_bbl=pl.when(pl.col("unit") == "$/gal")
        .then(pl.col("value") * GAL_PER_BBL)
        .otherwise(pl.col("value"))
    )


def crack_321(prices: pl.DataFrame, location: str = "usgc") -> pl.DataFrame:
    """3-2-1 crack against WTI: (2 x gasoline + 1 x ULSD) / 3 - WTI, $/bbl, daily.

    Used by the spec's "margin trend" validation check.
    """
    p = per_bbl(prices)
    gas = p.filter(
        (pl.col("product") == "gasoline_conventional") & (pl.col("location") == location)
    )
    dsl = p.filter((pl.col("product") == "ulsd") & (pl.col("location") == location))
    wti = p.filter(pl.col("product") == "wti")
    return (
        gas.select("date", gasoline=pl.col("value_per_bbl"))
        .join(dsl.select("date", ulsd=pl.col("value_per_bbl")), on="date")
        .join(wti.select("date", wti=pl.col("value_per_bbl")), on="date")
        .with_columns(crack_321=(2 * pl.col("gasoline") + pl.col("ulsd")) / 3 - pl.col("wti"))
        .sort("date")
    )


# --------------------------------------------------------------------------- PADD stats


@dataclass(frozen=True)
class PaddDataset:
    """An EIA v2 route pulled whole (optionally narrowed by facets) into ``padd_stats``."""

    metric: str
    route: str
    frequency: str
    facets: dict[str, list[str]] = field(default_factory=dict)


PADDS = ["NUS", "R10", "R20", "R30", "R40", "R50"]

PADD_DATASETS: tuple[PaddDataset, ...] = (
    # Refinery yield (% of input) by product and PADD, monthly: regional-yield validation.
    PaddDataset("refinery_yield_pct", "petroleum/pnp/pct", "monthly", {"duoarea": PADDS}),
    # Weekly inputs and utilisation by PADD: calibration.
    PaddDataset("weekly_inputs_utilization", "petroleum/pnp/wiup", "weekly", {"duoarea": PADDS}),
)


def padd_rows_to_frame(rows: list[dict], ds: PaddDataset) -> pl.DataFrame:
    out = []
    for r in rows:
        sid = r.get("series") or "_".join(
            str(r.get(k, "")) for k in ("duoarea", "product", "process") if r.get(k)
        )
        out.append(
            dict(
                period=_to_date(r["period"]),
                frequency=ds.frequency,
                series_id=sid,
                metric=r.get("series-description") or f"{ds.metric}:{r.get('product-name', '')}",
                padd=r.get("duoarea"),
                value=_f(r.get("value")),
                unit=r.get("units"),
            )
        )
    schema = {
        "period": pl.Date,
        "frequency": pl.String,
        "series_id": pl.String,
        "metric": pl.String,
        "padd": pl.String,
        "value": pl.Float64,
        "unit": pl.String,
    }
    return (
        pl.DataFrame(out, schema=schema, orient="row")
        .filter(pl.col("value").is_not_null())
        .unique(["period", "frequency", "series_id"], keep="last")
    )


def fetch_padd_stats(
    client: EIAClient, start: str | None = None, datasets=PADD_DATASETS
) -> dict[str, pl.DataFrame]:
    out = {}
    for ds in datasets:
        rows = list(
            client.iter_data(ds.route, frequency=ds.frequency, facets=ds.facets, start=start)
        )
        out[ds.metric] = padd_rows_to_frame(rows, ds)
    return out
