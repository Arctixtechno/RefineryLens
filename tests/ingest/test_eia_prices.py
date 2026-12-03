import json
from datetime import date
from pathlib import Path

import pytest

from refinerylens.ingest.eia_api import EIAClient, EIAError
from refinerylens.ingest.eia_prices import (
    crack_321,
    fetch_padd_stats,
    fetch_spot_prices,
    per_bbl,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures"


class FakeResp:
    def __init__(self, body, status=200):
        self._body, self.status_code, self.text = body, status, json.dumps(body)

    def json(self):
        return self._body


class FakeSession:
    """Serves rows from a v2-shaped fixture, honouring offset/length like the real API."""

    def __init__(self, rows, fail_first=0, status=503):
        self.rows, self.calls, self.fail_first, self.status = rows, [], fail_first, status

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, list(params)))
        if len(self.calls) <= self.fail_first:
            return FakeResp({}, self.status)
        p = dict(params)
        off, n = int(p["offset"]), int(p["length"])
        return FakeResp(
            {"response": {"total": str(len(self.rows)), "data": self.rows[off : off + n]}}
        )


@pytest.fixture
def spot_rows():
    return json.loads((FIX / "eia_v2_spot.json").read_text())["response"]["data"]


def test_fetch_spot_prices_pages(spot_rows):
    sess = FakeSession(spot_rows)
    client = EIAClient(key="k", session=sess)
    # Force small pages to exercise pagination.
    rows = list(client.iter_data("petroleum/pri/spt", frequency="daily", page=3))
    assert len(rows) == len(spot_rows) and len(sess.calls) == 4
    url, params = sess.calls[0]
    assert url == "https://api.eia.gov/v2/petroleum/pri/spt/data/"
    assert ("api_key", "k") in params and ("data[0]", "value") in params

    df = fetch_spot_prices(EIAClient(key="k", session=FakeSession(spot_rows)), start="2025-11-01")
    assert df.height == len(spot_rows) - 1  # one null value dropped
    wti = df.filter(df["series_id"] == "RWTC").sort("date")
    assert wti["product"][0] == "wti" and wti["unit"][0] == "$/bbl"
    assert wti["value"][-1] == pytest.approx(60.5)


def test_crack_and_per_bbl(spot_rows):
    df = fetch_spot_prices(EIAClient(key="k", session=FakeSession(spot_rows)))
    gas = per_bbl(df).filter(df["series_id"] == "EER_EPMRU_PF4_RGC_DPG")
    assert gas["value_per_bbl"][0] == pytest.approx(gas["value"][0] * 42)
    crack = crack_321(df)
    r = crack.filter(crack["date"] == date(2025, 11, 24)).row(0, named=True)
    assert r["crack_321"] == pytest.approx((2 * 1.90 * 42 + 2.30 * 42) / 3 - 58.0)


def test_retry_then_success(spot_rows, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    sess = FakeSession(spot_rows, fail_first=2)
    rows = list(EIAClient(key="k", session=sess).iter_data("petroleum/pri/spt"))
    assert len(rows) == len(spot_rows)


def test_client_error_not_retried():
    sess = FakeSession([], fail_first=10, status=403)
    with pytest.raises(EIAError, match="403"):
        list(EIAClient(key="k", session=sess).iter_data("x"))
    assert len(sess.calls) == 1


def test_missing_key(monkeypatch):
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    with pytest.raises(EIAError, match="EIA_API_KEY"):
        EIAClient()


def test_padd_stats():
    rows = [
        {
            "period": "2025-08",
            "duoarea": "R30",
            "area-name": "PADD 3",
            "product": "EPM0F",
            "product-name": "Finished Motor Gasoline",
            "series": "MGFRYP32",
            "series-description": "Gulf Coast (PADD 3) Refinery Yield of Finished Motor Gasoline",
            "value": "44.1",
            "units": "%",
        },
        {"period": "2025-08", "duoarea": "R30", "product": "EPD0", "value": 31.0, "units": "%"},
    ]
    out = fetch_padd_stats(EIAClient(key="k", session=FakeSession(rows)))
    y = out["refinery_yield_pct"]
    assert y.height == 2
    assert set(y["series_id"]) == {"MGFRYP32", "R30_EPD0"}
    assert y["period"][0] == date(2025, 8, 1)
