# Real Earth

A RimWorld 1.7 world built from real data: a Worldbuilder preset ("Real Earth") plus a companion
mod (`mod/`, packageId `primor.realearth`) that loads the per-tile climate ranges and stone types,
places the map labels, and adds tile features after Worldbuilder restores the terrain.

The preset uses core biomes only. Picks that need a biome mod (Realistic Planets: savanna, steppe,
prairie, cold desert, permafrost, oasis; Medieval Overhaul: Dark Forest) go in a separate layer of
`RealEarthClimate.xml`, which the mod applies at world creation where those defs are loaded.

Roads (`tools/roads.py`) are the modern network as the game's ancient roads: hub towns (bigger
towns closer together) are linked to their natural neighbours along the cheapest real roads, so the
network is connected and thinned to suit ~30 km tiles. Motorways become ancient asphalt highways,
trunk roads ancient asphalt roads, other roads dirt roads.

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
`mod/Worldbuilder` and `mod/Credits.txt` into `<RimWorld>/Mods/RealEarth/` (1.7 reads local mods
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
| Rock types `data/glim/` | GLiM, Hartmann & Moosdorf 2012, 0.5° | CC BY 3.0 |
| Map labels `data/wikidata_labels.json` | Wikidata (`tools/fetch_wikidata_labels.py`) | CC0 |
