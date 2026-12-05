# /// script
# dependencies = ["numpy", "scipy", "pillow", "shapely>=2"]
# ///
"""A reference map for placing labels by hand in Worldbuilder: our own tiles (biomes, relief,
rivers) with every Natural Earth and Wikidata name on top, shown as you zoom like a web map
(Natural Earth's own min_label zoom). Hover a name for its rank, how well known it is (English
Wikipedia views a year) and a suggested Worldbuilder size; the cursor readout gives lon/lat.

    uv run tools/label_map.py ["Real Earth"]   ->  out/label_map/index.html (opens in a browser)
"""
import base64, csv, json, math, re, sys, zlib
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
import shapely
from shapely.geometry import shape
from shapely.ops import polylabel

ROOT = Path(__file__).resolve().parent.parent
RW = Path.home() / "Library/Application Support/RimWorld"
sys.path.insert(0, str(ROOT / "tools"))
from presets import find_preset
OUT = ROOT / "out/label_map"
W = 8192                                     # base map width, px (~5 km a pixel; tiles are ~31 km)
TILE_KM = 31.5

# ---- base map: the preset's tiles, equirectangular -------------------------------------------
txt = (find_preset(sys.argv[1] if len(sys.argv) > 1 else "Real Earth") / "TerrainData.xml").read_text(encoding="utf-8-sig")
L = {k: zlib.decompress(base64.b64decode("".join(v.split())), -15) for k, v in re.findall(r"<(tile\w+)Deflate>(.*?)</\1Deflate>", txt, re.S)}
biome = np.frombuffer(L["tileBiome"], "<u2")
elev = np.frombuffer(L["tileElevation"], "<u2").astype(float) - 8192
defs = {(r["kind"], int(r["shortHash"])): r["defName"] for r in csv.DictReader(open(RW / "EarthDump/defs.csv"))}
lon, lat, nb = [], [], []
for row in csv.reader(open(sorted((RW / "EarthDump").glob("tiles_*.csv"))[-1])):
    if row[0] == "id": continue
    lon.append(float(row[1])); lat.append(float(row[2])); nb.append([int(x) for x in row[3].split()])
lon, lat = np.radians(lon), np.radians(lat)
xyz = lambda lo, la: np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)
tree = cKDTree(xyz(lon, lat))
MAP = {"Ocean": "#36445c", "Lake": "#4a6283", "SeaIce": "#d5dbe2", "IceSheet": "#eceff2",
       "TemperateForest": "#7d8448", "BorealForest": "#5d6d4c", "TropicalRainforest": "#5b7a3c",
       "AridShrubland": "#b08f66", "Desert": "#c4a77c", "ExtremeDesert": "#d0b489",
       "Tundra": "#9a9888", "ColdBog": "#6f7c6c", "TemperateSwamp": "#687456", "TropicalSwamp": "#587052"}
hexrgb = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float)
names = [defs.get(("biome", b), "") for b in biome]
rgb = np.array([hexrgb(MAP.get(n, "#9a8a6a")) for n in names])
land = ~np.isin(names, ["Ocean", "Lake", "SeaIce"])
hi = (np.clip((elev - 1500) / 3000, 0, 1) * land)[:, None]
rgb = rgb * (1 - 0.35 * hi) + np.array([140, 128, 112]) * 0.35 * hi
river = np.zeros(len(biome), bool)
for o, a in zip(np.frombuffer(L["tileRiverOrigins"], "<i4"), np.frombuffer(L["tileRiverAdjacency"], "u1")):
    river[o] = river[nb[o][a]] = True
rgb[river & land] = rgb[river & land] * 0.55 + hexrgb("#5d7fae") * 0.45
H = W // 2
img = np.zeros((H, W, 3), np.uint8)
for y0 in range(0, H, 256):                                  # in bands: 33M pixels
    yy, xx = np.mgrid[y0:min(H, y0 + 256), 0:W]
    plo = np.radians((xx + 0.5) / W * 360 - 180); pla = np.radians(90 - (yy + 0.5) / H * 180)
    _, idx = tree.query(xyz(plo, pla).reshape(-1, 3))
    img[y0:y0 + yy.shape[0]] = rgb[idx].reshape(yy.shape + (3,)).astype(np.uint8)
OUT.mkdir(parents=True, exist_ok=True)
Image.fromarray(img).save(OUT / "base.jpg", quality=88)

# ---- names --------------------------------------------------------------------------------------
def nice(n):
    n = " ".join((n or "").split())
    if n.isupper():
        small = {"of", "the", "de", "del", "and", "da", "do", "al"}
        n = " ".join(w if i and w in small else w.capitalize() for i, w in enumerate(n.lower().split()))
    n = re.sub(r"\bIs\.$", "Islands", n); n = re.sub(r"\bI\.$", "Island", n)
    return n[:1].upper() + n[1:]

def suggest(inradius_km):
    """Worldbuilder size like vanilla's: 2.4 x the tile distance from the label to the edge."""
    return int(max(1, min(200, round(2.4 * inradius_km / TILE_KM))))

ne_views = json.load(open(ROOT / "data/ne_pageviews.json"))["views"] if (ROOT / "data/ne_pageviews.json").exists() else {}
items = []
for fn, src, nk, rk, ck, mk, qk in [("ne_10m_geography_regions_polys", "Natural Earth region", "NAME", "SCALERANK", "FEATURECLA", "MIN_LABEL", "WIKIDATAID"),
                                    ("ne_10m_geography_marine_polys", "Natural Earth sea", "name", "scalerank", "featurecla", "min_label", "wikidataid"),
                                    ("ne_10m_lakes", "Natural Earth lake", "name", "scalerank", "featurecla", "min_label", "wikidataid")]:
    for f in json.load(open(ROOT / f"data/{fn}.geojson"))["features"]:
        p, g = f["properties"], f["geometry"]
        if not g or not p.get(nk): continue
        if fn == "ne_10m_lakes" and (p.get(rk) or 99) > 6: continue
        geom = shape(g)
        part = max(geom.geoms, key=lambda q: q.area) if geom.geom_type == "MultiPolygon" else geom
        try: c = polylabel(part, tolerance=0.05)
        except Exception: c = part.representative_point()
        r_km = part.exterior.distance(c) * 111.0 * math.cos(math.radians(c.y)) if part.geom_type == "Polygon" else 0
        items.append(dict(n=nice(p.get("NAME_EN") or p[nk]), s=src, c=str(p.get(ck) or "").lower(), r=p.get(rk),
                          z=float(p[mk] if p.get(mk) is not None else 1 + (p[rk] if p.get(rk) is not None else 5)), v=ne_views.get(p.get(qk)), x=round(c.x, 3), y=round(c.y, 3),
                          sz=suggest(r_km)))
wd = json.load(open(ROOT / "data/wikidata_labels.json"))["items"]
for e in wd:
    a = e["area_km2"]
    if a is not None and a < 300: continue
    z = 2 if a and a >= 1e6 else 3 if a and a >= 1e5 else 4 if a and a >= 1e4 else 5 if a and a >= 1e3 else 6
    items.append(dict(n=e["name"], s="Wikidata", c=e["kind"], r=None, z=z, v=e.get("views"), x=round(e["lon"], 3), y=round(e["lat"], 3),
                      sz=suggest(0.6 * math.sqrt(a / math.pi)) if a else None, sl=e["sitelinks"], a=a and round(a)))
print(f"{len(items)} names")

html = (Path(__file__).with_name("label_map.html")).read_text().replace("/*DATA*/[]", json.dumps(items, ensure_ascii=False, separators=(",", ":")))
(OUT / "index.html").write_text(html, encoding="utf-8")
print(OUT / "index.html")
