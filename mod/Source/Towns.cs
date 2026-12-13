using System;
using System.Collections.Generic;
using System.Linq;
using System.Xml;
using RimWorld;
using RimWorld.Planet;
using UnityEngine;
using Verse;
using Worldbuilder;

namespace RealEarth
{
    public class RealEarthSettings : ModSettings
    {
        /// Rename each faction base after the real town it sits on (off: RimWorld's own names).
        public bool realTownNames;
        /// Post-collapse powers on real lands (Factions/Factions.xml) instead of the game's own factions.
        public bool regionalFactions = true;
        /// Each world draws which lands survive and who holds them; off: every land, its local power.
        public bool varyFactions = true;
        /// Wild animals keep to their real continents (Fauna/AnimalRanges.xml).
        public bool nativeAnimals = true;
        /// Wild plants keep to their real continents (Flora/PlantRanges.xml).
        public bool nativePlants = true;

        public override void ExposeData()
        {
            base.ExposeData();
            Scribe_Values.Look(ref realTownNames, "realTownNames", false);
            Scribe_Values.Look(ref regionalFactions, "regionalFactions", true);
            Scribe_Values.Look(ref varyFactions, "varyFactions", true);
            Scribe_Values.Look(ref nativeAnimals, "nativeAnimals", true);
            Scribe_Values.Look(ref nativePlants, "nativePlants", true);
        }
    }

    public class RealEarthSettingsMod : Mod
    {
        public static RealEarthSettings Settings;

        public RealEarthSettingsMod(ModContentPack content) : base(content)
        {
            Settings = GetSettings<RealEarthSettings>();
            RegionalFactions.Load(content.RootDir);
            RealEarthFauna.Load(content.RootDir);
            RealEarthFlora.Load(content.RootDir);
        }

        public override string SettingsCategory() => "Real Earth";

        private const float Indent = 12f;

        public override void DoSettingsWindowContents(Rect inRect)
        {
            var list = new Listing_Standard();
            list.Begin(inRect);
            list.Label("New worlds");
            list.CheckboxLabeled("Regional factions", ref Settings.regionalFactions,
                "Post-collapse powers descended from real peoples hold real lands (Iberian Compact, Kanto Remnant...), "
                + "their bases on their lands' towns, their people named like the peoples there. Some lands are lost. "
                + "Applies to worlds created afterwards.");
            // Only means something with regional factions on: shown greyed out and indented under it.
            list.Indent();
            list.ColumnWidth -= Indent;
            bool wasEnabled = GUI.enabled;
            GUI.enabled = Settings.regionalFactions;
            list.CheckboxLabeled("Vary factions between worlds", ref Settings.varyFactions,
                "Each world draws which lands survive and which powers hold them (the same seed gives the same draw). "
                + "Off: every land survives, held by its own local power. Needs regional factions. "
                + "Applies to worlds created afterwards.");
            GUI.enabled = wasEnabled;
            list.ColumnWidth += Indent;
            list.Outdent();
            list.CheckboxLabeled("Name other faction bases after real towns", ref Settings.realTownNames,
                "Regional factions always name their bases after their towns. With this on, the other factions' bases "
                + "take their town's name too. Applies to worlds created afterwards.");

            list.Gap();
            list.Label("Wildlife (existing saves too)");
            list.CheckboxLabeled("Native animals", ref Settings.nativeAnimals,
                "Wild animals, herd migrations and manhunter packs keep to the animals of the map's real continent. "
                + "Off: each biome's full animal list everywhere. Takes effect immediately.");
            list.CheckboxLabeled("Native plants", ref Settings.nativePlants,
                "Wild plants keep to the plants of the map's real continent (a map never loses all its trees). "
                + "Off: each biome's full plant list everywhere. Takes effect on maps generated or loaded afterwards.");
            list.End();
        }
    }

    /// Worldbuilder swaps the real terrain in after the game has placed the factions' bases on the
    /// random world it generated first, so those bases sit wherever the random land was: often at
    /// sea or on ice. Move them onto the real terrain, preferring real towns (the road hubs, so
    /// the ancient roads lead somewhere).
    internal static class TownPlacement
    {
        private struct Town { public int tile; public float weight; public string name; public string land; }

        public static void PlaceBases(World world, WorldPreset preset, XmlDocument doc)
        {
            // A preset that stores its own bases (saved by a player from Worldbuilder) placed them on
            // purpose: leave those alone.
            if (preset.saveBases && preset.savedSettlementsData != null && preset.savedSettlementsData.Count > 0) return;

            SurfaceLayer surface = world.grid.Surface;
            var towns = new List<Town>();
            XmlNode node = doc.SelectSingleNode("//towns");
            if (node != null)
                foreach (XmlNode li in node.SelectNodes("li"))
                {
                    var rec = RealEarth.Core.Regional.ParseTown(li.InnerText);
                    if (rec == null || rec.Tile < 0 || rec.Tile >= surface.TilesCount) continue;
                    // big cities draw more bases, but small towns still get some (10 M people: x30 a 10 k town)
                    towns.Add(new Town { tile = rec.Tile, weight = Mathf.Sqrt(Mathf.Max(rec.Pop, 10000f)), name = rec.Name, land = rec.Land });
                }

            var allTowns = towns.ToList();
            var bases = world.worldObjects.AllWorldObjects.OfType<Settlement>()
                .Where(s => s.Faction != null && !s.Faction.IsPlayer && s.Tile.Layer == surface).ToList();
            Diag.Note($"[Real Earth] {world.worldObjects.AllWorldObjects.Count} world objects, {bases.Count} faction bases to place, {towns.Count} towns; population {world.info.overallPopulation}");
            if (bases.Count == 0) return;

            // Regional factions: powers keep to the towns of their lands, raiders to their continent,
            // and each power's share of bases follows its lands' towns.
            bool regional = RegionalFactions.Pool != null;
            var landsOf = new Dictionary<Faction, HashSet<string>>();
            var continentOf = new Dictionary<Faction, string>();
            var homeOf = new Dictionary<Faction, HashSet<string>>();
            foreach (Faction f in Find.FactionManager.AllFactionsListForReading.Where(x => !x.IsPlayer))
                if (regional && RegionalFactions.TryGet(f, out string[] lands, out string continent, out _))
                {
                    if (lands.Length > 0) landsOf[f] = new HashSet<string>(lands);
                    else
                    {
                        continentOf[f] = continent;
                        string[] home = RegionalFactions.HomeOf(f);
                        if (home.Length > 0) homeOf[f] = new HashSet<string>(home);
                    }
                }
            if (landsOf.Count > 0) Rebalance(bases, landsOf, RegionalFactions.LandWeights(doc));
            string ContinentOfLand(string land) => land == null ? null : RegionalFactions.Pool?.LandById(land)?.Continent;

            // Take them all off the map first so their random-world tiles don't block real ones
            var oldTile = new Dictionary<Settlement, PlanetTile>();
            foreach (Settlement s in bases) { oldTile[s] = s.Tile; world.worldObjects.Remove(s); }

            bool rename = RealEarthSettingsMod.Settings?.realTownNames ?? false;
            var usedNames = new HashSet<string>(world.worldObjects.AllWorldObjects.OfType<Settlement>().Select(s => s.Name));
            var usedTowns = new HashSet<int>();
            int atTowns = 0, elsewhere = 0, lost = 0, renamed = 0, outside = 0;
            var perPower = new Dictionary<Faction, int>();
            Rand.PushState(GenText.StableStringHash(world.info?.seedString ?? "RealEarth") ^ 0x70A5);
            try
            {
                // The game's full check scans every world object, so run it once per town up front
                // (nothing is placed yet) and again only on the town actually drawn.
                towns = towns.Where(tw => TileFinder.IsValidTileForNewSettlement(new PlanetTile(tw.tile, surface))).ToList();
                foreach (Settlement s in bases.InRandomOrder().ToList())
                {
                    Faction f = s.Faction;
                    landsOf.TryGetValue(f, out HashSet<string> myLands);
                    continentOf.TryGetValue(f, out string myContinent);
                    homeOf.TryGetValue(f, out HashSet<string> myHome);
                    // raiders keep to their home lands' towns, then settle next to them (as powers do)
                    HashSet<string> keepTo = myLands ?? myHome;
                    bool OnContinent(Town tw) => myContinent == null || ContinentOfLand(tw.land) == myContinent;
                    bool Allowed(Town tw) => keepTo != null ? tw.land != null && keepTo.Contains(tw.land) : OnContinent(tw);
                    bool TryTown(Func<Town, bool> allowed, out Town picked)
                    {
                        picked = default;
                        var options = new List<(Town town, float w)>();
                        foreach (Town tw in towns)
                        {
                            if (usedTowns.Contains(tw.tile) || !allowed(tw)) continue;
                            float w = tw.weight * BaseWeight(f, surface, tw.tile);
                            if (w > 0f) options.Add((tw, w));
                        }
                        while (options.Count > 0)
                        {
                            var pick = options.RandomElementByWeight(o => o.w);
                            options.Remove(pick);
                            if (TileFinder.IsValidTileForNewSettlement(new PlanetTile(pick.town.tile, surface))) { picked = pick.town; return true; }
                            usedTowns.Add(pick.town.tile);   // a base placed off-town took its spot
                        }
                        return false;
                    }
                    bool found = TryTown(Allowed, out Town town);
                    if (found)
                    {
                        usedTowns.Add(town.tile);
                        s.Tile = new PlanetTile(town.tile, surface);
                        if ((rename || myLands != null) && !usedNames.Contains(town.name)) { s.Name = town.name; renamed++; }
                        atTowns++;
                    }
                    else
                    {
                        // a power with no town left settles near one of its lands' towns, else anywhere
                        PlanetTile t = PlanetTile.Invalid;
                        bool near = false;
                        if (keepTo != null)
                            foreach (Town tw in allTowns.Where(x => x.land != null && keepTo.Contains(x.land)).InRandomOrder())
                                if (TileFinder.TryFindPassableTileWithTraversalDistance(new PlanetTile(tw.tile, surface), 1, 6, out PlanetTile nt,
                                        x => TileFinder.IsValidTileForNewSettlement(x))) { t = nt; near = true; break; }
                        // a raider whose home is full takes a town elsewhere on its continent
                        if (!near && myHome != null && TryTown(OnContinent, out Town ct))
                        {
                            usedTowns.Add(ct.tile);
                            t = new PlanetTile(ct.tile, surface);
                            near = true;
                        }
                        if (!near)
                        {
                            t = TileFinder.RandomSettlementTileFor(surface, f);
                            if (keepTo != null && t.Valid) outside++;
                        }
                        if (!t.Valid) { lost++; continue; }
                        s.Tile = t;
                        elsewhere++;
                    }
                    if (keepTo != null) perPower[f] = (perPower.TryGetValue(f, out int n) ? n : 0) + 1;
                    usedNames.Add(s.Name);
                    world.worldObjects.Add(s);
                }
            }
            finally { Rand.PopState(); }

            int moved = MoveStrandedObjects(world, surface, oldTile, allTowns);
            Diag.Note($"[Real Earth] faction bases: {atTowns} at real towns, {elsewhere} elsewhere on the real land"
                + (outside > 0 ? $", {outside} of regional factions outside their lands and continent" : "")
                + (lost > 0 ? $", {lost} with no room (removed)" : "")
                + (renamed > 0 ? $", {renamed} named after their town" : "")
                + (moved > 0 ? $"; {moved} faction objects moved off the water" : "") + ".");
            foreach (Faction f in landsOf.Keys.Concat(homeOf.Keys).Where(f => !perPower.ContainsKey(f)))
                Diag.Error($"[Real Earth]   {f.Name}: no bases");
            foreach (var kv in perPower.OrderByDescending(kv => kv.Value))
                Diag.Note($"[Real Earth]   {kv.Key.Name}: {kv.Value} bases");
        }

        /// Give each regional power its share of the bases (by its lands' town weight); the bases of
        /// the other factions are not touched. Ownership moves from powers over their share to those under.
        private static void Rebalance(List<Settlement> bases, Dictionary<Faction, HashSet<string>> landsOf, Dictionary<string, int> landWeights)
        {
            var byFaction = bases.GroupBy(b => b.Faction).ToDictionary(g => g.Key, g => g.ToList());
            var current = byFaction.ToDictionary(kv => kv.Key.loadID, kv => kv.Value.Count);
            foreach (Faction f in landsOf.Keys) if (!current.ContainsKey(f.loadID)) current[f.loadID] = 0;
            var quotas = RealEarth.Core.Regional.Quotas(bases.Count, current,
                landsOf.ToDictionary(kv => kv.Key.loadID, kv => kv.Value.ToArray()), landWeights);
            var spare = new List<Settlement>();
            foreach (Faction f in landsOf.Keys)
                if (byFaction.TryGetValue(f, out var mine) && mine.Count > quotas[f.loadID])
                    spare.AddRange(mine.Skip(quotas[f.loadID]));
            foreach (Faction f in landsOf.Keys)
            {
                int have = byFaction.TryGetValue(f, out var mine) ? mine.Count : 0;
                for (; have < quotas[f.loadID] && spare.Count > 0; have++)
                {
                    Settlement s = spare[spare.Count - 1];
                    spare.RemoveAt(spare.Count - 1);
                    s.SetFaction(f);
                }
            }
        }

        /// The game's own preference for a faction's base on a tile: the biome's settlement weight
        /// times the faction's tolerance for the tile's coldest temperature.
        private static float BaseWeight(Faction f, SurfaceLayer surface, int tile)
        {
            var t = new PlanetTile(tile, surface);
            float w = surface[tile].PrimaryBiome?.settlementSelectionWeight ?? 0f;
            SimpleCurve curve = f.def.minSettlementTemperatureChanceCurve;
            if (curve != null) w *= curve.Evaluate(GenTemperature.MinTemperatureAtTile(t));
            return w;
        }

        /// Other generated world objects of the factions (traders' caravans and the like) were
        /// placed on the random world too; any now at sea or on impassable ground goes to one of
        /// its faction's bases.
        private static int MoveStrandedObjects(World world, SurfaceLayer surface, Dictionary<Settlement, PlanetTile> oldTile, List<Town> towns)
        {
            int moved = 0;
            foreach (WorldObject o in world.worldObjects.AllWorldObjects.ToList())
            {
                if (o is Settlement || o.Faction == null || o.Faction.IsPlayer || o.Tile.Layer != surface) continue;
                Tile tile = surface[o.Tile.tileId];
                if (!tile.WaterCovered && tile.hilliness != Hilliness.Impassable) continue;
                Settlement home = world.worldObjects.AllWorldObjects.OfType<Settlement>()
                    .Where(s => s.Faction == o.Faction).RandomElementWithFallback();
                if (home != null) o.Tile = home.Tile;
                else
                {
                    // a faction with no bases (VFE Medieval's travelling merchant guild): the nearest real town
                    PlanetTile from = o.Tile;
                    var near = towns.Select(t => new PlanetTile(t.tile, surface))
                        .Where(t => !surface[t.tileId].WaterCovered)
                        .OrderBy(t => Find.WorldGrid.ApproxDistanceInTiles(from, t)).Take(1).ToList();
                    if (near.Count == 0) continue;
                    o.Tile = near[0];
                }
                moved++;
            }
            return moved;
        }
    }
}
