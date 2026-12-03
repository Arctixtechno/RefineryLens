import importlib.util
import itertools

import pytest

from refinerylens.api import engine as eng
from refinerylens.api.stub_engine import StubEngine


def test_stub_satisfies_protocol():
    assert isinstance(StubEngine(), eng.EngineBackend)


def test_get_engine_forced_stub(monkeypatch):
    monkeypatch.setenv("REFINERYLENS_ENGINE", "stub")
    eng.get_engine.cache_clear()
    try:
        assert eng.get_engine().name == "stub"
    finally:
        eng.get_engine.cache_clear()


def test_stub_balances_close():
    e = StubEngine()
    prices = e.default_prices()
    for crude, ref in itertools.product(e.list_crudes(), e.list_refineries()):
        out = e.run(crude, ref, prices)
        if out.feasible:
            total = sum(out.yields_vol.values())
            assert 0.95 < total < 1.06, (crude.id, ref.id, total)
            assert all(v >= 0 for v in out.yields_vol.values())


def _core_present() -> bool:
    try:
        return importlib.util.find_spec("refinerylens.model.run") is not None
    except ModuleNotFoundError:
        return False


CORE_PRESENT = _core_present()


@pytest.mark.skipif(not CORE_PRESENT, reason="core engine not merged yet")
def test_core_adapter_contract():
    from refinerylens.api.core_adapter import CoreAdapter

    core = CoreAdapter()
    assert isinstance(core, eng.EngineBackend)
    crudes, refs = core.list_crudes(), core.list_refineries()
    assert crudes and refs
    out = core.run(crudes[0], refs[0], core.default_prices())
    assert out.crude_id == crudes[0].id


@pytest.fixture(scope="module")
def core_client():
    from fastapi.testclient import TestClient

    from refinerylens.api.config import Settings
    from refinerylens.api.core_adapter import CoreAdapter
    from refinerylens.api.main import create_app

    app = create_app(engine=CoreAdapter(), settings=Settings(frozenset(), "disabled", ()))
    with TestClient(app) as c:
        yield c


@pytest.mark.skipif(not CORE_PRESENT, reason="core engine not merged yet")
def test_api_end_to_end_on_core_engine(core_client):
    c = core_client
    assert c.get("/health").json()["engine"] == "core"
    refs = c.get("/v1/refineries").json()["items"]
    coker = next(r for r in refs if r["capacities_bpd"].get("coker"))
    r = c.post("/v1/runs", json={"crude_id": "maya", "refinery_id": coker["id"]}).json()
    assert r["feasible"], r
    assert r["gross_product_worth"] == pytest.approx(
        sum(y["revenue_per_bbl_crude"] for y in r["yields"]), abs=0.2
    )
    assert r["netback"] == pytest.approx(r["gross_product_worth"] - r["opex"] - r["freight"], 0.05)
    assert r["value_vs_benchmark"] is not None
    assert any(
        b["name"].endswith("_capacity") and b["shadow_price"] for b in r["binding_constraints"]
    )

    out = c.post(
        "/v1/runs", json={"crude_id": "maya", "refinery_id": coker["id"], "outages": ["coker"]}
    ).json()
    assert not out["feasible"] or out["netback"] < r["netback"]

    homes = c.get("/v1/crudes/maya/best-homes").json()["items"]
    nbs = [h["netback"] for h in homes]
    assert nbs == sorted(nbs, reverse=True)

    bench = c.get(f"/v1/refineries/{coker['id']}/best-crudes", params={"limit": 50}).json()
    wti = [i for i in bench["items"] if i["crude_id"] == "wti-cushing"]
    assert wti and wti[0]["value_vs_benchmark"] == 0

    s = c.post(
        "/v1/scenarios",
        json={
            "price_deltas": {"ulsd": 5},
            "crude_ids": ["maya", "bakken"],
            "refinery_ids": [coker["id"]],
        },
    ).json()
    assert all(cell["delta"] is None or cell["delta"] >= 0 for cell in s["cells"])

    g = c.post("/v1/new-grade", json={"api": 30, "sulfur_wt": 0.2, "limit": 3}).json()
    assert g["crude"]["synthetic"] and g["items"]
