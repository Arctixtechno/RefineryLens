def scenario(client, **body):
    r = client.post("/v1/scenarios", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_diesel_crack_scenario_raises_netbacks(client):
    r = scenario(client, name="diesel +5", price_deltas={"ulsd": 5})
    assert r["name"] == "diesel +5"
    feasible = [c for c in r["cells"] if c["delta"] is not None]
    assert feasible and all(c["delta"] >= 0 for c in feasible)
    # Every plant with a diesel hydrotreater gains.
    assert all(c["delta"] > 0 for c in feasible if c["refinery_id"] != "ak-topping-a")
    gains = [s["mean_delta_value_vs_benchmark"] for s in r["crude_summary"]]
    known = [g for g in gains if g is not None]
    assert known == sorted(known, reverse=True)


def test_coker_outage_hurts_heavy_crudes_most(client):
    r = scenario(client, outages=[{"unit": "coker", "archetype": "fcc_coker"}])
    by = {s["crude_id"]: s for s in r["crude_summary"]}
    assert by["wcs"]["mean_delta_netback"] < by["bakken"]["mean_delta_netback"]
    # Plants outside the archetype are untouched.
    hc = [c for c in r["cells"] if c["refinery_id"] == "gc-hydrocrack-a" and c["delta"] is not None]
    assert hc and all(c["delta"] == 0 for c in hc)


def test_outage_scoped_to_one_refinery(client):
    r = scenario(
        client,
        outages=[{"unit": "fcc", "refinery_id": "gc-fcc-a"}],
        crude_ids=["wti-cushing", "mars"],
        refinery_ids=["gc-fcc-a", "mw-fcc-a"],
    )
    assert len(r["cells"]) == 4
    for c in r["cells"]:
        if c["refinery_id"] == "mw-fcc-a" and c["delta"] is not None:
            assert c["delta"] == 0
        if c["refinery_id"] == "gc-fcc-a" and c["crude_id"] == "wti-cushing":
            assert c["delta"] < 0


def test_scenario_validation(client):
    bad = {"outages": [{"unit": "fcc", "refinery_id": "gc-fcc-a", "archetype": "fcc"}]}
    assert client.post("/v1/scenarios", json=bad).status_code == 422
    bad = {"outages": [{"unit": "fcc", "refinery_id": "nope"}]}
    assert client.post("/v1/scenarios", json=bad).status_code == 404
    assert client.post("/v1/scenarios", json={"crude_ids": ["nope"]}).status_code == 404


def test_new_grade_estimator(client):
    r = client.post("/v1/new-grade", json={"api": 30, "sulfur_wt": 0.2, "name": "Test Grade"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["crude"]["synthetic"] is True
    assert body["crude"]["api"] == 30
    assert body["items"] and body["items"][0]["rank"] == 1
    assert client.post("/v1/new-grade", json={"api": 200, "sulfur_wt": 1}).status_code == 422
