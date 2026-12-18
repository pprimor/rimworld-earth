"""Roads from Natural Earth 10m roads, as the ancient roads of a lost world.

A ~30 km tile grid cannot carry the real network (it would put a road on half the land), and
Natural Earth's road classes mean different things on different continents. So roads connect
places, as in vanilla RimWorld: hub towns (Natural Earth populated places, biggest first, at
least hub_spacing() tiles apart) are linked to their natural neighbours (relative neighbourhood
graph), and each link follows the cheapest route over the real roads traced onto the tiles.
The road type of a tile link is the class of the real road it follows.
"""
import heapq
import json
from collections import deque

import numpy as np

from lands import land_of

# class: 3 motorway, 2 trunk, 1 road, 0 track / off-road. A highway is a dual carriageway: only
# Natural Earth's `expressway` roads get class 3 (a "Major Highway" can be the two-lane Stuart Highway)
NE_CLASS = {"Major Highway": 2, "Beltway": 2, "Bypass": 2, "Secondary Highway": 2,
            "Road": 1, "Unknown": 1, "Track": 0}
ROAD_DEF = {3: "AncientAsphaltHighway", 2: "AncientAsphaltRoad", 1: "DirtRoad", 0: "DirtPath"}
STEP_COST = {3: 1.0, 2: 1.2, 1: 1.5, 0: 1.8}
OFF_ROAD = 4.0                 # a step with no real road under it
def hub_spacing(pop):
    """Tiles a hub town keeps from other hubs: cities pack closer, so busy country gets a
    finer network than empty country (the Sahara keeps its main routes, not a mesh). Any network
    joining towns s tiles apart puts a road on roughly 1/s of the land, so spacing sets density:
    these give ~10-12% in Europe, China and the eastern US."""
    return 8 if pop >= 1_000_000 else 10 if pop >= 200_000 else 13
MIN_ISLAND = 15                # tiles: a landmass this big keeps at least two hub towns...
ISLAND_SPACING = 3             # ... even closer than hub_spacing() (Dublin-Belfast, Cagliari-Sassari)
MAX_LINK = 16                  # tiles: longer gaps get no road (oceans, empty deserts)
MAX_OFF_ROAD = 0.3             # share of a link's steps allowed off the real roads
LINK_GRADE_SHARE = 0.6         # a town link takes the best class covering this share of its route


def link_grade(cls):
    """One road grade per town link: the best class that at least LINK_GRADE_SHARE of the route
    is on. Per-step classes flicker (highway - dirt road - highway) wherever the traced motorway
    zigzags or the route cuts a corner on a smaller road; a link of one grade changes only at towns."""
    n = len(cls)
    for c in (3, 2, 1, 0):
        if sum(1 for x in cls if x >= c) >= LINK_GRADE_SHARE * n: return c
    return 0


def straighten(path, nbrs, look=4):
    """Cut corners off a tile route: from each tile jump to the furthest of the next `look`
    tiles that is its neighbour. A real road running along the border between two rows of
    hexes traces as a zigzag (up, down, up...); each up-down pair has a straight one-step
    equivalent, and the road never moves more than a tile from the real one."""
    out, i = [path[0]], 0
    while i < len(path) - 1:
        nb = nbrs[path[i]]
        j = next((k for k in range(min(len(path) - 1, i + look), i, -1) if path[k] in nb), i + 1)
        out.append(path[j]); i = j
    return out


def load_road_lines(path, region):
    """[(pts [(lon, lat)], cls)] for every road piece in the region (ferries left out)."""
    import shapely
    from shapely.geometry import shape
    box = shapely.box(region["lon"][0], region["lat"][0], region["lon"][1], region["lat"][1])
    out = []
    for f in json.load(open(path))["features"]:
        p, g = f["properties"], f["geometry"]
        cls = NE_CLASS.get(p.get("type"))
        if cls is None or not g: continue
        if p.get("expressway") == 1 and cls >= 1: cls = 3
        geom = shape(g)
        if not geom.intersects(box): continue
        for ln in ([geom] if geom.geom_type == "LineString" else list(geom.geoms)):
            out.append((list(shapely.segmentize(ln, 0.1).coords), cls))   # ~10 km steps
    return out


def load_hubs(path, region):
    """[(lon, lat, name, population, country ADM0_A3, province ADM1NAME)], most important first."""
    out = []
    for f in json.load(open(path))["features"]:
        p = f["properties"]
        x, y = p["LONGITUDE"], p["LATITUDE"]
        if not (region["lon"][0] <= x <= region["lon"][1] and region["lat"][0] <= y <= region["lat"][1]): continue
        out.append((p["SCALERANK"], -(p.get("POP_MAX") or 0), x, y, p["NAME"], p.get("ADM0_A3") or "", p.get("ADM1NAME") or ""))
    out.sort(key=lambda o: o[:5])
    return [(x, y, name, -negpop, adm0, adm1) for _, negpop, x, y, name, adm0, adm1 in out]


def spread_towns(hubs, places, nbrs):
    """Base sites for the mod: the hub towns, then every other place (biggest first) whose tile is
    neither taken nor next to a town already kept. Items are (tile, name, pop, land)."""
    taken = set()
    out = []
    for t in list(hubs) + list(places):
        if t[0] in taken: continue
        out.append(t)
        taken.add(t[0]); taken.update(nbrs[t[0]])
    return out


def more_towns(towns, places):
    """More base sites: every place (in the given order, biggest first) on a tile that holds
    neither one of `towns` nor an earlier place. Neighbouring tiles are fine. Items (tile, name, pop, land)."""
    taken = {t[0] for t in towns}
    out = []
    for p in places:
        if p[0] in taken: continue
        out.append(p)
        taken.add(p[0])
    return out


def not_in_towns(places, towns):
    """Natural Earth places that are not already one of `towns` (a hub snapped onto a road tile
    sits on another tile than its own record: match by name and population, not tile)."""
    have = {(t[1], t[2]) for t in towns}
    return [p for p in places if (p[1], p[2]) not in have]


def drop_copies(extra, sites, lon, lat, km=60.0):
    """GeoNames places minus the copies of a Natural Earth site: same name (case ignored) on a
    tile within `km` of the site's tile. Items (tile, name, pop, land); lon/lat by tile id."""
    by_name = {}
    for s in sites:
        by_name.setdefault(s[1].casefold(), []).append(s[0])
    cos_max = np.cos(km / 6371.0)
    def near(a, b):
        la, lb, d = np.radians(lat[a]), np.radians(lat[b]), np.radians(lon[a] - lon[b])
        return np.sin(la) * np.sin(lb) + np.cos(la) * np.cos(lb) * np.cos(d) >= cos_max
    return [p for p in extra if not any(near(p[0], t) for t in by_name.get(p[1].casefold(), ()))]


def nearest_land(places, ref):
    """Places (tile, name, pop, land, lon, lat) whose land is "-" take the land of the nearest
    reference point (lon, lat, land) that has one; the others are kept as they are."""
    ref = [r for r in ref if r[2] and r[2] != "-"]
    if not ref: return list(places)
    def xyz(lo, la):
        lo, la = np.radians(lo), np.radians(la)
        return np.column_stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)])
    rx = xyz(np.array([r[0] for r in ref]), np.array([r[1] for r in ref]))
    out = []
    for p in places:
        if p[3] == "-":
            i = int(np.argmax(rx @ xyz(np.array([p[4]]), np.array([p[5]]))[0]))
            p = p[:3] + (ref[i][2],) + p[4:]
        out.append(p)
    return out


def build_roads(lines, hubs, lon, lat, nbrs, is_land, land_ids, trace_tiles, lonlat_to_xyz, cKDTree, extra_places=()):
    """{(a, b): defName} for tile links a < b."""
    land_ids = np.asarray(land_ids)
    tile_xyz = lonlat_to_xyz(lon, lat)
    tree = cKDTree(tile_xyz[land_ids])
    n = len(lon)

    # 1) the real network on the tiles: best class per tile link
    real = {}
    for pts, cls in lines:
        xyz = lonlat_to_xyz(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
        tiles = trace_tiles(xyz, tree, land_ids, tile_xyz, nbrs, lambda u: is_land[u])
        for a, b in zip(tiles, tiles[1:]):
            if b in nbrs[a]:
                k = (min(a, b), max(a, b))
                if real.get(k, -1) < cls: real[k] = cls
    on_road = np.zeros(n, bool)
    for a, b in real: on_road[a] = on_road[b] = True

    # 2) hub towns: biggest first, hub_spacing() tiles apart, snapped onto a real road if one is adjacent
    INF = 1 << 30
    dist = np.full(n, INF, np.int64)
    hub_tiles, hub_names, hub_pop, hub_land = [], [], [], []
    reach = hub_spacing(0)
    for x, y, name, pop, adm0, adm1 in hubs:
        _, i = tree.query(lonlat_to_xyz(np.array([x]), np.array([y]))[0])
        t = int(land_ids[i])
        if not on_road[t]:
            near = [u for u in nbrs[t] if on_road[u]]
            if near: t = near[0]
        if dist[t] < hub_spacing(pop): continue
        hub_tiles.append(t); hub_names.append(name); hub_pop.append(pop); hub_land.append(land_of(adm0, adm1, x, y) or "-")
        dist[t] = 0; q = deque([t])
        while q:
            a = q.popleft(); d = dist[a] + 1
            if d >= reach: continue
            for u in nbrs[a]:
                if dist[u] > d: dist[u] = d; q.append(u)

    # 2b) islands: wide spacing leaves a mid-sized island one hub and so no road at all; give every
    # landmass of MIN_ISLAND+ tiles at least two, its biggest towns, ISLAND_SPACING apart
    comp = np.full(n, -1, np.int64); sizes = []
    for t0 in land_ids:
        if comp[t0] >= 0: continue
        c = len(sizes); comp[t0] = c; q = deque([t0]); k = 0
        while q:
            a = q.popleft(); k += 1
            for u in nbrs[a]:
                if is_land[u] and comp[u] < 0: comp[u] = c; q.append(u)
        sizes.append(k)
    per = {}
    for t in hub_tiles: per[comp[t]] = per.get(comp[t], 0) + 1
    added = 0
    for x, y, name, pop, adm0, adm1 in hubs:
        _, i = tree.query(lonlat_to_xyz(np.array([x]), np.array([y]))[0])
        t = int(land_ids[i])
        c = comp[t]
        if sizes[c] < MIN_ISLAND or per.get(c, 0) >= 2: continue
        near, q = {t}, deque([(t, 0)])                    # tiles within ISLAND_SPACING - 1 steps
        while q:
            a, d = q.popleft()
            if d + 1 >= ISLAND_SPACING: continue
            for u in nbrs[a]:
                if u not in near: near.add(u); q.append((u, d + 1))
        if near & set(hub_tiles): continue
        hub_tiles.append(t); hub_names.append(name); hub_pop.append(pop); hub_land.append(land_of(adm0, adm1, x, y) or "-"); per[c] = per.get(c, 0) + 1; added += 1
    print(f"roads: {added} extra hub towns on islands")

    # 3) links: relative neighbourhood graph of the hubs (a-b unless some c is closer to both)
    step = float(np.median([np.linalg.norm(tile_xyz[a] - tile_xyz[nbrs[a][0]]) for a in land_ids[:2000]]))
    hx = tile_xyz[hub_tiles]
    htree = cKDTree(hx)
    links = []
    for i in range(len(hub_tiles)):
        cand = htree.query_ball_point(hx[i], MAX_LINK * step)
        for j in cand:
            if j <= i: continue
            dij = np.linalg.norm(hx[i] - hx[j])
            if any(max(np.linalg.norm(hx[i] - hx[k]), np.linalg.norm(hx[j] - hx[k])) < dij for k in cand if k != i and k != j):
                continue
            links.append((dij, i, j))
    links.sort()

    # 4) route each link over the real roads (A*, off-road steps allowed but dear)
    def route(s, g):
        goal = tile_xyz[g]
        h = lambda t: np.linalg.norm(tile_xyz[t] - goal) / step * 0.95
        best = {s: 0.0}; prev = {s: None}
        heap = [(h(s), 0.0, s)]
        limit = MAX_LINK * 3 * OFF_ROAD
        while heap:
            f, c, t = heapq.heappop(heap)
            if t == g:
                path = []
                while t is not None: path.append(t); t = prev[t]
                return path[::-1]
            if c > best.get(t, 1e18) or f > limit: continue
            for u in nbrs[t]:
                if not is_land[u]: continue
                k = (min(t, u), max(t, u))
                cu = c + (STEP_COST[real[k]] if k in real else OFF_ROAD)
                if cu < best.get(u, 1e18):
                    best[u] = cu; prev[u] = t; heapq.heappush(heap, (cu + h(u), cu, u))
        return None

    edges = {}
    made = skipped = 0
    for _, i, j in links:
        path = route(hub_tiles[i], hub_tiles[j])
        if path is None: skipped += 1; continue
        steps = [(min(a, b), max(a, b)) for a, b in zip(path, path[1:])]
        off = sum(1 for k in steps if k not in real)
        if off > max(2, MAX_OFF_ROAD * len(steps)): skipped += 1; continue
        made += 1
        grade = link_grade([real.get(k, 0) for k in steps])
        path = straighten(path, nbrs)
        steps = [(min(a, b), max(a, b)) for a, b in zip(path, path[1:])]
        for k in steps:
            edges[k] = max(edges.get(k, -1), grade)
    print(f"roads: {len(real)} real road links on the tiles, {len(hub_tiles)} hub towns, "
          f"{len(links)} hub links: {made} routed, {skipped} without a road")
    # base sites for the mod: the hubs plus every other populated place, one per tile, never adjacent
    places = []
    for x, y, name, pop, adm0, adm1 in sorted(hubs, key=lambda h: -h[3]):
        _, i = tree.query(lonlat_to_xyz(np.array([x]), np.array([y]))[0])
        places.append((int(land_ids[i]), name, pop, land_of(adm0, adm1, x, y) or "-"))
    towns = spread_towns(list(zip(hub_tiles, hub_names, hub_pop, hub_land)), places, nbrs)
    print(f"roads: {len(towns)} towns for faction bases ({len(hub_tiles)} hubs + {len(towns) - len(hub_tiles)} smaller places)")

    # more base sites: the other Natural Earth places, then GeoNames towns (within ~1.5 tiles of
    # land), one per tile; a GeoNames town of a country lands.py doesn't know takes the land of the
    # nearest Natural Earth place
    ref = [(x, y, land_of(adm0, adm1, x, y) or "-") for x, y, name, pop, adm0, adm1 in hubs]
    extra = []
    if len(extra_places):
        d, idx = tree.query(lonlat_to_xyz(np.array([p[0] for p in extra_places]), np.array([p[1] for p in extra_places])))
        for (x, y, name, pop, adm0, adm1), di, i in zip(extra_places, d, idx):
            if di > 0.0075: continue   # chord on the unit sphere: ~48 km
            extra.append((int(land_ids[i]), name, pop, land_of(adm0, adm1, x, y) or "-", x, y))
        extra = [p[:4] for p in nearest_land(extra, ref)]
    ne_rest = not_in_towns(places, towns)
    extra = drop_copies(extra, towns + ne_rest, lon, lat)
    more = more_towns(towns, ne_rest + extra)
    n_ne = sum(1 for _ in more_towns(towns, ne_rest))
    print(f"roads: {len(more)} more towns ({n_ne} Natural Earth, {len(more) - n_ne} GeoNames)")
    return {k: ROAD_DEF[c] for k, c in edges.items()}, towns, more
