# Real Earth

A RimWorld 1.6 world built from real data: a Worldbuilder preset ("Real Earth") plus a companion
mod (`mod/`, packageId `primor.realearth`) that loads the per-tile climate ranges and stone types,
places the map labels, and adds tile features after Worldbuilder restores the terrain.

## Build

    uv run tools/build_preset.py --region world     # ~90 s, ~5.5 GB RAM

Writes `~/Library/Application Support/RimWorld/Worldbuilder/Real Earth/`. The tile grid and def
hashes come from an in-game dump (`<SaveData>/EarthDump/`, written by `helper/` when that folder
exists). The build prints river checks (each named river must reach its real mouth).
`uv run tools/render_preset.py "Real Earth" out.png lonmin,lonmax,latmin,latmax` draws a region.

Mod: `cd mod/Source && dotnet build -c Release`, then copy `mod/1.6/Assemblies/RealEarth.dll`
into `RimWorldMac.app/Mods/RealEarth/1.6/Assemblies/` (a copy, not a link; restart the game).

## Data

Tracked here: hand-made data (`data/*.json`), the Wikidata label cache, and derived summaries that
are slow to rebuild (`data/glwd/world.npz`, `data/glim/`). Everything else under `data/` is
downloaded and ignored by git:

| Data | Source | Licence |
|---|---|---|
| Elevation `data/etopo_world/` | NOAA ETOPO global relief, 3′, via ERDDAP | public domain |
| Climate `data/worldclim/` | WorldClim 2.1, 10′ bioclim | CC BY 4.0 |
| Köppen `data/koppen/` | Beck et al. 2023 | CC BY 4.0 |
| Ecoregions `data/ecoregions/` | RESOLVE Ecoregions 2017, Dinerstein et al. | CC BY 4.0 |
| Wetlands `data/glwd/world.npz` | GLWD v2, Lehner et al. 2025 (aggregated by `tools/aggregate_glwd.py`; the raw grid may not be redistributed whole) | CC BY 4.0 |
| Sea ice `data/seaice*/` | NSIDC Sea Ice Index G02135 v4 | NSIDC terms |
| Rivers, lakes, coasts, regions | Natural Earth 10m | public domain |
| Rock types `data/glim/` | GLiM, Hartmann & Moosdorf 2012, 0.5° | CC BY 3.0 |
| Map labels `data/wikidata_labels.json` | Wikidata (`tools/fetch_wikidata_labels.py`) | CC0 |
