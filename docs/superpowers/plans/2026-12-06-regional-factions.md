# Regional Factions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Real Earth worlds get one regional faction per big region (drawn from a pool of candidates), continental raiders, regional base names and regional people's names.

**Architecture:** The Python build tags every hub town with a region. The mod ships a faction pool (`Factions/Factions.xml`) and name pools (`Factions/Names/*.xml`). Engine-free C# (`RegionalCore.cs`, unit-tested) does the draw, fallbacks, slot matching, quotas and name picking. Thin Harmony glue swaps the faction list before world generation, then names, assigns and places the factions in the existing `RestoreWorld` postfix, and names pawns as they are generated.

**Tech Stack:** Python 3 (uv, numpy, pytest) for `tools/`; C# net10.0 + Harmony 2 for the mod; xUnit for the engine-free core.

**Spec:** `docs/superpowers/specs/2026-12-06-regional-factions-design.md`

## Global Constraints

- RimWorld 1.7 (`1.7.5028`), mod DLL targets net10.0 (`mod/Source/RealEarth.csproj`), output `mod/1.7/Assemblies/`.
- Must work with core + Royalty only (no VFE): every candidate has a fallback type from core (`OutlanderCivil`, `OutlanderRough`, `TribeCivil`, `TribeRough`, `Pirate`).
- No regional faction uses `TribeSavage` (no permanently hostile region); only raiders are permanent enemies.
- VFEC republics (`VFEC_WesternRepublic`, `VFEC_CentralRepublic`, `VFEC_EasternRepublic`) are one-of-a-kind; any other VFE type is one-of-a-kind if its def caps instances (`maxCountAtGameStart`/`maxConfigurableAtWorldCreation` == 1).
- The faction list is replaced **before** generation; never add or remove factions afterwards.
- Only new worlds are affected; settings: `regionalFactions` (default true), `varyFactions` (default true), existing `realTownNames` (applies only to non-regional factions).
- Draw is deterministic from the world seed string.
- Names: first and last name always from the same pool; pools weighted by today's population share.
- Never overwrite the installed DLL while RimWorld is running (`pgrep -x RimWorld` must be empty before installing).
- Installed mod: `~/Library/Application Support/Steam/steamapps/common/RimWorld/Mods/RealEarth`.

## Review Focus

1. A region whose every candidate town is invalid (e.g. Oceania islands taken) -> its faction still gets bases on valid tiles in the region, else anywhere; never zero bases silently (log it). Test in Task 4 (`Quotas_NeverZeroForRegional`), behaviour in Task 7.
2. A world seed that draws two regions onto the same one-of-a-kind type -> impossible by construction; test `Draw_OneOfAKindNeverTwice` in Task 4.
3. Old town format (`tile pop name`, 3 tokens) in a preset built before this change -> parser treats region as unknown, regional placement falls back to today's behaviour, no crash. Test in Task 2.
4. Faction mods not in the pool (Empire, VFE Deserters, unknown) -> kept from the original list, generated normally, keep today's placement. Test `BuildList_KeepsGlobalFactions` in Task 4.
5. Save and reload -> faction regions persist (pawns generated after reload still get regional names). Checked in Task 9 step list.

---

### Task 1: Region of every town (Python)

**Files:**
- Create: `tools/regions.py`
- Create: `tools/tests/test_regions.py`
- Create: `tools/tests/conftest.py` (puts `tools/` on `sys.path`)

**Interfaces:**
- Produces: `REGIONS: list[dict]` with keys `id: str`, `name: str`, `continent: str` (one of `europe asia africa americas oceania`); `region_of(adm0_a3: str, lon: float, lat: float) -> str | None`.
- Region ids (exact): `iberia italy aegean gaul britain central_europe scandinavia east_europe siberia central_asia middle_east south_asia china japan_korea southeast_asia north_africa west_africa central_africa east_africa southern_africa na_east na_west mesoamerica andes brazil oceania`.
- Splits by longitude: `RUS` lon < 60 -> `east_europe`, else `siberia`; `USA`/`CAN` lon < -100 -> `na_west`, else `na_east`. Everything else by country list (the builder fills the lists to match the spec's region names; Greenland -> `na_east`, Iceland -> `scandinavia`, Turkey/Cyprus -> `aegean`, Egypt/Libya/Maghreb -> `north_africa`, Sudan -> `east_africa`, Kazakhstan/Mongolia -> `central_asia`, Taiwan -> `china`, Philippines/Indonesia/PNG west of 141 E -> `southeast_asia`, PNG/Pacific -> `oceania`, Guianas -> `brazil`, Colombia/Venezuela/Ecuador/Peru/Bolivia/Chile/Argentina/Uruguay/Paraguay -> `andes`).

- [ ] **Step 1: Write the failing tests**

```python
from regions import REGIONS, region_of
import json, pathlib

def test_splits():
    assert region_of("RUS", 37.6, 55.7) == "east_europe"   # Moscow
    assert region_of("RUS", 104.3, 52.3) == "siberia"      # Irkutsk
    assert region_of("USA", -74.0, 40.7) == "na_east"
    assert region_of("USA", -118.2, 34.0) == "na_west"
    assert region_of("PRT", -9.1, 38.7) == "iberia"
    assert region_of("JPN", 139.7, 35.7) == "japan_korea"
    assert region_of("SAU", 46.7, 24.7) == "middle_east"

def test_ids_and_continents():
    assert len(REGIONS) == 26
    assert {r["continent"] for r in REGIONS} == {"europe", "asia", "africa", "americas", "oceania"}

def test_every_populated_place_has_a_region():
    root = pathlib.Path(__file__).resolve().parents[2]
    feats = json.load(open(root / "data/ne_10m_populated_places.geojson"))["features"]
    missing = {f["properties"]["ADM0_A3"] for f in feats
               if region_of(f["properties"]["ADM0_A3"], f["properties"]["LONGITUDE"], f["properties"]["LATITUDE"]) is None}
    assert missing <= {"ATA"}, sorted(missing)
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd tools && uv run --with pytest pytest tests/test_regions.py -q`
Expected: FAIL, `ModuleNotFoundError: No module named 'regions'`

- [ ] **Step 3: Implement `tools/regions.py`** (`REGIONS` table with country lists, `region_of` with the longitude splits above).

- [ ] **Step 4: Run to verify it passes**

Run: `cd tools && uv run --with pytest pytest tests/test_regions.py -q`
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add tools/regions.py tools/tests/test_regions.py
git commit -m "Regions: 26 big regions from country codes"
```

### Task 2: Towns carry their region (build output and mod parser)

**Files:**
- Modify: `tools/roads.py` (`load_hubs`, `build_roads`: carry `ADM0_A3` through to `towns`)
- Modify: `tools/build_preset.py` (the `<towns>` writer)
- Modify: `mod/Source/Towns.cs` (town parsing)
- Test: `tools/tests/test_regions.py`

**Interfaces:**
- Consumes: `region_of` (Task 1).
- Produces: `RealEarthClimate.xml` `<towns><li>{tile} {pop} {region} {name}</li>` (4 tokens, region id or `-` when unknown); C# `struct Town { int tile; float weight; string name; string region; }` where `region` is null for `-` or for the old 3-token format.

- [ ] **Step 1: Write the failing test** `test_hub_towns_carry_region`: call `roads.load_hubs(path, {"lon": (-10, 5), "lat": (36, 44)})` and assert every element is a 5-tuple `(lon, lat, name, pop, adm0)` with Lisbon's `adm0 == "PRT"`.

- [ ] **Step 2: Run to verify it fails**

Run: `cd tools && uv run --with pytest --with numpy pytest tests/test_regions.py -q`
Expected: FAIL (tuples have 4 elements)

- [ ] **Step 3: Implement**: `load_hubs` returns `(lon, lat, name, pop, adm0)`; `build_roads` keeps `hub_adm0` alongside `hub_names` (including the island extras) and returns `towns = list(zip(hub_tiles, hub_names, hub_pop, hub_region))` with `hub_region = region_of(adm0, lon, lat) or "-"`; `build_preset.py` writes `f"{tile} {pop} {region} {escape(name)}"`. In `Towns.cs`, split with limit 4; if `parts.Length == 4` and `parts[2]` is a known id or `-`, region = `parts[2]` (null for `-`), name = `parts[3]`; else fall back to the 3-token parse (name = rest after pop, region null).

- [ ] **Step 4: Verify**

Run: `cd tools && uv run --with pytest --with numpy pytest tests -q && cd .. && uv run tools/build_preset.py --region world | tail -3 && grep -c "<li>[0-9]* [0-9.]* [a-z_-]* " "mod/Worldbuilder/Real Earth/RealEarthClimate.xml"`
Expected: tests pass; build ends with `wrote ...`; the count is >= 900. Then `cd mod/Source && dotnet build -c Release` -> `Build succeeded`.

- [ ] **Step 5: Commit**

```bash
git add tools/roads.py tools/build_preset.py tools/tests/test_regions.py mod/Source/Towns.cs
git commit -m "Towns carry their region"
```

### Task 3: Faction pool data

**Files:**
- Create: `mod/Factions/Factions.xml`

**Interfaces:**
- Produces the format Task 4 parses:

```xml
<RealEarthFactions>
  <region id="iberia" continent="europe" name="Iberia">
    <candidate def="VFEC_WesternRepublic" fallback="OutlanderCivil" name="Iberian Compact" fallbackName="Iberian Compact"/>
    <candidate def="VFEM2_KingdomCivil" fallback="OutlanderCivil" name="Castilian Crown" fallbackName="Castilian League"/>
    <candidate def="TribeCivil" name="Lusitanian Clans"/>
  </region>
  <raiders continent="europe">
    <candidate def="Pirate" name="Baltic Corsairs"/>
    <candidate def="VFEP_Mercenaries" fallback="Pirate" name="Balkan Brigands" fallbackName="Balkan Brigands"/>
  </raiders>
</RealEarthFactions>
```

`fallback`/`fallbackName` omitted when `def` is core. First candidate = the spec's main table; second and third = the spec's alternatives table; raiders = the spec's raider list. Region ids from Task 1.

- [ ] **Step 1: Write the file** with all 26 regions (3 candidates each) and 5 continents (2 raider candidates each), values copied from the spec tables.

- [ ] **Step 2: Verify**

Run: `python3 -c "import xml.etree.ElementTree as E;r=E.parse('mod/Factions/Factions.xml').getroot();print(len(r.findall('region')),sum(len(x) for x in r.findall('region')),len(r.findall('raiders')),[c.get('def') for c in r.iter('candidate') if c.get('def')=='TribeSavage'])"`
Expected: `26 78 5 []`

- [ ] **Step 3: Commit**

```bash
git add mod/Factions/Factions.xml
git commit -m "Faction pool: 78 regional and 10 raider candidates"
```

### Task 4: Engine-free core: draw, fallbacks, slots, quotas

**Files:**
- Create: `mod/Source/RegionalCore.cs` (no RimWorld/Unity references; `System.Xml` only)
- Create: `mod/Tests/RealEarth.Tests.csproj` (net10.0, xUnit, `<Compile Include="../Source/RegionalCore.cs" />`)
- Create: `mod/Tests/RegionalCoreTests.cs`
- Modify: `mod/Source/RealEarth.csproj` (exclude `../Tests/**`)

**Interfaces:**
- Produces (namespace `RealEarth.Core`):
  - `record Candidate(string Def, string Fallback, string Name, string FallbackName)`
  - `record RegionPool(string Id, string Continent, string Name, IReadOnlyList<Candidate> Candidates)`
  - `class FactionPool { IReadOnlyList<RegionPool> Regions; IReadOnlyDictionary<string, IReadOnlyList<Candidate>> Raiders /* by continent */; static FactionPool Parse(XmlDocument doc); }`
  - `record Slot(string Def, string Name, string RegionId /* null for raiders */, string Continent, bool UsedFallback)`
  - `static List<Slot> Draw(FactionPool pool, string seed, bool vary, Func<string, bool> defLoaded, Func<string, bool> oneOfAKind)`: one slot per region and per continent's raiders; with `vary` false take the first candidate; candidate unusable when its def is not loaded (use fallback def + fallbackName) or is one-of-a-kind and already taken (use fallback). Deterministic: `new Random(StableHash(seed))`, `StableHash` = FNV-1a 32-bit over UTF-8.
  - `static List<string> BuildFactionList(IReadOnlyList<string> original, IReadOnlyList<Slot> slots, ISet<string> poolDefs)`: removes every entry of `original` whose def is in `poolDefs` (all defs and fallbacks named anywhere in the pool), then appends `slots` defs in order.
  - `static Dictionary<int, Slot> MatchSlots(IReadOnlyList<Slot> slots, IReadOnlyList<(int loadId, string def)> factions)`: for each def, the k-th slot of that def (slot order) -> the k-th faction of that def by ascending loadId.
  - `static Dictionary<int, int> Quotas(int totalBases, IReadOnlyDictionary<int, int> currentBases /* by loadId */, IReadOnlyDictionary<int, string> regionOf /* regional only */, IReadOnlyDictionary<string, int> townsPerRegion)`: non-regional factions keep their current count; the rest is split among regional factions proportional to their region's towns (largest remainder), each regional faction at least 1.

- [ ] **Step 1: Write the failing tests** in `RegionalCoreTests.cs`, against a small pool built in the test (2 regions + 1 raider continent):
  - `Draw_SameSeedSameResult`: `Draw(p,"Earth",true,_=>true,_=>false)` twice -> sequence-equal.
  - `Draw_NoVaryTakesFirst`: with `vary:false` every slot name == region's first candidate name.
  - `Draw_FallbackWhenNotLoaded`: `defLoaded = d => !d.StartsWith("VFE")` -> no slot def starts with `VFE`, those slots have `UsedFallback == true` and `Name == FallbackName`.
  - `Draw_OneOfAKindNeverTwice`: two regions whose every candidate is `VFEC_X` (fallback `OutlanderCivil`), `oneOfAKind = d => d == "VFEC_X"` -> exactly one slot with def `VFEC_X` over 50 seeds.
  - `BuildList_KeepsGlobalFactions`: original `["OutlanderCivil","Empire","Pirate","VFEE_Deserters"]`, poolDefs `{"OutlanderCivil","Pirate","TribeCivil"}` -> result starts with `["Empire","VFEE_Deserters"]` then the slot defs.
  - `MatchSlots_ByDefAndLoadOrder`: slots `[A(Outlander,iberia), B(Tribe,sahel), C(Outlander,china)]`, factions `[(12,"OutlanderCivil"),(9,"TribeCivil"),(5,"OutlanderCivil")]` -> `{5:A, 12:C, 9:B}`.
  - `Quotas_SumAndProportion`: total 100, one non-regional faction with 10 current, regions towns `{a:60,b:30}` -> non-regional 10, a 60, b 30.
  - `Quotas_NeverZeroForRegional`: region with 0 towns still gets 1.
  - `Parse_ReadsShippedPool`: parse `../../Factions/Factions.xml` -> 26 regions, 5 raider continents.

- [ ] **Step 2: Run to verify it fails**

Run: `cd mod/Tests && dotnet test 2>&1 | tail -3`
Expected: build error, `RealEarth.Core` not found.

- [ ] **Step 3: Implement `RegionalCore.cs`** with the signatures above.

- [ ] **Step 4: Run to verify it passes**

Run: `cd mod/Tests && dotnet test 2>&1 | tail -3` and `cd ../Source && dotnet build -c Release 2>&1 | grep -E "error|Build succeeded"`
Expected: `Passed! ... Failed: 0`; `Build succeeded`.

- [ ] **Step 5: Commit**

```bash
git add mod/Source/RegionalCore.cs mod/Source/RealEarth.csproj mod/Tests
git commit -m "Regional factions core: draw, fallbacks, slots, quotas"
```

### Task 5: Name pools core and the two pilot regions

**Files:**
- Modify: `mod/Source/RegionalCore.cs`
- Modify: `mod/Tests/RegionalCoreTests.cs`
- Create: `mod/Factions/Names/iberia.xml`, `mod/Factions/Names/japan_korea.xml`

**Interfaces:**
- File format:

```xml
<names region="iberia">
  <pool id="portuguese" weight="0.18">
    <male>Joam Tomás Rui ...</male>     <!-- whitespace separated; multi-word names use '_' -->
    <female>Inês Leonor ...</female>
    <last>Carvalho Ferreira ...</last>
  </pool>
  <pool id="spanish" weight="0.82"> ... </pool>
</names>
```

- Produces: `class NamePools { static NamePools Parse(XmlDocument doc); (string first, string last) Pick(bool female, Random rng); }` — draws a pool by weight, then first and last from that same pool; `_` becomes a space.
- Pilot content: Iberia (Spanish incl. Catalan/Basque/Galician given names in the Spanish pool, Portuguese), Japan and Korea (Japanese, Korean); each pool >= 40 male, 40 female, 60 last; weights by today's population; light post-collapse wear on roughly 1 in 8 names (spelling drift, never jokes).

- [ ] **Step 1: Write the failing tests**: `Names_FirstAndLastFromSamePool` (2 pools with disjoint names, 200 picks, every pair's first and last from the same pool), `Names_WeightRespected` (weights 0.9/0.1, 2000 picks, share of pool A in 0.85..0.95), `Names_ShippedPilotsParse` (both files parse, every pool has >= 40/40/60).

- [ ] **Step 2: Run to verify it fails**

Run: `cd mod/Tests && dotnet test 2>&1 | tail -3`
Expected: build error, `NamePools` not found.

- [ ] **Step 3: Implement `NamePools`, write the two pilot files.**

- [ ] **Step 4: Run to verify it passes**

Run: `cd mod/Tests && dotnet test 2>&1 | tail -3`
Expected: `Failed: 0`.

- [ ] **Step 5: Commit, then STOP for the user's review of the two pilot lists**

```bash
git add mod/Source/RegionalCore.cs mod/Tests mod/Factions/Names
git commit -m "Name pools, pilot lists for Iberia and Japan/Korea"
```

Show the user a sample of 20 generated names per pilot region (a test helper or `dotnet test --filter` printing them) and both files. Apply their feedback to the files before Task 8.

### Task 6: Game glue: settings, faction list, naming, persistence

**Files:**
- Create: `mod/Source/RegionalFactions.cs`
- Modify: `mod/Source/Towns.cs` (settings: `regionalFactions`, `varyFactions`, two checkboxes)
- Modify: `mod/Source/RealEarth.cs` (`WorldComponent_RealEarthClimate`: persist region by faction; `Patch_RestoreWorld`: call assignment before `TownPlacement.PlaceBases`)

**Interfaces:**
- Consumes: `FactionPool`, `Draw`, `BuildFactionList`, `MatchSlots`, `NamePools` (Tasks 4-5).
- Produces:
  - `static class RegionalFactions { static FactionPool Pool; static Dictionary<string, NamePools> Names; static List<Slot> PendingSlots; static void Assign(World world); static string RegionOf(Faction f); static string ContinentOf(Faction f); }`
  - `WorldComponent_RealEarthClimate.factionRegion: Dictionary<int, string>` (faction loadID -> region id, raiders `"raiders:<continent>"`), saved with `Scribe_Collections.Look(ref factionRegion, "realEarthFactionRegion", LookMode.Value, LookMode.Value)`.
- Pool and names load once from `content.RootDir + "/Factions"` in the `RealEarthSettingsMod` constructor, via `WorldComponent_RealEarthClimate.LoadXml`.
- Harmony prefix on `WorldGenerator.GenerateWorld` (parameter 7, `List<FactionDef>`): only when Worldbuilder's `WorldPresetManager.CurrentlyLoadedPreset` is the Real Earth preset (same check `Patch_RestoreWorld` uses) and `regionalFactions` is on. Draw with `seedString`, `defLoaded = d => DefDatabase<FactionDef>.GetNamedSilentFail(d) != null`, `oneOfAKind = d => d.StartsWith("VFEC_") || def.maxCountAtGameStart == 1 || def.maxConfigurableAtWorldCreation == 1`; replace the list with `BuildFactionList`; store `PendingSlots`.
- `Assign(world)` (called from `Patch_RestoreWorld` before `PlaceBases`): `MatchSlots` against `Find.FactionManager.AllFactionsListForReading` (non-player, non-hidden); for each match set `faction.Name = slot.Name`, record region in `factionRegion`, and rename every existing humanlike pawn of that faction (leader and world pawns) with `NamePools.Pick` seeded `StableHash(seed + loadId)`, keeping a pawn's `NameTriple.Nick` equal to the new first name. Clear `PendingSlots`. Log one `Diag.Note` line per faction: `"[Real Earth] {region}: {name} ({def}{, fallback})"`.
- Worldbuilder applies `factionNameOverrides` (keyed by def) in its own `World.FinalizeInit` patch; regional factions must keep their regional name: re-apply `slot.Name` after it (our `Patch_RestoreWorld` postfix runs later) and skip overrides for regional factions.
- Harmony postfix on `PawnBioAndNameGenerator.GiveAppropriateBioAndNameTo(Pawn, FactionDef, PawnGenerationRequest, XenotypeDef)`: if `request.Faction` (or `pawn.Faction`) has a region with a name list and `pawn.Name is NameTriple`, replace with the regional first/last (nick = first). Raiders and regions without a list: unchanged.

- [ ] **Step 1: Implement** the above; build.

Run: `cd mod/Source && dotnet build -c Release 2>&1 | grep -E "error|Build succeeded"`
Expected: `Build succeeded`.

- [ ] **Step 2: In-game smoke test (clean profile, core + Royalty + Worldbuilder + VFE core, no VFE faction mods)**: quit RimWorld, install (`cp mod/1.7/Assemblies/RealEarth.dll` and `rsync -a mod/Factions/ <installed>/Factions/`), user runs `~/RimWorldCleanTest/launch.sh`, creates a Real Earth world.
Expected in `~/RimWorldCleanTest/RealEarth.log`: 31 `[Real Earth] <region>:` lines, VFE candidates shown as `, fallback`; the faction list in game shows regional names; an Iberia trader caravan member has an Iberian name.

- [ ] **Step 3: Commit**

```bash
git add mod/Source
git commit -m "Regional factions: faction list, names, persistence"
```

### Task 7: Placement by region and continent

**Files:**
- Modify: `mod/Source/Towns.cs` (`TownPlacement.PlaceBases`)

**Interfaces:**
- Consumes: `Town.region` (Task 2), `RegionalFactions.RegionOf/ContinentOf`, `Quotas` (Task 4), region -> continent from `Pool`.
- Behaviour:
  - Compute `Quotas(total bases, current count per faction, regionOf, towns per region)`; reassign settlement ownership (`Settlement.SetFaction`) so each faction's base count matches its quota (take bases from factions over quota, give to those under), before placement.
  - Candidate towns: regional faction -> towns with `town.region == its region`; raiders -> towns whose region's continent == its continent; others -> all towns (today).
  - If a regional faction has no valid town left: `TileFinder.RandomSettlementTileFor` restricted to tiles whose nearest town is in its region (nearest by tile index distance over the towns list is acceptable), else anywhere; count these in the log as `outside region`.
  - Regional factions always take their town's name; `realTownNames` governs the rest.
  - Log: `"[Real Earth] faction bases: X at real towns, Y elsewhere, Z outside region..."` plus one line per regional faction `"{name}: {n} bases"`.

- [ ] **Step 1: Implement; build** (`dotnet build -c Release` -> `Build succeeded`).

- [ ] **Step 2: In-game check (main profile with VFE mods)**: user creates a Real Earth world; `RealEarth.log` shows each regional faction with ~15 bases and `outside region` 0 or small; on the world map, each faction's bases sit in its region (spot check Iberia, Japan, Brazil); Hegemony territories follow.

- [ ] **Step 3: Commit**

```bash
git add mod/Source/Towns.cs
git commit -m "Place regional factions in their regions, raiders on their continent"
```

### Task 8: Remaining 24 name lists

**Files:**
- Create: `mod/Factions/Names/<region>.xml` for the other 24 region ids

**Interfaces:**
- Same format and rules as Task 5, with the user's pilot feedback applied. Pools per the spec (e.g. `aegean`: Greek, Turkish; `gaul`: French, Dutch, German-Swiss; `middle_east`: Arabic, Persian, Kurdish, Hebrew, Turkish-Azeri; `andes`: Spanish, Quechua, Aymara, Mapuche; `brazil`: Portuguese, Tupi-Guarani and other Indigenous; `siberia`: Russian, Yakut, Buryat, Evenk; `central_africa`: French-Congolese, Lingala/Kikongo; `na_east`/`na_west`: English, Spanish, Native American, French in `na_east` Quebec weight). Weights by today's population share.

- [ ] **Step 1: Extend the test** `Names_ShippedPilotsParse` to `Names_AllRegionsShipped`: one file per region id in `Factions.xml`, each parses, weights sum to 1 +/- 0.01, every pool >= 40/40/60.

- [ ] **Step 2: Run to verify it fails** (`dotnet test` -> fails listing the 24 missing files).

- [ ] **Step 3: Write the 24 files.**

- [ ] **Step 4: Run to verify it passes** (`dotnet test` -> `Failed: 0`).

- [ ] **Step 5: Commit**

```bash
git add mod/Factions/Names mod/Tests
git commit -m "Name lists for all regions"
```

### Task 9: Ship and verify

**Files:**
- Modify: `mod/About/About.xml` (description: regional factions, the pool and the two settings)
- Modify: `README.md` (install step includes the `Factions` folder)

- [ ] **Step 1: Update About.xml and README**; validate: `python3 -c "import xml.etree.ElementTree as E;E.parse('mod/About/About.xml')"` -> no output.

- [ ] **Step 2: Install** (RimWorld not running): DLL, `Factions/`, `Worldbuilder/`, `About/`; `cmp` each copied file -> no output.

- [ ] **Step 3: Full check with the user** (main profile): new Real Earth world; then
  - two worlds with different seeds give different candidates in at least some regions; the same seed twice gives the same;
  - `varyFactions` off -> every region's first candidate;
  - `regionalFactions` off -> today's factions and placement;
  - save, reload, a new trader from a regional faction still has a regional name;
  - no red errors on load or world creation.

- [ ] **Step 4: Commit**

```bash
git add mod/About/About.xml README.md
git commit -m "Regional factions: description and install notes"
```
