# /// script
# dependencies = ["numpy", "shapely>=2"]
# ///
"""Add map labels to data/labels_manual.json, the hand-curated label list the build writes into
the world (see build_preset.py; adjust them in game with Worldbuilder, then import them back).

Each name is looked up in Natural Earth (regions, seas, lakes); all its polygons together (Asia
and Polynesia come in pieces) give the label's geographic centre: the area-weighted centre of
the shape on the globe. Size follows vanilla (2.4 x the distance to the edge in tiles, max 200).

    uv run tools/add_labels.py "Africa" "North America" "Polynesia"
    uv run tools/add_labels.py --file names.txt        # one name per line; extra columns ignored
                                                        # if the name is the last column
Names already in the file are left as they are (your adjustments win).

Only well-known names are added: English Wikipedia views a year >= MIN_VIEWS, the higher of the
article Natural Earth links (data/ne_pageviews.json) and the article with the label's own name
(asked online: some Natural Earth links point at the wrong item). --all skips the filter."""
import json, math, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from pathlib import Path
import numpy as np
import shapely
from shapely.geometry import shape
from shapely.ops import polylabel, unary_union

ROOT = Path(__file__).resolve().parent.parent
DST = ROOT / "data/labels_manual.json"
TILE_KM = 31.5
MIN_VIEWS = 30_000                    # same bar as the label map's "well known only"
UA = {"User-Agent": "rimworld-earth-preset-builder/0.1 (map labels; non-commercial)"}
SOURCES = [("ne_10m_geography_regions_polys", "NAME", "NAME_EN", "FEATURECLA", "WIKIDATAID"),
           ("ne_10m_geography_marine_polys", "name", "name_en", "featurecla", "wikidataid"),
           ("ne_10m_lakes", "name", "name_en", "featurecla", "wikidataid")]
# Natural Earth class -> the game's FeatureDef (only its name shows; there is no "continent" def)
DEF = {"continent": "Island", "island": "Island", "island group": "Archipelago", "peninsula": "Peninsula",
       "pen/cape": "Peninsula", "isthmus": "Peninsula", "range/mtn": "MountainRange", "plateau": "MountainRange",
       "foothills": "MountainRange", "gorge": "MountainRange", "desert": "Desert", "wetlands": "TemperateSwamp",
       "delta": "TemperateSwamp", "tundra": "Tundra", "ocean": "Ocean", "sea": "Sea", "bay": "Bay", "gulf": "Bay",
       "sound": "Bay", "inlet": "Bay", "fjord": "Bay", "lagoon": "Bay", "strait": "Sea", "channel": "Sea",
       "generic": "Sea", "lake": "Lake", "reservoir": "Lake", "alkaline lake": "Lake"}


def nice(n):
    n = " ".join((n or "").split())
    if n.isupper():
        small = {"of", "the", "de", "del", "and", "da", "do", "al"}
        n = " ".join(w if i and w in small else w.capitalize() for i, w in enumerate(n.lower().split()))
    n = re.sub(r"\bIs\.$", "Islands", n); n = re.sub(r"\bI\.$", "Island", n)
    return n[:1].upper() + n[1:]


def key(n):
    n = unicodedata.normalize("NFKD", nice(n)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", n.lower())


# a label name -> the Natural Earth names that make it up (spellings, or a group of its parts)
ALIASES = {"Malacca Strait": ["Strait of Malacca"], "Gulf of St. Lawrence": ["Gulf of Saint Lawrence"],
           "Kyzylkum Desert": ["Kyzyl Kum"], "Karakum Desert": ["Garagum Desert"], "Zanzibar": ["Zanzibar Island"], "Taihu": ["Tai Hu"], "Crozet Islands": ["Îles Crozet"], "Qinghai Lake": ["Qinghai Hu"], "Åland Islands": ["Åland"], "Lake Titicaca": ["Titicaca"],
           "Andaman and Nicobar Islands": ["Andaman Islands", "Nicobar Islands", "N. Andaman", "Middle Andaman",
                                           "S. Andaman", "South Andaman Island", "Little Andaman", "Great Nicobar", "Car Nicobar"]}
# in neither Natural Earth nor Wikidata's list: (lon, lat, def, size)
# Also wins over a wrong match: Natural Earth's Channel Islands are California's.
PLACES = {"Celtic Sea": (-8.0, 50.0, "Sea", 18), "Maldives": (73.3, 3.5, "Archipelago", 8),
          "Channel Islands": (-2.4, 49.35, "Archipelago", 4),
          "Inner Niger Delta": (-4.3, 14.8, "TemperateSwamp", 6),   # Wikidata has a point, no area
          "Iranian Plateau": (56.0, 32.5, "MountainRange", 60)}   # Wikidata's point is near Mashhad
# names shared by several places: only shapes inside these bounds (lon0, lon1, lat0, lat1) count
BOUNDS = {"Sierra Nevada": (-125, -114, 34, 42),    # California's, not Spain's
          "Blue Mountains": (149, 151.5, -35, -32.5)}  # Australia's, not Jamaica's or Oregon's
WD_DEF = {"range": "MountainRange", "desert": "Desert", "forest": "TemperateForest", "island": "Island",
          "archipelago": "Archipelago", "peninsula": "Peninsula", "plain": "Island", "plateau": "MountainRange",
          "valley": "Island", "delta": "TemperateSwamp", "wetland": "TemperateSwamp", "lake": "Lake", "sea": "Sea", "bay": "Bay"}


def axis_angle(xs, ys, lon0, lat0):
    """Long, narrow shapes (Andes, Urals, Japan) start tilted along their main axis, degrees
    counter-clockwise from east; 0 when the shape is roundish or the tilt would be steep."""
    if len(xs) < 12: return 0.0, 0.0
    X = (((xs - lon0 + 180) % 360) - 180) * 111.0 * np.cos(np.radians(ys)); Y = (ys - lat0) * 111.0
    ev, evec = np.linalg.eigh(np.cov(np.vstack([X, Y])))
    length_km = 2 * math.sqrt(3 * ev[1])
    if ev[0] <= 0 or math.sqrt(ev[1] / ev[0]) < 2.2: return 0.0, length_km
    a = (math.degrees(math.atan2(evec[1, 1], evec[0, 1])) + 90) % 180 - 90
    return (round(a, 1) if 12 <= abs(a) <= 65 else 0.0), length_km


def centre(geom):
    """Area-weighted centre on the sphere: sample the shape on a 0.25 deg grid, weight by cos(lat).
    Returns lon, lat and the sample points (for the axis)."""
    x0, y0, x1, y1 = geom.bounds
    step = 0.25 if (x1 - x0) * (y1 - y0) < 2000 else 0.5
    xs, ys = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    xs, ys = xs.ravel(), ys.ravel()
    inside = shapely.contains_xy(geom, xs, ys)
    if not inside.any():
        p = geom.representative_point(); return p.x, p.y, np.array([]), np.array([])
    lo, la = np.radians(xs[inside]), np.radians(ys[inside])
    v = (np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], 1) * np.cos(la)[:, None]).sum(0)
    return math.degrees(math.atan2(v[1], v[0])), math.degrees(math.asin(v[2] / np.linalg.norm(v))), xs[inside], ys[inside]


def title_views(titles):
    """{title: English Wikipedia views a year} (last 60 days, scaled), following redirects.
    50 titles a request, following continuations; waits out rate limits (HTTP 429)."""
    out = {}
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        q = {"action": "query", "prop": "pageviews", "titles": "|".join(batch), "redirects": 1, "format": "json", "formatversion": 2}
        alias, per = {t: t for t in batch}, {}
        while True:
            for attempt in range(8):
                try:
                    with urllib.request.urlopen(urllib.request.Request("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q), headers=UA), timeout=60) as r:
                        res = json.load(r); break
                except urllib.error.HTTPError as e:
                    time.sleep(float(e.headers.get("retry-after") or 5 * (attempt + 1)) + 1)
                except (urllib.error.URLError, TimeoutError):
                    time.sleep(5 * (attempt + 1))
            else:
                print("  (Wikipedia unreachable: the rest scored by Natural Earth only)"); return out
            qr = res.get("query", {})
            for x in qr.get("normalized", []) + qr.get("redirects", []):
                for t, a in alias.items():
                    if a == x["from"]: alias[t] = x["to"]
            for pg in qr.get("pages", []):
                pv = pg.get("pageviews")
                if pv: per[pg["title"]] = round(sum(v or 0 for v in pv.values()) * 365 / len(pv))
            if "continue" not in res: break
            q.update(res["continue"]); time.sleep(0.5)
        for t in batch: out[t] = per.get(alias[t], 0)
        time.sleep(0.5)
    return out

args = sys.argv[1:]
show_all = "--all" in args
args = [a for a in args if a != "--all"]
if args[:1] == ["--file"]:
    wanted = [re.split(r"\t+|\s{2,}", l.strip())[-1] for l in open(args[1]) if l.strip()]
else:
    wanted = args
wanted = list(dict.fromkeys(nice(w) for w in wanted))

found = {}
ne_views = json.load(open(ROOT / "data/ne_pageviews.json"))["views"]
alias_of = {key(a): w for w in wanted for a in ALIASES.get(w, [])}
for fn, nk, ek, ck, qk in SOURCES:
    for f in json.load(open(ROOT / f"data/{fn}.geojson"))["features"]:
        p, g = f["properties"], f["geometry"]
        if not g: continue
        names = {key(p.get(nk) or ""), key(p.get(ek) or "")}
        for w in wanted:
            if key(w) in names or (names & {k for k, v in alias_of.items() if v == w}):
                if w in BOUNDS:
                    c, (x0, x1, y0, y1) = shape(g).representative_point(), BOUNDS[w]
                    if not (x0 <= c.x <= x1 and y0 <= c.y <= y1): continue
                e = found.setdefault(w, {"cls": str(p.get(ck) or "").lower(), "geoms": [], "views": 0})
                e["geoms"].append(shape(g)); e["views"] = max(e["views"], ne_views.get(p.get(qk), 0))

wd = {}
for e in json.load(open(ROOT / "data/wikidata_labels.json"))["items"]:
    if key(e["name"]) not in wd or (e.get("area_km2") or 0) > (wd[key(e["name"])].get("area_km2") or 0): wd[key(e["name"])] = e
data = json.load(open(DST)) if DST.exists() else {"_comment": "Hand-curated map labels written into the world by build_preset.py. "
                                                   "lon/lat = label centre, size = Worldbuilder size (1-200), angle = degrees counter-clockwise.",
                                                   "labels": []}
have = {key(l["name"]) for l in data["labels"]}
own = {} if show_all else title_views([w for w in wanted if w in found and key(w) not in have])
skipped = []
for w in wanted:
    if key(w) in have: print(f"  {w}: already there, kept"); continue
    if w in PLACES:
        x, y, d, size = PLACES[w]
        data["labels"].append({"name": w, "def": d, "lon": x, "lat": y, "size": size, "angle": 0.0}); print(f"  {w}: placed by hand at {x}, {y}"); continue
    if w not in found and key(w) in wd:
        e = wd[key(w)]; a = e.get("area_km2")
        size = int(max(4, min(200, round(2.4 * 0.6 * math.sqrt(a / math.pi) / TILE_KM)))) if a else 8
        d = WD_DEF.get(e["kind"], "Island")
        data["labels"].append({"name": w, "def": d, "lon": round(e["lon"], 2), "lat": round(e["lat"], 2), "size": size, "angle": 0.0})
        print(f"  {w}: Wikidata point ({e['kind']}) -> {d}, at {e['lon']:.1f}, {e['lat']:.1f}, size {size}"); continue
    if w not in found: print(f"  {w}: NOT FOUND in Natural Earth or Wikidata"); continue
    views = max(found[w]["views"], own.get(w, 0))
    if views < MIN_VIEWS and not show_all: skipped.append((w, views)); continue
    geom = unary_union(found[w]["geoms"])
    lon, lat, sx, sy = centre(geom)
    angle, length_km = axis_angle(sx, sy, lon, lat)
    part = max(geom.geoms, key=lambda q: q.area) if geom.geom_type == "MultiPolygon" else geom
    try: r_km = part.exterior.distance(polylabel(part, tolerance=0.1)) * 111.0 * math.cos(math.radians(lat))
    except Exception: r_km = 0
    size = int(max(1, min(200, round(2.4 * r_km / TILE_KM))))
    if angle:   # along its length the name may be bigger than the width allows (up to 2x, ~0.8 of the length)
        e_fit = 0.8 * length_km / TILE_KM * 30 / max(6, len(w))
        size = int(max(size, min(2 * size, np.interp(e_fit, [15, 40, 90, 150, 200], [10, 25, 50, 100, 200]))))
    if found[w]["cls"] in ("continent", "ocean"): size, angle = 200, 0.0
    d = DEF.get(found[w]["cls"], "Island")
    data["labels"].append({"name": w, "def": d, "lon": round(lon, 2), "lat": round(lat, 2), "size": size, "angle": angle})
    print(f"  {w}: {found[w]['cls']} -> {d}, centre {lon:.1f}, {lat:.1f}, size {size}" + (f", angle {angle}" if angle else ""))
json.dump(data, open(DST, "w"), ensure_ascii=False, indent=1)
for w, v in skipped: print(f"  {w}: SKIPPED, not well known ({v:,} views a year < {MIN_VIEWS:,}; --all to add anyway)")
print(f"{len(data['labels'])} labels in {DST}")
