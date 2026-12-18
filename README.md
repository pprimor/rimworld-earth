# Real Earth

A RimWorld 1.7 world built from real data: a Worldbuilder preset ("Real Earth") plus a companion
mod (`mod/`, packageId `primor.realearth`) that loads the per-tile climate ranges and stone types,
places the map labels, and adds tile features after Worldbuilder restores the terrain.

**Just want to play it?** Subscribe on the
[Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3855647317). You don't
need anything in this repo.

**Here to see how it's made?** The Python in `tools/` samples real elevation, climate, ecosystem,
rock and wetland maps onto RimWorld's ~30 km tiles and writes a Worldbuilder preset.
`tools/build_preset.py` does most of the work. The companion mod (`mod/`) adds what a preset can't
hold, such as per-tile temperature ranges, stone types, labels and regional factions. The scripts
run with [uv](https://docs.astral.sh/uv/), which installs each script's own dependencies.
The raw datasets are too big to keep in git, so a full build needs them downloaded first: see
[Data](#data). The tile grid comes from a small helper mod (`helper/`) that dumps it from the
running game. The regional factions are described in [docs/regional-factions.md](docs/regional-factions.md).
This is a personal project, so expect rough edges.

The preset uses core biomes only. Picks that need a biome mod (Realistic Planets 2: savanna, steppe,
prairie, cold desert, permafrost, oasis; Medieval Overhaul: Dark Forest) go in a separate layer of
`RealEarthClimate.xml`, which the mod applies at world creation where those defs are loaded.

Map labels are hand-curated in `data/labels_manual.json` (name, label type, centre, size, angle;
a `\n` in a name is a line break). The loop:

1. `uv run tools/add_labels.py --file names.txt` places new names at the geographic centre of their
   Natural Earth shape (Wikidata's point where Natural Earth has none), tilted along long, narrow
   shapes. Names below 30k English Wikipedia views a year are skipped unless `--all`.
2. Build and install, then move, rotate, resize, rename, add or delete labels in game with
   Worldbuilder's map-text editor and save the world as a preset.
3. `uv run tools/import_labels.py <saved preset>` reads them back into `labels_manual.json`.

The mod draws each label on one line unless its name has a line break (vanilla wraps at 150 px).
`tools/label_map.py` makes a browsable reference map of every Natural Earth and Wikidata name;
`tools/rank_names.py` ranks Natural Earth names by page views. The older automatic placement
(`build_preset.py --auto-labels`, with `data/labels_extra.json`) is still there.

Roads (`tools/roads.py`) are the modern network as the game's ancient roads: hub towns (bigger
towns closer together) are linked to their natural neighbours along the cheapest real roads, so the
network is connected and thinned to suit ~30 km tiles. Expressways (dual carriageways) become ancient asphalt highways,
trunk roads ancient asphalt roads, other roads dirt roads.
Faction bases go on real towns: the hub towns, then every other Natural Earth place and every
GeoNames town of 1,000+ people, one per tile, so each world puts them on different towns.

## Build

    uv run tools/build_preset.py --region world     # ~2.5 min, ~5.5 GB RAM
    uv run tools/render_globe.py                     # preset pictures + About/Preview.png

The world preset goes in the mod, `mod/Worldbuilder/Real Earth/` (Worldbuilder loads presets from a
mod's `Worldbuilder/` folder; built, so not in git). Test regions (`--region iberia`) go to the
game's own `<SaveData>/Worldbuilder/`. The tile grid and def hashes come from an in-game dump
(`<SaveData>/EarthDump/`, written by `helper/` when that folder exists). The build prints river
checks (each named river must reach its real mouth).
`uv run tools/render_preset.py "Real Earth" out.png lonmin,lonmax,latmin,latmax` draws a region.

Mod: `cd mod/Source && dotnet build -c Release` builds `mod/1.7/Assemblies/RealEarth.dll` (.NET 10,
against the 1.7 game in `RimWorld.app/Contents/MacOS`). Install by copying `mod/About`, `mod/1.7`,
`mod/Factions`, `mod/Fauna`, `mod/Flora`, `mod/Worldbuilder`, `mod/Credits.txt` and `mod/LICENSE.txt` into `<RimWorld>/Mods/RealEarth/` (1.7 reads local mods
there; copies, not links; restart the game). That folder is also what gets uploaded. 1.6 is not
supported: its DLL was a .NET 4.8 build that the current source no longer targets.

## Data

Tracked here: hand-made data (`data/*.json`), the Wikidata label cache, and derived summaries that
are slow to rebuild (`data/glwd/world.npz`, `data/glim/`). Everything else under `data/` is
downloaded and ignored by git:

| Data | Source | Licence |
|---|---|---|
| Elevation `data/etopo_world/` | NOAA ETOPO1 (ice surface), 3′, via ERDDAP | public domain |
| Climate `data/worldclim/` | WorldClim 2.1, 10′ bioclim | CC BY 4.0 |
| Köppen `data/koppen/` | Beck et al. 2023 | CC BY 4.0 |
| Ecoregions `data/ecoregions/` | RESOLVE Ecoregions 2017, Dinerstein et al. | CC BY 4.0 |
| Wetlands `data/glwd/world.npz` | GLWD v2, Lehner et al. 2025 (aggregated by `tools/aggregate_glwd.py`; the raw grid may not be redistributed whole) | CC BY 4.0 |
| Sea ice `data/seaice*/` | NSIDC Sea Ice Index G02135 v4 | NSIDC terms |
| Rivers, lakes, coasts, regions, roads, towns | Natural Earth 10m (`ne_10m_roads`, `ne_10m_populated_places` for road hubs) | public domain |
| Base towns `data/geonames/` | GeoNames `cities1000` (`tools/fetch_geonames.py`) | CC BY 4.0 |
| Rock types `data/glim/` | GLiM, Hartmann & Moosdorf 2012, 0.5° | CC BY 3.0 |
| Map labels `data/wikidata_labels.json` | Wikidata (`tools/fetch_wikidata_labels.py`) | CC0 |
| Label fame `data/ne_pageviews.json`, `views` in the above | English Wikipedia page views via the Wikimedia API (`tools/fetch_pageviews.py`) | CC0 |

## Licence

Code, preset and map labels are MIT (`LICENSE`, also shipped as `mod/LICENSE.txt`). Each data source keeps its own licence: see the table above and `mod/Credits.txt`.
