# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "scipy", "rasterio", "shapely>=2", "pyshp", "pyproj"]
# ///
"""Build a Worldbuilder preset whose tiles carry real-Earth terrain and climate.

Tiles inside the chosen region (--region iberia|europe) get real elevation, hilliness,
temperature, rainfall, biome, lakes and rivers; every other tile is ocean. Coast/cave/mountain
mutators are added in-game by the Real Earth companion mod, which also applies
the per-tile seasonal and daily temperature ranges written to RealEarthClimate.xml.

Inputs (see README):
  EarthDump/tiles_<n>.csv  id,lon,lat,neighbours  (from the EarthTileDump helper mod)
  EarthDump/defs.csv       kind,defName,shortHash,mod
  data/etopo_iberia_1m.csv ETOPO 1-arc-minute elevation (NOAA ERDDAP)
  data/worldclim/wc2.1_10m_bio_{1,12}.tif  annual mean temp (C), annual precip (mm)
  data/ecoregions/Ecoregions2017.shp  RESOLVE Ecoregions 2017 (Dinerstein et al., CC BY 4.0) -> biomes
  data/koppen/koppen_geiger_0p00833333.tif  Koppen-Geiger 1991-2020, Beck et al. 2023 (CC BY 4.0) -> alpine zones, gaps
"""
import argparse, base64, csv, heapq, json, math, os, re, shutil, struct, zlib
from collections import deque
from pathlib import Path

import numpy as np
import rasterio
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent.parent
RW = Path.home() / "Library/Application Support/RimWorld"
REGIONS = {
    "iberia": dict(lat=(35.5, 44.2), lon=(-10.2, 4.6), etopo=["etopo_iberia_1m.csv"], glwd="europe",
                   name="Real Earth (Iberia test)",
                   checks=[("Guadiana", -6.97, 38.88), ("Tajo", -4.02, 39.86), ("Douro", -4.72, 41.65), ("Mondego", -8.43, 40.21), ("Guadalquivir", -4.78, 37.88)]),
    # Iceland to the Urals, North Cape to Crete (brings a strip of N. Africa, Anatolia, Caucasus)
    "europe": dict(lat=(34.0, 82.0), lon=(-25.0, 60.0), etopo=["etopo_eu_2m_34.csv", "etopo_eu_2m_47.csv", "etopo_eu_2m_60.csv", "etopo_eu_2m_72.csv"], glwd="europe",
                   name="Real Earth (Europe)",
                   checks=[("Volga@Kazan", 49.1, 55.8), ("Danube@Vienna", 16.37, 48.21), ("Rhine@Cologne", 6.96, 50.94), ("Seine@Paris", 2.35, 48.86),
                           ("Thames@Reading", -0.97, 51.46), ("Vistula@Warsaw", 21.01, 52.23), ("Dnieper@Kyiv", 30.52, 50.45), ("Po@Piacenza", 9.69, 45.05),
                           ("Loire@Orleans", 1.91, 47.9), ("Elbe@Dresden", 13.74, 51.05), ("Tajo@Toledo", -4.02, 39.86), ("Mondego@Coimbra", -8.43, 40.21),
                           ("Rhone@Lyon", 4.83, 45.76), ("Ebro@Zaragoza", -0.88, 41.65), ("Oder@Wroclaw", 17.03, 51.11), ("Don@Voronezh", 39.2, 51.67),
                           ("NDvina@Kotlas", 46.6, 61.25), ("Garonne@Toulouse", 1.44, 43.6), ("Douro@Zamora", -5.75, 41.5), ("Guadalquivir@Cordoba", -4.78, 37.88),
                           ("Ural@Orenburg", 55.1, 51.77), ("Kama@Perm", 56.25, 58.0), ("Daugava@Vitebsk", 30.2, 55.19), ("Neman@Grodno", 23.83, 53.68),
                           ("Severn@Shrewsbury", -2.75, 52.71), ("Weser@Minden", 8.92, 52.29), ("Dniester@Mohyliv", 27.79, 48.45), ("Pechora@Pechora", 57.16, 65.15)]),
    # the whole planet: ETOPO at 3', every continent
    "world": dict(lat=(-90.0, 90.0), lon=(-180.0, 180.0), etopo=[f"etopo_world/etopo3_{b}.nc" for b in (-90, -60, -30, 0, 30, 60)],
                  glwd="world", eco_res=0.05, name="Real Earth",
                  rivers=["ne_10m_rivers_lake_centerlines.geojson", "ne_10m_rivers_europe.geojson", "ne_10m_rivers_north_america.geojson"],
                  lakes=["ne_10m_lakes.geojson", "ne_10m_lakes_north_america.geojson"],
                  checks=[("Volga@Kazan", 49.1, 55.8), ("Danube@Vienna", 16.37, 48.21), ("Rhine@Cologne", 6.96, 50.94), ("Dnieper@Kyiv", 30.52, 50.45),
                          ("Thames@Reading", -0.97, 51.46), ("Tajo@Toledo", -4.02, 39.86), ("Elbe@Dresden", 13.74, 51.05), ("Rhone@Lyon", 4.83, 45.76),
                          ("Nile@Aswan", 32.9, 24.09), ("Nile@Khartoum", 32.53, 15.6), ("Niger@Bamako", -8.0, 12.65), ("Congo@Kisangani", 25.19, 0.52),
                          ("Zambezi@Tete", 33.59, -16.16), ("Orange@Upington", 21.25, -28.45), ("Tigris@Baghdad", 44.4, 33.3), ("Indus@Hyderabad", 68.37, 25.39),
                          ("Ganges@Patna", 85.14, 25.6), ("Brahmaputra@Guwahati", 91.74, 26.18), ("Irrawaddy@Mandalay", 96.08, 21.97), ("Mekong@Vientiane", 102.6, 17.97),
                          ("Yangtze@Wuhan", 114.3, 30.58), ("Yellow@Zhengzhou", 113.65, 34.9), ("Amur@Khabarovsk", 135.07, 48.48), ("Lena@Yakutsk", 129.73, 62.03),
                          ("Yenisei@Krasnoyarsk", 92.87, 56.01), ("Ob@Novosibirsk", 82.92, 55.03), ("AmuDarya@Termez", 67.28, 37.22), ("Mississippi@StLouis", -90.2, 38.63),
                          ("Missouri@Omaha", -95.93, 41.26), ("Ohio@Cincinnati", -84.51, 39.1), ("StLawrence@Montreal", -73.55, 45.5), ("Niagara@Lewiston", -79.05, 43.17), ("Detroit@Windsor", -83.05, 42.3), ("StMarys@SaultSteMarie", -84.35, 46.5), ("StClair@PortHuron", -82.42, 42.97), ("Mackenzie@FortSimpson", -121.35, 61.86),
                          ("Yukon@Dawson", -139.43, 64.06), ("Columbia@ThreeRivers", -119.1, 46.24), ("Colorado@Yuma", -114.62, 32.72), ("RioGrande@Albuquerque", -106.65, 35.08),
                          ("Amazon@Manaus", -60.0, -3.1), ("Parana@Rosario", -60.64, -32.95), ("Orinoco@CiudadBolivar", -63.55, 8.12), ("SaoFrancisco@Juazeiro", -40.5, -9.41),
                          ("Murray@Mildura", 142.16, -34.19), ("Darling@Bourke", 145.94, -30.09)]),
}
REGION = REGIONS["iberia"]  # set in main()

# Hilliness enum values (RimWorld.Planet.Hilliness)
FLAT, SMALL_HILLS, LARGE_HILLS, MOUNTAINOUS = 1, 2, 3, 4


def lonlat_to_xyz(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.column_stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])


def load_tiles(path):
    ids, lon, lat, nbrs = [], [], [], []
    with open(path) as f:
        r = csv.reader(f)
        next(r)
        for row in r:
            ids.append(int(row[0])); lon.append(float(row[1])); lat.append(float(row[2]))
            nbrs.append([int(x) for x in row[3].split()])
    assert ids == list(range(len(ids))), "tile ids must be dense 0..n-1"
    return np.array(lon), np.array(lat), nbrs


# Natural Earth scalerank -> RimWorld river size (smaller rank = bigger river)
def river_def_for(rank):
    if rank <= 3: return "HugeRiver"
    if rank <= 6: return "LargeRiver"
    if rank <= 10: return "River"
    return "Creek"
RIVER_ORDER = ["Creek", "River", "LargeRiver", "HugeRiver"]


def densify(coords, step_deg=0.03):
    out = []
    for (x0, y0), (x1, y1) in zip(coords, coords[1:]):
        k = max(1, int(math.hypot(x1 - x0, y1 - y0) / step_deg))
        out.extend((x0 + (x1 - x0) * t / k, y0 + (y1 - y0) * t / k) for t in range(k))
    out.append(tuple(coords[-1]))
    return out


def bfs_to(a, nbrs, allowed, is_target, limit=10):
    """Shortest path from a to the nearest tile satisfying is_target (through allowed tiles)."""
    prev = {a: None}; q = deque([(a, 0)])
    while q:
        t, d = q.popleft()
        if t != a and is_target(t):
            path = []
            while t is not None: path.append(t); t = prev[t]
            return path[::-1]
        if d >= limit: continue
        for u in nbrs[t]:
            if u not in prev and (allowed(u) or is_target(u)):
                prev[u] = t; q.append((u, d + 1))
    return None


def bfs_path(a, b, nbrs, allowed, limit=6):
    """Shortest neighbour path a->b through allowed tiles (b always allowed)."""
    prev = {a: None}; q = deque([(a, 0)])
    while q:
        t, d = q.popleft()
        if t == b:
            path = [];
            while t is not None: path.append(t); t = prev[t]
            return path[::-1]
        if d >= limit: continue
        for u in nbrs[t]:
            if u not in prev and (allowed(u) or u == b):
                prev[u] = t; q.append((u, d + 1))
    return None


def trace_tiles(pts_xyz, tree, region_ids, tile_xyz, nbrs, passable, hysteresis=0.8):
    """Walk a polyline across tiles. Only step to a new tile once the line is clearly
    inside it (closer than `hysteresis` x the distance to the current centre), so a
    line running along a tile border doesn't flip back and forth. Gaps are bridged
    with a shortest neighbour path; loops are cut out."""
    _, idx = tree.query(pts_xyz)
    tiles, pos = [], {}
    def push(t):
        if t in pos:                       # loop: cut back to the earlier visit
            for u in tiles[pos[t] + 1:]: pos.pop(u, None)
            del tiles[pos[t] + 1:]
            return
        pos[t] = len(tiles); tiles.append(t)
    for p, i in zip(pts_xyz, idx):
        cand = int(region_ids[i])
        if not tiles:
            push(cand); continue
        cur = tiles[-1]
        if cand == cur: continue
        if np.linalg.norm(p - tile_xyz[cand]) > hysteresis * np.linalg.norm(p - tile_xyz[cur]): continue
        if cand not in nbrs[cur]:
            path = bfs_path(cur, cand, nbrs, passable)
            if path is None: continue      # keep what we have; skip this point
            for t in path[1:-1]: push(t)
        push(cand)
    return tiles


def build_rivers(paths, tree, region_ids, lon, lat, nbrs, is_water, elev, in_region):
    """Rasterise river polylines onto the tile graph. Returns {(a,b): defName}, riverDist array."""
    tile_xyz = lonlat_to_xyz(lon, lat)
    passable = lambda u: in_region[u] and not is_water[u]
    edges, dist = {}, np.zeros(len(lon), np.int32)
    river_tiles = set()
    unfinished = 0
    for coords, rank in sorted(paths, key=lambda p: p[1]):   # big rivers first; tributaries join them
        pts = densify(coords)
        seq = trace_tiles(lonlat_to_xyz(np.array([p[0] for p in pts]), np.array([p[1] for p in pts])),
                          tree, region_ids, tile_xyz, nbrs, passable)
        # source = higher end (compare a few tiles at each end; single tiles are noisy)
        k = max(1, min(3, len(seq) // 3))
        if len(seq) > 1 and np.mean(elev[seq[:k]]) < np.mean(elev[seq[-k:]]): seq.reverse()
        # stop at the first sea tile; keep that link so the river visibly reaches the coast
        tiles = []
        for t in seq:
            tiles.append(t)
            if is_water[t]: break
        while tiles and is_water[tiles[0]]: tiles.pop(0)
        if not tiles: continue
        # Natural Earth splits rivers at borders/confluences: carry the downstream end on
        # until it meets the sea or another river already placed.
        own = set(tiles)
        end = tiles[-1]
        if not is_water[end] and end not in river_tiles - own:
            # rivers run downhill: never extend through ground much higher than the end tile
            ext = bfs_to(end, nbrs, lambda u: passable(u) and elev[u] <= elev[end] + 120,
                         lambda u: is_water[u] or (u in river_tiles and u not in own and elev[u] <= elev[end] + 120), limit=3)
            if ext: tiles.extend(ext[1:])
            else: unfinished += 1
        dname = river_def_for(rank)
        for a, b in zip(tiles, tiles[1:]):
            key = (min(a, b), max(a, b))
            if key not in edges or RIVER_ORDER.index(dname) > RIVER_ORDER.index(edges[key]):
                edges[key] = dname
        for i, t in enumerate(tiles):
            dist[t] = max(dist[t], min(i + 1, 255))
            if not is_water[t]: river_tiles.add(t)
    if unfinished: print(f"  {unfinished} river ends could not be joined to sea or another river")
    edges = break_loops(edges, is_water)
    return edges, dist


def break_loops(edges, is_water):
    """Real drainage networks are trees. Keep links biggest-river-first and drop any link
    that would close a loop (all sea tiles count as one node, so several mouths are fine)."""
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    node = lambda t: -1 if is_water[t] else t
    kept, dropped = {}, 0
    for (a, b), d in sorted(edges.items(), key=lambda kv: -RIVER_ORDER.index(kv[1])):
        ra, rb = find(node(a)), find(node(b))
        if ra == rb: dropped += 1; continue
        parent[ra] = rb; kept[(a, b)] = d
    print(f"  dropped {dropped} links that closed river loops")
    return kept


def apply_estuaries(paths, estuary_file):
    """Continue rivers whose source line stops at the head of a wide estuary (see data/estuaries.json)."""
    if not estuary_file.exists(): return paths
    near = lambda a, b: abs(a[0] - b[0]) < 0.05 and abs(a[1] - b[1]) < 0.05
    for e in json.load(open(estuary_file))["estuaries"]:
        hit = False
        for coords, _ in paths:
            if near(coords[-1], e["from"]):
                coords.extend(tuple(p) for p in e["path"]); hit = True
            elif near(coords[0], e["from"]):
                coords[:0] = [tuple(p) for p in reversed(e["path"])]; hit = True
        print(f"  estuary {e['name']}: {'applied' if hit else 'NO MATCHING RIVER END'}")
    return paths


def build_rivers_hydro(paths, lon, lat, nbrs, is_water, elev, rain, in_region, land_ids, e_lon, e_lat, e_elev, through_lakes=()):
    """Drainage-network rivers.

    1. Burn the real river lines into the elevation: each land tile is lowered by up to
       BURN[size] metres, fading with distance from the nearest river line, so real
       channels become valleys and the cheapest hex path hugs the real course.
    2. Priority-flood from the sea (Barnes et al. 2014): every land tile gets one
       downstream neighbour and drains to the sea; pits are filled implicitly. The result
       is a tree: no loops, no dead ends, every river reaches the coast.
    3. Accumulate real annual rainfall downstream; links whose flow passes a threshold
       become rivers, sized by flow."""
    import heapq
    xyz = lonlat_to_xyz(lon, lat)
    deg = math.radians(1.0)                      # chord length of 1 degree on the unit sphere
    SIGMA = 0.13 * deg                           # ~half a tile: centres on the line get full burn
    BURN = lambda rank: 3000.0 if rank <= 6 else 2000.0 if rank <= 10 else 1200.0
    # Every tile a river line passes through (its nearest-tile cells form a connected chain)
    # is burned at least 70% deep, so a channel never has gaps; the remaining 30% rewards
    # tiles whose centre lies close to the line, so flow takes the centred hex path.
    land_arr = np.array(sorted(land_ids)); ltree = cKDTree(xyz[land_arr])
    # Riverbed elevation: sample the elevation grid along each line, orient the line so it
    # runs downhill, then force it to never rise downstream (running minimum). A tile on a
    # river gets e = bed - BURN, so water on a river always continues down that river and
    # never climbs into a neighbouring river's headwaters. No line-to-line chaining needed.
    etree = cKDTree(lonlat_to_xyz(e_lon, e_lat))
    bed = np.full(len(lon), np.inf); burn = np.zeros(len(lon)); flipped = 0; ends = []
    lines_at = {}                               # tile -> ids of the river lines through it
    # orient each line downhill; a flat one (a lake centreline: Timiskaming) has no slope to
    # go by, so it runs toward the end where another, sloped line begins (the Ottawa River at
    # the lake's south end). Left the wrong way, its end was bridged over North Bay to the
    # French River and Lake Huron drained into the Ottawa.
    prep = []
    for lid, (coords, rank) in enumerate(paths):
        dp = np.array(densify(coords, 0.02))
        if len(dp) < 2: prep.append(None); continue
        pxyz = lonlat_to_xyz(dp[:, 0], dp[:, 1])
        _, ei = etree.query(pxyz)
        z = np.maximum(e_elev[ei], 0.0)
        m = max(1, len(z) // 10)
        za, zb_ = np.median(z[:m]), np.median(z[-m:])
        flat = id(coords) in CENTERLINES           # a lake's bottom gives it a false slope
        if za < zb_ - 5:
            dp, pxyz, z = dp[::-1], pxyz[::-1], z[::-1]; flipped += 1
        prep.append([dp, pxyz, z, flat])
    starts = {}
    for q in prep:
        if q is not None and not q[3]: starts.setdefault((round(q[0][0][0], 1), round(q[0][0][1], 1)), True)
    def begins_here(pt):
        return any((round(pt[0], 1) + dx, round(pt[1], 1) + dy) in starts for dx in (-0.1, 0, 0.1) for dy in (-0.1, 0, 0.1))
    for q in prep:
        if q is None or not q[3]: continue
        if begins_here(q[0][0]) and not begins_here(q[0][-1]):      # downstream end is the first point: flip
            q[0], q[1], q[2] = q[0][::-1], q[1][::-1], q[2][::-1]; flipped += 1
    for lid, (coords, rank) in enumerate(paths):
        if prep[lid] is None: continue
        dp, pxyz, z, _ = prep[lid]
        z = np.minimum.accumulate(z)
        dist_c, k = ltree.query(pxyz)
        own, last = set(), None
        for dc, ki, zb in zip(dist_c, k, z):
            if dc > 0.25 * deg: continue           # line point out at sea / off the land grid
            t = land_arr[ki]
            if zb < bed[t]: bed[t] = zb
            burn[t] = max(burn[t], BURN(rank)); own.add(t); last = t
            lines_at.setdefault(t, set()).add(lid)
        if last is not None: ends.append((last, own, rank, lid))
    # Natural Earth lines have gaps (the Elbe stops at Hamburg and breaks near Magdeburg).
    # Join each line's downstream end to the sea or to a lower river: cheapest path over
    # the terrain, at most 12 tiles, burned at the end's bed level. Lowest ends first, so
    # later bridges can land on earlier ones.
    # A line only counts as joined when what it touches already reaches the sea: the Amazon
    # line stops 250 km short and touches the Jari, whose own end touches the Amazon.
    landset = set(int(t) for t in land_ids); bridged = 0; reached = set()
    for t0, own, rank, lid in sorted(ends, key=lambda x: bed[x[0]]):
        z0 = bed[t0]
        def is_target(u, slack=1):
            return is_water[u] or (u not in own and np.isfinite(bed[u]) and bed[u] <= z0 + slack and bool(lines_at.get(u, set()) & reached))
        # right next to a river that reaches the sea, the end is joined even if that river's
        # sampled bed is a little higher (terrain, not water level: the Ottawa below Timiskaming)
        touch = [u for u in nbrs[t0] if is_target(u, 50)]
        if touch:
            for u in touch:
                if not is_water[u]: lines_at.setdefault(u, set()).add(lid)
            reached.add(lid); continue
        dist_, prev, pq_, hit = {t0: 0.0}, {}, [(0.0, 0, t0)], None
        while pq_:
            d0, n0, u = heapq.heappop(pq_)
            if d0 > dist_.get(u, 1e18) or n0 > 12: continue
            if u != t0 and is_target(u): hit = u; break
            for v in nbrs[u]:
                if not (v in landset or is_water[v]): continue
                dv = d0 + 1.0 + max(0.0, (elev[v] if not is_water[v] else 0) - z0) / 25.0
                if dv < dist_.get(v, 1e18):
                    dist_[v] = dv; prev[v] = u; heapq.heappush(pq_, (dv, n0 + 1, v))
        if hit is None: continue
        u = prev.get(hit)
        while u is not None and u != t0:
            if not is_water[u]:
                bed[u] = min(bed[u], z0); burn[u] = max(burn[u], BURN(rank))
                lines_at.setdefault(u, set()).add(lid)
            u = prev.get(u)
        if not is_water[hit]: lines_at.setdefault(hit, set()).add(lid)
        if os.environ.get("BRIDGE_DEBUG"):
            x0, x1, y0, y1 = map(float, os.environ["BRIDGE_DEBUG"].split(","))
            if x0 <= lon[t0] <= x1 and y0 <= lat[t0] <= y1:
                print(f"    bridge line {lid} rank {rank} from {lon[t0]:.2f},{lat[t0]:.2f} bed {z0:.0f} to {lon[hit]:.2f},{lat[hit]:.2f} water {bool(is_water[hit])} lines {lines_at.get(hit)}")
        bridged += 1; reached.add(lid)
    print(f"  bridged {bridged} of {len(ends)} line ends to the sea or a lower river")
    on_line = np.isfinite(bed)
    print(f"  reoriented {flipped} of {len(paths)} river lines to run downhill; {int(on_line.sum())} river tiles")
    e = np.where(on_line, np.where(on_line, bed, 0) - burn, elev)

    if os.environ.get("RIVER_PROBE"):
        pts = [tuple(map(float, q.split(":"))) for q in os.environ["RIVER_PROBE"].split(";")]
        for (a0, b0), (a1, b1) in zip(pts, pts[1:]):
            for f_ in np.linspace(0, 1, 12):
                lo_, la_ = a0 + (a1 - a0) * f_, b0 + (b1 - b0) * f_
                d_, k_ = ltree.query(lonlat_to_xyz(np.array([lo_]), np.array([la_]))[0]); t_ = land_arr[k_]
                wn = sum(1 for u in nbrs[t_] if is_water[u])
                print(f"      probe {lo_:6.2f},{la_:5.2f} -> tile {lon[t_]:6.2f},{lat[t_]:5.2f} elev {elev[t_]:5.0f} e {e[t_]:7.0f} water_nbrs {wn}")
    # priority flood from every sea tile (and closed-basin lake) that touches the region's
    # land. Lakes on a river's course (Poyang, Tonle Sap, the Great Lakes) are flooded like
    # land at their surface height, so water passes through them to the real mouth.
    land = set(int(t) for t in land_ids)
    lakes_thru = set(int(t) for t in through_lakes)
    node = land | lakes_thru
    # ...but not at their surface height: rivers are burned far below the terrain, so a lake at
    # its real level was easier to reach over a burned headwater (Lake Ontario "drained" up the
    # Genesee into the Allegheny). Each lake is flat at the level of the deepest river channel
    # touching it, normally its outlet (the biggest river); not lower, or a lake would join
    # every basin around it (Williston Lake pulling the upper Columbia into the Mackenzie).
    seen_l = set(); lake_comps = []
    for t0 in lakes_thru:
        if t0 in seen_l: continue
        comp, stack = [], [t0]; seen_l.add(t0)
        while stack:
            t = stack.pop(); comp.append(t)
            for u in nbrs[t]:
                u = int(u)
                if u in lakes_thru and u not in seen_l: seen_l.add(u); stack.append(u)
        lake_comps.append(comp)
        rim = [e[int(u)] for t in comp for u in nbrs[t] if int(u) not in lakes_thru and on_line[int(u)]]
        if rim:
            lvl = min(rim)
            for t in comp: e[t] = min(e[t], lvl)
    # lakes with a known outlet: entered only through land tiles within ~50 km of it
    lake_entry = {}                                    # lake tile -> allowed entry tiles
    for name_, (olo, ola) in LAKE_OUTLETS.items():
        q = lonlat_to_xyz(np.array([olo]), np.array([ola]))[0]
        best_c, best_d = None, 1e9
        for comp in lake_comps:
            d = float(np.min(np.linalg.norm(xyz[comp] - q, axis=1)))
            if d < best_d: best_c, best_d = comp, d
        if best_c is None or best_d > math.radians(1.0): print(f"  lake outlet {name_}: no lake nearby"); continue
        near = set(int(t) for t in np.nonzero(np.linalg.norm(xyz - q, axis=1) < math.radians(0.45))[0]) - lakes_thru
        for t in best_c: lake_entry[t] = near
    # Two channels that touch without sharing a line (headwaters of neighbouring basins)
    # are not connected: crossing between them costs the real terrain height.
    receiver, order, done, best, pq = {}, [], set(), {}, []
    for t in node:
        for u in nbrs[t]:
            if is_water[u] and u not in node and u not in best:
                best[u] = -1e9; heapq.heappush(pq, (-1e9, u, -1))
    while pq:
        level, t, frm = heapq.heappop(pq)
        if t in done or level > best.get(t, 1e18): continue
        done.add(t)
        if t in node:
            receiver[t] = frm; order.append(t)
        lt = lines_at.get(t)
        for u in nbrs[t]:
            if u not in node or u in done: continue
            lu = lines_at.get(u)
            eu = e[u] if not (lt and lu and not (lt & lu)) else elev[u]
            if u in lake_entry and t not in lakes_thru and t not in lake_entry[u]:
                eu = elev[u] + 1e5                     # not this lake's outlet
            lv = max(eu, level)
            if lv < best.get(u, 1e18):
                best[u] = lv; heapq.heappush(pq, (lv, u, t))

    # flow accumulation: process from the last-reached (upstream) to the first (coast)
    # runoff, not rainfall: in drylands nearly all rain evaporates (Sahara wadis are dry),
    # so a tile under 150 mm adds nothing, ramping to all of it at 400 mm and above.
    # Rivers that cross deserts (Nile, Niger, Colorado) still carry what they bring.
    def runoff(r):
        r = float(r)
        return r if r >= 400 else r * max(0.0, (r - 150.0) / 250.0)
    acc = {t: runoff(rain[t]) for t in node}
    up = {t: 0 for t in node}
    # channel losses: off the real river lines, water crossing dry land soaks in and evaporates
    # (up to 25% per tile under 150 mm, none from 250 mm), so mountain runoff ends in wadis and
    # chotts instead of carving an invented river to the coast (Aures -> Gulf of Gabes)
    def keep(t):
        if burn[t] > 600: return 1.0
        r = float(rain[t])
        return 1.0 if r >= 250 else 0.75 + 0.25 * max(0.0, (r - 150.0) / 100.0)
    for t in reversed(order):
        r = receiver[t]
        if r in acc:
            acc[r] += acc[t] * keep(t); up[r] = max(up[r], up[t] + 1)

    # thresholds in "mm x tiles" (a tile is ~600 km2): Mondego ~ 1e4, Tejo/Douro ~ 1e5
    def size(f):
        if f >= 400000: return "HugeRiver"
        if f >= 25000: return "LargeRiver"
        if f >= 6000: return "River"
        return "Creek"
    MIN_FLOW, MIN_FLOW_ON_REAL_RIVER = 9000, 2500
    # inland Australia: the most variable rivers on Earth (Cooper, Diamantina, Georgina, Finke) run
    # for weeks after a big wet season and are chains of waterholes otherwise, so in the dry
    # interior they are creeks; the Murray and Darling (300-500k) keep their size
    def ephemeral(t, f):
        return (AUSTRALIA[0] <= lon[t] <= AUSTRALIA[1] and AUSTRALIA[2] <= lat[t] <= AUSTRALIA[3]
                and rain[t] < 300 and f < 100000)
    edges, dist = {}, np.zeros(len(lon), np.int32)
    for t in order:
        if t in lakes_thru: continue                # no river inside a lake; its outlet carries the flow
        f = acc[t]
        on_real = burn[t] > 600
        if f < MIN_FLOW and not (on_real and f >= MIN_FLOW_ON_REAL_RIVER):
            continue
        r = receiver[t]
        edges[(min(t, r), max(t, r))] = "Creek" if ephemeral(t, f) else size(f)
        dist[t] = min(255, up[t] + 1)
    print(f"  drainage: {len(order)} land tiles routed, {len(edges)} river links")
    if os.environ.get("FLOW_PROBE"):                     # "name:lon,lat;..." -> biggest flow within 2 rings
        tt_ = cKDTree(xyz[list(land)]); ll_ = list(land)
        for item in os.environ["FLOW_PROBE"].split(";"):
            nm, pt = item.split(":"); lo, la = map(float, pt.split(","))
            _, k_ = tt_.query(lonlat_to_xyz(np.array([lo]), np.array([la]))[0]); t_ = ll_[k_]
            ring = {t_} | {u for v in nbrs[t_] for u in [v] + list(nbrs[v]) if u in land}
            t_ = max(ring, key=lambda u: acc.get(u, 0))
            print(f"   flow {nm}: {acc.get(t_, 0):.0f} ({size(acc.get(t_, 0))}), rain {rain[t_]:.0f}, real line {burn[t_] > 600}")
    tt = cKDTree(xyz[list(land)]); landl = list(land)
    for town, lo, la in REGION["checks"]:
        _, k = tt.query(lonlat_to_xyz(np.array([lo]), np.array([la]))[0]); t = landl[k]; path = []
        # snap to the biggest river within two tile rings of the town
        ring = {t} | {u for v in nbrs[t] for u in [v] + list(nbrs[v]) if u in land}
        t = max(ring, key=lambda u: acc.get(u, 0)); k = landl.index(t)
        while t in receiver and len(path) < 400:
            path.append(f"{lon[t]:.1f},{lat[t]:.1f}"); t = receiver[t]
        print(f"   {town}: {len(path)} tiles to sea, mouth near {path[-1]} (flow {acc[landl[k]]:.0f})")
        if os.environ.get("RIVER_DEBUG") and any(town.startswith(x) for x in os.environ["RIVER_DEBUG"].split(",")):
            t = landl[k]; n_ = 0
            while t in receiver and n_ < 400:
                ls = sorted(lines_at.get(t, ()))
                print(f"      {lon[t]:6.2f},{lat[t]:5.2f} elev {elev[t]:6.0f} burn {burn[t]:7.0f} e {e[t]:8.0f} lines " +
                      " ".join(f"{l}(r{paths[l][1]} {paths[l][0][0][0]:.2f},{paths[l][0][0][1]:.2f})" for l in ls))
                t = receiver[t]; n_ += 1
    return edges, dist


CENTERLINES = set()     # id() of the coordinate lists that are Natural Earth lake centrelines


def load_river_paths(files, region):
    out = []
    for f in files:
        for feat in json.load(open(f))["features"]:
            g, rank = feat["geometry"], feat["properties"].get("scalerank") or 12
            if not g: continue
            if rank > 11: continue
            # canals are not rivers (Erie Canal along Lake Ontario, Suez, Panama, Welland)
            p_ = feat["properties"]
            if "canal" in str(p_.get("name") or "").lower() or p_.get("featurecla") == "Canal": continue
            lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
            for line in lines:
                if any(region["lon"][0] <= x <= region["lon"][1] and region["lat"][0] <= y <= region["lat"][1] for x, y, *_ in line):
                    pts = [(x, y) for x, y, *_ in line]
                    if "Centerline" in str(p_.get("featurecla") or ""): CENTERLINES.add(id(pts))
                    out.append((pts, rank))
    return out


def load_defs(path):
    out = {}
    with open(path) as f:
        for row in csv.DictReader(f):
            out[(row["kind"], row["defName"])] = int(row["shortHash"])
    return out


def load_etopo(paths):
    parts = []
    for path in paths:
        if path.suffix == ".nc":                 # ERDDAP netCDF grid (lat, lon) -> rows of lat, lon, elev
            cache = path.with_suffix(".npy")
            if not cache.exists():
                from scipy.io import netcdf_file
                nc = netcdf_file(path, mmap=False); v = nc.variables
                la, lo = np.meshgrid(v["latitude"].data.astype(np.float32), v["longitude"].data.astype(np.float32), indexing="ij")
                np.save(cache, np.column_stack([la.ravel(), lo.ravel(), v["altitude"].data.astype(np.float32).ravel()]))
            parts.append(np.load(cache)); continue
        cache = path.with_suffix(".npy")
        if cache.exists() and cache.stat().st_mtime > path.stat().st_mtime:
            parts.append(np.load(cache))
        else:
            a = np.loadtxt(path, delimiter=",", skiprows=2, dtype=np.float32)
            np.save(cache, a); parts.append(a)
    a = np.concatenate(parts)
    return a[:, 1].astype(float), a[:, 0].astype(float), a[:, 2].astype(float)  # lon, lat, elevation m


def land_lake_masks(lon, lat, region):
    """Natural Earth land / lake membership for each point (elevation <= 0 is not 'sea':
    Dutch polders and the Caspian lowlands are below sea level)."""
    import shapely
    from shapely.geometry import box, shape
    bb = box(region["lon"][0] - 1, region["lat"][0] - 1, region["lon"][1] + 1, region["lat"][1] + 1)
    def geom(file, min_area=0.0):
        gs = []
        for f in json.load(open(file))["features"]:
            if f["properties"].get("featurecla") == "Reservoir": continue   # dammed rivers stay rivers
            g = shape(f["geometry"])
            if g.intersects(bb) and g.area >= min_area: gs.append(g.intersection(bb))
        u = shapely.union_all(gs) if gs else shapely.Polygon()
        shapely.prepare(u); return u
    land = geom(ROOT / "data/ne_10m_land.geojson")
    if region["lat"][0] < -60:                   # Antarctic ice shelves: floating, but land ice to a colonist
        land = shapely.union(land, geom(ROOT / "data/ne_10m_antarctic_ice_shelves_polys.geojson")); shapely.prepare(land)
    lakes = shapely.union_all([geom(ROOT / "data" / f, 0.02) for f in region.get("lakes", ["ne_10m_lakes.geojson"])])   # only lakes big enough to matter at tile scale
    shapely.prepare(lakes)
    is_land = shapely.contains_xy(land, lon, lat)
    is_lake = shapely.contains_xy(lakes, lon, lat)
    return is_land & ~is_lake, is_lake


def fix_connectivity(kind, reg_ids, groups, nbrs, elon, elat, e_land, frac_land, frac_lake, region, tlon=None, tlat=None):
    """Tiles are ~30 km across, so a half-land threshold breaks narrow islands (Crete) and
    seals narrow straits (Bosporus, Dardanelles, Kerch). Repair both:
      - every real island / landmass stays one connected piece: tile pieces of the same
        Natural Earth polygon are joined through the tiles that hold most of its land;
        an island big enough to matter but with no tile gets its best one;
      - every sea pocket joins the open ocean through the wettest short path; tiny
        pockets with no short way out become land instead."""
    import heapq, shapely
    from shapely.geometry import box, shape
    loc = {int(t): k for k, t in enumerate(reg_ids)}
    cells_per_tile = np.median([len(g) for g in groups if len(g)])
    tile_of_cell = np.empty(len(elon), np.int64)
    for k, g in enumerate(groups): tile_of_cell[g] = k
    nb = lambda k: [loc[u] for u in nbrs[int(reg_ids[k])] if u in loc]

    def components(members):
        members, seen, comps = set(members), set(), []
        for m in members:
            if m in seen: continue
            stack, comp = [m], []
            seen.add(m)
            while stack:
                a = stack.pop(); comp.append(a)
                for b in nb(a):
                    if b in members and b not in seen: seen.add(b); stack.append(b)
            comps.append(comp)
        return comps

    def cheapest_path(src, dst, cost, allowed, max_len, step=lambda b: 1):
        dist, prev, pq = {a: 0.0 for a in src}, {}, [(0.0, 0, a) for a in src]
        heapq.heapify(pq)
        while pq:
            d, n, a = heapq.heappop(pq)
            if d > dist.get(a, 1e18): continue
            if a in dst:
                path = []
                while a not in src: path.append(a); a = prev[a]
                return path, d
            if n >= max_len: continue
            for b in nb(a):
                if not allowed(b): continue
                nd = d + cost(b)
                if nd < dist.get(b, 1e18): dist[b] = nd; prev[b] = a; heapq.heappush(pq, (nd, n + step(b), b))
        return None, None

    # --- land: keep each island in one piece
    bb = box(region["lon"][0], region["lat"][0], region["lon"][1], region["lat"][1])
    polys = []
    for f in json.load(open(ROOT / "data/ne_10m_land.geojson"))["features"]:
        g = shape(f["geometry"])
        for p in (g.geoms if g.geom_type == "MultiPolygon" else [g]):
            if p.intersects(bb): polys.append(p)
    added = joined = grown = 0; tiny = []; owner = {}; pid = 0
    land_cells = np.nonzero(e_land)[0]
    min_deg2 = 0.04 * cells_per_tile * float(np.median(np.abs(np.diff(np.unique(elat[:20000]))))) ** 2
    for p in polys:
        if p.area < min_deg2: tiny.append(p); continue
        x0, y0, x1, y1 = p.bounds
        sel = land_cells[(elon[land_cells] >= x0) & (elon[land_cells] <= x1) & (elat[land_cells] >= y0) & (elat[land_cells] <= y1)]
        if len(sel) == 0: tiny.append(p); continue
        sel = sel[shapely.contains_xy(p, elon[sel], elat[sel])]
        if len(sel) == 0: tiny.append(p); continue
        ks, cnt = np.unique(tile_of_cell[sel], return_counts=True)
        share = {int(a): c / max(1, len(groups[a])) for a, c in zip(ks, cnt)}
        if sum(share.values()) >= 2.0:                            # landmasses only, not islets
            for a, v in share.items():
                if v > owner.get(a, (-1, 0.0))[1] and v >= 0.6 * frac_land[a]: owner[a] = (pid, v)
        pid += 1
        # an island of ~0.12 tile (~100 km2: Grenada, St Kitts, Tobago) still gets a tile;
        # measured against its own tiles, since cells per tile grow toward the poles
        if sum(share.values()) < 0.12: tiny.append(p); continue
        mine = [a for a in share if kind[a] == 1]
        if not mine:
            best = max(share, key=share.get); kind[best] = 1; added += 1; continue
        comps = sorted(components(mine), key=len, reverse=True)
        main = set(comps[0])
        for comp in comps[1:]:
            path, _ = cheapest_path(set(comp), main, lambda b: 1.05 - share.get(b, 0.0),
                                    lambda b: b in share and kind[b] != 2, 8)
            if path is None: continue
            for a in path: kind[a] = 1
            main |= set(comp) | set(path); joined += 1
        # a narrow island (Long Island, Crete) loses most of its tiles to the half-land
        # threshold: give it as many tiles as its land adds up to, best-covered first
        target = int(round(sum(share.values())))
        if target < 80:
            have_n = sum(1 for a in share if kind[a] == 1)
            while have_n < target:
                cand = [b for a in main for b in nb(a) if b in share and kind[b] == 0 and share[b] >= 0.2]
                if not cand: break
                b = max(cand, key=share.get); kind[b] = 1; main.add(b); have_n += 1; grown += 1

    # --- keep separate landmasses separate: a strait narrower than a tile (Johnstone Strait
    # behind Vancouver Island, Messina, the Danish belts) leaves land tiles of two different
    # Natural Earth polygons touching. Turn the wetter tile of each touching pair into sea,
    # never a landmass's last tile.
    def own(a): return owner[a][0] if a in owner and kind[a] == 1 else None
    count_of = {}
    for a in range(len(kind)):
        o = own(a)
        if o is not None: count_of[o] = count_of.get(o, 0) + 1
    split = 0
    for a in range(len(kind)):
        oa = own(a)
        if oa is None: continue
        for b in nb(a):
            ob = own(b)
            if ob is None or ob == oa or kind[a] != 1: continue
            c = a if frac_land[a] < frac_land[b] else b
            oc = own(c)
            if count_of.get(oc, 0) <= 1 or frac_land[c] >= 0.8:
                c = b if c == a else a; oc = own(c)
                if count_of.get(oc, 0) <= 1 or frac_land[c] >= 0.8: continue
            kind[c] = 0; count_of[oc] -= 1; split += 1
    # a mostly-water tile whose land is split between several small pieces has no dominant
    # owner, so the rule above never sees it; when it sits between two different landmasses
    # it is a strait too (Muhu tile joining Saaremaa to the Estonian mainland)
    for a in range(len(kind)):
        if kind[a] != 1 or own(a) is not None or frac_land[a] >= 0.5: continue
        sides = {own(b) for b in nb(a)} - {None}
        if len([o for o in sides if count_of.get(o, 0) >= 2]) >= 2: kind[a] = 0; split += 1
    print(f"  straits: {split} tiles turned to sea between touching landmasses")
    if os.environ.get("STRAIT_PROBE"):      # "lon0,lon1,lat0,lat1": owner, land share and kind of each tile
        x0, x1, y0, y1 = map(float, os.environ["STRAIT_PROBE"].split(","))
        for a in range(len(kind)):
            g = groups[a]
            if len(g) and x0 <= elon[g].mean() <= x1 and y0 <= elat[g].mean() <= y1:
                print(f"    probe {elon[g].mean():6.2f},{elat[g].mean():6.2f} kind {kind[a]} land {frac_land[a]:.2f} owner {owner.get(a)} n_owner {count_of.get(owner.get(a, (None,))[0])}")

    # --- remote atolls (Maldives, Pacific): islands too small for any tile, but the only land
    # for hundreds of km. Sum their area per tile; a tile with >= ~15 km2 of island and no
    # land within 5 tiles becomes land, largest first.
    remote = 0
    if tiny and tlon is not None:
        ttree = cKDTree(lonlat_to_xyz(np.asarray(tlon), np.asarray(tlat)))
        pts = [q.representative_point() for q in tiny]
        _, kk = ttree.query(lonlat_to_xyz(np.array([q.x for q in pts]), np.array([q.y for q in pts])))
        area = {}
        for k_, q in zip(kk, tiny): area[int(k_)] = area.get(int(k_), 0.0) + q.area
        def dense(k_):
            return any(x0 <= tlon[k_] <= x1 and y0 <= tlat[k_] <= y1 for _, x0, x1, y0, y1 in ATOLL_GROUPS)
        for k_, a_ in sorted(area.items(), key=lambda x: -x[1]):
            d_ = dense(k_)
            if a_ < (2.5e-5 if d_ else 1.2e-3) or kind[k_] != 0: continue   # >= ~0.3 / ~15 km2 of island
            ring, near = {k_}, False
            for _ in range(1 if d_ else 5):                     # one tile per atoll group, not per islet
                ring = ring | {b for a in ring for b in nb(a)}
            if any(kind[b] == 1 for b in ring): continue
            kind[k_] = 1; remote += 1
    print(f"  remote atolls: {remote} tiles")

    # --- sea: every pocket reaches the open ocean
    sea = [k for k in range(len(kind)) if kind[k] == 0]
    border = set(k for k in sea if len(nb(k)) < len(nbrs[int(reg_ids[k])]))   # touches the outside ocean
    comps = components(sea)
    open_sea = set()
    for c in comps:
        if border & set(c): open_sea |= set(c)
    if not border and comps: open_sea |= set(max(comps, key=len))   # the whole planet: the world ocean
    opened = filled = 0
    # crossing existing sea is nearly free and does not count toward the length cap,
    # so Black Sea -> Bosporus -> Marmara -> Dardanelles -> Aegean is found in one go
    wet = lambda b: 0.02 if kind[b] == 0 else 1.05 - (1.0 - frac_land[b] - frac_lake[b])
    for c in sorted((c for c in comps if not (set(c) & open_sea)), key=len, reverse=True):
        path, cost = cheapest_path(set(c), open_sea, wet, lambda b: kind[b] != 2, 5, step=lambda b: 0 if kind[b] == 0 else 1)
        cuts = 0 if path is None else sum(1 for a in path if kind[a] != 0)
        # big seas (Black Sea, Azov) get their strait; a small enclosed water (Long Island
        # Sound at tile scale) stays enclosed rather than cutting an island in two
        # ...unless the way out only crosses coastal tiles that are partly water anyway (Strait of
        # Tiran for the Gulf of Aqaba, Rigolet narrows for Lake Melville)
        shore_cut = path is not None and all(frac_land[x] < 0.85 for x in path if kind[x] != 0)
        if path is not None and (cuts == 0 or len(c) >= 10 or (len(c) < 3 and cost <= 1.6) or shore_cut):
            for a in path: kind[a] = 0
            open_sea |= set(c) | set(path); opened += 1
            if cuts: print(f"  sea pocket of {len(c)} tiles near {np.mean(elon[groups[c[0]]]):.1f},{np.mean(elat[groups[c[0]]]):.1f} opened, cutting {cuts} land tiles")
        elif len(c) < 3 and path is not None:
            for a in c: kind[a] = 1
            filled += 1
        else:
            if os.environ.get("POCKET_DEBUG") and path is not None:
                lf = [round(float(frac_land[x]), 2) for x in path if kind[x] != 0]
                print(f"  closed pocket {len(c)} tiles near {np.mean(elon[groups[c[0]]]):.1f},{np.mean(elat[groups[c[0]]]):.1f}: cuts {cuts} cost {cost:.2f} land {lf}")
            open_sea |= set(c)                                          # a real inland sea (Caspian)
    print(f"connectivity: {added} islands given a tile, {joined} island pieces joined, {grown} tiles added to narrow islands, "
          f"{opened} sea pockets opened to the ocean, {filled} tiny pockets filled")
    return kind


def sample_raster(path, lon, lat):
    """Nearest-pixel sample; nodata filled from the nearest valid pixel (coasts)."""
    with rasterio.open(path) as src:
        band = src.read(1).astype(float)
        nod = src.nodata
        valid = ~np.isnan(band) if nod is None else (band != nod) & ~np.isnan(band)
        inv = ~src.transform
        cols, rows = inv * (np.asarray(lon), np.asarray(lat))
        rows, cols = np.floor(rows).astype(int), np.floor(cols).astype(int)
        rows, cols = np.clip(rows, 0, band.shape[0] - 1), np.clip(cols, 0, band.shape[1] - 1)
        vals = band[rows, cols]
        bad = ~valid[rows, cols]
        if bad.any():
            vr, vc = np.nonzero(valid)
            tree = cKDTree(np.column_stack([vr, vc]))
            _, k = tree.query(np.column_stack([rows[bad], cols[bad]]))
            vals[bad] = band[vr[k], vc[k]]
        return vals


KOPPEN = ["", "Af", "Am", "Aw", "BWh", "BWk", "BSh", "BSk", "Csa", "Csb", "Csc", "Cwa", "Cwb", "Cwc", "Cfa", "Cfb", "Cfc",
          "Dsa", "Dsb", "Dsc", "Dsd", "Dwa", "Dwb", "Dwc", "Dwd", "Dfa", "Dfb", "Dfc", "Dfd", "ET", "EF"]


def koppen_at(lon, lat, region):
    """Koppen-Geiger class index (Beck et al. 2023, 1991-2020, 1 km) at each point; 0 = sea."""
    from rasterio.windows import from_bounds
    with rasterio.open(ROOT / "data/koppen/koppen_geiger_0p00833333.tif") as src:
        b = src.bounds
        win = from_bounds(max(b.left, region["lon"][0] - 1), max(b.bottom, region["lat"][0] - 1), min(b.right, region["lon"][1] + 1), min(b.top, region["lat"][1] + 1),
                          src.transform).round_offsets().round_lengths()
        band = src.read(1, window=win)
        inv = ~src.window_transform(win)
    cols, rows = inv * (np.asarray(lon), np.asarray(lat))
    rows = np.clip(np.floor(rows).astype(int), 0, band.shape[0] - 1)
    cols = np.clip(np.floor(cols).astype(int), 0, band.shape[1] - 1)
    return band[rows, cols]


# GLWD v2 vegetated wetland classes: marsh, swamp forest, floodplain, peatland, delta,
# saltmarsh (8-19, 22-31). Left out: open water (1-7, already lakes and rivers), ephemeral
# wetlands (20-21) and salt pans (32), which are dry most of the year, and rice paddies (33).
WETLAND_VEG = np.zeros(256, bool); WETLAND_VEG[8:20] = True; WETLAND_VEG[22:32] = True
PEAT_BOREAL = (22, 23)


def wetland_at(lon, lat, region):
    """Vegetated-wetland cover (0..1) at each point (Lehner et al. 2025), and either the flooded
    share of it (global summary) or the dominant GLWD class (regional crop)."""
    z = np.load(ROOT / f"data/glwd/{region['glwd']}.npz")
    a, b_, c, d, e, f = z["transform"]
    cols = np.floor((np.asarray(lon) - c) / a).astype(int); rows = np.floor((np.asarray(lat) - f) / e).astype(int)
    if "veg_pct" in z:                           # global summary (tools/aggregate_glwd.py): already vegetated-only
        v = z["veg_pct"]
        inside = (rows >= 0) & (rows < v.shape[0]) & (cols >= 0) & (cols < v.shape[1])
        r_, c2 = np.clip(rows, 0, v.shape[0] - 1), np.clip(cols, 0, v.shape[1] - 1)
        fl = z["flood_pct"] if "flood_pct" in z else v
        return np.where(inside, v[r_, c2] / 100.0, 0.0), np.where(inside, fl[r_, c2] / 100.0, 0.0)
    pct, cls = z["area_pct"], z["main_class"]
    inside = (rows >= 0) & (rows < pct.shape[0]) & (cols >= 0) & (cols < pct.shape[1])   # crop ends at 72.5 N
    rows = np.clip(rows, 0, pct.shape[0] - 1); cols = np.clip(cols, 0, pct.shape[1] - 1)
    c_ = np.where(inside, cls[rows, cols], 0)
    return np.where(WETLAND_VEG[c_], pct[rows, cols] / 100.0, 0.0), c_


def seaice_frequency(lon, lat, folder="seaice"):
    """Share of Septembers 1991-2020 (the yearly minimum) in which each point lay inside
    the NSIDC sea-ice extent (G02135 v4, >= 15% concentration). >= 0.5 means perennial ice."""
    import shapefile, shapely, pyproj
    from shapely.geometry import shape
    years = sorted((ROOT / "data" / folder).glob("[12][0-9][0-9][0-9]"))
    wkt = next(years[0].glob("*.prj")).read_text()
    x, y = pyproj.Transformer.from_crs("EPSG:4326", pyproj.CRS.from_wkt(wkt), always_xy=True).transform(np.asarray(lon), np.asarray(lat))
    hits = np.zeros(len(x))
    for yd in years:
        r = shapefile.Reader(str(next(yd.glob("*.shp"))))
        g = shapely.union_all([shape(sh.__geo_interface__) for sh in r.shapes()])
        hits += shapely.contains_xy(g, x, y)
    return hits / max(1, len(years))


def ecoregion_at(lon, lat, region, res=None):
    """RESOLVE Ecoregions 2017 id at each point (0 = none), via a raster of the region."""
    import shapefile
    from rasterio.features import rasterize
    from rasterio.transform import from_origin
    res = res or region.get("eco_res", 0.02)
    x0, x1, y0, y1 = region["lon"][0] - 1, region["lon"][1] + 1, region["lat"][0] - 1, region["lat"][1] + 1
    cache = ROOT / f"data/ecoregions/raster_{x0}_{x1}_{y0}_{y1}_{res}.npy"
    tr = from_origin(x0, y1, res, res)
    w, h = int(round((x1 - x0) / res)), int(round((y1 - y0) / res))
    if cache.exists():
        grid = np.load(cache)
    else:
        r = shapefile.Reader(str(ROOT / "data/ecoregions/Ecoregions2017.shp"), encoding="latin-1")
        shapes = []
        for i, rec in enumerate(r.iterRecords(fields=["ECO_ID"])):
            sh = r.shape(i)
            bx0, by0, bx1, by1 = sh.bbox
            if bx1 < x0 or bx0 > x1 or by1 < y0 or by0 > y1: continue
            shapes.append((sh.__geo_interface__, int(rec["ECO_ID"]) if rec["ECO_ID"] else 9999))
        grid = rasterize(shapes, out_shape=(h, w), transform=tr, fill=-1, dtype="int16")
        np.save(cache, grid)
    cols, rows = ~tr * (np.asarray(lon), np.asarray(lat))
    rows = np.clip(np.floor(rows).astype(int), 0, h - 1); cols = np.clip(np.floor(cols).astype(int), 0, w - 1)
    return grid[rows, cols]


def eco_biome_nums():
    """ECO_ID -> BIOME_NUM, from the shapefile's table."""
    import shapefile
    r = shapefile.Reader(str(ROOT / "data/ecoregions/Ecoregions2017.shp"), encoding="latin-1")
    return {int(rec["ECO_ID"]): int(rec["BIOME_NUM"] or 0) for rec in r.iterRecords(fields=["ECO_ID", "BIOME_NUM"]) if rec["ECO_ID"] is not None}


# Ecoregions whose name says more than their biome category
ECO_OVERRIDE = {
    661: "forest_steppe",   # East European forest steppe (filed under broadleaf forests)
    731: "forest_steppe",   # Kazakh forest steppe
    652: "grass",   # Central Anatolian steppe and woodlands
    688: "AridShrubland", 695: "AridShrubland",   # Zagros / Elburz forest steppe
    729: "Tundra",  # Faroe Islands boreal grasslands
    711: "BorealForest",   # Iceland birch forest and alpine tundra: Koppen ET / the moor rule make the treeless part tundra
    780: "BorealForest",   # Scandinavian montane birch forest and grasslands: birch woodland below the Koppen-ET tree line
    739: "AridShrubland", 797: "AridShrubland", 803: "AridShrubland",   # Syrian xeric, Maghreb dry woodland, SE Iberian shrub
    833: "xeric",   # North Saharan xeric steppe and woodland: shrub on the wetter coast, desert inland
    745: "desert",  # Saharan halophytics: salt flats, not swamp
    69: "desert", 70: "desert", 73: "desert",   # East African, Etosha, Makgadikgadi halophytics: salt pans
    0: "IceSheet",  # Rock and Ice
    # filed as grassland/savanna, but open woodland on the ground: longleaf pine flatwoods,
    # oak savanna, pine barrens
    399: "TemperateForest", 400: "TemperateForest", 403: "TemperateForest", 393: "TemperateForest",
}


def pick_biome_eco(eco, biome_num, kg, temp, rain, elev, warm_q, cold_q, have):
    """Natural vegetation (RESOLVE ecoregion) -> RimWorld biome. Koppen still marks the
    alpine zone (ET/EF) above the tree line, which ecoregions fold into mountain forest."""
    k = KOPPEN[kg] if kg else ""
    if k == "EF": return "IceSheet"
    # ET is "warmest month under 10 C". In the tropical highlands that is a mild, frost-at-night
    # grassland (the puna round Titicaca averages ~9 C), not tundra; Tibet (~0 C) stays tundra
    if k == "ET" and not (biome_num == 10 and temp >= 5): return "Tundra"
    if warm_q < 11.6 and cold_q > -1 and k != "ET": return "Tundra"   # windswept oceanic moor
    kind = ECO_OVERRIDE.get(eco)
    if kind is None:
        kind = {1: "TropicalRainforest", 2: "dry_tropical", 3: "TropicalRainforest", 4: "TemperateForest",
                5: "TemperateForest", 6: "BorealForest", 7: "savanna", 8: "grass", 9: "TemperateSwamp",
                10: "grass", 11: "Tundra", 12: "med", 13: "desert", 14: "TropicalSwamp"}.get(biome_num)
    if kind is None: return None
    if kind == "forest_steppe": return "RP_Prairie" if have("RP_Prairie") else "TemperateForest"
    if kind == "grass":
        # wet mountain grassland (Southern Alps tussock, 2000+ mm): alpine above, beech forest in
        # the valleys a ~30 km tile spans; never dry scrub
        if biome_num == 10 and rain >= 1000: return "Tundra" if warm_q < 10 else "TemperateForest"
        if have("RP_Steppe") and (cold_q < -6 or elev > 700): return "RP_Steppe"   # Kazakh, Lower Volga, Anatolia
        if have("RP_Prairie"): return "RP_Prairie"                                     # forest steppe, Pontic black earth
        # no grassland biome: grass that gets enough rain for its warmth (Canterbury Plains, Pampas,
        # tallgrass prairie, western Ukraine) grows like temperate forest country; the dry steppes
        # (Central Otago, Patagonia, Mongolia, Kazakhstan) are shrubland
        if biome_num == 8 and rain >= 500 and rain >= 27.0 * (temp + 10.0): return "TemperateForest"
        return "AridShrubland"
    if kind == "med":
        return "AridShrubland" if rain < 520 and rain < 30.0 * (temp + 7.0) else "TemperateForest"
    if kind == "desert":
        if rain >= 250: return "AridShrubland"
        if temp < 14: return "RP_ColdDesert" if have("RP_ColdDesert") else "Desert"
        return "ExtremeDesert" if rain < 100 else "Desert"
    if kind == "xeric":
        # graded by rain so the coastal steppe fades through desert into the Sahara proper
        if rain >= 200: return "AridShrubland"
        return "Desert" if rain >= 90 else "ExtremeDesert"
    if eco in FOREST_SAVANNA and rain >= 1300: return "TropicalRainforest"
    if kind == "savanna":
        if have("RP_Savanna"): return "RP_Savanna"
        # subtropical grassland that is humid all year (Koppen Cf: Uruguayan savanna and the campos of
        # Rio Grande do Sul, 1300-1600 mm; Espinal; humid Chaco) is temperate country. Savannas with a
        # dry season stay shrubland: the miombo of Angola and Zambia (Cw/Aw) has as much rain, but
        # none for half the year
        if k.startswith("Cf") and rain >= 500 and rain >= 27.0 * (temp + 10.0): return "TemperateForest"
        return "AridShrubland"
    if kind == "dry_tropical":
        if have("RP_Savanna"): return "RP_Savanna"
        # without a savanna biome, grade by rain: the Caatinga, South Deccan and Sonoran dry
        # forests (500-850 mm) are thorn scrub, Tumbes-Piura is desert, while Indochina,
        # Madagascar and Maranhao dry forests (1300-1900 mm) are still forest
        if rain < 300: return "Desert"
        return "AridShrubland" if rain < 1000 else "TropicalRainforest"
    if kind == "TemperateSwamp" and not have("TemperateSwamp"): return "TemperateForest"
    # "Tropical and subtropical moist forest" also covers the subtropics with real winters
    # (Sichuan, the Yangtze, the Himalayan foothills: coldest quarter ~5 C): temperate forest
    # in RimWorld terms. Hong Kong, Taiwan and the tropical highlands (coldest quarter >= 12 C) stay
    if kind == "TropicalRainforest" and cold_q < 12: return "TemperateForest"
    # "Temperate conifer/broadleaf forest" also covers the Sayan, Altai and Khentii taiga
    # (mean below 0 C, Koppen Dwc/Dfc): boreal forest
    if kind == "TemperateForest" and (temp < -1 or (k[:1] == "D" and k[2:3] in ("c", "d"))): return "BorealForest"
    return kind


# Biomes every game has. The preset itself uses only these, so it loads without any biome mod;
# richer picks from optional mods (Realistic Planets, Medieval Overhaul) go in a separate layer
# that the companion mod applies only where their defs are loaded.
CORE_BIOMES = {"Ocean", "Lake", "SeaIce", "IceSheet", "Tundra", "BorealForest", "TemperateForest", "TropicalRainforest",
               "AridShrubland", "Desert", "ExtremeDesert", "TemperateSwamp", "TropicalSwamp", "ColdBog"}
# African forest-savanna mosaics (Guinean; Northern, Southern, Western Congolian; Victoria Basin):
# about half closed forest, with rainforest rain (~1500 mm) around the Congo basin. Their wetter
# tiles are forest, so the Congo forest reaches its real extent instead of stopping at the core.
FOREST_SAVANNA = {44, 52, 58, 61, 63}
OPTIONAL_BIOMES = ["RP_Prairie", "RP_Steppe", "RP_Savanna", "RP_ColdDesert", "RP_Permafrost", "RP_Oasis",
                   "DankPyon_DarkForest"]   # Realistic Planets, Medieval Overhaul
COLD_BASE = {"BorealForest", "Tundra", "RP_Permafrost", "IceSheet"}
DRY_BASE = {"Desert", "ExtremeDesert", "RP_ColdDesert"}


def refine_biome(name, temp, wet, eco, have, cold_q=0.0, rain=1000.0, flood=None):
    """Overrides on top of the vegetation biome:
    - wetlands (GLWD v2): a tile whose land is >= 25% vegetated wetland is a swamp -
      Cold bog in boreal/tundra country (Karelia, Lapland mires, Flow Country is mild so
      it stays temperate), Tropical swamp where it is hot, else Temperate swamp (Polesie,
      Biebrza, Danube/Volga/Po deltas, Camargue, Donana);
    - permafrost: tundra where the mean annual temperature is <= -4.5 C (Vorkuta, Polar
      Urals, Novaya Zemlya), i.e. the continuous permafrost zone."""
    if name in ("IceSheet",): return name
    # drylands: seasonal floodplains (Tarim, Pilbara) are dry most of the year; only big
    # marshes (Sudd, Okavango, the Mesopotamian marshes) stay swamp, and only standing water
    # counts there: GLWD's seasonally saturated Tigris floodplain (Kut, Amarah) is farmland
    if rain < 400 and flood is not None: wet = flood
    if wet >= (0.6 if rain < 200 else 0.5 if rain < 400 else 0.25):
        # truly tropical (no cool season), a wetland in rainforest country, or a hot one: the Pearl
        # and Red River deltas (~22 C, winter ~14 C) are estuary in the ecoregion map, so they come
        # here through Koppen Cwa (temperate) but are subtropical swamp
        if (cold_q >= 18 or name == "TropicalRainforest" or temp >= 20) and have("TropicalSwamp"): return "TropicalSwamp"
        if name in COLD_BASE and have("ColdBog"): return "ColdBog"
        if have("TemperateSwamp"): return "TemperateSwamp"
    # a dryland "flooded grassland" ecoregion without the standing water to show for it: the
    # Tigris-Euphrates salt marsh ecoregion spans all of lower Iraq, Etosha and Makgadikgadi are pans
    if name in ("TemperateSwamp", "TropicalSwamp") and rain < 400 and flood is not None:
        return "Desert" if rain < 250 else "AridShrubland"
    if name == "Tundra" and temp <= -4.5 and have("RP_Permafrost"): return "RP_Permafrost"
    # an ecoregion swamp (flooded grassland: the Sudd, the Pantanal) takes its climate too
    if name == "TemperateSwamp" and cold_q >= 18 and have("TropicalSwamp"): return "TropicalSwamp"
    return name


# Lakes with no outlet to the sea: rivers end in them. Every other lake is passed through.
CLOSED_LAKES = {"Aral": (60.0, 45.0), "Balkhash": (75.0, 46.5), "Issyk-Kul": (77.3, 42.4), "Chad": (14.0, 13.0), "Great Salt Lake": (-112.5, 41.1),
                "Titicaca/Poopo": (-69.4, -15.8), "Eyre": (137.3, -28.4), "Urmia": (45.4, 37.7), "Van": (42.9, 38.6), "Dead Sea": (35.5, 31.5),
                "Turkana": (36.1, 3.6), "Qinghai": (100.2, 36.9), "Tuz": (33.4, 38.7), "Mar Chiquita": (-62.6, -30.7), "Uvs": (92.8, 50.3),
                "Torrens": (137.9, -31.0), "Gairdner": (135.9, -31.6), "Sistan": (61.2, 31.0), "Ebi": (82.9, 44.9), "Lop Nur/Bosten": (86.9, 41.9),
                "Pyramid/Walker": (-119.6, 40.0), "Abhe/Abaya": (37.8, 6.3), "Chew Bahir": (36.8, 4.7), "Etosha": (16.3, -18.8),
                "Makgadikgadi": (25.6, -20.7), "Natron/Eyasi": (35.8, -2.3), "Rukwa": (32.4, -8.0), "Ulungur": (87.3, 47.2), "Khyargas": (93.3, 49.1),
                "Har-Us": (92.3, 48.0), "Tengiz": (69.0, 50.4), "Hamun-e-Jaz": (58.5, 27.5), "Namtso": (90.6, 30.7), "Siling": (89.0, 31.8)}


# Tiles forced to sea (0), land (1) or lake (2) after the automatic strait/pocket pass, which can open the
# right number of channels in the wrong place when both are under a tile wide. (name, lon, lat, kind)
KIND_OVERRIDES = [
    # Gulf of Corinth opens west through Rio-Antirrio, not east across the isthmus
    ("Rio-Antirrio strait (Achaea side)", 21.91, 38.15, 0),
    ("Gulf of Corinth west end", 22.19, 38.32, 0),
    ("Isthmus of Corinth", 23.15, 37.94, 1),
    # Gallipoli is a peninsula joined to Thrace at Bolayir; the Dardanelles runs on its Asian side
    ("Gallipoli peninsula", 26.28, 40.36, 1),
    ("Bolayir neck", 26.58, 40.52, 1),
    ("Dardanelles mouth (Kumkale)", 26.31, 40.06, 0),
    ("Dardanelles (Canakkale-Lapseki)", 26.61, 40.23, 0),
    # Channel Islands: Guernsey is under the island rule's share of a tile (Jersey, 22 km off
    # Cotentin, already shows as a point of the coast)
    ("Guernsey", -2.58, 49.46, 1),
    # Jersey (22 km off Cotentin) touched the coast tile next to it; Cap de la Hague stuck out as
    # a lone tile
    ("Cotentin west coast, off Jersey", -1.59, 49.17, 0),
    ("Cap de la Hague", -1.61, 49.64, 0),
    # Orkney: the Pentland Firth is under a tile, so Hoy's tile touched Caithness. Make it sea and
    # give the northern isles (Sanday) their tile instead
    ("Hoy / South Ronaldsay", -3.16, 58.76, 0),
    ("Sanday", -2.63, 59.27, 1),
    # Lake Balkhash narrows to a few km at Saryshagan, and its east end too: under half a tile of
    # water, so the lake came out in three pieces
    # Florida Keys: a few hundred metres wide, so no tile of their own; Key West and the middle
    # Keys (Marathon) as two islands off the tip of Florida
    ("Key West", -81.71, 24.56, 1),
    ("Marathon (middle Keys)", -81.20, 24.79, 1),
    # Denmark: a lone tile in the Kattegat off Frederikshavn; Fyn joined Lolland (so Zealand)
    # through Langeland's tile across the Langeland Belt
    ("Kattegat off Frederikshavn", 10.80, 57.29, 0),
    ("Langeland (Langeland Belt)", 10.66, 54.83, 0),
    ("Lake Balkhash, Saryshagan strait", 76.31, 46.55, 2),
    ("Lake Balkhash, east end", 78.39, 46.61, 2),
]


# Island chains made of atolls (lon0, lon1, lat0, lat1): every atoll of ~0.3 km2 or more gets a
# tile unless a neighbouring tile is land already, instead of one tile per ~150 km. Elsewhere only
# atolls of ~15 km2 count, so the Bahamas or the Maldives don't turn into a land bridge.
ATOLL_GROUPS = [
    ("Northwestern Hawaiian Islands", -179.9, -160.5, 22.5, 29.0),
    ("Gilbert Islands", 172.0, 177.5, -3.0, 4.0),
    ("Phoenix Islands", -175.0, -170.0, -5.0, -2.0),
    ("Line Islands", -162.0, -149.5, -12.0, 7.0),
    ("Caroline Islands", 131.0, 164.0, 0.5, 11.0),
]


# Major river deltas: their river-mouth tiles get Geological Landforms' RiverDelta landform (applied
# by the mod; GL otherwise picks deltas at random among coastal landforms). (name, lon, lat, radius deg)
DELTAS = [
    ("Nile", 31.1, 31.45, 0.9), ("Mississippi", -89.9, 29.8, 0.8), ("Ganges-Brahmaputra", 90.0, 22.0, 1.2),
    ("Danube", 29.5, 45.15, 0.6), ("Volga", 47.9, 45.8, 0.8), ("Lena", 126.5, 72.6, 1.0), ("Mekong", 106.4, 9.8, 0.8),
    ("Niger", 6.0, 4.6, 0.9), ("Indus", 67.5, 24.0, 0.6), ("Yangtze", 121.7, 31.5, 0.5), ("Pearl", 113.6, 22.4, 0.5),
    ("Irrawaddy", 95.2, 16.0, 0.8), ("Amazon", -50.0, -0.3, 1.0), ("Orinoco", -61.3, 8.8, 0.8), ("Mackenzie", -135.0, 68.9, 0.6),
    ("Yukon", -164.6, 62.8, 0.5), ("Rhine-Meuse", 4.2, 51.9, 0.4), ("Po", 12.4, 44.95, 0.4), ("Ebro", 0.85, 40.7, 0.5),
    ("Rhone", 4.6, 43.45, 0.4), ("Shatt al-Arab", 48.6, 29.95, 0.5), ("Zambezi", 36.3, -18.8, 0.5), ("Red River", 106.6, 20.3, 0.5),
    ("Yellow River", 119.1, 37.8, 0.5), ("Godavari-Krishna", 81.8, 16.3, 0.8), ("Chao Phraya", 100.55, 13.5, 0.4),
    ("Fraser", -123.2, 49.1, 0.3), ("Colorado", -114.8, 31.8, 0.4),
]

# Distributaries: (river, fork lon, lat, second mouth lon, lat). The drainage gives each tile one
# downstream neighbour, so a delta reaches the sea once; these add the other big branches, one
# river size smaller. A branch whose mouth already has the main river beside it is skipped.
DISTRIBUTARIES = [
    ("Nile (Damietta)", 31.15, 30.15, 31.82, 31.50),
    ("Danube (Chilia)", 28.75, 45.25, 29.75, 45.40), ("Danube (St George)", 28.75, 45.25, 29.62, 44.88),
    ("Rhine (IJssel)", 6.05, 51.85, 5.85, 52.55),
    ("Ganges (Hooghly)", 87.95, 24.80, 88.05, 21.70),
    ("Mekong (Bassac)", 104.92, 11.55, 106.30, 9.50),
    ("Niger (Forcados)", 6.45, 5.40, 5.35, 5.35), ("Niger (Nun)", 6.45, 5.40, 6.08, 4.30),
    ("Lena (Bykovsky)", 126.80, 72.35, 129.20, 71.85), ("Lena (Olenyok channel)", 126.80, 72.35, 123.30, 73.05),
    ("Volga (Buzan)", 48.00, 46.40, 49.00, 45.90), ("Volga (Bakhtemir)", 48.00, 46.40, 47.50, 45.60),
    ("Mississippi (Atchafalaya)", -91.60, 31.00, -91.30, 29.45),
    ("Irrawaddy (Pathein)", 95.40, 17.60, 94.30, 15.95),
    ("Orinoco (Manamo)", -62.30, 8.55, -62.20, 9.95),
    ("Mackenzie (west)", -134.10, 67.60, -136.40, 68.90), ("Mackenzie (east)", -134.10, 67.60, -134.40, 69.45),
    ("Rhone (Petit Rhone)", 4.63, 43.68, 4.35, 43.45),
]


def add_distributaries(edges, river_dist, lon, lat, nbrs, is_water, ocean_like, land_ids, elev):
    """Route each DISTRIBUTARIES branch from the river at its fork to the coast near its real mouth,
    over land off the river's own channels. Returns the branch mouth tiles (for the delta landform)."""
    xyz = lonlat_to_xyz(lon, lat)
    land = np.asarray(land_ids)
    coast = np.array([t for t in land if any(ocean_like[u] for u in nbrs[t])])
    ctree, ltree = cKDTree(xyz[coast]), cKDTree(xyz[land])
    mouths, made = [], 0
    for name, fx, fy, mx, my in DISTRIBUTARIES:
        river_tiles = {t for e in edges for t in e}
        # fork: the biggest river tile within two rings of the point
        _, k = ltree.query(lonlat_to_xyz(np.array([fx]), np.array([fy]))[0]); t0 = int(land[k])
        ring = {t0} | {u for v in nbrs[t0] for u in [v] + list(nbrs[v])}
        size = lambda t: max((RIVER_ORDER.index(d) for e, d in edges.items() if t in e), default=-1)
        fork = max((u for u in ring if u in river_tiles and not is_water[u]), key=size, default=None)
        _, k = ctree.query(lonlat_to_xyz(np.array([mx]), np.array([my]))[0]); goal = int(coast[k])
        if fork is None or size(fork) < 1:
            print(f"  distributary {name}: no river at the fork"); continue
        # the fork's own channels to the sea (main stem and branches already added)
        adj = {}
        for a, b in edges: adj.setdefault(a, []).append(b); adj.setdefault(b, []).append(a)
        main, st = {fork}, [fork]
        while st:
            t = st.pop()
            for u in adj.get(t, ()):
                if u not in main and not is_water[u] and river_dist[u] > river_dist[t]: main.add(u); st.append(u)
        if goal in main or any(u in main for u in nbrs[goal]):
            print(f"  distributary {name}: the river already reaches the sea there"); continue
        # A* over land, off the river's own channels; lower ground is cheaper (deltas run through the lowlands)
        gx = xyz[goal]
        h = lambda t: np.linalg.norm(xyz[t] - gx) / 0.0047
        best, prev, pq = {fork: 0.0}, {fork: None}, [(h(fork), 0.0, fork)]
        while pq:
            f, c, t = heapq.heappop(pq)
            if t == goal or c > 40: break
            if c > best[t]: continue
            for u in nbrs[t]:
                if is_water[u] or u in main: continue
                cu = c + 1.0 + min(1.0, max(0.0, elev[u]) / 200.0)
                if cu < best.get(u, 1e18):
                    best[u] = cu; prev[u] = t; heapq.heappush(pq, (cu + h(u), cu, u))
        if goal not in prev:
            print(f"  distributary {name}: no route"); continue
        path, t = [], goal
        while t is not None: path.append(t); t = prev[t]
        path = path[::-1]
        sea = min((u for u in nbrs[goal] if ocean_like[u]), key=lambda u: np.linalg.norm(xyz[u] - lonlat_to_xyz(np.array([mx]), np.array([my]))[0]))
        path.append(sea)
        dname = RIVER_ORDER[size(fork) - 1]
        for i, (a, b) in enumerate(zip(path, path[1:])):
            k = (min(a, b), max(a, b))          # crossing a smaller river: the bigger def wins
            if k not in edges or RIVER_ORDER.index(edges[k]) < RIVER_ORDER.index(dname): edges[k] = dname
            if not is_water[b]: river_dist[b] = max(int(river_dist[b]), min(255, int(river_dist[fork]) + i + 1))
        mouths.append(goal); made += 1
        print(f"  distributary {name}: {len(path) - 2} tiles, {dname}")
    print(f"distributaries: {made} of {len(DISTRIBUTARIES)}")
    return mouths


# Salt pans: lakes that are dry most years. Natural Earth's "Alkaline Lake" class mixes these with
# wet salt lakes (Great Salt Lake, Dead Sea, Issyk-Kul), so: every Australian alkaline lake (Eyre,
# Torrens, Gairdner, Frome, Mackay, Amadeus...) plus these. They become flat land under Geological
# Landforms' "dry lake" landform instead of open water.
DRY_LAKE_POINTS = {"Etosha": (16.3, -18.8), "Makgadikgadi": (25.6, -20.7), "Lop Nur": (90.3, 40.3),
                   "Chott el Djerid": (8.4, 33.7), "Salar de Uyuni": (-67.5, -20.2)}
AUSTRALIA = (110.0, 155.0, -45.0, -10.0)


def dry_lake_tiles(lon, lat, nbrs, is_lake):
    """Lake tiles of the salt pans: whole connected lake pieces near a pan."""
    import shapely
    from shapely.geometry import shape
    pans = [shape(f["geometry"]) for f in json.load(open(ROOT / "data/ne_10m_lakes.geojson"))["features"]
            if f["properties"].get("featurecla") == "Alkaline Lake" and f["geometry"]
            and AUSTRALIA[0] <= shape(f["geometry"]).centroid.x <= AUSTRALIA[1]
            and AUSTRALIA[2] <= shape(f["geometry"]).centroid.y <= AUSTRALIA[3]]
    pans += [shapely.Point(x, y).buffer(0.6) for x, y in DRY_LAKE_POINTS.values()]
    pan = shapely.union_all(pans).buffer(0.3)
    lakes = set(int(t) for t in np.nonzero(is_lake)[0])
    seen, out = set(), []
    for t0 in lakes:
        if t0 in seen: continue
        comp, st = [], [t0]; seen.add(t0)
        while st:
            a = st.pop(); comp.append(a)
            for b in nbrs[a]:
                if b in lakes and b not in seen: seen.add(b); st.append(b)
        if shapely.contains_xy(pan, lon[comp], lat[comp]).any(): out.extend(comp)
    return sorted(out)


# Real outlets of lakes whose outflow the burned terrain cannot decide: channels are burned far
# below the land, which erases low divides (Chicago is a few metres above Lake Michigan).
# Such a lake is entered by the priority flood only from its outlet, so all of it drains there.
LAKE_OUTLETS = {"Superior": (-84.37, 46.52), "Michigan-Huron": (-82.42, 43.0), "Erie": (-78.92, 42.9),
                "Ontario": (-76.3, 44.15), "Winnipeg": (-97.85, 53.9), "Great Slave": (-117.3, 61.2),
                "Victoria": (33.2, 0.45), "Baikal": (104.85, 51.85)}


def through_lakes(is_lake, nbrs, lon, lat):
    """Lake tiles that rivers flow through: every lake piece except the closed basins."""
    lake = set(int(t) for t in np.nonzero(is_lake)[0]); seen, out, closed = set(), [], 0
    xyz = lonlat_to_xyz(np.array([c[0] for c in CLOSED_LAKES.values()]), np.array([c[1] for c in CLOSED_LAKES.values()]))
    for t0 in lake:
        if t0 in seen: continue
        comp, st = [], [t0]; seen.add(t0)
        while st:
            a = st.pop(); comp.append(a)
            for b in nbrs[a]:
                if b in lake and b not in seen: seen.add(b); st.append(b)
        c = lonlat_to_xyz(lon[comp], lat[comp])
        d = np.min(np.linalg.norm(c[:, None, :] - xyz[None, :, :], axis=2))
        if d < math.radians(1.2): closed += 1
        else: out.extend(comp)
    print(f"  lakes: {closed} closed-basin lake pieces keep their water, {len(out)} lake tiles passed through")
    return out


def place_oases(biome, edges, nbrs, is_water, swamp, rain, bh, have):
    """An oasis is a green spot in true desert: a desert tile with under 200 mm of rain a
    year, fed by a large river with a floodplain or a real wetland, and not on the coast (coastal and delta
    wetlands are swamps or plain desert shore). Euphrates in Syria, the Ural through the
    Kazakh desert."""
    if not have("RP_Oasis"): return
    dry = {bh(x) for x in DRY_BASE if have(x)}
    ocean = bh("Ocean")
    big_river = set()
    for (a, b), d in edges.items():
        if d in ("LargeRiver", "HugeRiver"): big_river.add(a); big_river.add(b)
    count = 0
    for t in np.nonzero(np.isin(biome, list(dry)))[0]:
        t = int(t)
        if rain[t] >= 200 or any(biome[u] == ocean for u in nbrs[t]): continue
        # a big river makes an oasis only where it has a floodplain (Egyptian Nile, Tarim,
        # Euphrates at Deir: yes; the Nubian Nile gorges, Orange at Upington: bare desert)
        # away from a big river it takes a real marsh (>= 30% wetland): the Aralkum seabed and
        # seasonal floodplain blobs between the Amu and Syr Darya are not oases
        if (t in big_river and swamp[t] >= 0.16) or swamp[t] >= 0.6:
            biome[t] = bh("RP_Oasis"); count += 1
    print(f"oases: {count} desert tiles with water")


def place_special(biome, lon, lat, land_ids, bh, defs):
    """Hand-placed biomes from data/special_biomes.json (Dark Forest in old-growth forests)."""
    spec = json.load(open(ROOT / "data/special_biomes.json"))["places"]
    forest = {bh(x) for x in ("TemperateForest", "BorealForest") if ("biome", x) in defs}
    land = np.array(sorted(land_ids))
    for p in spec:
        if ("biome", p["biome"]) not in defs: continue
        d = 6371.0 * np.arccos(np.clip(np.sin(np.radians(lat[land])) * np.sin(np.radians(p["lat"])) +
                                       np.cos(np.radians(lat[land])) * np.cos(np.radians(p["lat"])) * np.cos(np.radians(lon[land] - p["lon"])), -1, 1))
        hit = land[(d <= max(p["radius_km"], 18.0))]
        hit = [t for t in hit if biome[t] in forest] or ([int(land[np.argmin(d)])] if d.min() < 40 else [])
        for t in hit: biome[t] = bh(p["biome"])
        print(f"  {p['name']}: {len(hit)} tiles of {p['biome']}")


def pick_biome_koppen(kg, temp, rain, elev, warm_q, cold_q, t_range, have):
    """Koppen-Geiger class -> RimWorld biome, with exceptions Koppen cannot see:
    - treeless windswept oceanic coasts (Iceland, Shetland, Highland moor) -> tundra;
    - continental grassland: Koppen calls the Pontic-Caspian steppe and central Anatolia
      Dfa/Dsa because their rain is spread over the year; treat a continental tile
      (annual range >= 30 C) that is drier than Koppen's summer-rain aridity line
      (20 T + 280 mm) as grassland too. The Hungarian plain sits just above it;
    - grassland -> scrub (mild Mediterranean winter), steppe (harsh winter or plateau)
      or prairie (fertile lowland);
    - the wet/dry split inside Csa (Alentejo scrub vs Lisbon woodland)."""
    k = KOPPEN[kg]
    if k == "EF": return "IceSheet"
    if k == "ET": return "Tundra"
    if warm_q < 11.6 and cold_q > -1: return "Tundra"
    if k[0] in "CD" and k[2] in "cd": return "BorealForest"        # Dfc, Dfd, Cfc, Dsc...: cold short summers
    grass = k == "BSk" or (k[0] in "CD" and t_range >= 30 and rain < 20.0 * temp + 280.0)
    if grass:
        if rain < 250: return "RP_ColdDesert" if have("RP_ColdDesert") else "Desert"   # Caspian semi-desert
        if cold_q > 2: return "AridShrubland"                      # Mediterranean semi-arid: Ebro, Murcia, Madrid
        if have("RP_Steppe") and (cold_q < -6 or elev > 700): return "RP_Steppe"   # Lower Volga, Anatolia
        return "RP_Prairie" if have("RP_Prairie") else "AridShrubland"               # Pontic black earth
    if k == "Csa":
        return "AridShrubland" if rain < 520 and rain < 30.0 * (temp + 7.0) else "TemperateForest"
    if k[0] in "CD": return "TemperateForest"
    if k == "BSh": return "AridShrubland"
    if k == "BWk": return "RP_ColdDesert" if have("RP_ColdDesert") else "Desert"
    if k == "BWh": return "ExtremeDesert" if rain < 100 else "Desert"
    if k in ("Af", "Am"): return "TropicalRainforest"
    if k == "Aw": return "RP_Savanna" if have("RP_Savanna") else "AridShrubland"
    return None


def pick_biome(temp, rain, elev, warm_q, cold_q, t_range, have):
    """Real climate -> RimWorld biome name (land tiles only).
    warm_q / cold_q = mean temperature of the warmest / coldest quarter (BIO10 / BIO11),
    t_range = annual temperature range (BIO7). Thresholds checked against Reykjavik,
    Shetland, Helgeland, Bergen, Edinburgh, St Petersburg, Warsaw, Kyiv, Hungary, Meseta."""
    if warm_q < 0: return "IceSheet"
    if warm_q < 9.5: return "Tundra"                               # beyond the tree line
    if warm_q < 11.6 and cold_q > -1: return "Tundra"              # windswept oceanic moor: Iceland, Shetland, Highlands
    if temp < 4 or (warm_q < 13 and cold_q < 0) or (cold_q < -5 and warm_q < 17):
        return "BorealForest"                                      # subarctic coast, continental taiga
    arid = 30.0 * (temp + 7.0)                                     # rainfall below which it is dry for its warmth
    if t_range >= 30 and 250 <= rain < 1.35 * arid and temp < 14:  # continental grassland
        # harsh winters or high plateau -> thin-soil steppe (Lower Volga, Anatolia, Meseta);
        # milder lowland -> fertile prairie (Hungarian plain, Ukrainian black earth)
        if have("RP_Steppe") and (cold_q < -6 or elev > 700): return "RP_Steppe"
        if have("RP_Prairie"): return "RP_Prairie"
    if cold_q >= 18:                                               # frost-free tropics (atolls, cays)
        # graded by rain like the dry tropical forests: Scorpion Reef (26 C, 643 mm) is scrubby
        # cays, not temperate forest
        if rain < 300: return "ExtremeDesert" if rain < 100 else "Desert"
        if rain < 1000: return "RP_Savanna" if have("RP_Savanna") else "AridShrubland"
        return "TropicalRainforest"
    if rain < 150: return "ExtremeDesert" if temp > 18 else ("RP_ColdDesert" if temp < 14 and have("RP_ColdDesert") else "Desert")
    if rain < 300: return "Desert"
    if rain < 520 and rain < arid: return "AridShrubland"
    if temp >= 22 and rain >= 1500: return "TropicalRainforest"
    return "TemperateForest"


# Natural Earth class -> RimWorld FeatureDef (the def only picks the label's kind; "biome"
# takes the def of the region's most common biome)
REGION_FEATURE = {"Desert": "Desert", "Range/mtn": "MountainRange", "Plateau": "MountainRange", "Foothills": "MountainRange",
                  "Gorge": "MountainRange", "Peninsula": "Peninsula", "Pen/cape": "Peninsula", "Isthmus": "Peninsula",
                  "Island": "Island", "Island group": "Archipelago", "Wetlands": "swamp", "Delta": "swamp", "Tundra": "Tundra",
                  "Basin": "biome", "Plain": "biome", "Lowland": "biome", "Valley": "biome", "Depression": "biome",
                  "Geoarea": "biome"}   # "Coast" left out: 20 Antarctic coast names
MARINE_FEATURE = {"ocean": "Ocean", "sea": "Sea", "bay": "Bay", "gulf": "Bay", "sound": "Bay", "inlet": "Bay", "fjord": "Bay",
                  "lagoon": "Bay", "strait": "Sea", "channel": "Sea", "generic": "Sea"}
BIOME_FEATURE = {"TemperateForest": "TemperateForest", "DankPyon_DarkForest": "TemperateForest", "TropicalRainforest": "TropicalRainforest",
                 "BorealForest": "BorealForest", "AridShrubland": "AridShrubland", "RP_Prairie": "AridShrubland",
                 "RP_Steppe": "AridShrubland", "RP_Savanna": "AridShrubland", "Desert": "Desert", "ExtremeDesert": "Desert",
                 "RP_ColdDesert": "Desert", "RP_Oasis": "Desert", "Tundra": "Tundra", "RP_Permafrost": "Tundra",
                 "IceSheet": "IceSheet", "SeaIce": "IceSheet", "TemperateSwamp": "TemperateSwamp", "TropicalSwamp": "TropicalSwamp",
                 "ColdBog": "ColdBog"}


def nice_name(props):
    # regions: NAME_EN has proper case ("Sahara"); marine and lakes: their own "name"
    # (marine name_en merges North/South Pacific; lake name_en is odd: Victoria -> "Nyanza")
    n = props.get("NAME_EN") or props.get("NAME") or props.get("name") or ""
    n = " ".join(n.split())
    if n.isupper():
        small = {"of", "the", "de", "del", "and", "da", "do", "al"}
        n = " ".join(w.lower() if i and w.lower() in small else w.capitalize() for i, w in enumerate(n.lower().split()))
    n = n[:1].upper() + n[1:]
    n = re.sub(r"\b(mountains|hills|range|plateau|peninsula|desert|islands?|basin|valley)\b", lambda m: m.group(1).capitalize(), n)
    n = re.sub(r"\bIs\.$", "Islands", n); n = re.sub(r"\bI\.$", "Island", n)
    return n


FILL_RANK_REGION = 5      # Natural Earth regions to this rank are second-tier labels (first tier: <= 2)
FILL_RANK_EXTRA = 2       # marine areas and lakes: second tier = up to this many ranks past the first
NE_PROMOTE_VIEWS = 60_000 # ... and with this many it is labelled like a first-tier one
NE_FILL_VIEWS = 30_000    # page views a year a second-tier Natural Earth name needs
FILL_KM = 480             # a second-tier label needs no other label within this distance
WD_VIEWS_SMALL, WD_VIEWS_MID, WD_VIEWS_BIG, WD_VIEWS_NOAREA = 40_000, 30_000, 10_000, 40_000   # views/yr, by area <5k / <50k / more km2
WD_MIN_SITELINKS = 30     # ...and known beyond English (The Fens, Yorkshire Dales: many readers, few languages)
WD_FILL_SHARE = 0.3       # a Wikidata feature with this share of the views it needs is second tier
LABEL_TILT_GROW = 1.0
GROUP_MIN_SHARE = 0.25    # a label whose pieces outside the biggest hold this share is an island group...
GROUP_KEEP_ISLAND = 40    # tiles: a smaller island inside a labelled group gets no label of its own
GROUP_GROW = 2.5          # ... labelled across the group, up to this times the vanilla size
LABEL_TILT_ELONGATION = 2.2   # a feature this many times longer than wide is labelled along its length...
LABEL_TILT_MIN, LABEL_TILT_MAX = 12, 65   # ... if that tilts the text by this much (degrees)


def wd_tier(e, area):
    """How well known a Wikidata feature is: 1 = label it, 2 = only where the map is empty, 0 =
    never. Readers, not bot-written articles: English Wikipedia page views per year (the smaller
    the feature, the more it needs) plus articles in WD_MIN_SITELINKS languages, so neither
    Cebuano stubs (Belgica Mountains) nor English-only fame (The Fens) is enough. Falls back to
    sitelinks without views."""
    if "views" not in e:
        need = (60 if e["kind"] == "range" else 50) if area is None else 50 if area < 5000 else 35 if area < 50000 else 15
        return 1 if e["sitelinks"] >= need else 0
    v = e["views"]
    # no recorded area: a famous mountain or park is not a map region; many Wikipedias suggests a range
    if area is None and e["sitelinks"] < 50: return 0
    if e["sitelinks"] < WD_MIN_SITELINKS: return 0
    need = WD_VIEWS_NOAREA if area is None else WD_VIEWS_SMALL if area < 5000 else WD_VIEWS_MID if area < 50000 else WD_VIEWS_BIG
    return 1 if v >= need else 2 if v >= need * WD_FILL_SHARE else 0


def build_labels(lon, lat, nbrs, biome, names, region, xyz, dry_tiles=()):
    """World features (map labels) from Natural Earth named regions, marine areas and big lakes,
    plus data/labels_extra.json. Each label owns the tiles inside its shape (land regions:
    land tiles; seas: water tiles), smaller shapes winning overlaps; it is drawn at the
    shape's pole of inaccessibility, sized like vanilla (2.4 x tile distance to the edge)."""
    import shapely
    from shapely.geometry import shape, Point
    from shapely.ops import polylabel
    n = len(lon); bname = np.array([names[int(b)] for b in biome])
    water = np.isin(bname, ["Ocean", "SeaIce"]); lake = bname == "Lake"; land = ~(water | lake)
    lake = lake.copy(); lake[list(dry_tiles)] = True               # salt pans keep their lake label
    in_box = (lat >= region["lat"][0]) & (lat <= region["lat"][1]) & (lon >= region["lon"][0]) & (lon <= region["lon"][1])
    # tier 1 = well known, labelled anywhere there is room; tier 2 = the next rank down, labelled
    # only where no other label is near (open oceans, Pacific island groups)
    cands = []   # (name, def or 'biome'/'swamp', geometry, mask, tier)
    for f in json.load(open(ROOT / "data/ne_10m_geography_regions_polys.geojson"))["features"]:
        p = f["properties"]; d = REGION_FEATURE.get(p["FEATURECLA"])
        if not (d and p["SCALERANK"] <= FILL_RANK_REGION and f["geometry"]): continue
        g = shape(f["geometry"])
        if p["SCALERANK"] > 2 and g.bounds[3] < -60: continue          # no second-tier Antarctic names
        # Antarctica keeps East/West Antarctica and its peninsula, not every named land
        if g.bounds[3] < -60 and (p["FEATURECLA"] in ("Geoarea", "Plateau") and p["NAME"] not in ("East Antarctica", "West Antarctica")
                                  or p["FEATURECLA"] == "Range/mtn" and p["SCALERANK"] > 1): continue
        cands.append((nice_name(p), d, g, land, 1 if p["SCALERANK"] <= 2 else 2, p.get("WIKIDATAID")))
    for f in json.load(open(ROOT / "data/ne_10m_geography_marine_polys.geojson"))["features"]:
        p = f["properties"]; d = MARINE_FEATURE.get(p["featurecla"])
        if p["name"] == "Caspian Sea": d = "Lake"
        if d and f["geometry"] and shape(f["geometry"]).bounds[3] < -60 and p["featurecla"] not in ("ocean", "sea"): continue   # Antarctic inlets
        # oceans, seas and gulfs to rank 4; bays, straits, sounds and channels only the major ones
        max_rank = 4 if p["featurecla"] in ("ocean", "sea", "gulf") else 3
        if d and p["scalerank"] <= max_rank + FILL_RANK_EXTRA and f["geometry"]:
            cands.append((nice_name(p), d, shape(f["geometry"]), water | lake if d == "Lake" else water, 1 if p["scalerank"] <= max_rank else 2, p.get("wikidataid")))
    for f in json.load(open(ROOT / "data/ne_10m_lakes.geojson"))["features"]:
        p = f["properties"]
        if p.get("scalerank") is not None and p["scalerank"] <= 2 + FILL_RANK_EXTRA and p.get("name") and p.get("featurecla") != "Reservoir" and f["geometry"]:
            cands.append((nice_name(p), "Lake", shape(f["geometry"]), lake, 1 if p["scalerank"] <= 2 else 2, p.get("wikidataid")))
    extra = json.load(open(ROOT / "data/labels_extra.json"))
    seen = set(extra.get("exclude", []))                         # blacklisted names, from any source
    feats = []
    cands.sort(key=lambda c: c[4])                               # a name goes to its tier-1 shape first
    # second-tier Natural Earth names must be known too (English Wikipedia readers; see fetch_pageviews.py)
    nev = ROOT / "data/ne_pageviews.json"
    ne_views = json.load(open(nev))["views"] if nev.exists() else {}
    for nm, d, g, mask, tier, qid in cands:
        if not nm or nm in seen: continue
        fame = ne_views.get(qid) if qid else None                  # None: no Wikidata link (Falkland Is.)
        if tier == 2 and fame is not None and fame < NE_FILL_VIEWS: continue
        if tier == 2 and fame is not None and fame >= NE_PROMOTE_VIEWS: tier = 1   # Colorado Plateau
        fame = fame or 0
        if d in ("Island", "Archipelago"): g = g.buffer(0.2)          # islands smaller than a tile (Tonga, Samoa)
        x0, y0, x1, y1 = g.bounds
        sel = np.nonzero(mask & in_box & (lon >= x0) & (lon <= x1) & (lat >= y0) & (lat <= y1))[0]
        if len(sel) == 0: continue
        sel = sel[shapely.contains_xy(g, lon[sel], lat[sel])]
        if os.environ.get("LABEL_PROBE_NAME") and nm in os.environ["LABEL_PROBE_NAME"].split(";"): print(f"  probe cand {nm} tier {tier}: {len(sel)} tiles")
        if len(sel) < (1 if d in ("Island", "Archipelago") else 2): continue
        part = max(g.geoms, key=lambda q: q.area) if g.geom_type == "MultiPolygon" else g
        try: c = polylabel(part, tolerance=0.05)
        except Exception: c = part.representative_point()
        seen.add(nm); feats.append(dict(name=nm, d=d, tiles=sel, at=(c.x, c.y), tier=tier, fame=fame))
    for e in extra["labels"]:
        dist = 6371.0 * np.arccos(np.clip(np.sin(np.radians(lat)) * np.sin(np.radians(e["lat"])) + np.cos(np.radians(lat)) *
                                          np.cos(np.radians(e["lat"])) * np.cos(np.radians(lon - e["lon"])), -1, 1))
        sel = np.nonzero(land & in_box & (dist <= e["radius_km"]))[0]
        if len(sel): feats.append(dict(name=e["name"], d=e["def"], tiles=sel, at=(e["lon"], e["lat"]), tier=1))
    # Wikidata (CC0): named forests, ranges, regions... that Natural Earth lacks. A label needs
    # a real extent (>= 500 km2, or 50+ Wikipedias when no area is recorded), not continent
    # scale, and no Natural Earth label of the same name nearby.
    wd = ROOT / "data/wikidata_labels.json"
    if wd.exists():
        import re as _re
        def norm(x):
            x = _re.sub(r"\b(the|mountains?|mts?|range|forest|desert|plateau|plain|region|peninsula|pen|islands?|is|valley|basin)\b\.?", " ", x.lower())
            return " ".join(_re.sub(r"[^a-z0-9 ]", " ", x).split())
        have = [(norm(f["name"]), f["at"], f) for f in feats]
        WD_DEF = {"forest": "forest", "range": "MountainRange", "plateau": "MountainRange", "desert": "Desert", "wetland": "swamp",
                  "peninsula": "Peninsula", "archipelago": "Archipelago", "plain": "biome", "region": "biome", "valley": "biome", "depression": "biome"}
        WD_RADIUS = {"forest": 40, "range": 120, "plateau": 150, "desert": 200, "wetland": 50, "peninsula": 100, "archipelago": 80,
                     "plain": 200, "region": 150, "valley": 60, "depression": 80}
        added_wd = 0
        for e in json.load(open(wd))["items"]:
            a = extra.get("area_km2", {}).get(e["name"], e["area_km2"])   # hand fixes for bad Wikidata areas
            if a is not None and not (500 <= a <= 3e6): continue
            # capes, single volcanoes and summits have no area and are too small to label
            if a is None and e["kind"] not in ("range", "desert", "forest"): continue
            tier = wd_tier(e, a)
            if not tier: continue
            if e["name"] in seen:       # same name already labelled: a second-tier shape becomes first tier if this is well known
                for f_ in feats:
                    if f_["name"] == e["name"]: f_["tier"] = min(f_["tier"], tier)
                continue
            nm = norm(e["name"])
            def near(p_, dlat, dlon): return abs(e["lat"] - p_[1]) < dlat and abs(((e["lon"] - p_[0] + 180) % 360) - 180) < dlon
            # same name within ~2500 km (big features' label points differ a lot), or one name
            # inside the other nearby; two Sierra Nevadas on two continents both stay
            dup = [f_ for h, p_, f_ in have if (nm == h and near(p_, 22, 30)) or (len(nm) > 3 and (nm in h or h in nm) and near(p_, 8, 12))]
            if not nm: continue
            if dup:                     # already there (a second-tier Natural Earth shape is promoted if this one is well known)
                for f_ in dup:
                    if f_["tier"] == 2 and tier == 1 and e["name"] not in seen:   # promoted: Wikipedia's name (Kola -> Kola Peninsula)
                        seen.add(e["name"]); f_["name"] = e["name"]
                    f_["tier"] = min(f_["tier"], tier)
                continue
            r_km = math.sqrt(a / math.pi) if a else WD_RADIUS[e["kind"]]
            dist = 6371.0 * np.arccos(np.clip(np.sin(np.radians(lat)) * np.sin(np.radians(e["lat"])) + np.cos(np.radians(lat)) *
                                              np.cos(np.radians(e["lat"])) * np.cos(np.radians(lon - e["lon"])), -1, 1))
            sel = np.nonzero(land & in_box & (dist <= max(r_km, 20.0)))[0]
            if len(sel) == 0: continue
            feats.append(dict(name=e["name"], d=WD_DEF[e["kind"]], tiles=sel, at=(e["lon"], e["lat"]), tier=tier, fame=e.get("views", 0)))
            have.append((nm, (e["lon"], e["lat"]), feats[-1])); added_wd += 1
        print(f"  wikidata: {added_wd} labels added")

    # a label mostly inside a bigger one of the same kind is redundant at this scale
    # (Queen Elizabeth Islands in the Canadian Arctic Archipelago, sub-ranges of the Alps)
    feats.sort(key=lambda f: (f["tier"], -len(f["tiles"])))
    keep, nested = [], 0
    for f in feats:
        ts = set(int(t) for t in f["tiles"])
        if any(k["d"] == f["d"] and len(k["tiles"]) > len(ts) and len(ts & k["set"]) >= 0.7 * len(ts) for k in keep):
            if os.environ.get("LABEL_PROBE_NAME") and f["name"] in os.environ["LABEL_PROBE_NAME"].split(";"): print(f"  probe nested {f['name']}")
            nested += 1; continue
        f["set"] = ts; keep.append(f)
    feats = keep
    # an island group is named as a whole: its small islands are not (Hawaiian Islands, not
    # Niihau and Molokai); big ones (North Island, Great Britain) keep their own label if it fits
    groups_ = [k for k in feats if k["d"] == "Archipelago"]
    keep = []
    for f in feats:
        inside = [k for k in groups_ if k is not f and len(k["set"]) > len(f["set"]) and len(f["set"] & k["set"]) >= 0.7 * len(f["set"])]
        if f["d"] in ("Island", "Archipelago") and len(f["set"]) < GROUP_KEEP_ISLAND and inside:
            for k in inside: k["tier"] = min(k["tier"], f["tier"])
            nested += 1; continue
        keep.append(f)
    feats = keep
    print(f"  nested: {nested} labels inside a bigger one of the same kind dropped")
    pins = extra.get("pin", {})
    out = []
    for f in feats:
        members = f["set"]
        # like vanilla FeatureWorker: the label goes on the tile deepest inside the feature
        # (polylabel of a multi-part polygon picked one part: the Sahara landed in Sudan), and its
        # size is 2.4 x that tile's distance to the edge. Ties go to the tile nearest the source point.
        depth = {t: 0 for t in members if any(u not in members for u in nbrs[t])}
        frontier = list(depth)
        while frontier:
            nxt = []
            for t in frontier:
                for u in nbrs[t]:
                    u = int(u)
                    if u in members and u not in depth: depth[u] = depth[t] + 1; nxt.append(u)
            frontier = nxt
        for t in members: depth.setdefault(t, 0)
        best_d = max(depth.values())
        tl = np.array(sorted(t for t, v in depth.items() if v == best_d))
        q = lonlat_to_xyz(np.array([f["at"][0]]), np.array([f["at"][1]]))[0]
        t0 = int(tl[np.argmin(np.linalg.norm(xyz[tl] - q, axis=1))])
        if f["d"] in ("Ocean", "Sea", "Bay") and best_d >= 2:
            # seas: the middle of the sea, not its single deepest point, which sits off to one side
            # (Bering Sea, North Pacific): the tile nearest the sea's centre that is at least half
            # as deep as the deepest, so the name still clears the coasts
            ok_ = np.array(sorted(t for t, v_ in depth.items() if v_ >= 0.5 * best_d))
            c_ = xyz[np.fromiter(members, np.int64)].mean(axis=0)
            t0 = int(ok_[np.argmin(np.linalg.norm(xyz[ok_] - c_ / np.linalg.norm(c_), axis=1))])
        if best_d > 0: f["at"] = (float(lon[t0]), float(lat[t0]))
        size = max(1.0, best_d * 2.4)
        # island groups (New Zealand, Fiji, Svalbard): the deepest tile is always on the biggest
        # island, so the name goes over the middle of the whole group instead, sized to its length
        pieces, left = [], set(members)
        while left:
            t = left.pop(); comp = [t]; stack = [t]
            while stack:
                a = stack.pop()
                for u in nbrs[a]:
                    u = int(u)
                    if u in left: left.remove(u); comp.append(u); stack.append(u)
            pieces.append(comp)
        strait_angle = None
        group = len(pieces) >= 2 and 1 - max(len(c) for c in pieces) / len(members) >= GROUP_MIN_SHARE
        if group:
            # the middle of the group's extent along its own axes (a tile-weighted mean is pulled
            # onto the biggest island: New Zealand's name sat on the South Island)
            ts_ = np.fromiter(members, np.int64)
            v = xyz[ts_].mean(axis=0); lo_c = math.degrees(math.atan2(v[1], v[0])); la_c = math.degrees(math.asin(v[2] / np.linalg.norm(v)))
            X = (((lon[ts_] - lo_c + 180) % 360) - 180) * 111.0 * math.cos(math.radians(la_c))
            Y = (lat[ts_] - la_c) * 111.0
            _, evec = np.linalg.eigh(np.cov(np.vstack([X, Y])))
            P = np.vstack([X, Y]).T @ evec                                     # km along the minor, major axes
            mid = evec @ ((P.min(axis=0) + P.max(axis=0)) / 2)                 # back to km east, north
            la_m = la_c + mid[1] / 111.0
            f["at"] = ((lo_c + mid[0] / (111.0 * math.cos(math.radians(la_c))) + 180) % 360 - 180, la_m)
            # two main islands (New Zealand): across the strait between them, along the line joining them
            pieces.sort(key=len, reverse=True)
            if len(pieces[1]) >= GROUP_MIN_SHARE * len(members) and len(pieces[0]) + len(pieces[1]) >= 0.8 * len(members):
                A, B = np.array(pieces[0]), np.array(pieces[1])
                dd = np.linalg.norm(xyz[A][:, None, :] - xyz[B][None, :, :], axis=2)
                i_, j_ = np.unravel_index(np.argmin(dd), dd.shape)
                v = xyz[A[i_]] + xyz[B[j_]]
                f["at"] = (math.degrees(math.atan2(v[1], v[0])), math.degrees(math.asin(v[2] / np.linalg.norm(v))))
                ca, cb = xyz[A].mean(axis=0), xyz[B].mean(axis=0)
                lla = [(math.degrees(math.atan2(c[1], c[0])), math.degrees(math.asin(c[2] / np.linalg.norm(c)))) for c in (ca, cb)]
                dx = (((lla[1][0] - lla[0][0] + 180) % 360) - 180) * math.cos(math.radians((lla[0][1] + lla[1][1]) / 2))
                strait_angle = (math.degrees(math.atan2(lla[1][1] - lla[0][1], dx)) + 90) % 180 - 90
        if f["name"] in pins: f["at"] = tuple(pins[f["name"]])   # hand-placed (lon, lat)
        # long, narrow features (Red Sea, Andes, Japan) are written along their length, like a
        # paper map: the angle of the tiles' main axis in the local east/north plane
        angle = 0.0
        tiles_ = np.fromiter(members, np.int64)
        if len(tiles_) >= 12:
            X = (((lon[tiles_] - f["at"][0] + 180) % 360) - 180) * 111.0 * np.cos(np.radians(lat[tiles_]))   # km east
            Y = (lat[tiles_] - f["at"][1]) * 111.0                                                        # km north
            ev, evec = np.linalg.eigh(np.cov(np.vstack([X, Y])))
            if ev[0] > 0 and math.sqrt(ev[1] / ev[0]) >= LABEL_TILT_ELONGATION:
                ang = math.degrees(math.atan2(evec[1, 1], evec[0, 1]))
                ang = (ang + 90) % 180 - 90                           # -90..90: text reads left to right
                if LABEL_TILT_MIN <= abs(ang) <= LABEL_TILT_MAX:
                    angle = ang
                    # along its length the name can be bigger than the width allows: up to
                    # 0.8 x the length, at most twice the vanilla size
                    length = 2 * math.sqrt(3 * ev[1]) / 31.5                               # tiles
                    e_fit = 0.8 * length * 30 / max(6, len(f["name"]))
                    size = max(size, min(LABEL_TILT_GROW * size, float(np.interp(e_fit, [15, 40, 90, 150, 200], [10, 25, 50, 100, 200]))))
        if strait_angle is not None and f["name"] not in pins:
            angle = strait_angle if LABEL_TILT_MIN <= abs(strait_angle) <= LABEL_TILT_MAX else 0.0
        if group and len(tiles_) >= 3:
            X = (((lon[tiles_] - f["at"][0] + 180) % 360) - 180) * 111.0 * np.cos(np.radians(lat[tiles_]))
            Y = (lat[tiles_] - f["at"][1]) * 111.0
            length = 2 * math.sqrt(3 * max(np.linalg.eigvalsh(np.cov(np.vstack([X, Y]))))) / 31.5   # tiles
            e_fit = 0.7 * length * 30 / max(6, len(f["name"]))
            size = min(GROUP_GROW * size, max(size, float(np.interp(e_fit, [15, 40, 90, 150, 200], [10, 25, 50, 100, 200]))))
        d = f["d"]
        if d == "forest":
            b, cnt = np.unique(bname[f["tiles"]], return_counts=True)
            d = {"TropicalRainforest": "TropicalRainforest", "BorealForest": "BorealForest"}.get(b[np.argmax(cnt)], "TemperateForest")
        if d in ("biome", "swamp"):
            b, cnt = np.unique(bname[f["tiles"]], return_counts=True)
            d = BIOME_FEATURE.get(b[np.argmax(cnt)], "TemperateForest")
            if f["d"] == "swamp" and d not in ("TemperateSwamp", "TropicalSwamp", "ColdBog"):
                d = "TropicalSwamp" if abs(lat[t0]) < 23.5 else "TemperateSwamp"
        la, lo = math.radians(f["at"][1]), math.radians(f["at"][0])
        out.append(dict(name=f["name"], def_=d, size=size, angle=angle, tier=f["tier"], fame=f.get("fame", 0), tiles=f["tiles"], t0=t0,
                        lat_=f["at"][1], lon_=f["at"][0],
                        center=(100 * math.cos(la) * math.sin(lo), 100 * math.sin(la), -100 * math.cos(la) * math.cos(lo))))
    # Declutter: the game draws a small feature's name at a fixed minimum size (about a tile
    # high), so a dozen German ranges within a few tiles overprint each other. Place labels
    # pinned first, then tier 1 biggest first, then tier 2 by rank, dropping any whose text box
    # would overlap one already placed; a tier-2 label also needs FILL_KM of empty map around
    # it. Text box, in tiles (~30 km): line height E/15, character width E/30 (E = the game's
    # EffectiveDrawSize), words wrapped at ~12 characters at the minimum size.
    from shapely.geometry import box as sbox
    from shapely import affinity
    def effective(m):
        return float(np.interp(m, [10, 25, 50, 100, 200], [15, 40, 90, 150, 200]))
    def text_box(o):
        e = effective(o["size"]); lines, cur = [], ""
        for w in o["name"].split():
            if cur and len(cur) + 1 + len(w) > 12: lines.append(cur); cur = w
            else: cur = (cur + " " + w).strip()
        lines.append(cur)
        width = max(len(l) for l in lines) * e / 30.0 * 30.0          # km
        height = len(lines) * e / 15.0 * 30.0
        return width * 1.35, height * 1.6        # clear space around each label, not just no overlap
    for o in out: o["w_"], o["h_"] = text_box(o)
    def shape_at(o, ref):
        dy = (o["lat_"] - ref["lat_"]) * 111.0
        dx = (((o["lon_"] - ref["lon_"] + 180) % 360) - 180) * 111.0 * math.cos(math.radians((o["lat_"] + ref["lat_"]) / 2))
        r = sbox(dx - o["w_"] / 2, dy - o["h_"] / 2, dx + o["w_"] / 2, dy + o["h_"] / 2)
        return affinity.rotate(r, o["angle"], origin=(dx, dy)) if o["angle"] else r
    def km(o, q):
        dy = (o["lat_"] - q["lat_"]) * 111.0
        dx = (((o["lon_"] - q["lon_"] + 180) % 360) - 180) * 111.0 * math.cos(math.radians((o["lat_"] + q["lat_"]) / 2))
        return math.hypot(dx, dy)
    # tier 1 biggest first; tier 2 best known first (Taiwan before Taiwan Strait)
    order_ = sorted(range(len(out)), key=lambda i: (out[i]["name"] not in pins, out[i]["tier"],
                                                    -out[i]["size"] if out[i]["tier"] == 1 else -out[i]["fame"], -len(out[i]["tiles"])))
    probe = [float(v) for v in os.environ.get("LABEL_PROBE", "").split(",") if v]   # lon0,lon1,lat0,lat1
    placed = []
    for i in order_:
        o = out[i]; mine = shape_at(o, o); ok = True
        for j in placed:
            q = out[j]
            if km(o, q) > 4000: continue
            if o["tier"] == 2 and km(o, q) < FILL_KM or mine.intersects(shape_at(q, o)): ok = False; break
        if ok: placed.append(i)
        if probe and probe[0] <= o["lon_"] <= probe[1] and probe[2] <= o["lat_"] <= probe[3]:
            print(f"  probe label {o['name']} tier {o['tier']} size {o['size']:.1f} at {o['lon_']:.1f},{o['lat_']:.1f}:",
                  "placed" if ok else f"blocked by {q['name']} ({km(o, q):.0f} km)")
    keep = sorted(placed)
    print(f"  declutter: {len(out) - len(keep)} labels dropped (overlap, or tier 2 near another label); "
          f"{sum(1 for i in keep if out[i]['tier'] == 2)} tier-2 labels fill empty regions")
    out = [out[i] for i in keep]
    # tiles: biggest first, so smaller (more specific) shapes win the overlaps
    owner = np.full(n, -1, np.int64)
    for i in sorted(range(len(out)), key=lambda i: -len(out[i]["tiles"])): owner[out[i]["tiles"]] = i
    for i, o in enumerate(out):
        o["uid"] = i + 1
        if not (owner == i).any(): owner[o["t0"]] = i                # every label keeps at least its centre tile
    tile_feature = np.where(owner >= 0, owner + 1, 0xFFFF).astype("<u2")
    kinds = {}
    for o in out: kinds[o["def_"]] = kinds.get(o["def_"], 0) + 1
    print(f"labels: {len(out)} map labels ({sum(1 for o in out if o['angle'])} tilted)", kinds)
    return out, tile_feature


def manual_labels(lon, lat, n):
    """The hand-curated labels in data/labels_manual.json (tools/add_labels.py adds them, the
    player adjusts them in Worldbuilder and they are imported back). Each owns only the tile under
    its centre, so the tile inspector shows nothing odd across a whole continent."""
    src = ROOT / "data/labels_manual.json"
    entries = json.load(open(src))["labels"] if src.exists() else []
    tree = cKDTree(lonlat_to_xyz(lon, lat))
    out, tile_feature = [], np.full(n, 0xFFFF, "<u2")
    for i, e in enumerate(entries):
        la, lo = math.radians(e["lat"]), math.radians(e["lon"])
        _, t = tree.query(lonlat_to_xyz(np.array([e["lon"]]), np.array([e["lat"]]))[0])
        if tile_feature[t] == 0xFFFF: tile_feature[t] = i + 1
        out.append(dict(uid=i + 1, name=e["name"], def_=e["def"], size=float(e["size"]), angle=float(e.get("angle", 0)),
                        center=(100 * math.cos(la) * math.sin(lo), 100 * math.sin(la), -100 * math.cos(la) * math.cos(lo))))
    print(f"labels: {len(out)} hand-curated (data/labels_manual.json)")
    return out, tile_feature


def hilliness(std, rng):
    if std > 380 or rng > 1600: return MOUNTAINOUS
    if std > 170 or rng > 800: return LARGE_HILLS
    if std > 55 or rng > 250: return SMALL_HILLS
    return FLAT


def ocean_temp(lat):
    # rough zonal sea-surface air temperature; only used for open ocean tiles
    return 27.0 * np.cos(np.radians(lat)) ** 1.6 - 2.0


# Stone types from GLiM (Hartmann & Moosdorf 2012, CC BY 3.0), 0.5 deg dominant rock class.
# Each class gives weights to RimWorld rocks; vanilla has no basalt, so volcanics go to slate
# (dark, fine-grained) and granite. Clay is Medieval Overhaul's natural rock: the mod drops it
# when that def is not loaded.
STONES = ["Granite", "Limestone", "Marble", "Sandstone", "Slate", "DankPyon_NaturalWall_Clay"]
GLIM_STONE = {   # GLiM class -> {stone: weight}
    "su": {"DankPyon_NaturalWall_Clay": .7, "Sandstone": .3},          # unconsolidated sediments
    "ss": {"Sandstone": 1},                                            # siliciclastic sedimentary
    "sm": {"Sandstone": .45, "Limestone": .35, "Slate": .2},           # mixed sedimentary (shale)
    "sc": {"Limestone": .85, "Marble": .15},                           # carbonate
    "ev": {"Limestone": .5, "Sandstone": .5},                          # evaporites
    "mt": {"Slate": .55, "Granite": .35, "Marble": .1},                # metamorphics
    "pa": {"Granite": 1}, "pi": {"Granite": 1}, "pb": {"Granite": 1},  # plutonics
    "va": {"Granite": .6, "Slate": .4}, "vi": {"Slate": .5, "Granite": .5}, "vb": {"Slate": .6, "Granite": .4},
    "py": {"Slate": .5, "Sandstone": .5},                              # pyroclastics
}


def stone_types(lon, lat, land):
    """uint8 (n, 3): indices into STONES, 0xFF = none. Each land tile pools the GLiM cells
    within ~80 km and keeps the stones with >= 15% of the weight (2-3 of them, like vanilla);
    if that area is too uniform or ice-covered it widens to find a second stone."""
    folder = ROOT / "data/glim"
    asc = next(folder.glob("*.asc"))
    codes = {}
    for line in open(folder / "Classnames.txt", encoding="utf-8").read().splitlines()[1:]:
        parts = line.split(";")
        if len(parts) >= 4: codes[int(parts[1])] = parts[3].strip('"')
    grid = np.loadtxt(asc, skiprows=6).astype(int)                 # row 0 = 90 N
    rows, cols = np.nonzero(grid > 0)
    clat = 89.75 - rows * 0.5; clon = -179.75 + cols * 0.5
    w = np.zeros((len(rows), len(STONES)))
    for k, (r, c) in enumerate(zip(rows, cols)):
        for st, v in GLIM_STONE.get(codes.get(int(grid[r, c]), ""), {}).items(): w[k, STONES.index(st)] = v
    keep = w.sum(axis=1) > 0
    tree = cKDTree(lonlat_to_xyz(clon[keep], clat[keep])); w = w[keep]
    out = np.full((len(lon), 3), 0xFF, np.uint8)
    idx = np.nonzero(land)[0]
    pts = lonlat_to_xyz(lon[idx], lat[idx])
    for radius_deg in (0.75, 1.5, 3.0, 6.0):
        todo = idx[out[idx, 1] == 0xFF]
        if len(todo) == 0: break
        hits = tree.query_ball_point(lonlat_to_xyz(lon[todo], lat[todo]), math.radians(radius_deg))
        for t, h in zip(todo, hits):
            if not h: continue
            tot = w[h].sum(axis=0); share = tot / tot.sum()
            order = [int(i) for i in np.argsort(-share) if share[i] > 0]
            pick = [i for i in order if share[i] >= 0.15][:3]
            if len(pick) < 2:
                if len(order) < 2: continue                   # widen the search
                pick = order[:2]
            out[t, :len(pick)] = pick
    # nothing nearby at all (Antarctic ice, Greenland interior): shield bedrock
    bare = idx[out[idx, 0] == 0xFF]
    out[bare, 0] = STONES.index("Granite"); out[bare, 1] = STONES.index("Slate")
    for t in idx[(out[idx, 0] != 0xFF) & (out[idx, 1] == 0xFF)]:
        out[t, 1] = STONES.index("Slate") if out[t, 0] != STONES.index("Slate") else STONES.index("Granite")
    return out


def deflate_b64(raw: bytes) -> str:
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    data = c.compress(raw) + c.flush()
    s = base64.b64encode(data).decode()
    return "\n".join(s[i:i + 100] for i in range(0, len(s), 100))


PRESET_DESCRIPTION = (
    "Earth, tile for tile. Coastlines, mountains, climate, rivers, lakes and roads come from real "
    "elevation, climate and map data, so every tile sits where it does on the real planet, with its "
    "real seasons.\n\nThe factions are what is left of the world after the collapse: regional powers in the old lands, raiders on every continent.")


def preset_dir(name, for_world):
    """The shipped world goes in the mod (Worldbuilder loads presets from a mod's Worldbuilder/
    folder); test regions go to the game's own presets folder."""
    return (ROOT / "mod" / "Worldbuilder" / name) if for_world else (RW / "Worldbuilder" / name)


def preset_xml(name, biomes):
    """Worldbuilder's Preset.xml: terrain and map labels saved, factions and ideologies not (the
    game's own are used), so the preset holds only the land."""
    from xml.sax.saxutils import escape
    li = "".join(f"\n\t\t<li>{b}</li>" for b in biomes)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<worldPreset>
\t<name>{escape(name)}</name>
\t<planetType>Midworld</planetType>
\t<difficulty>3</difficulty>
\t<biomes>{li}
\t</biomes>
\t<landmarks IsNull="True" />
\t<features>
\t\t<li>Mountain</li>
\t\t<li>Caves</li>
\t\t<li>Coast</li>
\t\t<li>River</li>
\t</features>
\t<description>{escape(PRESET_DESCRIPTION)}</description>
\t<saveFactions>True</saveFactions>
\t<saveIdeologies>False</saveIdeologies>
\t<saveTerrain>True</saveTerrain>
\t<saveBases>False</saveBases>
\t<saveMapMarkers>True</saveMapMarkers>
\t<saveMapText>True</saveMapText>
\t<scenParts IsNull="True" />
\t<scenPartDefs IsNull="True" />
\t<customizationDefaults>
\t\t<keys />
\t\t<values />
\t</customizationDefaults>
\t<factionSettlementCustomizationDefaults IsNull="True" />
\t<factionNameOverrides IsNull="True" />
\t<factionDescriptionOverrides IsNull="True" />
\t<presetStories />
\t<savedFactionDefs IsNull="True" />
\t<savedSettlementsData />
\t<savedMapMarkersData />
\t<savedMapTextFeaturesData />
\t<worldInfo>
\t\t<name>{escape(name)}</name>
\t\t<planetCoverage>1</planetCoverage>
\t\t<seedString>Earth</seedString>
\t\t<persistentRandomValue>1543835476</persistentRandomValue>
\t\t<overallRainfall>Normal</overallRainfall>
\t\t<overallTemperature>Normal</overallTemperature>
\t\t<overallPopulation>Normal</overallPopulation>
\t\t<landmarkDensity>Normal</landmarkDensity>
\t\t<initialMapSize>(250, 1, 250)</initialMapSize>
\t\t<factions IsNull="True" />
\t</worldInfo>
</worldPreset>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", choices=sorted(REGIONS), default="iberia")
    ap.add_argument("--name", default=None)
    ap.add_argument("--auto-labels", action="store_true",
                    help="generate map labels from Natural Earth/Wikidata (off: labels are placed by hand in Worldbuilder)")
    ap.add_argument("--out", default=None, help="preset folder (default: the mod's Worldbuilder/ for the world, "
                    "else the game's own Worldbuilder presets folder)")
    args = ap.parse_args()
    global REGION
    REGION = REGIONS[args.region]
    args.name = args.name or REGION["name"]

    dump = RW / "EarthDump"
    tiles_csv = sorted(dump.glob("tiles_*.csv"))[-1]
    lon, lat, nbrs = load_tiles(tiles_csv)
    n = len(lon)
    defs = load_defs(dump / "defs.csv")
    # Optional-mod biomes go in the name-based layer only, never in the preset, so they need not
    # be loaded when the dump was made: give missing ones placeholder hashes for the build.
    used = set(defs.values())
    for name in OPTIONAL_BIOMES:
        if ("biome", name) not in defs:
            h = 65000
            while h in used: h -= 1
            defs[("biome", name)] = h; used.add(h)
    bh = lambda name: defs[("biome", name)]
    print(f"{n} tiles from {tiles_csv.name}")

    # Tile footprint: assign each ETOPO cell to its nearest tile centre.
    elon, elat, eelev = load_etopo([ROOT / "data" / f for f in REGION["etopo"]])
    e_land, e_lake = land_lake_masks(elon, elat, REGION)
    print(f"elevation cells: {len(elon)}, land {e_land.mean():.0%}, lake {e_lake.mean():.1%}")
    in_region = (lat >= REGION["lat"][0]) & (lat <= REGION["lat"][1]) & (lon >= REGION["lon"][0]) & (lon <= REGION["lon"][1])
    reg_ids = np.nonzero(in_region)[0]
    tree = cKDTree(lonlat_to_xyz(lon[reg_ids], lat[reg_ids]))
    _, nearest = tree.query(lonlat_to_xyz(elon, elat))
    order = np.argsort(nearest)
    groups = np.split(order, np.searchsorted(nearest[order], np.arange(1, len(reg_ids))))

    biome = np.full(n, bh("Ocean"), np.uint16)
    biome_mod = np.full(n, bh("Ocean"), np.uint16)     # the same with optional biome mods loaded
    elev = np.full(n, -3000.0)
    hill = np.full(n, FLAT, np.uint8)
    temp = ocean_temp(lat)
    rain = np.full(n, 0.0)

    wc = lambda b: sample_raster(ROOT / f"data/worldclim/wc2.1_10m_bio_{b}.tif", lon[reg_ids], lat[reg_ids])
    t_real, p_real, warm_q, cold_q, t_rng = wc(1), wc(12), wc(10), wc(11), wc(7)
    have = lambda b: ("biome", b) in defs
    have_core = lambda b: b in CORE_BIOMES and have(b)
    # "Challenging" climate: the seasonal swing alone spans BIO6..BIO5 (mean minimum of the
    # coldest month .. mean maximum of the warmest month), so the range the game shows reads
    # as "average winter night .. average summer afternoon". The day/night swing (BIO2 = mean
    # diurnal range) then goes on top, which lands the rare extremes near real cold snaps and
    # heatwaves.
    seasonal_amp = (wc(5) - wc(6)) / 2.0
    daily_amp = wc(2) / 2.0
    NO_DATA = 0xFFFF
    seas_arr = np.full(n, NO_DATA, np.uint16); daily_arr = np.full(n, NO_DATA, np.uint16)

    # 1) What each tile is: land / lake / sea, by area fraction of its elevation cells.
    frac_land = np.zeros(len(reg_ids)); frac_lake = np.zeros(len(reg_ids))
    for k in range(len(reg_ids)):
        g = groups[k]
        if len(g):
            frac_land[k] = e_land[g].mean(); frac_lake[k] = e_lake[g].mean()
    kind = np.where(frac_lake >= 0.5, 2, np.where(frac_land >= 0.5, 1, 0))   # 0 sea, 1 land, 2 lake
    kind = fix_connectivity(kind, reg_ids, groups, nbrs, elon, elat, e_land, frac_land, frac_lake, REGION, lon[reg_ids], lat[reg_ids])
    # Hand fixes where a strait or isthmus narrower than a tile came out on the wrong side
    pos = {int(t): k for k, t in enumerate(reg_ids)}
    ktree = cKDTree(lonlat_to_xyz(lon[reg_ids], lat[reg_ids]))
    for name, x, y, want in KIND_OVERRIDES:
        _, k = ktree.query(lonlat_to_xyz(np.array([x]), np.array([y]))[0])
        if kind[k] != want: kind[k] = want; print(f"  {name}: tile at {lon[reg_ids[k]]:.2f},{lat[reg_ids[k]]:.2f} -> {('sea', 'land', 'lake')[want]}")

    # Koppen class per tile: the most common class among its land cells
    e_kg = koppen_at(elon, elat, REGION)
    tile_kg = np.zeros(len(reg_ids), np.int64)
    for k in range(len(reg_ids)):
        g = groups[k]
        if len(g):
            v = e_kg[g][e_land[g]] if e_land[g].any() else e_kg[g]
            v = v[v > 0]
            if len(v): tile_kg[k] = np.bincount(v).argmax()
    # natural vegetation per tile: the most common ecoregion among its land cells
    # glaciers (Natural Earth): Koppen only marks the highest ice caps EF
    import shapely
    from shapely.geometry import shape
    gfiles = ["ne_10m_glaciated_areas.geojson"] + (["ne_10m_antarctic_ice_shelves_polys.geojson"] if REGION["lat"][0] < -60 else [])
    glac = shapely.union_all([shape(f["geometry"]) for gf in gfiles for f in json.load(open(ROOT / "data" / gf))["features"]
                              if shape(f["geometry"]).intersects(shapely.box(REGION["lon"][0], REGION["lat"][0], REGION["lon"][1], REGION["lat"][1]))])
    shapely.prepare(glac)
    e_glac = np.zeros(len(elon), bool); li = np.nonzero(e_land)[0]
    e_glac[li] = shapely.contains_xy(glac, elon[li], elat[li])
    tile_glac = np.zeros(len(reg_ids))
    e_wet, e_flood = wetland_at(elon, elat, REGION)
    if e_flood is None or e_flood.dtype != np.float64: e_flood = e_wet          # regional crop: no flooded share
    tile_wet = np.zeros(len(reg_ids)); tile_flood = np.zeros(len(reg_ids))
    for k in range(len(reg_ids)):
        g = groups[k]
        if len(g):
            lm = e_land[g]
            tile_wet[k] = e_wet[g][lm].mean() if lm.any() else 0.0
            tile_flood[k] = e_flood[g][lm].mean() if lm.any() else 0.0
            tile_glac[k] = e_glac[g][lm].mean() if lm.any() else 0.0
    swamp = np.zeros(n)
    e_eco = ecoregion_at(elon, elat, REGION); eco_num = eco_biome_nums()
    tile_eco = np.full(len(reg_ids), -1, np.int64)
    for k in range(len(reg_ids)):
        g = groups[k]
        if len(g):
            v = e_eco[g][e_land[g]] if e_land[g].any() else e_eco[g]
            v = v[(v >= 0) & (v != 9999)]
            if len(v): tile_eco[k] = np.bincount(v).argmax()

    ice_freq = np.zeros(len(reg_ids))
    for sel, folder in (((lat[reg_ids] > 70), "seaice"), ((lat[reg_ids] < -55), "seaice_s")):   # Sept minimum north, Feb south
        cand = np.nonzero((kind == 0) & sel)[0]
        if len(cand) and ("biome", "SeaIce") in defs:
            ice_freq[cand] = seaice_frequency(lon[reg_ids][cand], lat[reg_ids][cand], folder)
    print(f"sea ice: {int((ice_freq >= 0.5).sum())} perennial-ice ocean tiles")

    # 2) Fill in each tile.
    land_count = lake_count = 0
    for k, tid in enumerate(reg_ids):
        g = groups[k]
        cells = eelev[g]
        if len(cells) == 0:
            continue
        lm = e_land[g]
        land = cells[lm] if lm.any() else np.maximum(cells, 1.0)
        if kind[k] == 2:
            biome[tid] = bh("Lake"); elev[tid] = max(1.0, float(cells.mean())); lake_count += 1
            temp[tid] = t_real[k]; rain[tid] = p_real[k]
            continue
        if kind[k] == 0:
            elev[tid] = min(-50.0, float(cells.mean()))
            if ice_freq[k] >= 0.5:                          # pack ice that survives the summer
                biome[tid] = bh("SeaIce"); temp[tid] = -14.0; rain[tid] = 150.0
                seas_arr[tid] = 1500; daily_arr[tid] = 300   # about -29 C in winter, 1 C in summer
            continue
        land_count += 1
        e = float(land.mean())
        elev[tid] = max(e, 1.0)
        hill[tid] = hilliness(float(land.std()), float(np.percentile(land, 95) - np.percentile(land, 5)))
        temp[tid] = t_real[k]
        rain[tid] = p_real[k]
        seas_arr[tid] = int(round(max(0.0, seasonal_amp[k]) * 100))
        daily_arr[tid] = int(round(max(0.0, daily_amp[k]) * 100))
        def pick(hv):
            name = None
            if tile_eco[k] >= 0:
                name = pick_biome_eco(int(tile_eco[k]), eco_num.get(int(tile_eco[k]), 0), tile_kg[k], t_real[k], p_real[k], e, warm_q[k], cold_q[k], hv)
            if name is None and tile_kg[k]:
                name = pick_biome_koppen(tile_kg[k], t_real[k], p_real[k], e, warm_q[k], cold_q[k], t_rng[k], hv)
            name = name or pick_biome(t_real[k], p_real[k], e, warm_q[k], cold_q[k], t_rng[k], hv)
            return "IceSheet" if tile_glac[k] >= 0.5 else refine_biome(name, t_real[k], tile_wet[k], int(tile_eco[k]), hv, cold_q[k], p_real[k], tile_flood[k])
        swamp[tid] = min(1.0, 2.0 * tile_wet[k])
        biome[tid] = bh(pick(have_core))
        biome_mod[tid] = bh(pick(have))

    print(f"region tiles: {len(reg_ids)}, land: {land_count}, lake: {lake_count}")
    names = {v: k[1] for k, v in defs.items() if k[0] == "biome"}
    vals, counts = np.unique(biome[reg_ids], return_counts=True)
    print("biomes:", {names[v]: int(c) for v, c in zip(vals, counts)})
    print("hilliness:", dict(zip(*np.unique(hill[reg_ids][biome[reg_ids] != bh('Ocean')], return_counts=True))))

    is_water = (biome == bh("Ocean")) | (biome == bh("Lake"))
    if ("biome", "SeaIce") in defs: is_water |= biome == bh("SeaIce")      # rivers end at the ice edge too
    river_paths = load_river_paths([ROOT / "data" / f for f in REGION.get("rivers", ["ne_10m_rivers_lake_centerlines.geojson", "ne_10m_rivers_europe.geojson"])], REGION)
    river_paths = apply_estuaries(river_paths, ROOT / "data/estuaries.json")
    land_ids = [int(t) for t in reg_ids if not is_water[t]]
    edges, river_dist = build_rivers_hydro(river_paths, lon, lat, nbrs, is_water, elev, rain, in_region, land_ids, elon, elat, eelev,
                                           through_lakes(biome == bh("Lake"), nbrs, lon, lat))
    biome_mod[is_water] = biome[is_water]
    # river-mouth tiles of the major deltas (land, on a river, touching the sea)
    ocean_like = (biome == bh("Ocean")) | ((biome == bh("SeaIce")) if have("SeaIce") else False)
    delta_tiles = add_distributaries(edges, river_dist, lon, lat, nbrs, is_water, ocean_like, land_ids, elev)
    river_tiles = {t for e in edges for t in e}
    for name, x, y, r in DELTAS:
        d = np.degrees(np.arccos(np.clip(lonlat_to_xyz(lon[reg_ids], lat[reg_ids]) @ lonlat_to_xyz(np.array([x]), np.array([y]))[0], -1, 1)))
        hit = [int(t) for t in reg_ids[d <= r] if int(t) in river_tiles and not is_water[t] and any(ocean_like[u] for u in nbrs[int(t)])]
        delta_tiles += hit
        if not hit: print(f"  delta {name}: no river mouth found")
    delta_tiles = sorted(set(delta_tiles))
    print(f"deltas: {len(delta_tiles)} river-mouth tiles")
    # salt pans: land in the surrounding biome, flat, rivers end at their shore
    dry_tiles = dry_lake_tiles(lon, lat, nbrs, biome == bh("Lake"))
    dry = set(dry_tiles)
    for k in [k for k in edges if k[0] in dry or k[1] in dry]: del edges[k]
    todo = list(dry_tiles)
    while todo:                                                    # fill from the shore inward
        left = []
        for t in todo:
            ring = [u for u in nbrs[t] if not is_water[u] and u not in dry]
            if not ring: left.append(t); continue
            pick_ = lambda arr: max(set(int(arr[u]) for u in ring), key=lambda b: sum(1 for u in ring if arr[u] == b))
            biome[t] = pick_(biome); biome_mod[t] = pick_(biome_mod)
            seas_arr[t] = int(np.mean([seas_arr[u] for u in ring])); daily_arr[t] = int(np.mean([daily_arr[u] for u in ring]))
            hill[t] = FLAT; swamp[t] = 0.0; is_water[t] = False
        for t in todo:
            if t not in left: dry.discard(t)
        if len(left) == len(todo): break
        todo = left
    dry = set(dry_tiles)
    print(f"dry lakes: {len(dry_tiles)} salt-pan tiles")
    place_oases(biome_mod, edges, nbrs, is_water, swamp, rain, bh, have)
    place_special(biome_mod, lon, lat, land_ids, bh, defs)
    names = {v: k[1] for k, v in defs.items() if k[0] == "biome"}
    vals, counts = np.unique(biome[reg_ids], return_counts=True)
    print("final biomes:", {names[v]: int(c) for v, c in zip(vals, counts)})
    # optional layer: tiles whose pick needs a biome mod; 0xFF = keep the core biome
    alt = np.nonzero(biome_mod != biome)[0]
    alt_names = sorted({names[int(biome_mod[t])] for t in alt})
    assert len(alt_names) < 255 and not set(alt_names) & CORE_BIOMES, alt_names
    biome_alt = np.full(n, 0xFF, np.uint8)
    for t in alt: biome_alt[t] = alt_names.index(names[int(biome_mod[t])])
    print("mod biomes (applied when loaded):", {x: int((biome_alt == i).sum()) for i, x in enumerate(alt_names)})
    if args.auto_labels:
        labels, tile_feature = build_labels(lon, lat, nbrs, biome, names, REGION, lonlat_to_xyz(lon, lat), dry_tiles)
    else:
        labels, tile_feature = manual_labels(lon, lat, n)
    land_mask = ~np.isin(biome, [bh("Ocean"), bh("Lake")] + ([bh("SeaIce")] if have("SeaIce") else []))
    stones = stone_types(lon, lat, land_mask)
    sv, sc_ = np.unique([tuple(r) for r in stones[land_mask]], axis=0, return_counts=True)
    print("stones (top combos):", [("+".join(STONES[i] for i in r if i != 255), int(c)) for r, c in sorted(zip(sv.tolist(), sc_), key=lambda x: -x[1])[:8]])
    import roads as roads_mod
    road_edges, towns, more_towns = {}, [], []
    if (ROOT / "data/ne_10m_roads.geojson").exists():
        import geonames
        gn_dir = ROOT / "data/geonames"
        gn = geonames.load_places(gn_dir, REGION) if (gn_dir / "cities1000.txt").exists() else []
        if not gn: print("GeoNames towns skipped (run tools/fetch_geonames.py)")
        road_edges, towns, more_towns = roads_mod.build_roads(roads_mod.load_road_lines(ROOT / "data/ne_10m_roads.geojson", REGION),
                                           roads_mod.load_hubs(ROOT / "data/ne_10m_populated_places.geojson", REGION),
                                           lon, lat, nbrs, ~is_water & in_region, land_ids, trace_tiles, lonlat_to_xyz, cKDTree,
                                           extra_places=gn)
        print("towns in portugal:", sum(1 for t in towns + more_towns if t[3] == "portugal"))
        print("road links:", {d: sum(1 for v in road_edges.values() if v == d) for d in roads_mod.ROAD_DEF.values()},
              f"tiles with a road: {len({t for k in road_edges for t in k})} of {len(land_ids)} land")
    road_def_hash = {k[1]: v for k, v in defs.items() if k[0] == "road"}
    g_orig, g_adj, g_def = [], [], []
    for (a, b), dname in sorted(road_edges.items()):
        g_orig.append(a); g_adj.append(nbrs[a].index(b)); g_def.append(road_def_hash[dname])
    rdefs = {k[1]: v for k, v in defs.items() if k[0] == "river"}
    r_orig, r_adj, r_def = [], [], []
    for (a, b), dname in sorted(edges.items()):
        r_orig.append(a); r_adj.append(nbrs[a].index(b)); r_def.append(rdefs[dname])
    print(f"rivers: {len(river_paths)} polylines -> {len(edges)} tile links", {d: sum(1 for v in edges.values() if v == d) for d in RIVER_ORDER})

    # Same encodings as RimWorld.SurfaceLayer.TilesToRawData
    u16 = lambda a: np.asarray(a, "<u2").tobytes()
    layers = {
        "tileBiome": u16(biome),
        "tileElevation": u16(np.clip(np.rint(elev + 8192), 0, 65535)),
        "tileHilliness": hill.tobytes(),
        "tileTemperature": u16(np.clip(np.rint((temp + 300) * 10), 0, 65535)),
        "tileRainfall": u16(np.clip(np.rint(rain), 0, 65535)),
        "tileSwampiness": np.clip(np.rint(swamp * 255), 0, 255).astype(np.uint8).tobytes(),
        "tilePollution": bytes(2 * n),
        "tileFeature": tile_feature.tobytes(),
        "tileRiverDistances": np.clip(river_dist, 0, 255).astype(np.uint8).tobytes(),
        "tileRiverOrigins": np.asarray(r_orig, "<i4").tobytes(),
        "tileRiverAdjacency": np.asarray(r_adj, np.uint8).tobytes(),
        "tileRiverDef": u16(r_def),
        "tileRoadOrigins": np.asarray(g_orig, "<i4").tobytes(),
        "tileRoadAdjacency": np.asarray(g_adj, np.uint8).tobytes(),
        "tileRoadDef": u16(g_def),
    }
    out_dir = Path(args.out) if args.out else preset_dir(args.name, for_world=args.region == "world")
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "TerrainData.xml", "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n<terrainData>\n')
        for k, raw in layers.items():
            f.write(f"\t<{k}Deflate>{deflate_b64(raw)}</{k}Deflate>\n")
        from xml.sax.saxutils import escape
        if labels:
            f.write("\t<features>\n")
            for o in labels:
                cx, cy, cz = o["center"]
                f.write(f"\t\t<li>\n\t\t\t<def>{o['def_']}</def>\n\t\t\t<uniqueID>{o['uid']}</uniqueID>\n\t\t\t<name>{escape(o['name']).replace(chr(10), chr(92) + 'n')}</name>\n"
                        f"\t\t\t<drawCenter>({cx:.4f}, {cy:.4f}, {cz:.4f})</drawCenter>\n\t\t\t<maxDrawSizeInTiles>{o['size']:.1f}</maxDrawSizeInTiles>\n"
                        + (f"\t\t\t<drawAngle>{-o['angle'] % 360:.1f}</drawAngle>\n" if o["angle"] else "") +   # the game turns labels clockwise
                        f"\t\t\t<layer>null</layer>\n\t\t</li>\n")
            f.write("\t</features>\n")
        else:
            f.write("\t<features />\n")
        # No <landmarks>: an empty element makes the game log "Cannot fill dictionary because there are no keys".
        f.write("\t<rockTypeOverrides />\n</terrainData>\n")

    with open(out_dir / "RealEarthClimate.xml", "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>\n<realEarthClimate>\n')
        f.write(f"\t<tilesCount>{n}</tilesCount>\n")
        f.write(f"\t<seasonalAmplitudeDeflate>{deflate_b64(u16(seas_arr))}</seasonalAmplitudeDeflate>\n")
        f.write(f"\t<dailyAmplitudeDeflate>{deflate_b64(u16(daily_arr))}</dailyAmplitudeDeflate>\n")
        f.write("\t<deltaTiles>" + " ".join(map(str, delta_tiles)) + "</deltaTiles>\n")
        f.write("\t<dryLakeTiles>" + " ".join(map(str, dry_tiles)) + "</dryLakeTiles>\n")
        f.write("\t<biomeNames>" + "".join(f"<li>{x}</li>" for x in alt_names) + "</biomeNames>\n")
        f.write(f"\t<biomesDeflate>{deflate_b64(biome_alt.tobytes())}</biomesDeflate>\n")
        f.write("\t<stoneNames>" + "".join(f"<li>{x}</li>" for x in STONES) + "</stoneNames>\n")
        f.write(f"\t<stonesDeflate>{deflate_b64(stones.tobytes())}</stonesDeflate>\n")
        # real towns (the road hubs): the mod moves the factions' bases onto them, biggest towns first
        f.write("\t<towns>" + "".join(f"<li>{tt} {int(pop or 0)} {land} {escape(name)}</li>" for tt, name, pop, land in towns) + "</towns>\n")
        # every other real town, one per tile: more base sites (not counted in the lands' weights)
        f.write("\t<moreTowns>" + "".join(f"<li>{tt} {int(pop or 0)} {land} {escape(name)}</li>" for tt, name, pop, land in more_towns) + "</moreTowns>\n")
        f.write("</realEarthClimate>\n")

    used = [b for b in sorted(CORE_BIOMES) if ("biome", b) in defs and (biome == bh(b)).any()]
    (out_dir / "Preset.xml").write_text(preset_xml(args.name, used), encoding="utf-8")
    print(f"wrote {out_dir}")


if __name__ == "__main__":
    main()
