import pytest


def run(client, crude, ref, **kw):
    r = client.post("/v1/runs", json={"crude_id": crude, "refinery_id": ref, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_run_shape_and_economics(client):
    r = run(client, "mars", "gc-deep-a")
    assert r["feasible"]
    assert 0.95 < sum(y["vol_frac"] for y in r["yields"]) < 1.05
    assert r["netback"] == pytest.approx(r["gross_product_worth"] - r["opex"] - r["freight"], 0.02)
    assert r["gross_product_worth"] == pytest.approx(
        sum(y["revenue_per_bbl_crude"] for y in r["yields"]), abs=0.1
    )
    assert r["value_vs_benchmark"] == pytest.approx(r["netback"] - r["benchmark_netback"], 0.02)
    assert r["breakeven_price"] == pytest.approx(74.0 + r["value_vs_benchmark"], 0.02)
    assert r["notes"]


def test_benchmark_is_worth_zero_vs_itself(client):
    assert run(client, "wti-cushing", "gc-fcc-a")["value_vs_benchmark"] == 0


def test_infeasible_run_explains_why(client):
    r = run(client, "doba", "gc-fcc-a")
    assert not r["feasible"]
    assert "TAN" in r["infeasible_reason"]
    assert r["value_vs_benchmark"] is None


def test_outage_changes_result(client):
    base = run(client, "maya", "gc-deep-a")
    out = run(client, "maya", "gc-deep-a", outages=["coker"])
    assert out["netback"] < base["netback"]
    assert not any(y["product"] == "coke" for y in out["yields"])


def test_cdu_outage_is_infeasible(client):
    assert not run(client, "wti-cushing", "gc-deep-a", outages=["cdu"])["feasible"]


def test_price_inputs(client):
    base = run(client, "wti-cushing", "gc-deep-a")
    up = run(client, "wti-cushing", "gc-deep-a", price_deltas={"ulsd": 10})
    assert up["netback"] > base["netback"]
    over = run(client, "wti-cushing", "gc-deep-a", price_overrides={"gasoline": 0})
    assert over["netback"] < base["netback"]


def test_bad_inputs_are_422(client):
    r = client.post(
        "/v1/runs",
        json={"crude_id": "wti-cushing", "refinery_id": "gc-deep-a", "price_deltas": {"x": 1}},
    )
    assert r.status_code == 422 and "Unknown price key" in r.json()["detail"]
    r = client.post(
        "/v1/runs",
        json={"crude_id": "wti-cushing", "refinery_id": "gc-deep-a", "outages": ["teleporter"]},
    )
    assert r.status_code == 422
    r = client.post("/v1/runs", json={"crude_id": "wti-cushing"})
    assert r.status_code == 422
    r = client.post(
        "/v1/runs", json={"crude_id": "wti-cushing", "refinery_id": "gc-deep-a", "extra": 1}
    )
    assert r.status_code == 422


def test_shadow_prices_reported_on_binding_units(client):
    r = run(client, "maya", "gc-deep-a")
    coker = [c for c in r["binding_constraints"] if c["name"] == "coker_capacity"]
    assert coker and coker[0]["shadow_price"] > 0


def test_best_homes_ranked(client):
    r = client.get("/v1/crudes/maya/best-homes").json()
    nbs = [i["netback"] for i in r["items"]]
    assert nbs == sorted(nbs, reverse=True)
    assert [i["rank"] for i in r["items"]] == list(range(1, len(nbs) + 1))
    # Heavy sour crude belongs at deep conversion, not at simple plants.
    assert r["items"][0]["archetype"] in ("fcc_coker", "hydrocracking")
    assert {e["id"] for e in r["infeasible"]} >= {"ak-topping-a", "rm-hydroskim-a"}
    assert all(i["reason"] for i in r["items"])


def test_best_homes_filters_and_limit(client):
    r = client.get("/v1/crudes/wti-cushing/best-homes", params={"limit": 2}).json()
    assert len(r["items"]) == 2
    r = client.get("/v1/crudes/wti-cushing/best-homes", params={"padd": 5}).json()
    assert all(i["padd"] == 5 for i in r["items"])
    assert client.get("/v1/crudes/wti-cushing/best-homes?limit=0").status_code == 422


def test_best_crudes_ranked(client):
    r = client.get("/v1/refineries/gc-deep-a/best-crudes", params={"limit": 50}).json()
    vals = [i["value_vs_benchmark"] for i in r["items"]]
    assert vals == sorted(vals, reverse=True)
    assert "doba" in {e["id"] for e in r["infeasible"]}
    assert r["refinery"]["id"] == "gc-deep-a"


def test_matrix_by_archetype(client):
    r = client.get("/v1/matrix").json()
    assert r["axis"] == "archetype"
    assert len(r["values"]) == len(r["rows"])
    assert all(len(row) == len(r["columns"]) for row in r["values"])
    assert len(r["cells"]) == len(r["rows"]) * len(r["columns"])
    wti = r["values"][r["rows"].index("wti-cushing")]
    assert all(v == 0 for v in wti)
    doba = r["values"][r["rows"].index("doba")]
    assert all(v is None for v in doba)


def test_matrix_by_refinery_subset(client):
    r = client.get(
        "/v1/matrix",
        params=[
            ("axis", "refinery"),
            ("metric", "netback"),
            ("crude_id", "maya"),
            ("crude_id", "bakken"),
            ("refinery_id", "gc-deep-a"),
        ],
    ).json()
    assert r["rows"] == ["maya", "bakken"] and r["columns"] == ["gc-deep-a"]
    assert r["values"][0][0] == r["cells"][0]["netback"]


def test_matrix_post_with_prices(client):
    base = client.get("/v1/matrix", params={"metric": "netback"}).json()
    up = client.post("/v1/matrix", json={"metric": "netback", "price_deltas": {"lpg": 20}}).json()
    i = base["rows"].index("wti-cushing")
    assert all(u > b for u, b in zip(up["values"][i], base["values"][i], strict=True))
