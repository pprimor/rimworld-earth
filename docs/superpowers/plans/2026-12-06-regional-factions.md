# Regional Factions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each Real Earth world draws a different post-collapse political map: lands survive by population-weighted chance, surviving lands are held by local powers or unions, the rest is lost land; powers get regional faction, base and people's names; continental raiders roam.

**Architecture:** The Python build tags every hub town with its land. The mod ships the lands and powers (`mod/Factions/Factions.xml`) and one name list per people (`mod/Factions/Names/<people>.xml`). Engine-free C# (`RegionalCore.cs`, unit-tested with xUnit) does the draw, fallbacks, slot matching, quotas and name picking. Thin Harmony glue swaps the faction list before world generation, names and records the factions and places their bases in the existing `RestoreWorld` postfix, and names pawns as they are generated.

**Tech Stack:** Python 3 (uv, numpy, pytest) for `tools/`; C# net10.0 + Harmony 2 for the mod; xUnit for the engine-free core.

**Spec:** `docs/superpowers/specs/2026-12-06-regional-factions-design.md`

## Global Constraints

- RimWorld 1.7 (`1.7.5028`), mod DLL targets net10.0 (`mod/Source/RealEarth.csproj`), output `mod/1.7/Assemblies/`.
- Must work with core + Royalty only (no VFE): every power has a core fallback type (`OutlanderCivil`, `OutlanderRough`, `TribeCivil`, `TribeRough`, `Pirate`) and, where its name only fits the preferred type, a fallback name.
- No power uses `TribeSavage`; only raiders are permanent enemies.
- One-of-a-kind types: `VFEC_WesternRepublic`, `VFEC_CentralRepublic`, `VFEC_EasternRepublic`, and any def with `maxCountAtGameStart == 1` or `maxConfigurableAtWorldCreation == 1`.
- The faction list is replaced **before** generation; never add or remove factions afterwards.
- Only new worlds are affected. Settings: `regionalFactions` (default true), `varyFactions` (default true; off = every land survives with its local power), existing `realTownNames` (only non-regional factions).
- Draw deterministic from the world seed string (FNV-1a 32-bit over UTF-8 seeds `System.Random`).
- Union take probability 0.4; target 25-35 regional factions per world on average over 200 seeds, lost towns about 10%.
- Names: a person's first and last name always from one people's list.
- Never install over the DLL while RimWorld runs (`pgrep -x RimWorld` empty first). Installed mod: `~/Library/Application Support/Steam/steamapps/common/RimWorld/Mods/RealEarth`.

## Review Focus

1. A power whose lands' towns are all invalid or taken (small island lands, e.g. `pacific`) -> still gets bases on valid tiles in its lands, else anywhere, never silently zero (logged). Test `Quotas_NeverZeroForPower` in Task 4; behaviour in Task 7.
2. Two powers drawing the same one-of-a-kind type (Iberian Compact and Latin Concord can both survive) -> second uses its fallback. Test `Draw_OneOfAKindNeverTwice` in Task 4.
3. A preset built before this change (towns in the old 3-token format) -> land unknown, every power falls back to "valid tiles anywhere"; no crash. Test `ParseTown_OldFormat` in Task 2.
4. Faction mods not in the pool (Empire, VFE Deserters, unknown mods) -> kept, generated normally, today's placement. Test `BuildList_KeepsGlobalFactions` in Task 4.
5. Save and reload -> powers persist, pawns generated after reload still get regional names. Checked in Task 9.

---

### Task 1: The land of every town (Python)

**Files:**
- Create: `tools/lands.py`, `tools/tests/conftest.py` (puts `tools/` on `sys.path`), `tools/tests/test_lands.py`

**Interfaces:**
- Produces: `LANDS: list[dict]` with `id`, `continent` (`europe asia africa americas oceania`); `land_of(adm0_a3: str, adm1: str, lon: float, lat: float) -> str | None`. Ids and boundaries exactly as the spec's lands table (67 ids). Splits: ESP by `ADM1NAME` (Cataluña/Catalonia, Comunidad Valenciana/Valencia, Islas Baleares/Balearic Islands, Aragón/Aragon -> `catalonia`); CHN by `ADM1NAME` (Xinjiang, Xizang/Tibet, Qinghai -> `inner_asia`), else lat >= 32 `north_china`; RUS/USA/CAN/IND/BRA by lon/lat as in the table (alaska before us_west).

- [ ] **Step 1: Write the failing tests**

```python
from lands import LANDS, land_of
import json, pathlib

def test_spot_checks():
    assert land_of("PRT", "Lisboa", -9.1, 38.7) == "portugal"
    assert land_of("ESP", "Cataluña", 2.17, 41.39) == "catalonia"
    assert land_of("ESP", "Comunidad de Madrid", -3.7, 40.4) == "castile"
    assert land_of("RUS", "", 37.6, 55.7) == "muscovy"
    assert land_of("RUS", "", 104.3, 52.3) == "siberia_east"
    assert land_of("USA", "", -74.0, 40.7) == "us_northeast"
    assert land_of("USA", "", -149.9, 61.2) == "alaska"
    assert land_of("CHN", "Xinjiang", 87.6, 43.8) == "inner_asia"
    assert land_of("CHN", "Guangdong", 113.3, 23.1) == "south_china"
    assert land_of("IND", "", 80.3, 13.1) == "deccan"
    assert land_of("BRA", "", -60.0, -3.1) == "amazon"

def test_ids_and_continents():
    assert len(LANDS) == 67
    assert {l["continent"] for l in LANDS} == {"europe", "asia", "africa", "americas", "oceania"}

def test_every_populated_place_has_a_land():
    root = pathlib.Path(__file__).resolve().parents[2]
    feats = json.load(open(root / "data/ne_10m_populated_places.geojson"))["features"]
    missing = {f["properties"]["ADM0_A3"] for f in feats
               if land_of(f["properties"]["ADM0_A3"], f["properties"].get("ADM1NAME") or "", f["properties"]["LONGITUDE"], f["properties"]["LATITUDE"]) is None}
    assert missing <= {"ATA"}, sorted(missing)
```

- [ ] **Step 2: Run to verify it fails** — `cd tools && uv run --with pytest pytest tests/test_lands.py -q` -> `ModuleNotFoundError: No module named 'lands'`.
- [ ] **Step 3: Implement `tools/lands.py`.** Check the real `ADM1NAME` spellings in the geojson for the ESP/CHN splits before hard-coding them.
- [ ] **Step 4: Run to verify it passes** — same command -> `3 passed`.
- [ ] **Step 5: Commit** — `git add tools/lands.py tools/tests && git commit -m "Lands: 67 lands from country, province and position"`

### Task 2: Towns carry their land

**Files:**
- Modify: `tools/roads.py` (`load_hubs`, `build_roads`), `tools/build_preset.py` (`<towns>` writer), `mod/Source/Towns.cs` (town parsing; extract `static Town? ParseTown(string text, int tilesCount)` into `RegionalCore.cs`-free helper in `Towns.cs`)
- Test: `tools/tests/test_lands.py`, `mod/Tests/RegionalCoreTests.cs` (created in Task 4; this task's C# test lands there)

**Interfaces:**
- Consumes: `land_of` (Task 1).
- Produces: `RealEarthClimate.xml` `<towns><li>{tile} {pop} {land} {name}</li>` (land id, or `-` when unknown). C# `RealEarth.Core.TownRecord(int Tile, float Pop, string Land, string Name)` and `static TownRecord ParseTown(string text)` in `RegionalCore.cs`: 4 tokens with a land id or `-` -> Land (null for `-`); otherwise the old 3-token format -> Land null, Name = rest.

- [ ] **Step 1: Write the failing test** `test_hub_towns_carry_land`: `roads.load_hubs(path, {"lon": (-10, 5), "lat": (36, 44)})` returns 6-tuples `(lon, lat, name, pop, adm0, adm1)`; Lisbon has `adm0 == "PRT"`.
- [ ] **Step 2: Run to verify it fails** — `cd tools && uv run --with pytest --with numpy pytest tests -q` -> FAIL (4-tuples).
- [ ] **Step 3: Implement**: carry `adm0, adm1` through `load_hubs` and `build_roads` (island extras included); `towns = list(zip(hub_tiles, hub_names, hub_pop, hub_land))`, `hub_land = land_of(...) or "-"`; writer emits `f"{tile} {pop} {land} {escape(name)}"`; `Towns.cs` uses `ParseTown` (added in Task 4 with tests `ParseTown_NewFormat`, `ParseTown_OldFormat`, `ParseTown_UnknownLand`; if Task 4 is not yet done, add `ParseTown` and those three tests now and create the test project as Task 4 describes).
- [ ] **Step 4: Verify** — `cd tools && uv run --with pytest --with numpy pytest tests -q` passes; `cd .. && uv run tools/build_preset.py --region world | tail -2` ends with `wrote ...`; `grep -c "<li>[0-9]* [0-9.]* [a-z_-]* " "mod/Worldbuilder/Real Earth/RealEarthClimate.xml"` >= 900; `cd mod/Source && dotnet build -c Release` -> `Build succeeded`.
- [ ] **Step 5: Commit** — `git add tools mod/Source && git commit -m "Towns carry their land"`

### Task 3: Lands and powers data

**Files:**
- Create: `mod/Factions/Factions.xml`

**Interfaces:**
- Produces (parsed in Task 4):

```xml
<RealEarthFactions unionChance="0.4">
  <land id="portugal" continent="europe" survive="0.9" peoples="portuguese:1"/>
  <land id="low_countries" continent="europe" survive="0.9" peoples="dutch:0.75 french:0.25"/>
  <power lands="portugal" def="OutlanderCivil" name="Lusitanian Republic"/>
  <power lands="castile" def="VFEM2_KingdomCivil" fallback="OutlanderCivil" name="Castilian Crown" fallbackName="Castilian League"/>
  <power lands="portugal castile catalonia" def="VFEC_WesternRepublic" fallback="OutlanderCivil" name="Iberian Compact"/>
  <raider continent="europe" def="Pirate" name="Baltic Corsairs"/>
  <raider continent="europe" def="VFEP_Mercenaries" fallback="Pirate" name="Balkan Brigands"/>
</RealEarthFactions>
```

A power with one land is that land's local power; more than one land = union. `fallbackName` defaults to `name`. `peoples` weights per land = today's population share, summing to 1.

- [ ] **Step 1: Write the file** from the spec's lands, local powers, unions and raiders tables.
- [ ] **Step 2: Verify** — `python3 -c "import xml.etree.ElementTree as E;r=E.parse('mod/Factions/Factions.xml').getroot();P=r.findall('power');print(len(r.findall('land')),sum(len(p.get('lands').split())==1 for p in P),sum(len(p.get('lands').split())>1 for p in P),len(r.findall('raider')),[p.get('name') for p in P if p.get('def')=='TribeSavage'])"` -> `67 67 27 10 []`.
- [ ] **Step 3: Commit** — `git add mod/Factions/Factions.xml && git commit -m "Lands and powers pool"`

### Task 4: Engine-free core: pool, draw, slots, quotas

**Files:**
- Create: `mod/Source/RegionalCore.cs` (namespace `RealEarth.Core`; no RimWorld/Unity references; `System.Xml` only)
- Create: `mod/Tests/RealEarth.Tests.csproj` (net10.0, xUnit, `<Compile Include="../Source/RegionalCore.cs" />`), `mod/Tests/RegionalCoreTests.cs`
- Modify: `mod/Source/RealEarth.csproj` (exclude `../Tests/**`)

**Interfaces:**
- `record Land(string Id, string Continent, double Survive, IReadOnlyDictionary<string, double> Peoples)`
- `record Power(string[] Lands, string Def, string Fallback, string Name, string FallbackName)` (`IsUnion => Lands.Length > 1`)
- `record Raider(string Continent, string Def, string Fallback, string Name, string FallbackName)`
- `class FactionPool { IReadOnlyList<Land> Lands; IReadOnlyList<Power> Powers; IReadOnlyList<Raider> Raiders; double UnionChance; static FactionPool Parse(XmlDocument doc); ISet<string> AllDefs(); }`
- `record Slot(string Def, string Name, string[] Lands /* empty for raiders */, string Continent, bool UsedFallback)`
- `static List<Slot> Draw(FactionPool pool, string seed, bool vary, Func<string, bool> defLoaded, Func<string, bool> oneOfAKind)` — steps exactly as the spec's "The draw" (survive, unions in shuffled order at `UnionChance`, locals, one raider per continent, fallbacks); `vary == false`: all lands survive, no unions, first raider per continent.
- `static uint StableHash(string s)` (FNV-1a 32-bit, UTF-8).
- `static List<string> BuildFactionList(IReadOnlyList<string> original, IReadOnlyList<Slot> slots, ISet<string> poolDefs)` — original minus pool defs, then slot defs in order.
- `static Dictionary<int, Slot> MatchSlots(IReadOnlyList<Slot> slots, IReadOnlyList<(int loadId, string def)> factions)` — k-th slot of a def -> k-th faction of that def by ascending loadId.
- `static Dictionary<int, int> Quotas(int totalBases, IReadOnlyDictionary<int, int> currentBases, IReadOnlyDictionary<int, string[]> landsOf /* powers only */, IReadOnlyDictionary<string, int> townsPerLand)` — non-power factions keep their count; the rest split by towns in each power's lands (largest remainder), each power >= 1.

- [ ] **Step 1: Write the failing tests**:
  - `Draw_SameSeedSameResult`; `Draw_DifferentSeedsDiffer` (at least one of 10 seeds differs from seed 0).
  - `Draw_NoVaryAllLocals`: `vary:false` on the shipped pool -> 67 power slots, all single-land, + 5 raiders.
  - `Draw_LandsNeverShared`: 200 seeds, no land in two slots.
  - `Draw_UnionOnlyWhenAllLandsSurvive`: a pool with one union {a,b}, `a.Survive=1`, `b.Survive=0` -> never the union.
  - `Draw_FallbackWhenNotLoaded`: `defLoaded = d => !d.StartsWith("VFE")` -> no slot def starts with `VFE`; those have `UsedFallback` and the fallback name.
  - `Draw_OneOfAKindNeverTwice`: two single-land powers both `VFEC_X`, survive 1 -> exactly one `VFEC_X` slot over 50 seeds.
  - `Draw_ShippedPoolAverages25To35`: shipped pool, 200 seeds -> mean power slots in [25, 35]. (Tune survive/unionChance in `Factions.xml` if it fails; keep the spec's ordering of crowded vs empty lands.)
  - `BuildList_KeepsGlobalFactions`: original `["OutlanderCivil","Empire","Pirate","VFEE_Deserters"]`, poolDefs `{"OutlanderCivil","Pirate","TribeCivil"}` -> starts `["Empire","VFEE_Deserters"]`, then slot defs.
  - `MatchSlots_ByDefAndLoadOrder`: slots `[A(OutlanderCivil), B(TribeCivil), C(OutlanderCivil)]`, factions `[(12,"OutlanderCivil"),(9,"TribeCivil"),(5,"OutlanderCivil")]` -> `{5:A, 12:C, 9:B}`.
  - `Quotas_SumAndProportion`: total 100, one non-power faction at 10, powers on lands with towns 60 and 30 -> 10/60/30.
  - `Quotas_NeverZeroForPower`: a power whose lands have 0 towns gets 1.
  - `ParseTown_NewFormat` (`"123 50000 portugal Lisbon"`), `ParseTown_OldFormat` (`"123 50000 Lisbon"` -> Land null, Name "Lisbon"), `ParseTown_UnknownLand` (`"123 5 - Sao Tome"` -> Land null, Name "Sao Tome").
- [ ] **Step 2: Run to verify it fails** — `cd mod/Tests && dotnet test 2>&1 | tail -3` -> build error (`RealEarth.Core` missing).
- [ ] **Step 3: Implement `RegionalCore.cs`.**
- [ ] **Step 4: Run to verify it passes** — `dotnet test` -> `Failed: 0`; `cd ../Source && dotnet build -c Release` -> `Build succeeded`.
- [ ] **Step 5: Commit** — `git add mod/Source mod/Tests mod/Factions && git commit -m "Regional core: draw, fallbacks, slots, quotas"`

### Task 5: Name lists core and the five pilot peoples

**Files:**
- Modify: `mod/Source/RegionalCore.cs`, `mod/Tests/RegionalCoreTests.cs`
- Create: `mod/Factions/Names/portuguese.xml`, `castilian.xml`, `catalan.xml`, `japanese.xml`, `korean.xml`

**Interfaces:**
- File format: `<people id="portuguese"><male>Joam Tomás ...</male><female>...</female><last>...</last></people>` (whitespace separated; `_` = space inside a name).
- `class NameList { string Id; string[] Male, Female, Last; static NameList Parse(XmlDocument doc); }`
- `static IReadOnlyDictionary<string, double> PeopleMix(Slot slot, FactionPool pool, IReadOnlyDictionary<string, int> townsPerLand)` — sum over the slot's lands of land.Peoples × (land towns / total towns of the slot's lands); normalised; raiders -> empty.
- `static (string first, string last)? PickName(IReadOnlyDictionary<string, double> mix, IReadOnlyDictionary<string, NameList> lists, bool female, Random rng)` — draws a people by weight among those with a list; null if none.
- Content rules: >= 40 male, 40 female, 60 last per list; ordinary names; light post-collapse wear on about 1 in 8 (spelling drift only).

- [ ] **Step 1: Write the failing tests**: `PeopleMix_WeightsByTowns` (lands a {x:1} 30 towns, b {y:1} 10 towns -> x 0.75, y 0.25); `PickName_SamePeopleForFirstAndLast` (two lists with disjoint names, 200 picks); `PickName_NullWithoutLists`; `Names_PilotsParse` (5 files, sizes >= 40/40/60).
- [ ] **Step 2: Run to verify it fails** — `dotnet test` -> build error.
- [ ] **Step 3: Implement; write the five lists.**
- [ ] **Step 4: Run to verify it passes** — `dotnet test` -> `Failed: 0`.
- [ ] **Step 5: Commit, then STOP for the user's review** — `git add mod && git commit -m "Name lists: core and five pilot peoples"`. Print 15 sample names per pilot people (a test with `ITestOutputHelper`, run with `dotnet test --logger "console;verbosity=detailed" --filter Samples`) and show them with the files. Apply feedback before Task 8.

### Task 6: Game glue: settings, faction list, naming, persistence

**Files:**
- Create: `mod/Source/RegionalFactions.cs`
- Modify: `mod/Source/Towns.cs` (settings `regionalFactions`, `varyFactions` + checkboxes), `mod/Source/RealEarth.cs` (`WorldComponent_RealEarthClimate` persistence; `Patch_RestoreWorld` calls `RegionalFactions.Assign` before `TownPlacement.PlaceBases`)

**Interfaces:**
- Consumes: Task 4-5 core.
- Produces: `static class RegionalFactions { static FactionPool Pool; static Dictionary<string, NameList> Names; static List<Slot> PendingSlots; static void Assign(World world, XmlDocument climate); static Slot SlotOf(Faction f); }`; `WorldComponent_RealEarthClimate.factionSlot: Dictionary<int, string>` (loadID -> `"power:<land ids joined by +>"` or `"raider:<continent>"`), saved with `Scribe_Collections.Look(ref factionSlot, "realEarthFactionSlot", LookMode.Value, LookMode.Value)`; `SlotOf` rebuilds the `Slot` from it and `Pool`.
- Load `Pool` and `Names` once from `content.RootDir + "/Factions"` in `RealEarthSettingsMod`'s constructor (`WorldComponent_RealEarthClimate.LoadXml`); missing folder -> feature off, logged.
- Prefix on `WorldGenerator.GenerateWorld` (7th parameter `List<FactionDef>`, by `ref` via `__args[6]`): only when the preset being generated is Real Earth (same detection `Patch_RestoreWorld` uses) and `regionalFactions`; draw with the seed string, `defLoaded = d => DefDatabase<FactionDef>.GetNamedSilentFail(d) != null`, `oneOfAKind` per Global Constraints; replace the list with `BuildFactionList(original defNames, slots, Pool.AllDefs())` mapped back to defs; keep `PendingSlots`.
- `Assign`: `MatchSlots` over `Find.FactionManager.AllFactionsListForReading` (not player, not hidden); for each: `faction.Name = slot.Name` (after Worldbuilder's `factionNameOverrides`, which ran earlier), record `factionSlot`, rename that faction's existing humanlike pawns (leader, world pawns) via `PickName` with `new Random((int)StableHash(seed + loadId))`, nick = first name. Clear `PendingSlots`. `Diag.Note` per faction: `"[Real Earth] {lands}: {name} ({def}{, fallback})"`, then `"[Real Earth] lost lands: {ids}"`.
- Postfix on `PawnBioAndNameGenerator.GiveAppropriateBioAndNameTo(Pawn, FactionDef, PawnGenerationRequest, XenotypeDef)`: faction = `request.Faction ?? pawn.Faction`; if it has a power slot, `pawn.Name is NameTriple`, and `PickName` returns a name -> `pawn.Name = new NameTriple(first, first, last)`.

- [ ] **Step 1: Implement; build** — `cd mod/Source && dotnet build -c Release 2>&1 | grep -E "error|Build succeeded"` -> `Build succeeded`.
- [ ] **Step 2: In-game smoke test (clean profile: core + Royalty + Worldbuilder + VFE core)** — RimWorld closed; install DLL and `rsync -a mod/Factions/ <installed>/Factions/`; user runs `~/RimWorldCleanTest/launch.sh`, creates a Real Earth world. Expected in `~/RimWorldCleanTest/RealEarth.log`: 25-35 power lines + 5 raider lines, VFE types shown as `, fallback`, a `lost lands:` line; factions list in game shows those names; a pawn of a pilot-people power (e.g. Lusitanian Republic) has a Portuguese name.
- [ ] **Step 3: Commit** — `git add mod/Source && git commit -m "Regional factions: faction list, names, persistence"`

### Task 7: Placement by lands and continent

**Files:**
- Modify: `mod/Source/Towns.cs` (`TownPlacement.PlaceBases`)

**Interfaces:**
- Consumes: `ParseTown` (Task 2/4), `RegionalFactions.SlotOf`, `Quotas` (Task 4), land -> continent from `Pool`.
- Behaviour:
  - Quotas from `Quotas(total, current per faction, landsOf, towns per land)`; reassign settlement ownership with `Settlement.SetFaction` (from factions over quota to those under) before placement.
  - Candidate towns: power -> towns whose land is in its lands; raider -> towns whose land's continent is its continent (lost lands included); others -> all towns (today).
  - Power with no valid town left: valid tile whose nearest town (by great-circle over town tiles' centres) is in its lands, else `TileFinder.RandomSettlementTileFor` anywhere; count as `outside lands`.
  - Powers always take their town's name; `realTownNames` governs the rest.
  - Log: existing summary + `, {n} outside lands` + one line per power `"{name}: {bases} bases"`.

- [ ] **Step 1: Implement; build** -> `Build succeeded`.
- [ ] **Step 2: In-game check (main profile, VFE mods)** — new Real Earth world: log shows each power's bases (about 450 / factions each, proportional to lands' towns), `outside lands` 0 or small; world map spot checks (Iberia, Japan, Brazil, a lost land holding only raiders/global bases); Hegemony territories follow.
- [ ] **Step 3: Commit** — `git add mod/Source/Towns.cs && git commit -m "Place powers in their lands, raiders on their continent"`

### Task 8: The remaining name lists

**Files:**
- Create: `mod/Factions/Names/<people>.xml` for every people named in `Factions.xml` that has no file yet

**Interfaces:**
- Same format and rules as Task 5, with the user's pilot feedback applied.

- [ ] **Step 1: Extend the test** to `Names_AllPeoplesShipped`: every people id in `Factions.xml` has a file that parses with >= 40/40/60; every land's people weights sum to 1 +/- 0.01.
- [ ] **Step 2: Run to verify it fails** — `dotnet test` lists the missing peoples.
- [ ] **Step 3: Write the lists.**
- [ ] **Step 4: Run to verify it passes** — `dotnet test` -> `Failed: 0`.
- [ ] **Step 5: Commit** — `git add mod/Factions/Names mod/Tests && git commit -m "Name lists for every people"`

### Task 9: Ship and verify

**Files:**
- Modify: `mod/About/About.xml` (description: post-collapse powers, lost lands, the two settings), `README.md` (install step includes `Factions/`)

- [ ] **Step 1: Update both; validate** — `python3 -c "import xml.etree.ElementTree as E;E.parse('mod/About/About.xml')"` -> no output.
- [ ] **Step 2: Install** (RimWorld closed): DLL, `Factions/`, `Worldbuilder/`, `About/`; `cmp` each copied file -> no output.
- [ ] **Step 3: Full check with the user** (main profile):
  - two seeds give different maps; the same seed twice gives the same;
  - `varyFactions` off -> all 67 local powers, no lost land;
  - `regionalFactions` off -> today's factions and placement;
  - save, reload; a new trader from a power still has a regional name;
  - no red errors on load or world creation.
- [ ] **Step 4: Commit** — `git add mod/About/About.xml README.md && git commit -m "Regional factions: description and install notes"`
