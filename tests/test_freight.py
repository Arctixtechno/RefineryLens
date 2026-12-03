"""Tests for the freight module (illustrative rate card)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import pytest

from refinerylens.freight import (
    DEFAULT_RATES,
    LOCATIONS,
    NoRouteError,
    RouteOptions,
    UnknownLocationError,
    destination_for_padd,
    destination_for_refinery,
    destinations,
    freight_table,
    freight_usd_per_bbl,
    loading_ports,
    make_freight_fn,
    origins_for_assay,
    quote,
    quote_for,
)
from refinerylens.freight.__main__ import main as cli_main
from refinerylens.freight.routing import sea_pairs
from refinerylens.freight.voyage import pick_route, sea_routes, voyage_cost

FOREIGN_SEA = [
    "guyana_liza",
    "brazil_santos",
    "nigeria_bonny",
    "angola_offshore",
    "saudi_ras_tanura",
    "iraq_basrah",
]


# ---------------------------------------------------------------- distance table


def test_every_sea_pair_has_all_three_routes():
    for o, d in sea_pairs():
        names = {r.route for r in sea_routes(o, d)}
        assert names == {"open", "no_suez", "no_canals"}, (o, d)


def test_closing_canals_never_shortens_a_route():
    for o, d in sea_pairs():
        r = {x.route: x for x in sea_routes(o, d)}
        assert r["open"].distance_nm <= r["no_suez"].distance_nm <= r["no_canals"].distance_nm
        assert r["no_canals"].canals == ()
        assert "suez" not in r["no_suez"].canals


@pytest.mark.parametrize(
    ("o", "d", "lo", "hi"),
    [
        ("guyana_liza", "padd3_houston", 2_000, 3_000),
        ("nigeria_bonny", "padd3_houston", 5_500, 6_800),
        ("saudi_ras_tanura", "padd3_houston", 11_500, 13_000),  # via the Cape
        ("brazil_santos", "padd1_ny_harbor", 4_500, 5_300),
        ("padd3_houston", "padd5_la", 4_200, 4_800),  # via Panama
    ],
)
def test_distances_in_known_ranges(o, d, lo, hi):
    assert lo <= quote(o, d).distance_nm <= hi


def test_table_matches_searoute_when_installed():
    searoute = pytest.importorskip("searoute")
    a, b = LOCATIONS["nigeria_bonny"], LOCATIONS["padd1_ny_harbor"]
    live = searoute.searoute([a.lon, a.lat], [b.lon, b.lat], units="naut").properties["length"]
    stored = pick_route("nigeria_bonny", "padd1_ny_harbor", "Aframax").distance_nm
    assert stored == pytest.approx(live, rel=0.01)


# ---------------------------------------------------------------- voyage costs


def test_vlcc_cannot_use_suez_laden_or_panama():
    r = pick_route("saudi_ras_tanura", "padd3_houston", "VLCC")
    assert r.canals == ()
    assert pick_route("saudi_ras_tanura", "padd1_ny_harbor", "Suezmax").canals == ("suez",)


def test_avoid_suez_option():
    base = quote("saudi_ras_tanura", "padd1_ny_harbor")
    avoid = quote("saudi_ras_tanura", "padd1_ny_harbor", options=RouteOptions(avoid_suez=True))
    assert "suez" in base.legs[0].canals
    assert all("suez" not in leg.canals for leg in avoid.legs)
    assert avoid.usd_per_bbl > base.usd_per_bbl


def test_cost_breakdown_adds_up():
    c = voyage_cost("nigeria_bonny", "padd3_louisiana", "VLCC", DEFAULT_RATES)
    assert c is not None
    assert sum(c.breakdown_usd_bbl.values()) == pytest.approx(c.usd_per_bbl)
    assert c.total_days > c.sea_days > 0
    # Hand check of the hire line: TCE * days / barrels
    assert c.breakdown_usd_bbl["hire"] == pytest.approx(45_000 * c.total_days / 2_000_000)


def test_economies_of_scale_on_long_haul():
    rates = DEFAULT_RATES
    costs = {
        v: voyage_cost("saudi_ras_tanura", "padd3_louisiana", v, rates).usd_per_bbl
        for v in ("VLCC", "Suezmax", "Aframax")
    }
    assert costs["VLCC"] < costs["Suezmax"] < costs["Aframax"]


def test_cost_rises_with_distance():
    near = freight_usd_per_bbl("guyana_liza", "padd3_louisiana", vessel="VLCC")
    mid = freight_usd_per_bbl("nigeria_bonny", "padd3_louisiana", vessel="VLCC")
    far = freight_usd_per_bbl("saudi_ras_tanura", "padd3_louisiana", vessel="VLCC")
    assert 0 < near < mid < far


def test_higher_rates_raise_freight():
    hot = DEFAULT_RATES.with_tce(VLCC=90_000, Suezmax=80_000, Aframax=70_000)
    hot = replace(hot, label="illustrative-hot")
    base = freight_usd_per_bbl("brazil_santos", "padd3_houston")
    assert freight_usd_per_bbl("brazil_santos", "padd3_houston", rates=hot) > base
    assert quote("brazil_santos", "padd3_houston", rates=hot).rates_label == "illustrative-hot"


def test_vessel_access_limits():
    # No VLCC into New York Harbor; forcing one routes it via LOOP plus Jones Act.
    assert voyage_cost("guyana_liza", "padd1_ny_harbor", "VLCC", DEFAULT_RATES) is None
    forced = quote("guyana_liza", "padd1_ny_harbor", vessel="VLCC")
    assert [leg.vessel for leg in forced.legs] == ["VLCC", "JonesAct"]
    assert quote("brazil_santos", "padd5_puget").vessel_class == "Aframax"
    # LOOP takes a VLCC directly, so it beats Houston, which needs lightering.
    loop = quote("nigeria_bonny", "padd3_louisiana")
    hou = quote("nigeria_bonny", "padd3_houston")
    assert loop.vessel_class == "VLCC" and loop.breakdown_usd_bbl["lightering"] == 0
    assert hou.breakdown_usd_bbl["lightering"] > 0


def test_no_vlcc_lightering_option():
    q = quote("nigeria_bonny", "padd3_houston", options=RouteOptions(allow_vlcc_lightering=False))
    assert q.breakdown_usd_bbl.get("lightering", 0.0) == 0.0
    assert (
        voyage_cost(
            "nigeria_bonny",
            "padd3_houston",
            "VLCC",
            DEFAULT_RATES,
            RouteOptions(allow_vlcc_lightering=False),
        )
        is None
    )


# ---------------------------------------------------------------- routing


def test_every_origin_reaches_every_destination():
    for o in loading_ports():
        for d in destinations():
            q = quote(o.id, d.id)
            assert math.isfinite(q.usd_per_bbl) and q.usd_per_bbl >= 0, (o.id, d.id)
            assert q.usd_per_bbl == pytest.approx(sum(leg.usd_per_bbl for leg in q.legs))


def test_domestic_sea_moves_use_jones_act():
    q = quote("padd3_houston", "padd1_ny_harbor")
    assert [leg.vessel for leg in q.legs] == ["JonesAct"]
    # Importing to the East Coast is cheaper than shipping Gulf crude there.
    assert quote("nigeria_bonny", "padd1_ny_harbor").usd_per_bbl < q.usd_per_bbl


def test_canada_by_pipeline():
    chi = quote("canada_hardisty", "padd2_chicago")
    assert [leg.mode for leg in chi.legs] == ["pipeline"]
    assert chi.vessel_class is None
    la = quote("canada_hardisty", "padd5_la")
    assert [leg.mode for leg in la.legs] == ["pipeline", "sea"]
    assert la.legs[0].destination == "canada_westridge"


def test_inland_reached_through_gulf_hub():
    q = quote("guyana_liza", "padd2_chicago")
    assert q.legs[0].mode == "sea" and q.legs[-1].mode == "pipeline"


def test_same_location_is_free():
    assert freight_usd_per_bbl("usgc_houston", "padd3_houston") == 0.0


def test_aliases_and_bad_ids():
    assert quote("Liza", "LOOP").origin == "guyana_liza"
    with pytest.raises(UnknownLocationError):
        quote("atlantis", "padd3_houston")
    with pytest.raises(NoRouteError):
        quote("padd1_ny_harbor", "padd3_houston")  # NY is not a loading point
    with pytest.raises(ValueError):
        quote("guyana_liza", "padd3_houston", vessel="JonesAct")


def test_freight_table_shape():
    rows = freight_table(["guyana_liza", "canada_hardisty"], ["padd3_houston", "padd5_la"])
    assert len(rows) == 4
    assert {r["origin"] for r in rows} == {"guyana_liza", "canada_hardisty"}
    assert all(r["rates"] == "illustrative-default" for r in rows)


def test_cli(capsys):
    assert cli_main(["quote", "guyana_liza", "padd1_ny_harbor"]) == 0
    out = capsys.readouterr().out
    assert "guyana_liza -> padd1_ny_harbor" in out and "illustrative" in out


# ---------------------------------------------------------------- engine adapter


@dataclass
class FakeAssay:
    name: str
    meta: dict = field(default_factory=dict)


@dataclass
class FakeRefinery:
    name: str
    state: str | None = None
    padd: int | None = None
    city: str | None = None
    freight_destination: str | None = None


def test_destination_for_refinery_rules():
    assert (
        destination_for_refinery(FakeRefinery("x", freight_destination="loop")) == "padd3_louisiana"
    )
    assert (
        destination_for_refinery(FakeRefinery("x", state="TX", city="Corpus Christi"))
        == "padd3_corpus"
    )
    assert (
        destination_for_refinery(FakeRefinery("Motiva Port Arthur", state="TX")) == "padd3_beaumont"
    )
    assert (
        destination_for_refinery(FakeRefinery("x", state="CA", city="Martinez")) == "padd5_sf_bay"
    )
    assert destination_for_refinery(FakeRefinery("x", state="NJ")) == "padd1_ny_harbor"
    assert destination_for_refinery({"name": "x", "padd": 4}) == "padd4_rockies"
    # A Richmond outside California does not map to San Francisco Bay.
    assert (
        destination_for_refinery(FakeRefinery("x", state="TX", city="Richmond")) == "padd3_houston"
    )
    with pytest.raises(UnknownLocationError):
        destination_for_refinery(FakeRefinery("x"))


def test_destination_for_padd():
    assert [destination_for_padd(p) for p in range(1, 6)] == [
        "padd1_philadelphia",
        "padd2_chicago",
        "padd3_houston",
        "padd4_rockies",
        "padd5_la",
    ]
    with pytest.raises(UnknownLocationError):
        destination_for_padd(9)


def test_origins_for_assay():
    assert origins_for_assay(FakeAssay("a", {"load_port": "bonny"})) == ("nigeria_bonny",)
    assert origins_for_assay(FakeAssay("a", {"origin": "Guyana"})) == ("guyana_liza",)
    assert "us_cushing" in origins_for_assay({"meta": {"origin": "USA"}})
    with pytest.raises(UnknownLocationError):
        origins_for_assay(FakeAssay("a", {"origin": "Atlantis"}))


def test_make_freight_fn_matches_quote_and_picks_cheapest_origin():
    fn = make_freight_fn()
    assay = FakeAssay("Liza", {"load_port": "guyana_liza"})
    ref = FakeRefinery("Bayway", state="NJ")
    assert fn(assay, ref) == pytest.approx(quote("guyana_liza", "padd1_ny_harbor").usd_per_bbl)
    # Domestic crude at a Houston refinery comes from the Houston hub at zero freight.
    assert fn(FakeAssay("WTI", {"origin": "United States"}), FakeRefinery("h", state="TX")) == 0
    assert quote_for(assay, ref).vessel_class == "Suezmax"


def test_make_freight_fn_unknown_handling(caplog):
    assay = FakeAssay("Mystery", {"origin": "Atlantis"})
    ref = FakeRefinery("r", padd=3)
    assert make_freight_fn()(assay, ref) == 0.0
    assert "freight unavailable" in caplog.text
    assert math.isnan(make_freight_fn(on_unknown="nan")(assay, ref))
    with pytest.raises(UnknownLocationError):
        make_freight_fn(on_unknown="raise")(assay, ref)


def test_freight_enters_netback_as_a_subtraction():
    """The agreed contract: netback = GPW - OPEX - freight."""
    gpw, opex = 82.40, 4.10
    fn = make_freight_fn()
    f = fn(FakeAssay("Bonny Light", {"origin": "Nigeria"}), FakeRefinery("p", state="PA"))
    netback = gpw - opex - f
    assert 0 < f < 10
    assert netback == pytest.approx(
        gpw - opex - quote("nigeria_bonny", "padd1_philadelphia").usd_per_bbl
    )
