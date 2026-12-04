# /// script
# dependencies = ["numpy", "scipy"]
# ///
"""Decode a generated TerrainData.xml and print an ASCII map + sample tiles."""
import base64, re, sys, zlib, csv
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
RW = Path.home() / "Library/Application Support/RimWorld"
name = sys.argv[1] if len(sys.argv) > 1 else "Real Earth (Iberia test)"
txt = (RW / "Worldbuilder" / name / "TerrainData.xml").read_text(encoding="utf-8-sig")
L = {k: zlib.decompress(base64.b64decode("".join(v.split())), -15) for k, v in re.findall(r"<(tile\w+)Deflate>(.*?)</\1Deflate>", txt, re.S)}
biome = np.frombuffer(L["tileBiome"], "<u2"); elev = np.frombuffer(L["tileElevation"], "<u2").astype(int) - 8192
temp = np.frombuffer(L["tileTemperature"], "<u2") / 10 - 300; rain = np.frombuffer(L["tileRainfall"], "<u2"); hill = np.frombuffer(L["tileHilliness"], "u1")
defs = {int(r["shortHash"]): r["defName"] for r in csv.DictReader(open(RW / "EarthDump/defs.csv")) if r["kind"] == "biome"}
tiles = np.genfromtxt(sorted((RW / "EarthDump").glob("tiles_*.csv"))[-1], delimiter=",", skip_header=1, usecols=(1, 2))
lon, lat = tiles[:, 0], tiles[:, 1]
xyz = lambda lo, la: np.column_stack([np.cos(np.radians(la)) * np.cos(np.radians(lo)), np.cos(np.radians(la)) * np.sin(np.radians(lo)), np.sin(np.radians(la))])
tree = cKDTree(xyz(lon, lat))
sym = {"Ocean": " ", "TemperateForest": "T", "AridShrubland": "a", "Desert": "d", "BorealForest": "B"}
for la in np.arange(44, 35.4, -0.35):
    los = np.arange(-10, 4.6, 0.2)
    _, ids = tree.query(xyz(los, np.full_like(los, la)))
    print(f"{la:5.1f} " + "".join(sym.get(defs[biome[i]], "?") for i in ids))
for city, lo, la in [("Coimbra", -8.43, 40.21), ("Lisboa", -9.14, 38.72), ("Madrid", -3.70, 40.42), ("Sevilla", -5.98, 37.39), ("Almería", -2.46, 36.84), ("Pyrenees/Aneto", 0.66, 42.63), ("Sierra Nevada", -3.31, 37.05)]:
    _, i = tree.query(xyz([lo], [la])); i = i[0]
    print(f"{city:15s} tile {i:6d} at {lat[i]:.2f}N {lon[i]:.2f}: {defs[biome[i]]:16s} elev {elev[i]:5d} m  hill {hill[i]}  temp {temp[i]:5.1f}C  rain {rain[i]} mm")

# rivers + climate ranges
nb = {}
for row in csv.reader(open(sorted((RW / "EarthDump").glob("tiles_*.csv"))[-1])):
    if row[0] == "id": continue
    nb[int(row[0])] = [int(x) for x in row[3].split()]
rdefs = {int(r["shortHash"]): r["defName"] for r in csv.DictReader(open(RW / "EarthDump/defs.csv")) if r["kind"] == "river"}
ro = np.frombuffer(L["tileRiverOrigins"], "<i4"); ra = np.frombuffer(L["tileRiverAdjacency"], "u1"); rd = np.frombuffer(L["tileRiverDef"], "<u2")
links = {}
for o, a, d in zip(ro, ra, rd):
    b = nb[int(o)][a]; links.setdefault(int(o), []).append(rdefs[d]); links.setdefault(b, []).append(rdefs[d])
cx = (RW / "Worldbuilder" / name / "RealEarthClimate.xml").read_text()
C = {k: np.frombuffer(zlib.decompress(base64.b64decode("".join(v.split())), -15), "<u2") / 100 for k, v in re.findall(r"<(\w+)Deflate>(.*?)</\1Deflate>", cx, re.S)}
print()
for city, lo, la in [("Coimbra", -8.43, 40.21), ("Lisboa", -9.14, 38.72), ("Porto", -8.61, 41.15), ("Madrid", -3.70, 40.42), ("Zaragoza", -0.88, 41.65), ("Sevilla", -5.98, 37.39), ("Burgos", -3.70, 42.34)]:
    _, i = tree.query(xyz([lo], [la])); i = i[0]
    s, d = C["seasonalAmplitude"][i], C["dailyAmplitude"][i]
    print(f"{city:9s} avg {temp[i]:5.1f}C  shown {temp[i]-s:5.1f} to {temp[i]+s:5.1f}  extremes {temp[i]-s-d:5.1f} to {temp[i]+s+d:5.1f}  (season ±{s:.1f}, day ±{d:.1f})  rivers: {links.get(i, '-')}")
