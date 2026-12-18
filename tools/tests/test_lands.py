from lands import LANDS, land_of
import json, pathlib

def test_spot_checks():
    assert land_of("PRT", "Lisboa", -9.1, 38.7) == "portugal"
    assert land_of("ESP", "Cataluña", 2.17, 41.39) == "catalonia"
    assert land_of("ESP", "Comunidad de Madrid", -3.7, 40.4) == "castile"
    assert land_of("RUS", "", 37.6, 55.7) == "muscovy"
    assert land_of("RUS", "", 104.3, 52.3) == "siberia_east"
    assert land_of("USA", "", -74.0, 40.7) == "us_northeast"
    assert land_of("USA", "", -149.9, 61.2) == "alaska"
    assert land_of("CHN", "Xinjiang", 87.6, 43.8) == "inner_asia"
    assert land_of("CHN", "Guangdong", 113.3, 23.1) == "south_china"
    assert land_of("IND", "", 80.3, 13.1) == "deccan"
    assert land_of("BRA", "", -60.0, -3.1) == "amazon"

def test_ids_and_continents():
    assert len(LANDS) == 67
    assert {l["continent"] for l in LANDS} == {"europe", "asia", "africa", "americas", "oceania"}

def test_every_populated_place_has_a_land():
    root = pathlib.Path(__file__).resolve().parents[2]
    feats = json.load(open(root / "data/ne_10m_populated_places.geojson"))["features"]
    missing = {f["properties"]["ADM0_A3"] for f in feats
               if land_of(f["properties"]["ADM0_A3"], f["properties"].get("ADM1NAME") or "", f["properties"]["LONGITUDE"], f["properties"]["LATITUDE"]) is None}
    assert missing <= {"ATA"}, sorted(missing)


def test_hub_towns_carry_land():
    import roads
    root = pathlib.Path(__file__).resolve().parents[2]
    hubs = roads.load_hubs(root / "data/ne_10m_populated_places.geojson", {"lon": (-10, 5), "lat": (36, 44)})
    assert all(len(h) == 6 for h in hubs)
    lisbon = next(h for h in hubs if h[2] == "Lisbon")
    assert lisbon[4] == "PRT"


def test_spread_towns_keeps_hubs_and_spaces_the_rest():
    import roads
    nbrs = {i: [j for j in (i - 1, i + 1) if 0 <= j < 10] for i in range(10)}   # a line of 10 tiles
    hubs = [(0, "Hub", 5_000_000, "a")]
    places = [(0, "SameTile", 900, "a"), (1, "NextToHub", 800, "a"), (2, "Two", 700, "a"),
              (3, "NextToTwo", 600, "a"), (6, "Six", 500, "b")]
    towns = roads.spread_towns(hubs, places, nbrs)
    assert [t[1] for t in towns] == ["Hub", "Two", "Six"]


def test_more_towns_one_per_tile_and_not_on_towns():
    import roads
    towns = [(0, "Hub", 5_000_000, "a")]
    places = [(0, "OnHub", 900, "a"), (1, "NextToHub", 800, "a"), (1, "SameTile", 700, "a"), (2, "Two", 600, "a")]
    assert [t[1] for t in roads.more_towns(towns, places)] == ["NextToHub", "Two"]


def test_nearest_land_fills_unknown_country():
    import roads
    ref = [(21.17, 42.67, "balkans"), (-9.1, 38.7, "portugal")]
    out = roads.nearest_land([(5, "Prizren", 85000, "-", 20.74, 42.21), (6, "Tomar", 19000, "portugal", -8.4, 39.6)], ref)
    assert [p[3] for p in out] == ["balkans", "portugal"]


def test_names_are_escaped():
    from xml.sax.saxutils import escape
    assert escape("A & B <x>") == "A &amp; B &lt;x&gt;"


def test_natural_earth_places_already_in_towns_are_left_out():
    import roads
    towns = [(5, "Hub", 1000, "a")]          # the hub, snapped onto a road tile
    places = [(6, "Hub", 1000, "a"), (7, "Other", 10, "a")]
    assert [p[1] for p in roads.not_in_towns(places, towns)] == ["Other"]


def test_geonames_copies_of_a_natural_earth_town_are_dropped():
    import numpy as np, roads
    lon = np.array([0.0, 0.0, 0.0])
    lat = np.array([0.0, 0.4, 2.0])          # tile 1 ~44 km from tile 0, tile 2 ~222 km
    ne = [(0, "Ankara", 3_500_000, "anatolia")]
    extra = [(1, "Ankara", 3_000_000, "anatolia"), (2, "Ankara", 5000, "anatolia"), (1, "Polatlı", 90000, "anatolia")]
    assert [(p[0], p[1]) for p in roads.drop_copies(extra, ne, lon, lat)] == [(2, "Ankara"), (1, "Polatlı")]
