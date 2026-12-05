# /// script
# dependencies = []
# ///
"""Read the map labels of a world you saved as a Worldbuilder preset (after moving, rotating,
resizing, renaming, adding or deleting labels in game) back into data/labels_manual.json, so the
next build of Real Earth has them.

    uv run tools/import_labels.py "My Earth"          # the preset's name in <SaveData>/Worldbuilder/
    uv run tools/import_labels.py "My Earth" --dry-run

Labels are matched by name (a renamed label counts as deleted + added). Labels added with
Worldbuilder's own map-text tool are imported too. A line break typed into a name as \n is kept
(the mod draws every label on one line otherwise)."""
import json, math, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DST = ROOT / "data/labels_manual.json"
RW = Path.home() / "Library/Application Support/RimWorld"
args = [a for a in sys.argv[1:] if not a.startswith("--")]
dry = "--dry-run" in sys.argv
src = (Path(args[0]) if Path(args[0]).is_dir() else RW / "Worldbuilder" / args[0]) / "TerrainData.xml"
if not src.exists(): raise SystemExit(f"no saved terrain at {src} (save the world as a preset with terrain)")
txt = src.read_text(encoding="utf-8-sig")
block = txt.split("<features>")[1].split("</features>")[0] if "<features>" in txt else ""
unesc = lambda s: s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")
saved = []
for li in re.findall(r"<li>(.*?)</li>", block, re.S):
    g = lambda tag: (m.group(1) if (m := re.search(rf"<{tag}>(.*?)</{tag}>", li, re.S)) else None)
    c = g("drawCenter")
    if not g("name") or not c: continue
    x, y, z = map(float, c.strip("() ").split(","))
    r = math.sqrt(x * x + y * y + z * z)
    lat, lon = math.degrees(math.asin(y / r)), math.degrees(math.atan2(x, -z))
    ang = float(g("drawAngle") or 0)
    ang = (-ang + 180) % 360 - 180                       # the game turns clockwise; ours is counter-clockwise
    name = unesc(g("name")).replace("\\n", "\n").replace("\r", "")   # a line break typed as \n, or saved as one
    saved.append({"name": name, "def": g("def") or "Island", "lon": round(lon, 2), "lat": round(lat, 2),
                  "size": round(float(g("maxDrawSizeInTiles") or 40), 1), "angle": round(ang, 1)})

data = json.load(open(DST)) if DST.exists() else {"labels": []}
old = {l["name"]: l for l in data["labels"]}
new_names = {l["name"] for l in saved}
out = []
for l in saved:
    o = old.get(l["name"])
    if l["def"] == "WB_MapLabelFeature": l["def"] = o["def"] if o else "Island"   # Worldbuilder's own label def is not kept
    if o is None: print(f"  + {l['name']} at {l['lon']}, {l['lat']} size {l['size']}")
    else:
        ch = [k for k in ("lon", "lat", "size", "angle") if abs(float(o.get(k, 0)) - l[k]) > (0.05 if k in ("lon", "lat") else 0.5)]
        if ch: print(f"  ~ {l['name']}: " + ", ".join(f"{k} {o.get(k)} -> {l[k]}" for k in ch))
    out.append(l)
for n in old:
    if n not in new_names: print(f"  - {n}")
if not dry:
    data["labels"] = out
    json.dump(data, open(DST, "w"), ensure_ascii=False, indent=1)
    print(f"{len(out)} labels -> {DST}")
