from fastapi.testclient import TestClient

from refinerylens.api.config import DEV_KEY, Settings
from refinerylens.api.main import create_app


def test_health_needs_no_key(anon):
    r = anon.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "engine": "stub", "auth": "enabled", "version": "0.1.0"}


def test_missing_key_is_401(anon):
    r = anon.get("/v1/crudes")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "APIKey"


def test_wrong_key_is_403(anon):
    assert anon.get("/v1/crudes", headers={"X-API-Key": "nope"}).status_code == 403


def test_auth_disabled(engine):
    settings = Settings(frozenset(), "disabled", ())
    with TestClient(create_app(engine=engine, settings=settings)) as c:
        assert c.get("/v1/crudes").status_code == 200


def test_dev_mode_accepts_only_dev_key(engine, monkeypatch):
    monkeypatch.delenv("REFINERYLENS_API_KEYS", raising=False)
    monkeypatch.delenv("REFINERYLENS_AUTH_DISABLED", raising=False)
    settings = Settings.from_env()
    assert settings.auth_mode == "dev"
    with TestClient(create_app(engine=engine, settings=settings)) as c:
        assert c.get("/v1/crudes", headers={"X-API-Key": DEV_KEY}).status_code == 200
        assert c.get("/v1/crudes", headers={"X-API-Key": "x"}).status_code == 403


def test_keys_from_env(monkeypatch):
    monkeypatch.setenv("REFINERYLENS_API_KEYS", "a, b ,")
    s = Settings.from_env()
    assert s.auth_mode == "enabled" and s.api_keys == {"a", "b"}


def test_list_crudes_and_refineries(client):
    crudes = client.get("/v1/crudes").json()
    assert crudes["total"] == len(crudes["items"]) >= 10
    wti = client.get("/v1/crudes/wti-cushing").json()
    assert abs(sum(wti["cuts_vol"].values()) - 100) < 0.01

    refs = client.get("/v1/refineries").json()
    assert refs["total"] >= 5
    cokers = client.get("/v1/refineries", params={"archetype": "fcc_coker"}).json()
    assert cokers["items"] and all(r["archetype"] == "fcc_coker" for r in cokers["items"])
    padd3 = client.get("/v1/refineries", params={"padd": 3}).json()
    assert all(r["padd"] == 3 for r in padd3["items"])


def test_unknown_ids_are_404(client):
    assert client.get("/v1/crudes/nope").status_code == 404
    assert client.get("/v1/refineries/nope").status_code == 404
    assert client.get("/v1/crudes/nope/best-homes").status_code == 404
    assert client.get("/v1/refineries/nope/best-crudes").status_code == 404


def test_bad_archetype_is_422(client):
    assert client.get("/v1/refineries", params={"archetype": "spaceship"}).status_code == 422


def test_archetypes_and_prices(client):
    assert "fcc_coker" in client.get("/v1/archetypes").json()
    deck = client.get("/v1/prices").json()
    assert deck["prices"]["ulsd"] > deck["prices"]["fuel_oil"]
    assert "Not investment advice" in deck["meta"]["disclaimer"]


def test_openapi_lists_every_route(client):
    paths = client.get("/openapi.json").json()["paths"]
    for p in [
        "/v1/runs",
        "/v1/crudes/{crude_id}/best-homes",
        "/v1/refineries/{refinery_id}/best-crudes",
        "/v1/matrix",
        "/v1/scenarios",
        "/v1/new-grade",
    ]:
        assert p in paths
