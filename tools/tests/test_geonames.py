import geonames
from lands import land_of

ISO3 = {"PT": "PRT", "ES": "ESP", "CN": "CHN", "XK": "XKX"}


def row(name, cls, code, cc, adm1, pop, lat=38.0, lon=-9.0):
    cols = ["1", name, name, "", str(lat), str(lon), cls, code, cc, "", adm1, "", "", "", str(pop)] + [""] * 4
    return "\t".join(cols)


def test_parse_row_keeps_towns():
    assert geonames.parse_row(row("Tomar", "P", "PPLA2", "PT", "21", 19000), ISO3) == (-9.0, 38.0, "Tomar", 19000, "PRT", "")


def test_parse_row_drops_districts_and_dead_places():
    for code in ("PPLX", "PPLH", "PPLQ", "PPLW"):
        assert geonames.parse_row(row("X", "P", code, "PT", "21", 5000), ISO3) is None
    assert geonames.parse_row(row("X", "A", "ADM2", "PT", "21", 5000), ISO3) is None


def test_regions_land_where_natural_earth_puts_them():
    r = geonames.parse_row(row("Girona", "P", "PPLA2", "ES", "56", 100000, 41.98, 2.82), ISO3)
    assert land_of(r[4], r[5], r[0], r[1]) == "catalonia"
    r = geonames.parse_row(row("Kashgar", "P", "PPLA2", "CN", "13", 500000, 39.47, 75.99), ISO3)
    assert land_of(r[4], r[5], r[0], r[1]) == "inner_asia"
    r = geonames.parse_row(row("Tomar", "P", "PPLA2", "PT", "21", 19000, 39.6, -8.41), ISO3)
    assert land_of(r[4], r[5], r[0], r[1]) == "portugal"


def test_load_places_real_file_portugal():
    import pathlib, pytest
    root = pathlib.Path(__file__).resolve().parents[2]
    if not (root / "data/geonames/cities1000.txt").exists():
        pytest.skip("GeoNames not downloaded (uv run tools/fetch_geonames.py)")
    places = geonames.load_places(root / "data/geonames", {"lon": (-10, -6), "lat": (36.9, 42.2)})
    assert len([p for p in places if p[4] == "PRT"]) > 300
    assert [p[3] for p in places] == sorted((p[3] for p in places), reverse=True)
