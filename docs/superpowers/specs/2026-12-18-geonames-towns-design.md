# More real towns for faction bases (GeoNames)

## Why

Faction bases are placed on real towns, but the towns list comes only from Natural Earth's
populated places (7,342 worldwide, 5,940 after thinning). Western Iberia has about 20 of them,
weighted by size, so every new world puts its few bases there on the same names: Lisbon, Porto,
Leiria, Viana do Castelo, now and then Portalegre or Santarém. The goal is variety: across worlds,
a region's bases should land on many different real towns.

- **Goal:** nearly every inhabited land tile can hold a base with a real town name.
- **Non-goals:** more bases (the game's population setting decides how many), road changes, map labels.
- **Anti-goals:** world creation getting noticeably slower; big cities vanishing (Lisbon should still
  turn up often, just not every time).

## Approaches

1. **Add GeoNames `cities1000` as base sites (picked).** About 150k places with 1,000+ people,
   CC BY 4.0. Gives real variety everywhere. Costs: a new download and credit, a bigger preset,
   and the mod's placement loop has to scale from ~6k to ~100k towns.
2. Pull settlements from Wikidata. CC0 and existing tooling, but slow and rate-limited at world
   scale, and population is patchy, which the size weighting depends on.
3. Only flatten the size weighting. Nearly free, but Portugal still has just 20 names to cycle through.

## Design

**Data.** `data/geonames/cities1000.txt` and `countryInfo.txt` (ISO2 → ISO3) from
download.geonames.org. Downloaded, ignored by git. Credit GeoNames (CC BY 4.0) in the README data
table and `mod/Credits.txt`.

**Build (`tools/roads.py`, `tools/build_preset.py`).**
- Natural Earth keeps picking the road hubs, so roads don't change.
- Base sites: the hubs first, then Natural Earth places, then GeoNames places. Within each group
  the biggest go first.
- **One town per tile.** The rule that keeps towns off neighbouring tiles goes away, so most
  inhabited tiles get a name. The game still refuses a base next to another one, and the mod
  already skips a town the game rejects.
- GeoNames rows: only `P` feature class, without the codes for city districts, historical,
  abandoned or destroyed places (`PPLX`, `PPLH`, `PPLQ`, `PPLW`). Use the `name` field.
- **Lands:** country through ISO2 → ISO3, then `land_of`. GeoNames region codes for the regions
  `land_of` cares about (Catalonia, Valencia, Balearics, Aragon; Xinjiang, Tibet, Qinghai) map
  onto the Natural Earth names it expects. Where `land_of` still gives no land (for example
  Natural Earth's own country codes like Kosovo), use the land of the nearest Natural Earth place.
- The build prints town counts by source and for a few sample countries (Portugal among them).

**Mod (`mod/Source/Towns.cs`).**
- Weighting: `sqrt(pop)` with a floor of 1,000 people, down from 10,000. With 10,000, hundreds
  of villages would each count like a 10k town and swamp the cities. *(my call)*
- Placement must scale. Group towns by land and continent once, draw by weight, and check the
  game's settlement rules only on the town drawn, never on all ~100k for every base.
- The log line reports the town count and how long placement took. Target: well under a second
  added to world creation.

## Left to the builder

- Exact data structures for the weighted draw.
- Whether `cities1000` makes the preset too big. If it does (it adds roughly 4 MB), use
  `cities5000` instead and say so.

## Check

- Build `--region iberia`: Portugal should have hundreds of towns, not ~20.
- Land tests in `tools/tests/test_lands.py` for GeoNames rows (Catalonia, Xinjiang, Kosovo, a Portuguese town).
- In game: create three worlds with different seeds and compare western Iberia's base names.
  Also check placement time in `RealEarth.log`.
