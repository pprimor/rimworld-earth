# More real towns for faction bases (GeoNames) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Faction bases draw from ~100k real towns (Natural Earth + GeoNames `cities1000`) instead of 5,940, so a region's bases land on different real towns from world to world.

**Architecture:** The build keeps `<towns>` in `RealEarthClimate.xml` exactly as today (Natural Earth, spaced, which also sets each land's base quota and people mix through `LandWeights`). It writes a new `<moreTowns>` element: every other Natural Earth place plus GeoNames places, one per tile, on tiles not already in `<towns>`. The mod reads both as base sites, and placement moves to a weighted draw over cached per-faction pools so ~100k towns stay fast.

**Tech Stack:** Python 3.11 via uv (numpy, scipy cKDTree), pytest; C# .NET 10, xunit; RimWorld 1.7 + Harmony.

**Spec:** `docs/superpowers/specs/2026-12-18-geonames-towns-design.md`

## Global Constraints

- GeoNames data under `data/geonames/` (ignored by git via `data/*`); credit "GeoNames, geonames.org, CC BY 4.0" in the README data table and `mod/Credits.txt`.
- GeoNames rows: feature class `P` only; drop feature codes `PPLX`, `PPLH`, `PPLQ`, `PPLW`. Use the `name` column.
- Roads and hub towns don't change. `<towns>` content doesn't change (so land quotas and people mixes stay the same; this goes beyond the spec, which only said roads stay the same).
- Placement weight is `sqrt(max(pop, 1000))`. `LandWeights` keeps its `10000` floor and reads only `<towns>`.
- Placement stays deterministic for a seed (RimWorld `Rand` inside the existing `Rand.PushState` block).
- Target: placement adds well under a second to world creation; the log line reports town count and milliseconds.
- If `RealEarthClimate.xml` grows past ~8 MB, switch the source to `cities5000` and say so in the commit.

## Review Focus

- A town list that has only `<towns>` (presets built before this change): the mod must place bases exactly as before. Covered in Task 4 (missing `<moreTowns>` → empty list).
- A GeoNames place on a tile already held by a `<towns>` town: it must not appear in `<moreTowns>` (no duplicate site, the Natural Earth name wins). Test in Task 2.
- Names with XML-special characters or spaces ("Vila Nova de Gaia", "Bou Saâda", "A & B"): escaped on write, parsed whole by `ParseTown`. Test in Task 2 (escape) and existing `ParseTown` tests.
- A country GeoNames knows but `land_of` doesn't (Kosovo `XKX`): it gets the nearest Natural Earth place's land, never `-` when a Natural Earth place exists. Test in Task 1.
- A pool where most towns are taken or invalid (a small island, a crowded land): the draw must still find a free valid town, or report none, never loop forever. Test in Task 3.

---

### Task 1: GeoNames loader with lands

**Files:**
- Create: `tools/fetch_geonames.py`, `tools/geonames.py`
- Test: `tools/tests/test_geonames.py`

**Interfaces:**
- Produces: `geonames.load_places(dir: Path, region: dict) -> list[tuple[float, float, str, int, str, str]]`: `(lon, lat, name, pop, adm0_iso3, adm1)` in the same shape as `roads.load_hubs`, biggest population first. `adm1` is the Natural Earth `ADM1NAME` spelling for the regions `land_of` tests (else `""`).
- Produces: `geonames.ADM1_TO_NE: dict[tuple[str, str], str]` (`(iso2, admin1 code) -> NE name`).
- Produces: `geonames.parse_row(line: str, iso3: dict[str, str]) -> tuple | None` (one row, `None` when filtered out).

- [ ] **Step 1: Write `tools/fetch_geonames.py`** (uv script header, no dependencies): download `https://download.geonames.org/export/dump/cities1000.zip` (unzip `cities1000.txt`) and `countryInfo.txt` into `data/geonames/`, skipping files already there. Run it: `uv run tools/fetch_geonames.py`. Expected: both files exist; `wc -l data/geonames/cities1000.txt` is roughly 150k–170k.

- [ ] **Step 2: Check the admin1 codes against the data** before writing them down: `grep -P "\t(Barcelona|Valencia|Palma|Zaragoza|Ürümqi|Lhasa|Xining)\t" data/geonames/cities1000.txt | cut -f2,9,11`. Expected codes (fix the table if they differ): ES `56` Cataluña, `60` Comunidad Valenciana, `07` Islas Baleares, `52` Aragón; CN `13` Xinjiang, `14` Xizang, `06` Qinghai.

- [ ] **Step 3: Write the failing tests** in `tools/tests/test_geonames.py`:

```python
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
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    places = geonames.load_places(root / "data/geonames", {"lon": (-10, -6), "lat": (36.9, 42.2)})
    assert len([p for p in places if p[4] == "PRT"]) > 300
    assert [p[3] for p in places] == sorted((p[3] for p in places), reverse=True)
```

- [ ] **Step 4: Run them:** `uv run --with pytest --with numpy --with scipy pytest tools/tests/test_geonames.py -q`. Expected: FAIL, `No module named 'geonames'`.

- [ ] **Step 5: Implement `tools/geonames.py`**: `parse_row` splits on tab (columns: 1 name, 4 lat, 5 lon, 6 feature class, 7 feature code, 8 country, 10 admin1, 14 population), maps the country through `iso3` (unknown → `""`) and `(cc, admin1)` through `ADM1_TO_NE`. `load_places` reads `countryInfo.txt` (skip `#` lines; ISO2 col 0, ISO3 col 1), filters to the region box like `load_hubs`, sorts by population descending then name.

- [ ] **Step 6: Run the tests:** same command. Expected: 4 passed.

- [ ] **Step 7: Commit**

```bash
git add tools/fetch_geonames.py tools/geonames.py tools/tests/test_geonames.py
git commit -m "GeoNames towns loader, with lands"
```

### Task 2: `<moreTowns>` in the build

**Files:**
- Modify: `tools/roads.py` (`build_roads`, new `more_towns`), `tools/build_preset.py:2068-2080, 2139-2140`
- Test: `tools/tests/test_lands.py` (new tests next to `test_spread_towns_keeps_hubs_and_spaces_the_rest`, which must still pass unchanged)

**Interfaces:**
- Consumes: `geonames.load_places` (Task 1).
- Produces: `roads.more_towns(towns: list, places: list) -> list[tuple[int, str, int, str]]`: `(tile, name, pop, land)` for every place whose tile isn't a `towns` tile and isn't already taken in the result, in input order (callers pass biggest first). No adjacency rule.
- Produces: `roads.nearest_land(places: list, ref: list[tuple[float, float, str]]) -> list`: places whose land is `"-"` get the land of the nearest `ref` point `(lon, lat, land)` with a land; others unchanged. Places are `(tile, name, pop, land, lon, lat)` here, the coordinates dropped afterwards.
- Changes: `build_roads(..., extra_places=())` returns `(edges, towns, more)`. `extra_places` are GeoNames rows in `load_places` shape.
- `RealEarthClimate.xml` gains `\t<moreTowns><li>{tile} {pop} {land} {name}</li>...</moreTowns>\n` right after `<towns>`, same `<li>` format and `escape()`.

- [ ] **Step 1: Write the failing tests** in `tools/tests/test_lands.py`:

```python
def test_more_towns_one_per_tile_and_not_on_towns():
    import roads
    towns = [(0, "Hub", 5_000_000, "a")]
    places = [(0, "OnHub", 900, "a"), (1, "NextToHub", 800, "a"), (1, "SameTile", 700, "a"), (2, "Two", 600, "a")]
    assert [t[1] for t in roads.more_towns(towns, places)] == ["NextToHub", "Two"]

def test_nearest_land_fills_unknown_country():
    import roads
    ref = [(21.17, 42.67, "balkans"), (-9.1, 38.7, "portugal")]
    out = roads.nearest_land([(5, "Prizren", 85000, "-", 20.74, 42.21), (6, "Tomar", 19000, "portugal", -8.4, 39.6)], ref)
    assert [p[3] for p in out] == ["balkans", "portugal"]

def test_names_are_escaped():
    from xml.sax.saxutils import escape
    assert escape("A & B <x>") == "A &amp; B &lt;x&gt;"
```

- [ ] **Step 2: Run them:** `uv run --with pytest --with numpy --with scipy pytest tools/tests/test_lands.py -q`. Expected: the two `roads` tests FAIL with `AttributeError`.

- [ ] **Step 3: Implement `more_towns` and `nearest_land`** in `tools/roads.py` (`nearest_land` uses a `scipy.spatial.cKDTree` over `lonlat_to_xyz` of the ref points, or plain numpy if `ref` is small; either is fine).

- [ ] **Step 4: Wire it into `build_roads`**: after `towns = spread_towns(...)`, snap each `extra_places` row to its land tile with the same `tree.query` as the Natural Earth places (skip rows more than ~1 tile from land: distance check against the existing tree's distance return), build the land with `land_of` then `nearest_land` against the Natural Earth places `(x, y, land)`, then `more = more_towns(towns, ne_places_not_in_towns + geonames_places)` where Natural Earth places come before GeoNames. Print `roads: {len(more)} more towns ({n_ne} Natural Earth, {n_gn} GeoNames)`.

- [ ] **Step 5: Wire it into `build_preset.py`**: load `geonames.load_places(ROOT / "data/geonames", REGION)` when `data/geonames/cities1000.txt` exists (else `[]`, and print that GeoNames was skipped); pass it as `extra_places`; write `<moreTowns>` after `<towns>`. Also print the town counts for Portugal (land `portugal`) from `towns + more`.

- [ ] **Step 6: Run all Python tests:** `uv run --with pytest --with numpy --with scipy pytest tools/tests -q`. Expected: all pass.

- [ ] **Step 7: Build Iberia:** `uv run tools/build_preset.py --region iberia`. Expected: the road counts and `towns for faction bases` line match a build from `main` (`git stash` and compare if unsure); `more towns` is in the thousands; Portugal's count is in the hundreds.

- [ ] **Step 8: Commit**

```bash
git add tools/roads.py tools/build_preset.py tools/tests/test_lands.py
git commit -m "More base sites: every other populated place, GeoNames included, one per tile"
```

### Task 3: Weighted draw in the core

**Files:**
- Modify: `mod/Source/RegionalCore.cs` (new class in `RealEarth.Core`)
- Test: `mod/Tests/RegionalCoreTests.cs`

**Interfaces:**
- Produces: `public sealed class WeightedDraw` in namespace `RealEarth.Core`:
  - `public WeightedDraw(IReadOnlyList<int> items, IReadOnlyList<float> weights)`: items with weight `<= 0` are left out.
  - `public int Count { get; }`: items with positive weight.
  - `public int Draw(Func<float> uniform01, Func<int, bool> accept, int tries = 64)`: picks by weight (cumulative array + binary search) until `accept(item)` is true and returns that item; after `tries` rejections, scans the not-yet-rejected items in a weight-ordered random pass and returns the first accepted; `-1` when none. Never returns an item `accept` rejected.

- [ ] **Step 1: Write the failing tests:**

```csharp
[Fact]
public void WeightedDraw_FollowsWeights()
{
    var d = new WeightedDraw(new[] { 10, 20 }, new[] { 1f, 3f });
    var rng = new System.Random(1);
    int twenty = Enumerable.Range(0, 4000).Count(_ => d.Draw(() => (float)rng.NextDouble(), _ => true) == 20);
    Assert.InRange(twenty, 2800, 3200);
}

[Fact]
public void WeightedDraw_SkipsZeroWeightAndRejected()
{
    var d = new WeightedDraw(new[] { 1, 2, 3 }, new[] { 0f, 5f, 1f });
    Assert.Equal(2, d.Count);
    var rng = new System.Random(2);
    Assert.Equal(3, d.Draw(() => (float)rng.NextDouble(), t => t != 2));
}

[Fact]
public void WeightedDraw_FindsTheLastFreeItemInABigPool()
{
    var items = Enumerable.Range(0, 100_000).ToArray();
    var d = new WeightedDraw(items, items.Select(_ => 1f).ToArray());
    var rng = new System.Random(3);
    Assert.Equal(77_777, d.Draw(() => (float)rng.NextDouble(), t => t == 77_777));
    Assert.Equal(-1, d.Draw(() => (float)rng.NextDouble(), _ => false));
}
```

- [ ] **Step 2: Run them:** `cd mod/Tests && dotnet test --filter WeightedDraw`. Expected: build error, `WeightedDraw` not found.

- [ ] **Step 3: Implement `WeightedDraw`** in `RegionalCore.cs`. No RimWorld types (the test project compiles this file alone).

- [ ] **Step 4: Run the tests:** `cd mod/Tests && dotnet test`. Expected: all pass, including the existing `ParseTown` tests.

- [ ] **Step 5: Commit**

```bash
git add mod/Source/RegionalCore.cs mod/Tests/RegionalCoreTests.cs
git commit -m "Weighted draw for big town pools"
```

### Task 4: Mod places bases from both lists

**Files:**
- Modify: `mod/Source/Towns.cs:96-226`, `README.md` (Data table row and the paragraph on towns), `mod/Credits.txt`

**Interfaces:**
- Consumes: `WeightedDraw` (Task 3), `<moreTowns>` (Task 2), `Regional.ParseTown` (unchanged).

- [ ] **Step 1: Read both lists.** `PlaceBases` reads `//towns/li` then `//moreTowns/li` into `towns` (a missing `<moreTowns>` gives nothing extra). Town weight becomes `Mathf.Sqrt(Mathf.Max(rec.Pop, 1000f))`. `MoveStrandedObjects` gets only the `<towns>` entries (it scans by distance, and those are enough). `RegionalFactions.LandWeights` is not touched.

- [ ] **Step 2: Replace the per-base scan in `TryTown`** with cached pools: one `WeightedDraw` per `(faction loadID, "allowed"|"continent")`, built on first use from the towns that pass `allowed` with weight `tw.weight * BaseWeight(f, surface, tw.tile)`. Cache `BaseWeight` per `(FactionDef, tile)` so a def's tiles are evaluated once. Draw with `() => Rand.Value` and `accept = t => !usedTowns.Contains(t) && TileFinder.IsValidTileForNewSettlement(new PlanetTile(t, surface))`. Drop the up-front `IsValidTileForNewSettlement` filter over all towns. Keep everything else (fallbacks, renaming, `usedNames`, counters) as it is.

- [ ] **Step 3: Time it.** Wrap placement in a `System.Diagnostics.Stopwatch`; the existing `{towns.Count} towns` log line gains `({nTowns} + {nMore})`, and the `faction bases:` line ends with `in {ms} ms`.

- [ ] **Step 4: Build:** `cd mod/Source && dotnet build -c Release`. Expected: 0 errors. Then `cd mod/Tests && dotnet test`. Expected: all pass.

- [ ] **Step 5: Credits.** README data table: add a row `| Base towns | GeoNames cities1000 (tools/fetch_geonames.py) | CC BY 4.0 |`, and one sentence where roads/towns are described: bases use the hub towns plus every other Natural Earth and GeoNames place. `mod/Credits.txt`: a `Towns` entry after Natural Earth: `GeoNames (geonames.org), cities1000. CC BY 4.0.`

- [ ] **Step 6: Commit**

```bash
git add mod/Source/Towns.cs README.md mod/Credits.txt
git commit -m "Bases draw from every real town, GeoNames included"
```

### Task 5: World build and in-game check

**Files:** none changed (unless the size check fails).

- [ ] **Step 1: Full build:** `uv run tools/build_preset.py --region world`. Expected: completes; `ls -la "mod/Worldbuilder/Real Earth/RealEarthClimate.xml"` under ~8 MB (else switch to `cities5000` in `fetch_geonames.py`/`geonames.py`, rerun, and note it in a commit).

- [ ] **Step 2: Install** per the README (copy `mod/About`, `mod/1.7`, `mod/Factions`, `mod/Fauna`, `mod/Flora`, `mod/Worldbuilder`, `mod/Credits.txt`, `mod/LICENSE.txt` into `<RimWorld>/Mods/RealEarth/`).

- [ ] **Step 3: Hand over to Pedro for the in-game check** (needs the game): create three worlds with different seeds and compare western Iberia's base names; read `RealEarth.log` for the town counts and `in {ms} ms`. Expected: different town names across worlds, Lisbon or Porto sometimes but not every time; placement time well under 1000 ms; `0 elsewhere` or close to it.
