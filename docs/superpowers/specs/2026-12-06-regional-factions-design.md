# Regional factions: a post-collapse Earth

## Intent

Real Earth puts the game's factions on real towns, but the factions themselves are generic and
scattered: the same outlander faction can hold Lisbon and Lima. The goal is a post-apocalyptic
Earth whose survivors descend from real peoples and still live where those places were. When
you meet a trader, a raider or a recruit, where they come from should be obvious from their
faction's name, their base's name and their own name.

## Goals

- 26 big regions (Iberia, Scandinavia, the Sahel, Kanto/Japan, the Andes...), each with
  **one main faction** whose bases stay inside the region.
- **One shared raider faction per continent** (about 5), basing anywhere on its continent.
- **Global factions stay global**: Empire (off-world nobles holding scattered land), VFE
  Deserters (tied to the Empire), mechanoids, insects, ancients.
- 26 regional + 5 raider factions, about 30 with bases plus the global ones (today: 16); about 15 bases each.
- Each regional faction is an instance of an **existing faction type** (vanilla or a loaded
  mod's), picked to suit the region, so raids, trade, quests, ideologies and other mods work
  unchanged.
- **Names**: the faction has a regional post-collapse name ("Iberian Compact"); its bases take
  real town names from its region; its people get regional first and last names.

## Non-goals

- No new behaviour, gear, apparel, ideologies or backstories per region.
- No appearance tied to origin (no skin colour or body changes). Names only.
- No change to existing saves: only worlds created afterwards.
- No per-country granularity.

## Anti-goals (a failure even if it technically works)

- Breaking the published mod for players without the Vanilla Expanded mods: every regional
  faction must fall back to a core faction type when its preferred type is not loaded.
- Adding or removing factions after the game has generated them (ideos, leaders, world pawns
  and relations would be left inconsistent). The faction list must be right before generation.
- Name lists that read as caricature. Names should be ordinary names of the region, lightly
  worn down here and there ("Joam" for Joao), not jokes.
- Reusing a one-of-a-kind modded faction type (VFE Classical republics, Empire) for more than
  one faction.

## Constraints

- RimWorld 1.7, Worldbuilder generates the world (`WorldGeneratorUtility.GenerateWorldFromPreset`
  builds the faction list from `FactionGenerator.ConfigurableFactions` unless the preset saves
  factions); Real Earth's `World.FinalizeInit` postfix already moves bases onto towns
  (`mod/Source/Towns.cs`).
- The user owns Royalty only (no Ideology, no Biotech). Must still work if those DLCs are
  present.
- Town data: `data/ne_10m_populated_places.geojson` has `ADM0_A3` (country) and `ADM1NAME`
  (province) per town; `tools/roads.py` picks 901 hub towns, written into `RealEarthClimate.xml`
  as `<towns>` by `tools/build_preset.py`.
- The user's active faction mods: VFE Classical (3 republics), VFE Medieval 2 (kingdom, merchant
  guild, clan), VFE Pirates (junkers, mercenaries), VFE Empire (deserters), Vanilla Settlers
  (settler civil/rough/savage). Hegemony (faction territories) is active and draws territory
  around each faction's bases.

## Approaches considered

- **A. Regional versions of the game's faction types (chosen).** Existing faction types, one
  instance per region, with regional names and bases kept in the region. Medium: mostly data
  plus placement already built.
- B. Hand-written nations (15-20 custom factions with lore, ideology, gear). Most flavour, a big
  content project, and clashes with mods that expect the standard factions.
- C. Rename only: factions stay scattered, each named after where most of its bases landed.
  Cheap but unconvincing ("Iberian" faction with bases in Peru).

The user chose A with big regions, about 30 factions, and regional people's names as well as
faction and base names.

## Design

### Regions (data, decided at build time)

A region is a list of countries (`ADM0_A3`), with provinces (`ADM1NAME`) only where a country
must be split (Russia at the Urals, USA east/west, Canada east/west). Every hub town belongs to
exactly one region; the build writes the region id with each town in `RealEarthClimate.xml`.

Draft table (names and type picks are proposals, the user may edit them). "Type" is the
preferred faction def, then its fallback:

| Region | Faction name | Fallback name | Type (fallback) | Continent |
|---|---|---|---|---|
| Iberia | Iberian Compact | Iberian Compact | VFEC_WesternRepublic (OutlanderCivil) | Europe |
| Italy and the Adriatic | Latin Concord | Latin Concord | VFEC_CentralRepublic (OutlanderCivil) | Europe |
| Greece, Anatolia, Cyprus | Aegean League | Aegean League | VFEC_EasternRepublic (OutlanderCivil) | Europe |
| Gaul (France, Benelux, Switzerland) | Kingdom of the Loire | Loire Commonwealth | VFEM2_KingdomCivil (OutlanderCivil) | Europe |
| British Isles | Albion Settlements | Albion Settlements | SettlerCivil (OutlanderCivil) | Europe |
| Central Europe (Germany, Austria, Czechia, Poland) | Hanse of the Rhine | Rhine Towns | VFEM2_MerchantGuild (OutlanderCivil) | Europe |
| Scandinavia and the Baltic | Northmark Clans | Northmark Clans | VFEM2_ClanRough (TribeRough) | Europe |
| Eastern Europe, the Balkans and European Russia | Volga-Danube Holds | Volga-Danube Holds | SettlerRough (OutlanderRough) | Europe |
| Siberia and the Far East | Taiga Peoples | Taiga Peoples | TribeRough | Asia |
| Central Asia and Mongolia | Steppe Hordes | Steppe Hordes | TribeCivil | Asia |
| Middle East and Arabia (Levant, Mesopotamia, Iran, the peninsula) | Two Rivers Dominion | Two Rivers Pact | VFEM2_KingdomCivil (OutlanderCivil) | Asia |
| South Asia | Gangetic Union | Gangetic Union | OutlanderCivil | Asia |
| China | Middle Kingdom Remnant | Middle Kingdom Remnant | OutlanderCivil | Asia |
| Japan and Korea | Kanto Remnant | Kanto Remnant | SettlerCivil (OutlanderCivil) | Asia |
| Southeast Asia | Monsoon Isles | Monsoon Isles | TribeCivil | Asia |
| North Africa and Egypt | Nile and Atlas Pact | Nile and Atlas Pact | OutlanderCivil | Africa |
| Sahel and West Africa | Sahel Clans | Sahel Clans | TribeRough | Africa |
| Central Africa | Congo Peoples | Congo Peoples | TribeRough | Africa |
| East Africa and the Horn | Rift Federation | Rift Federation | TribeCivil | Africa |
| Southern Africa | Cape Settlements | Cape Settlements | SettlerCivil (OutlanderCivil) | Africa |
| Eastern North America | Atlantic Rustbelt | Atlantic Rustbelt | VFEP_Junkers (OutlanderRough) | Americas |
| Western North America | Frontier Holds | Frontier Holds | SettlerRough (OutlanderRough) | Americas |
| Mexico, Central America, Caribbean | Sierra Madre Pueblos | Sierra Madre Pueblos | SettlerCivil (OutlanderCivil) | Americas |
| Andes and the Southern Cone | Andean Ayllus | Andean Ayllus | TribeCivil | Americas |
| Brazil and the Amazon | Amazon Peoples | Amazon Peoples | TribeRough | Americas |
| Oceania | Southern Cross Settlements | Southern Cross Settlements | SettlerRough (OutlanderRough) | Oceania |

26 regional factions. When the preferred type is not loaded, the faction takes the fallback
type and the fallback name (user decision: names must fit the type actually used).

No regional faction is permanently hostile (user decision): TribeSavage is not used for
regions, so every region can be traded with or befriended. Permanent hostility belongs to the
continental raiders only.

### Faction pool and the draw (user decision: variety between worlds)

The table above is each region's **first candidate**. Every region has 2-3 candidates in total
(78 regional candidates plus 10 raider candidates in the pool); each new world draws **one per region**, seeded by the world seed (same
seed, same factions). A setting turns the draw off, giving every region its first candidate.
Region boundaries, base placement and people's names do not depend on the draw.

Each candidate has its own name, fallback name and type. One-of-a-kind types appear as a
candidate in one region only, so a draw can never pick one twice. Draft alternatives (second and
third candidates):

| Region | Alternatives |
|---|---|
| Iberia | Castilian Crown (VFEM2_KingdomCivil / Castilian League, OutlanderCivil); Lusitanian Clans (TribeCivil) |
| Italy and the Adriatic | Venetian Guilds (VFEM2_MerchantGuild / Venetian Towns, OutlanderCivil); Apennine Holds (SettlerRough / OutlanderRough) |
| Greece, Anatolia, Cyprus | Anatolian Sultanate (VFEM2_KingdomCivil / Anatolian Pact, OutlanderCivil); Aegean Islanders (SettlerCivil / OutlanderCivil) |
| Gaul | Free Cantons (SettlerCivil / OutlanderCivil); Ardennes Clans (TribeRough) |
| British Isles | Highland Clans (VFEM2_ClanRough / TribeRough); Thames Concord (OutlanderCivil) |
| Central Europe | Bohemian Crown (VFEM2_KingdomCivil / Bohemian Union, OutlanderCivil); Ruhr Scrappers (VFEP_Junkers / OutlanderRough) |
| Scandinavia and the Baltic | Baltic Union (OutlanderCivil); Sami Herders (TribeCivil) |
| Eastern Europe and European Russia | Muscovite Tsardom (VFEM2_KingdomCivil / Muscovite Union, OutlanderCivil); Cossack Hosts (TribeRough) |
| Siberia and the Far East | Trans-Siberian Line (SettlerRough / OutlanderRough); Yakut Clans (TribeCivil) |
| Central Asia and Mongolia | Silk Road Caravanserai (VFEM2_MerchantGuild / Silk Road Towns, OutlanderCivil); Khanate of the Steppe (VFEM2_ClanRough / TribeRough) |
| Middle East and Arabia | Persian Satrapies (OutlanderCivil); Bedouin Tribes (TribeCivil) |
| South Asia | Deccan Princely States (VFEM2_KingdomCivil / Deccan League, OutlanderCivil); Himalayan Clans (TribeRough) |
| China | Yangtze Republic (SettlerCivil / OutlanderCivil); Pearl Delta Salvagers (VFEP_Junkers / OutlanderRough) |
| Japan and Korea | Shogunate of the East (VFEM2_KingdomCivil / Eastern Shogunate, OutlanderCivil); Hanseong Compact (OutlanderCivil) |
| Southeast Asia | Malacca Traders (VFEM2_MerchantGuild / Malacca Towns, OutlanderCivil); Mekong Settlements (SettlerCivil / OutlanderCivil) |
| North Africa and Egypt | Maghreb Emirates (VFEM2_KingdomCivil / Maghreb Pact, OutlanderCivil); Berber Clans (TribeRough) |
| Sahel and West Africa | Mali Revival (VFEM2_KingdomCivil / Mali Union, OutlanderCivil); Niger Delta Holds (SettlerRough / OutlanderRough) |
| Central Africa | Kongo Kingdom (VFEM2_KingdomCivil / Kongo League, OutlanderCivil); Copperbelt Settlements (SettlerRough / OutlanderRough) |
| East Africa and the Horn | Abyssinian Highlands (OutlanderCivil); Swahili Coast Traders (VFEM2_MerchantGuild / Swahili Towns, OutlanderCivil) |
| Southern Africa | Zulu Nation (TribeCivil); Highveld Commandos (SettlerRough / OutlanderRough) |
| Eastern North America | New England Commonwealth (SettlerCivil / OutlanderCivil); Appalachian Clans (TribeRough) |
| Western North America | California Republic (OutlanderCivil); Plains Nations (TribeCivil) |
| Mexico, Central America, Caribbean | Mexica Revival (TribeCivil); Caribbean Free Ports (OutlanderCivil) |
| Andes and the Southern Cone | Gaucho Estancias (SettlerCivil / OutlanderCivil); Inca Restoration (VFEM2_KingdomCivil / Andean Union, OutlanderCivil) |
| Brazil and the Amazon | Bandeirante Settlements (SettlerRough / OutlanderRough); Sao Paulo Sprawl (VFEP_Junkers / OutlanderRough) |
| Oceania | Outback Settlers (SettlerRough / OutlanderRough); Maori and Pacific Iwi (TribeCivil) |

Shared types (VFEM2_KingdomCivil, MerchantGuild, ClanRough, VFEP_Junkers) may be drawn by
several regions in one world; only the VFEC republics are one-of-a-kind. The builder must check
each VFE type actually tolerates several instances; if not, it is one-of-a-kind and its other
candidates use the fallback type.

The continental raiders draw too: each continent has 2 candidates (e.g. Europe: Baltic
Corsairs / Balkan Brigands; Asia: Gobi Reavers / Malacca Pirates; Africa: Red Sea Pirates /
Kalahari Raiders; Americas: Gulf Pirates / Badlands Gangs; Oceania: Coral Sea Raiders /
Outback Marauders).

Continental raiders (one each): Europe, Asia, Africa, Americas, Oceania; types from Pirate,
SettlerSavage, VFEP_Mercenaries, with Pirate as the fallback. Names like "Baltic Corsairs",
"Gobi Reavers".

A type is used once only if it is one-of-a-kind (VFEC republics); the plain types (outlander,
tribe, settler, pirate) may be used by several regions.

### Faction generation

When the Real Earth preset is being generated, the faction list handed to world generation is
replaced by the regional list (preferred type if loaded, else fallback; global factions
appended as the game would generate them). The game then generates each faction normally
(leader, ideo, relations). Each generated faction is matched to its region and given its
regional name; the region is stored with the world so it survives save/load.

Factions not in the table that other mods add (VFE Deserters, Empire, any unknown mod
faction) stay as the game generates them: global, random names, today's placement.

### Placement

Extends `TownPlacement.PlaceBases`:
- a regional faction's bases go only to towns in its region, weighted as today (bigger towns
  draw more) times the game's biome/temperature preference;
- each regional faction's base count is proportional to its region's share of towns, keeping
  the world total near today's (~450);
- continental raiders take towns on their continent that remain;
- global factions keep today's behaviour;
- a regional faction that finds no valid town falls back to any valid tile in its region, then
  anywhere.

### Names

- **Faction names**: from the region table.
- **Base names**: regional factions always take their town's real name (the existing setting
  then only affects global factions). Duplicates keep the game's own name, as today.
- **People's names**: per region, one or more name pools, one per people living there (Greek /
  Turkish; Japanese / Korean; French / Dutch / German; Arabic / Persian / Kurdish / Hebrew...),
  weighted by today's population share. A pawn draws a pool, then its first and last names from
  that same pool, so names never mix peoples (user decision). Regions with Indigenous peoples
  follow today's mix too (user decision): e.g. the Andes mostly Spanish names with a solid
  Quechua and Aymara share, the Amazon mostly Portuguese with Indigenous pools, Siberia mostly
  Russian with Yakut/Evenk/Buryat pools. Each pool: about 40 male and 40 female first names
  and 60 last names, ordinary names with a light post-collapse wear on some (hand-written, not
  generated by a rule).
- **Name-list review (user decision)**: the builder writes the lists; Iberia and Kanto are written
  first and shown to the user before the other regions are written. A pawn generated as a member of a regional faction
  gets a first and last name from its region's list; nickname left to the game. Pawns of other
  factions, and the player's own starting colonists, are unchanged.
- Name lists are mod data files shipped with Real Earth.

### Settings

- "Regional factions" toggle, default on. Off gives today's behaviour.
- "Vary factions between worlds" toggle, default on. Off: every region takes its first candidate.
- Existing "Name faction bases after real towns" stays, for non-regional factions.

## Left to the builder

- Worldbuilder keeps `factionNameOverrides` keyed by faction def; regions sharing a def can't be
  told apart there. Only matters if a player saves a new preset from a Real Earth world; handle it.

- Exact hook for replacing the faction list (Worldbuilder's list, `WorldGenerator.GenerateWorld`
  argument, or the faction generator), and how generated factions are matched back to regions.
- Exact hook for regional pawn names (pawn generation name step), checking the faction is known
  at that point.
- The region-to-country lists, and resolving towns whose country is missing or ambiguous.
- How the region id is carried per town in `RealEarthClimate.xml`.
- Logging into `RealEarth.log` (factions made, fallbacks used, bases per faction).
- How the main-menu faction selection screen (if Worldbuilder shows one) interacts.

## Verification

- Clean test profile (`~/RimWorldCleanTest`, core + Royalty + Worldbuilder + VFE core): a new
  Real Earth world has about 30 factions with regional names, fallbacks logged.
- Main profile with VFE mods: preferred types used, each one-of-a-kind type once.
- World map: each regional faction's bases inside its region; Hegemony territories follow.
- Meeting pawns (a trader caravan, a raid) shows regional names.
- Save, reload: names and regions persist.
