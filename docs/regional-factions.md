# Regional factions: a post-collapse Earth

## Intent

Real Earth puts the game's factions on real towns, but the factions themselves are generic and
scattered: the same outlander faction can hold Lisbon and Lima. The goal is a post-apocalyptic
Earth whose survivors descend from real peoples and still live where those places were, and
whose political map is different every world: Iberia one power in one game, Portugal and Castile
in the next, and whole lands lost in another. When you meet a trader, a raider or a recruit,
where they come from should be obvious from their faction's name, their base's name and their
own name.

## Goals

- The map is cut into **67 lands** (Portugal, Castile, Catalonia, Kanto-sized pieces...).
- A pool of **powers** (94: one local power per land, 27 unions spanning several lands).
- Each world (seeded by the world seed):
  1. rolls which lands **survive**, with a chance that follows today's population (crowded
     lands ~0.9, empty ones 0.2-0.5);
  2. covers the surviving lands with powers, sometimes a union, sometimes the local powers;
  3. leaves the rest as **lost land**: no regional faction there, only continental raiders and
     global factions.
- Expect **25-35 regional factions** per world; about a quarter of the land area lost but only
  about a tenth of the towns.
- **One raider faction per continent** (5), drawn from 2 candidates each, basing anywhere on its
  continent, lost land included.
- **Global factions stay global**: Empire, VFE Deserters, mechanoids, insects, ancients, and any
  other mod's faction not in the pool.
- Each power is an instance of an **existing faction type** (vanilla or a loaded mod's), so raids,
  trade, quests, ideologies and other mods work unchanged.
- **Names**: regional post-collapse faction names; bases take real town names from the power's
  lands; people get names from the **peoples** of the power's lands.

## Non-goals

- No new behaviour, gear, apparel, ideologies or backstories per power.
- No appearance tied to origin (no skin colour or body changes). Names only.
- No change to existing saves: only worlds created afterwards.
- No modern-country granularity everywhere: lands are historical-cultural chunks.

## Anti-goals (a failure even if it technically works)

- Breaking the published mod for players without the Vanilla Expanded mods: every power must
  fall back to a core faction type, and take a name that fits that type.
- Adding or removing factions after the game generated them. The faction list must be right
  before generation.
- Name lists that read as caricature. Ordinary names of each people, lightly worn down here and
  there ("Joam" for Joao), not jokes.
- Reusing a one-of-a-kind modded faction type (VFE Classical republics) for two factions.
- A permanently hostile regional power (no `TribeSavage` in the pool): only raiders are permanent
  enemies.
- Mixing peoples inside one person's name ("Yiannis Ozturk").

## Constraints

- RimWorld 1.7; Worldbuilder generates the world (`WorldGeneratorUtility.GenerateWorldFromPreset`
  -> `WorldGenerator.GenerateWorld(..., List<FactionDef> factions, ...)`); Real Earth's
  `World.FinalizeInit` postfix already moves bases onto towns (`mod/Source/Towns.cs`).
- The user owns Royalty only (no Ideology, no Biotech). Must still work with them present.
- Town data: `data/ne_10m_populated_places.geojson` has `ADM0_A3`, `ADM1NAME`, `LONGITUDE`,
  `LATITUDE`; `tools/roads.py` picks 901 hub towns, written into `RealEarthClimate.xml`.
- The user's faction mods: VFE Classical (3 republics), VFE Medieval 2 (kingdom, merchant guild,
  clan), VFE Pirates (junkers, mercenaries), VFE Empire (deserters), Vanilla Settlers. Hegemony
  (faction territories) is active.
- Worldbuilder keeps `factionNameOverrides` keyed by faction def; regional names must win.

## Approaches considered

- A1. Fixed regions with 2-3 alternative factions each (names and types vary, borders never do).
  Rejected by the user: they want the map itself to vary.
- A2. **Land pool with lost land (chosen).** Lands survive by population-weighted chance; surviving
  lands are covered by local powers or unions; the rest is lost.
- A3. Land pool where neighbours absorb undrawn land. Whole map always claimed; rejected by the
  user in favour of lost land.
- B. Hand-written nations; C. rename only: rejected earlier (too big; unconvincing).

## Design

### Lands

A land is a set of countries (`ADM0_A3`), with longitude/latitude or province (`ADM1NAME`) splits
where a country spans several lands. Every hub town belongs to exactly one land (Antarctica: none).

| Land | Countries / split | Survives | Peoples (name lists) | Continent |
|---|---|---|---|---|
| portugal | PRT | 0.9 | portuguese | europe |
| castile | ESP except catalonia | 0.9 | castilian | europe |
| catalonia | ESP: Cataluna, C. Valenciana, Islas Baleares, Aragon | 0.85 | catalan | europe |
| france | FRA MCO AND | 0.95 | french | europe |
| low_countries | NLD BEL LUX | 0.9 | dutch, french | europe |
| britain | GBR | 0.95 | english, scottish | europe |
| ireland | IRL | 0.8 | irish | europe |
| germany | DEU | 0.95 | german | europe |
| alpine | CHE AUT LIE | 0.85 | german, italian, french | europe |
| italy | ITA SMR VAT MLT | 0.95 | italian | europe |
| norden | NOR SWE DNK ISL FRO | 0.8 | scandinavian | europe |
| baltic | FIN EST LVA LTU | 0.7 | finnish, baltic | europe |
| poland | POL | 0.9 | polish | europe |
| danubia | CZE SVK HUN SVN | 0.85 | czech, hungarian | europe |
| balkans | HRV BIH SRB MNE MKD ALB XKX ROU MDA BGR | 0.8 | south_slavic, romanian, albanian | europe |
| greece | GRC CYP | 0.85 | greek | europe |
| ruthenia | UKR BLR | 0.85 | ukrainian | europe |
| muscovy | RUS lon < 50 | 0.9 | russian | europe |
| anatolia | TUR | 0.9 | turkish | asia |
| caucasus | GEO ARM AZE | 0.7 | caucasian | asia |
| levant | SYR LBN ISR PSE JOR | 0.8 | arabic, hebrew | asia |
| mesopotamia | IRQ KWT | 0.8 | arabic, kurdish | asia |
| persia | IRN | 0.85 | persian, kurdish | asia |
| arabia | SAU YEM OMN ARE QAT BHR | 0.6 | arabic | asia |
| turan | KAZ UZB TKM KGZ TJK | 0.5 | turkic_central, russian | asia |
| khorasan | AFG PAK | 0.8 | pashto_urdu | asia |
| hindustan | IND lat >= 21, NPL BTN | 0.95 | hindi | asia |
| deccan | IND lat < 21, LKA MDV | 0.95 | south_indian | asia |
| bengal | BGD | 0.95 | bengali | asia |
| mongolia | MNG | 0.35 | mongolian | asia |
| inner_asia | CHN: Xinjiang, Xizang, Qinghai | 0.35 | uyghur, tibetan, chinese | asia |
| north_china | CHN other, lat >= 32 | 0.95 | chinese | asia |
| south_china | CHN other, lat < 32; TWN HKG MAC | 0.95 | chinese, cantonese | asia |
| korea | KOR PRK | 0.9 | korean | asia |
| japan | JPN | 0.95 | japanese | asia |
| indochina | VNM LAO KHM THA MMR | 0.85 | vietnamese, thai, burmese | asia |
| nusantara | IDN MYS SGP BRN TLS | 0.85 | malay_indonesian | asia |
| philippines | PHL | 0.85 | filipino | asia |
| siberia_west | RUS 50 <= lon < 100 | 0.4 | russian, tatar | asia |
| siberia_east | RUS lon >= 100 | 0.25 | russian, siberian_native | asia |
| maghreb | MAR DZA TUN ESH LBY | 0.75 | arabic, berber | africa |
| egypt | EGY | 0.9 | arabic | africa |
| sahel | MRT MLI NER TCD BFA | 0.4 | sahelian | africa |
| guinea_coast | SEN GMB GNB GIN SLE LBR CIV GHA TGO BEN | 0.8 | west_african | africa |
| nigeria | NGA CMR | 0.9 | nigerian | africa |
| nile_horn | SDN SSD ETH ERI DJI SOM | 0.6 | horn_african, arabic | africa |
| east_africa | KEN TZA UGA RWA BDI | 0.8 | east_african | africa |
| congo | COD COG CAF GAB GNQ AGO | 0.55 | central_african, portuguese | africa |
| zambezi | ZMB ZWE MWI MOZ MDG | 0.6 | southern_bantu, malagasy | africa |
| cape | ZAF LSO SWZ NAM BWA | 0.8 | southern_bantu, afrikaans, english | africa |
| us_northeast | USA lon > -90, lat >= 37 | 0.95 | english, irish, italian | americas |
| us_south | USA lon > -105, lat < 37 | 0.9 | english, spanish | americas |
| us_plains | USA -105 < lon <= -90, lat >= 37 | 0.7 | english, german, native_american | americas |
| us_west | USA lon <= -105 (not alaska), Hawaii | 0.85 | english, spanish | americas |
| alaska | USA lon < -130, lat > 50 | 0.3 | english, native_american | americas |
| canada | CAN lat < 60 | 0.75 | english, french | americas |
| far_north | CAN lat >= 60, GRL | 0.2 | inuit, english | americas |
| mexico | MEX | 0.9 | spanish, nahuatl | americas |
| central_caribbean | GTM BLZ SLV HND NIC CRI PAN, Caribbean | 0.75 | spanish, caribbean_english, maya | americas |
| gran_colombia | COL VEN ECU GUY SUR GUF | 0.8 | spanish | americas |
| andes | PER BOL CHL | 0.75 | spanish, quechua_aymara | americas |
| plata | ARG URY PRY | 0.8 | spanish, italian, guarani | americas |
| brazil_coast | BRA lon > -50 | 0.95 | portuguese | americas |
| amazon | BRA lon <= -50 | 0.4 | portuguese, amazonian | americas |
| australia | AUS | 0.7 | english | oceania |
| aotearoa | NZL | 0.85 | english, maori | oceania |
| pacific | PNG SLB VUT FJI NCL, other Pacific | 0.5 | melanesian, polynesian | oceania |

The builder may adjust boundaries and chances while keeping their intent; chances are tuned so a
world averages 25-35 regional factions (checked over 200 seeds).

### Powers

**Local powers** (one per land). "A / B": B is the fallback name, used when the preferred type is
not loaded.

| Land | Power | Type (fallback) |
|---|---|---|
| portugal | Lusitanian Republic | OutlanderCivil |
| castile | Castilian Crown / Castilian League | VFEM2_KingdomCivil (OutlanderCivil) |
| catalonia | Catalan Guilds / Catalan Towns | VFEM2_MerchantGuild (OutlanderCivil) |
| france | Kingdom of the Loire / Loire Commonwealth | VFEM2_KingdomCivil (OutlanderCivil) |
| low_countries | Free Cities of the Delta | SettlerCivil (OutlanderCivil) |
| britain | Albion Settlements | SettlerCivil (OutlanderCivil) |
| ireland | Eire Clans | TribeCivil |
| germany | Hanse of the Rhine / Rhine Towns | VFEM2_MerchantGuild (OutlanderCivil) |
| alpine | Free Cantons | SettlerCivil (OutlanderCivil) |
| italy | Latin Concord | VFEC_CentralRepublic (OutlanderCivil) |
| norden | Northmark Clans | VFEM2_ClanRough (TribeRough) |
| baltic | Amber Coast League | OutlanderCivil |
| poland | Vistula Holds | SettlerRough (OutlanderRough) |
| danubia | Bohemian Crown / Danube Union | VFEM2_KingdomCivil (OutlanderCivil) |
| balkans | Balkan Holds | SettlerRough (OutlanderRough) |
| greece | Aegean League | VFEC_EasternRepublic (OutlanderCivil) |
| ruthenia | Dnieper Cossacks | TribeRough |
| muscovy | Muscovite Tsardom / Muscovite Union | VFEM2_KingdomCivil (OutlanderCivil) |
| anatolia | Anatolian Sultanate / Anatolian Pact | VFEM2_KingdomCivil (OutlanderCivil) |
| caucasus | Mountain Princes | VFEM2_ClanRough (TribeRough) |
| levant | Levantine Free Ports | VFEM2_MerchantGuild (OutlanderCivil) |
| mesopotamia | Two Rivers Pact | OutlanderCivil |
| persia | Persian Satrapies | OutlanderCivil |
| arabia | Sands Confederacy | TribeCivil |
| turan | Silk Road Caravanserai / Silk Road Towns | VFEM2_MerchantGuild (OutlanderCivil) |
| khorasan | Khyber Clans | TribeRough |
| hindustan | Gangetic Union | OutlanderCivil |
| deccan | Deccan Princely States / Deccan League | VFEM2_KingdomCivil (OutlanderCivil) |
| bengal | Delta Republic | SettlerCivil (OutlanderCivil) |
| mongolia | Khanate of the Steppe | VFEM2_ClanRough (TribeRough) |
| inner_asia | Roof of the World | TribeCivil |
| north_china | Middle Kingdom Remnant | OutlanderCivil |
| south_china | Pearl Delta Salvagers | VFEP_Junkers (OutlanderRough) |
| korea | Hanseong Compact | OutlanderCivil |
| japan | Kanto Remnant | SettlerCivil (OutlanderCivil) |
| indochina | Mekong Settlements | SettlerCivil (OutlanderCivil) |
| nusantara | Monsoon Isles | TribeCivil |
| philippines | Luzon Free Ports | OutlanderCivil |
| siberia_west | Trans-Siberian Line | SettlerRough (OutlanderRough) |
| siberia_east | Taiga Peoples | TribeRough |
| maghreb | Atlas Emirates / Atlas Pact | VFEM2_KingdomCivil (OutlanderCivil) |
| egypt | Nile Concord | OutlanderCivil |
| sahel | Sahel Clans | TribeRough |
| guinea_coast | Gulf Coast Kin | TribeCivil |
| nigeria | Niger Delta Holds | SettlerRough (OutlanderRough) |
| nile_horn | Abyssinian Highlands | OutlanderCivil |
| east_africa | Rift Federation | TribeCivil |
| congo | Congo Peoples | TribeRough |
| zambezi | Zambezi Kin | TribeCivil |
| cape | Cape Settlements | SettlerCivil (OutlanderCivil) |
| us_northeast | Atlantic Rustbelt | VFEP_Junkers (OutlanderRough) |
| us_south | Gulf States Compact | OutlanderCivil |
| us_plains | Plains Nations | TribeCivil |
| us_west | California Republic | OutlanderCivil |
| alaska | Last Frontier | SettlerRough (OutlanderRough) |
| canada | Laurentian Settlements | SettlerCivil (OutlanderCivil) |
| far_north | Ice Peoples | TribeRough |
| mexico | Sierra Madre Pueblos | SettlerCivil (OutlanderCivil) |
| central_caribbean | Caribbean Free Ports | OutlanderCivil |
| gran_colombia | Bolivarian Remnant | OutlanderCivil |
| andes | Andean Ayllus | TribeCivil |
| plata | Gaucho Estancias | SettlerCivil (OutlanderCivil) |
| brazil_coast | Sao Paulo Sprawl | VFEP_Junkers (OutlanderRough) |
| amazon | Amazon Peoples | TribeRough |
| australia | Outback Settlers | SettlerRough (OutlanderRough) |
| aotearoa | Aotearoa Iwi | TribeCivil |
| pacific | Pacific Wayfinders | TribeCivil |

**Unions** (span several lands; drawn only if all their lands survived and are free):

| Union | Lands | Type (fallback) |
|---|---|---|
| Iberian Compact | portugal castile catalonia | VFEC_WesternRepublic (OutlanderCivil) |
| Frankish Realm / Frankish League | france low_countries | VFEM2_KingdomCivil (OutlanderCivil) |
| Holy Empire / Central Union | germany alpine danubia | VFEM2_KingdomCivil (OutlanderCivil) |
| Isles of Albion | britain ireland | SettlerCivil (OutlanderCivil) |
| Nordic Union | norden baltic | OutlanderCivil |
| Commonwealth of the Two Nations | poland baltic | OutlanderCivil |
| Rus Federation | muscovy ruthenia | OutlanderCivil |
| Balkan Concord | balkans greece | OutlanderCivil |
| Sublime Porte / Ottoman Pact | anatolia levant mesopotamia | VFEM2_KingdomCivil (OutlanderCivil) |
| Caliphate of the Sands / Sands Pact | arabia levant mesopotamia | VFEM2_KingdomCivil (OutlanderCivil) |
| Persian Empire / Iranian Union | persia caucasus khorasan | VFEM2_KingdomCivil (OutlanderCivil) |
| Golden Horde | turan mongolia inner_asia | VFEM2_ClanRough (TribeRough) |
| Bharat Union | hindustan deccan bengal | OutlanderCivil |
| Celestial Remnant | north_china south_china | OutlanderCivil |
| Eastern Sea Compact | korea japan | SettlerCivil (OutlanderCivil) |
| Spice Islands League / Spice Islands | nusantara philippines | VFEM2_MerchantGuild (OutlanderCivil) |
| Siberian Line | siberia_west siberia_east | SettlerRough (OutlanderRough) |
| Maghreb and Nile Pact | maghreb egypt | OutlanderCivil |
| Mali Revival / Mali Union | sahel guinea_coast | VFEM2_KingdomCivil (OutlanderCivil) |
| Swahili League / Swahili Towns | east_africa nile_horn | VFEM2_MerchantGuild (OutlanderCivil) |
| Southern Kin | cape zambezi | TribeCivil |
| Atlantic Union | us_northeast us_plains us_south | OutlanderCivil |
| Pacific States | us_west alaska | OutlanderCivil |
| Dominion of the North | canada far_north | SettlerRough (OutlanderRough) |
| Southern Cone Pact | plata andes | OutlanderCivil |
| United Brazil | brazil_coast amazon | OutlanderCivil |
| Tasman Commonwealth | australia aotearoa | SettlerCivil (OutlanderCivil) |

**Continental raiders** (one drawn per continent): Europe: Baltic Corsairs (Pirate) / Balkan
Brigands (VFEP_Mercenaries, fallback Pirate). Asia: Gobi Reavers (Pirate) / Malacca Pirates
(Pirate). Africa: Red Sea Pirates (Pirate) / Kalahari Raiders (SettlerSavage, fallback Pirate).
Americas: Gulf Pirates (Pirate) / Badlands Gangs (SettlerSavage, fallback Pirate). Oceania: Coral
Sea Raiders (Pirate) / Outback Marauders (VFEP_Mercenaries, fallback Pirate).

Names and types are proposals for the user to edit; the builder may fix obvious errors.

### The draw

Deterministic from the world seed. With "Vary factions between worlds" off, every land survives
and takes its local power (no unions).

1. Each land survives with its chance.
2. Unions are visited in random order; a union whose lands all survived and are still free is
   taken with probability 0.4 (tunable), claiming its lands.
3. Every surviving land still free takes its local power.
4. One raider per continent.
5. Types: a power whose type is not loaded, or is one-of-a-kind and already taken, uses its
   fallback type and fallback name. VFEC republics are one-of-a-kind; so is any def that caps
   itself at one instance.

### Faction generation

When the Real Earth preset is being generated, the faction list handed to world generation is
rebuilt: the original list minus every def that appears in the pool, plus one entry per drawn
power and raider. The game generates each faction normally (leader, ideo, relations). Each
generated faction is then matched to its power, renamed, and its power stored with the world
(survives save/load). Leaders and world pawns of a power are renamed from its peoples. Factions
not in the pool stay as generated.

### Placement

Extends `TownPlacement.PlaceBases`:
- a power's bases go only to towns in its lands (bigger towns draw more, times the game's
  biome/temperature preference);
- each power's base count is proportional to the towns in its lands, keeping the world total;
- raiders take remaining towns on their continent, lost land included;
- global factions keep today's behaviour;
- a power that runs out of valid towns falls back to valid tiles in its lands, then anywhere
  (logged).

### Names

- **Faction names**: the power's name (or fallback name).
- **Base names**: powers always take their town's real name; the existing "Name faction bases
  after real towns" setting applies to the other factions.
- **People's names**: name lists per **people** (about 45, as named in the lands table). A
  power's people mix is the union of its lands' peoples, weighted by today's population share
  within each land and by the lands' town counts. A person draws one people, then first and last
  name from that people's list, so names never mix peoples. Each list: about 40 male and 40
  female first names and 60 last names, ordinary names of that people with light post-collapse
  wear on some (hand-written).
- Indigenous peoples follow today's mix (the Andes mostly Spanish with a solid Quechua and Aymara
  share; the Amazon mostly Portuguese with Amazonian lists).
- **Review**: the builder writes portuguese, castilian, catalan, japanese and korean first and
  shows them to the user before writing the rest.

### Settings

- "Regional factions" (default on). Off: today's behaviour.
- "Vary factions between worlds" (default on). Off: every land survives with its local power.
- "Name faction bases after real towns" stays, for non-regional factions.

## Left to the builder

- Hooks: replacing the faction list (`WorldGenerator.GenerateWorld` prefix), matching generated
  factions to powers (by def and load order), naming new pawns (pawn generation name step).
- Exact country lists and province names for the splits; towns with missing country data.
- File formats for lands, powers and name lists; how the land id is carried per town.
- Tuning survival chances and union probability to the 25-35 target.
- Keeping regional names over Worldbuilder's `factionNameOverrides`.
- Logging into `RealEarth.log`.

## Verification

- Over 200 seeds: regional factions per world within 25-35 on average; lost towns about 10%.
- Clean test profile (core + Royalty + Worldbuilder + VFE core): fallbacks used and logged.
- Main profile: preferred types used, each one-of-a-kind type at most once.
- World map: each power's bases inside its lands; lost lands hold only raiders and global
  factions; Hegemony territories follow.
- Meeting pawns shows names from the right peoples; save and reload keep it.
