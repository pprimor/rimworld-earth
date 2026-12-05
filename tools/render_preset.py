# /// script
# dependencies = ["numpy", "matplotlib"]
# ///
"""Render a generated preset region (biomes as dots, river links as lines) to PNG."""
import base64, csv, re, sys, zlib
from pathlib import Path
import numpy as np, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
RW = Path.home() / "Library/Application Support/RimWorld"
from presets import find_preset
name = sys.argv[1] if len(sys.argv) > 1 else "Real Earth"
out = sys.argv[2] if len(sys.argv) > 2 else "/tmp/preset.png"
bbox = tuple(map(float, sys.argv[3].split(","))) if len(sys.argv) > 3 else (-10.5, 4.8, 35.5, 44.5)
txt = (find_preset(name) / "TerrainData.xml").read_text(encoding="utf-8-sig")
L = {k: zlib.decompress(base64.b64decode("".join(v.split())), -15) for k, v in re.findall(r"<(tile\w+)Deflate>(.*?)</\1Deflate>", txt, re.S)}
biome = np.frombuffer(L["tileBiome"], "<u2")
defs = {(r["kind"], int(r["shortHash"])): r["defName"] for r in csv.DictReader(open(RW / "EarthDump/defs.csv"))}
lon, lat, nb = [], [], []
for row in csv.reader(open(sorted((RW / "EarthDump").glob("tiles_*.csv"))[-1])):
    if row[0] == "id": continue
    lon.append(float(row[1])); lat.append(float(row[2])); nb.append([int(x) for x in row[3].split()])
lon, lat = np.array(lon), np.array(lat)
m = (lon > bbox[0]) & (lon < bbox[1]) & (lat > bbox[2]) & (lat < bbox[3])
col = {"Ocean": "#2b3a55", "TemperateForest": "#7a8a3a", "AridShrubland": "#c4996b", "Desert": "#e0c080", "BorealForest": "#3f6b4a", "Tundra": "#a9b8a8", "RRP_Steppes": "#c8bd62", "RRP_Prairie": "#a9a84a", "TemperateSwamp": "#4f7a6a", "ColdBog": "#6f8f86", "TropicalSwamp": "#2f6a5a", "RRP_Oasis": "#3fbf6f", "RRP_Permafrost": "#d8dde8", "DankPyon_DarkForest": "#1d2e22", "SeaIce": "#e8f0ff", "RRP_Savanna": "#d0b050", "TropicalRainforest": "#2a7a2a", "Lake": "#3d6fb0", "IceSheet": "#f4f8ff", "RRP_TemperateDesert": "#d8b890", "ExtremeDesert": "#f0d8a0"}
fig, ax = plt.subplots(figsize=(20, 15))
ids = np.nonzero(m)[0]
ax.set_xlim(bbox[0], bbox[1]); ax.set_ylim(bbox[2], bbox[3]); ax.set_aspect(1 / np.cos(np.radians((bbox[2] + bbox[3]) / 2)))
fig.canvas.draw()
ppd = (ax.transData.transform((bbox[0], bbox[2] + 1)) - ax.transData.transform((bbox[0], bbox[2])))[1] * 72 / fig.dpi
ax.scatter(lon[ids], lat[ids], s=(0.36 * ppd) ** 2, marker="h", c=[col.get(defs[("biome", biome[i])], "#f0f") for i in ids], linewidths=0)
w = {"Creek": 1, "River": 2, "LargeRiver": 3.5, "HugeRiver": 5}
for o, a, d in zip(np.frombuffer(L["tileRiverOrigins"], "<i4"), np.frombuffer(L["tileRiverAdjacency"], "u1"), np.frombuffer(L["tileRiverDef"], "<u2")):
    b = nb[o][a]
    if m[o] or m[b]:
        ax.plot([lon[o], lon[b]], [lat[o], lat[b]], color="#7fb2ff", lw=w[defs[("river", d)]])
rw = {"AncientAsphaltHighway": ("#3a3a3a", 2.6), "AncientAsphaltRoad": ("#5a5a5a", 1.8), "DirtRoad": ("#8a5a2a", 1.4), "DirtPath": ("#a07a4a", 1.0)}
if "tileRoadOrigins" in L:
    for o, a, d in zip(np.frombuffer(L["tileRoadOrigins"], "<i4"), np.frombuffer(L["tileRoadAdjacency"], "u1"), np.frombuffer(L["tileRoadDef"], "<u2")):
        b = nb[o][a]
        if m[o] or m[b]:
            c, lw = rw[defs[("road", d)]]
            ax.plot([lon[o], lon[b]], [lat[o], lat[b]], color=c, lw=lw)
for city, lo, la in [("Coimbra", -8.43, 40.21), ("Lisboa", -9.14, 38.72), ("Porto", -8.61, 41.15), ("Madrid", -3.70, 40.42), ("Sevilla", -5.98, 37.39), ("Zaragoza", -0.88, 41.65)]:
    if not (bbox[0] < lo < bbox[1] and bbox[2] < la < bbox[3]): continue
    ax.plot(lo, la, "k*", ms=8); ax.text(lo + 0.08, la + 0.08, city, fontsize=9)
# map labels, drawn as the build's declutter sees them: line height E/15 tiles (E = the game's
# effective draw size), words wrapped at ~12 characters; drawAngle is clockwise in the game
import math
for li in re.findall(r"<li>(.*?)</li>", txt.split("<features>")[1].split("</features>")[0] if "<features>" in txt else "", re.S):
    nm = re.search(r"<name>(.*?)</name>", li).group(1).replace("&amp;", "&")
    cx, cy, cz = map(float, re.search(r"<drawCenter>\((.*?)\)</drawCenter>", li).group(1).split(","))
    la, lo = math.degrees(math.asin(cy / 100)), math.degrees(math.atan2(cx, -cz))
    if not (bbox[0] < lo < bbox[1] and bbox[2] < la < bbox[3]): continue
    size = float(re.search(r"<maxDrawSizeInTiles>(.*?)</maxDrawSizeInTiles>", li).group(1))
    ang = re.search(r"<drawAngle>(.*?)</drawAngle>", li)
    ang = -float(ang.group(1)) if ang else 0.0
    e = float(np.interp(size, [10, 25, 50, 100, 200], [15, 40, 90, 150, 200]))
    lines, cur = [], ""
    for w_ in nm.split():
        if cur and len(cur) + 1 + len(w_) > 12: lines.append(cur); cur = w_
        else: cur = (cur + " " + w_).strip()
    lines.append(cur)
    ax.text(lo, la, "\n".join(lines), rotation=(ang + 180) % 360 - 180, rotation_mode="anchor", ha="center", va="center",
            fontsize=max(4, e / 15 * 0.283 * ppd * 0.75), color="white", alpha=0.75, linespacing=1.0)
ax.set_xlim(bbox[0], bbox[1]); ax.set_ylim(bbox[2], bbox[3]); ax.set_aspect(1 / np.cos(np.radians((bbox[2] + bbox[3]) / 2)))
fig.savefig(out, dpi=80, bbox_inches="tight"); print(out)
