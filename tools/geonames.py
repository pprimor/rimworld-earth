"""GeoNames towns of 1,000+ people (data/geonames/cities1000.txt, tools/fetch_geonames.py) as
extra faction base sites, in the same shape as roads.load_hubs:
(lon, lat, name, population, country ISO3, Natural Earth ADM1NAME or "")."""

# Regions lands.land_of looks at, from GeoNames (country, admin1 code) to Natural Earth's ADM1NAME
ADM1_TO_NE = {
    ("ES", "56"): "Cataluña", ("ES", "60"): "Comunidad Valenciana",
    ("ES", "07"): "Islas Baleares", ("ES", "52"): "Aragón",
    ("CN", "13"): "Xinjiang", ("CN", "14"): "Xizang", ("CN", "06"): "Qinghai",
}
# city districts, historical, abandoned and destroyed places
_SKIP_CODES = {"PPLX", "PPLH", "PPLQ", "PPLW"}


def parse_row(line, iso3):
    """One cities1000 row as a place tuple, or None when it is not a living town."""
    c = line.rstrip("\n").split("\t")
    if len(c) < 15 or c[6] != "P" or c[7] in _SKIP_CODES:
        return None
    cc = c[8]
    return (float(c[5]), float(c[4]), c[1], int(c[14] or 0), iso3.get(cc, ""), ADM1_TO_NE.get((cc, c[10]), ""))


def load_iso3(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        if line.startswith("#"): continue
        c = line.split("\t")
        if len(c) > 1: out[c[0]] = c[1]
    return out


def load_places(directory, region):
    """Towns inside the region box, biggest first."""
    iso3 = load_iso3(directory / "countryInfo.txt")
    out = []
    for line in open(directory / "cities1000.txt", encoding="utf-8"):
        p = parse_row(line, iso3)
        if p is None: continue
        if region["lon"][0] <= p[0] <= region["lon"][1] and region["lat"][0] <= p[1] <= region["lat"][1]:
            out.append(p)
    out.sort(key=lambda p: (-p[3], p[2]))
    return out
