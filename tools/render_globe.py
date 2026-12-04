# /// script
# dependencies = ["numpy", "scipy", "pillow"]
# ///
"""Worldbuilder's preset pictures, drawn from the preset itself: Thumbnail.png (the square icon in
the world list) and Flavor.png (the wide picture under the description). Orthographic globes of the
real tiles: biome colours, ice, rivers, a low sun and a starfield.

    uv run tools/render_globe.py ["Real Earth"]
"""
import base64, csv, re, sys, zlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
from scipy.spatial import cKDTree

RW = Path.home() / "Library/Application Support/RimWorld"
from presets import find_preset
name = sys.argv[1] if len(sys.argv) > 1 else "Real Earth"
preset = find_preset(name)
txt = (preset / "TerrainData.xml").read_text(encoding="utf-8-sig")
L = {k: zlib.decompress(base64.b64decode("".join(v.split())), -15) for k, v in re.findall(r"<(tile\w+)Deflate>(.*?)</\1Deflate>", txt, re.S)}
biome = np.frombuffer(L["tileBiome"], "<u2")
elev = np.frombuffer(L["tileElevation"], "<u2").astype(float) - 8192
defs = {(r["kind"], int(r["shortHash"])): r["defName"] for r in csv.DictReader(open(RW / "EarthDump/defs.csv"))}
lon, lat, nb = [], [], []
for row in csv.reader(open(sorted((RW / "EarthDump").glob("tiles_*.csv"))[-1])):
    if row[0] == "id": continue
    lon.append(float(row[1])); lat.append(float(row[2])); nb.append([int(x) for x in row[3].split()])
lon, lat = np.radians(lon), np.radians(lat)
xyz = np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], 1)
tree = cKDTree(xyz)

# muted colours, close to the game's world map
COL = {"Ocean": "#1d2c44", "Lake": "#2e4f78", "SeaIce": "#c9d4e0", "IceSheet": "#eef3f8",
       "TemperateForest": "#6f7d3c", "BorealForest": "#4a6345", "TropicalRainforest": "#3f6a2c",
       "AridShrubland": "#a8865a", "Desert": "#c9a46c", "ExtremeDesert": "#d6b47c",
       "Tundra": "#8a9180", "ColdBog": "#5f7466", "TemperateSwamp": "#566d4a", "TropicalSwamp": "#466449"}
hexrgb = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float) / 255
# the game's world map: warmer, lighter, slate sea
MAP = {"Ocean": "#36445c", "Lake": "#4a6283", "SeaIce": "#d5dbe2", "IceSheet": "#eceff2",
       "TemperateForest": "#7d8448", "BorealForest": "#5d6d4c", "TropicalRainforest": "#5b7a3c",
       "AridShrubland": "#b08f66", "Desert": "#c4a77c", "ExtremeDesert": "#d0b489",
       "Tundra": "#9a9888", "ColdBog": "#6f7c6c", "TemperateSwamp": "#687456", "TropicalSwamp": "#587052"}
tile_rgb = np.array([hexrgb(COL.get(defs.get(("biome", b), ""), "#8a7a5a")) for b in biome])
map_rgb = np.array([hexrgb(MAP.get(defs.get(("biome", b), ""), "#9a8a6a")) for b in biome])
land = ~np.isin([defs.get(("biome", b)) for b in biome], ["Ocean", "Lake", "SeaIce"])
# a little relief: mountains lighter and greyer
hi = np.clip((elev - 1500) / 3000, 0, 1)[:, None] * land[:, None]
tile_rgb = tile_rgb * (1 - 0.45 * hi) + np.array([0.62, 0.58, 0.52]) * 0.45 * hi
map_rgb = map_rgb * (1 - 0.35 * hi) + np.array([0.55, 0.50, 0.44]) * 0.35 * hi
river = np.zeros(len(biome), bool)
for o, a in zip(np.frombuffer(L["tileRiverOrigins"], "<i4"), np.frombuffer(L["tileRiverAdjacency"], "u1")):
    river[o] = river[nb[o][a]] = True


def rot(lon0, lat0):
    """Rows: the view's right, up and toward-viewer axes for a globe centred on lon0, lat0."""
    l, p = np.radians(lon0), np.radians(lat0)
    fwd = np.array([np.cos(p) * np.cos(l), np.cos(p) * np.sin(l), np.sin(p)])
    right = np.array([-np.sin(l), np.cos(l), 0.0])
    return np.stack([right, np.cross(fwd, right), fwd])


def globe(size, lon0, lat0, sun=(-0.55, 0.45, 0.70), style="art"):
    """RGBA float image of one globe filling a size x size square. style "art": lit by a low sun,
    natural colours; "map": the game's world map, evenly lit."""
    s = size * 0.46
    yy, xx = np.mgrid[0:size, 0:size]
    u, v = (xx - size / 2 + 0.5) / s, -(yy - size / 2 + 0.5) / s
    r2 = u * u + v * v
    disc = r2 <= 1
    w = np.sqrt(np.clip(1 - r2, 0, 1))
    view = np.stack([u, v, w], -1)                                  # view frame
    world = view[disc] @ rot(lon0, lat0)                           # -> world frame
    d, idx = tree.query(world, k=3)
    wt = 1 / np.maximum(d, 1e-6); wt /= wt.sum(1, keepdims=True)
    pal = map_rgb if style == "map" else tile_rgb
    rgb = (pal[idx] * wt[..., None]).sum(1) if style == "art" else pal[idx[:, 0]].copy()
    near = idx[:, 0]
    rgb[river[near]] = rgb[river[near]] * 0.6 + hexrgb("#4f78a8" if style == "art" else "#5d7fae") * 0.4
    sunv = np.array(sun) / np.linalg.norm(sun)
    lam = np.clip(view[disc] @ sunv, 0, 1)
    light = 0.08 + 0.92 * lam ** 0.8 if style == "art" else 0.55 + 0.45 * view[disc][:, 2] ** 0.5
    rgb = rgb * light[:, None]
    # sun glint on water
    water = ~land[near] & (style == "art")
    spec = np.clip(view[disc] @ ((sunv + [0, 0, 1]) / np.linalg.norm(sunv + [0, 0, 1])), 0, 1) ** 60
    rgb[water] += 0.25 * spec[water, None]
    out = np.zeros((size, size, 4))
    out[disc, :3] = rgb; out[disc, 3] = 1
    # atmosphere: a soft blue rim, lit side brighter
    r = np.sqrt(r2)
    lit = np.clip((u * sunv[0] + v * sunv[1]) / np.maximum(r, 1e-6), -1, 1) * 0.5 + 0.5
    halo = np.exp(-np.clip(r - 1, 0, None) / 0.025) * (r > 1) + (np.clip(r - 0.88, 0, None) / 0.12) ** 2 * disc
    a = np.clip(halo * (0.25 + 0.75 * lit), 0, 1)
    sky = np.array([0.55, 0.72, 1.0])
    out[..., :3] = out[..., :3] * (1 - a[..., None] * 0.6) + sky * a[..., None] * 0.6
    out[..., 3] = np.maximum(out[..., 3], a)
    return out


def moon(size, sun=(-0.55, 0.45, 0.70)):
    """A grey Moon: smooth noise maria under the same low sun."""
    s = size * 0.46
    yy, xx = np.mgrid[0:size, 0:size]
    u, v = (xx - size / 2 + 0.5) / s, -(yy - size / 2 + 0.5) / s
    r2 = u * u + v * v
    disc = r2 <= 1
    rng = np.random.default_rng(7)
    noise = np.asarray(Image.fromarray((rng.random((12, 12)) * 255).astype(np.uint8)).resize((size, size), Image.BICUBIC)) / 255
    sunv = np.array(sun) / np.linalg.norm(sun)
    lam = np.clip(u * sunv[0] + v * sunv[1] + np.sqrt(np.clip(1 - r2, 0, 1)) * sunv[2], 0, 1)
    grey = (0.45 + 0.25 * noise) * (0.05 + 0.95 * lam)
    out = np.zeros((size, size, 4))
    out[disc, :3] = grey[disc, None] * np.array([1.0, 0.97, 0.93]); out[disc, 3] = 1
    return out


def stars(h, w, seed=1):
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3)) + np.array([0.02, 0.025, 0.04])
    n = int(h * w / 900)
    ys, xs = rng.integers(0, h, n), rng.integers(0, w, n)
    b = rng.random(n) ** 3
    img[ys, xs] = np.minimum(1, img[ys, xs] + b[:, None] * np.array([0.9, 0.92, 1.0]))
    return img


def paste(bg, g, x, y):
    """Composite globe g onto bg with its corner at x, y; parts outside bg are cut off."""
    s = g.shape[0]
    y0, x0, y1, x1 = max(y, 0), max(x, 0), min(y + s, bg.shape[0]), min(x + s, bg.shape[1])
    gs = g[y0 - y:y1 - y, x0 - x:x1 - x]
    sub = bg[y0:y1, x0:x1]
    a = gs[..., 3:]
    sub[:] = sub * (1 - a) + gs[..., :3] * a


def save(img, path):
    Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(path); print(path)


SS = 2   # supersampling
thumb = stars(512 * SS, 512 * SS, 2)
paste(thumb, globe(512 * SS, 15, 25), 0, 0)
save(np.asarray(Image.fromarray((np.clip(thumb, 0, 1) * 255).astype(np.uint8)).resize((512, 512), Image.LANCZOS)) / 255, preset / "Thumbnail.png")

# Flavor.png, laid out like Worldbuilder's default: the world as the game's map shows it, labelled,
# beside a portrait of the planet
from PIL import ImageDraw, ImageFont
H, W = 640, 1840
LW, GAP = int(W * 0.383), 10                                     # left panel width, black gutter
flav = np.zeros((H * SS, W * SS, 3))
left = stars(H * SS, LW * SS, 4) * 0.8
gs = int(H * 0.96) * SS
LON0, LAT0 = 15, 30
paste(left, globe(gs, LON0, LAT0, style="map"), (LW * SS - gs) // 2, (H * SS - gs) // 2)
right = stars(H * SS, (W - LW - GAP) * SS, 3)
paste(right, globe(int(H * 1.35) * SS, -55, 22), int(0.02 * W) * SS, int(0.05 * H) * SS)   # the Americas, cropped below
paste(right, moon(int(H * 0.13) * SS), int(0.53 * W) * SS, int(0.62 * H) * SS)
flav[:, :LW * SS] = left; flav[:, (LW + GAP) * SS:] = right
img = Image.fromarray((np.clip(flav, 0, 1) * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS)

# labels on the map globe, as the game writes them: light, small, oceans in italics
LABELS = [("Atlantic Ocean", -32, 22, 1), ("Mediterranean Sea", 18, 34.6, 1), ("Black Sea", 33.5, 43.4, 1),
          ("Red Sea", 38, 20, 1), ("Norwegian Sea", 2, 68, 1), ("Indian Ocean", 62, 2, 1),
          ("Sahara", 9, 23, 0), ("Arabian Desert", 46, 24, 0), ("Alps", 10, 46.4, 0), ("Scandinavia", 17, 63.5, 0),
          ("Ural Mountains", 60, 58, 0), ("Congo Basin", 22, 0, 0), ("Greenland", -42, 72, 0), ("Kalahari", 22, -23, 0)]
draw = ImageDraw.Draw(img)
fonts = {1: ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Italic.ttf", 15),
         0: ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 14)}
R = rot(LON0, LAT0); rad = gs / SS * 0.46
cx, cy = LW / 2, H / 2
for text, lo, la, sea in LABELS:
    l, p_ = np.radians(lo), np.radians(la)
    u, v, w = R @ np.array([np.cos(p_) * np.cos(l), np.cos(p_) * np.sin(l), np.sin(p_)])
    if w < 0.35: continue
    x, y = cx + u * rad, cy - v * rad
    bw = draw.textlength(text, font=fonts[sea])
    draw.text((x - bw / 2 + 1, y - 7 + 1), text, font=fonts[sea], fill=(20, 24, 30))
    draw.text((x - bw / 2, y - 7), text, font=fonts[sea], fill=(214, 214, 206) if sea else (236, 232, 222))
img.save(preset / "Flavor.png"); print(preset / "Flavor.png")

# About/Preview.png, the Workshop picture (16:9), when the preset ships in the mod
about = preset.parent.parent / "About"
if preset.parent.name == "Worldbuilder" and about.is_dir():
    PH, PW = 576, 1024
    pv = stars(PH * SS, PW * SS, 5)
    paste(pv, globe(int(PH * 1.25) * SS, 10, 30), int(0.30 * PW) * SS, int(0.10 * PH) * SS)
    paste(pv, moon(int(PH * 0.12) * SS), int(0.10 * PW) * SS, int(0.62 * PH) * SS)
    img = Image.fromarray((np.clip(pv, 0, 1) * 255).astype(np.uint8)).resize((PW, PH), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    title = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 64)
    sub = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 24)
    d.text((48, 44), "Real Earth", font=title, fill=(238, 234, 224))
    d.text((52, 120), "The real planet, tile for tile", font=sub, fill=(200, 200, 192))
    img.save(about / "Preview.png"); print(about / "Preview.png")
