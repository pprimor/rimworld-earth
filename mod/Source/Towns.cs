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

        public override void ExposeData()
        {
            base.ExposeData();
            Scribe_Values.Look(ref realTownNames, "realTownNames", false);
            Scribe_Values.Look(ref regionalFactions, "regionalFactions", true);
            Scribe_Values.Look(ref varyFactions, "varyFactions", true);
        }
    }

    public class RealEarthSettingsMod : Mod
    {
        public static RealEarthSettings Settings;

        public RealEarthSettingsMod(ModContentPack content) : base(content)
        {
            Settings = GetSettings<RealEarthSettings>();
            RegionalFactions.Load(content.RootDir);
        }

        public override string SettingsCategory() => "Real Earth";

        public override void DoSettingsWindowContents(Rect inRect)
        {
            var list = new Listing_Standard();
            list.Begin(inRect);
            list.CheckboxLabeled("Regional factions", ref Settings.regionalFactions,
                "Post-collapse powers descended from real peoples hold real lands (Iberian Compact, Kanto Remnant...), "
                + "their bases on their lands' towns, their people named like the peoples there. Some lands are lost. "
                + "Applies to worlds created afterwards.");
            list.CheckboxLabeled("Vary factions between worlds", ref Settings.varyFactions,
                "Each world draws which lands survive and which powers hold them (the same seed gives the same draw). "
                + "Off: every land survives, held by its own local power.");
            list.CheckboxLabeled("Name other faction bases after real towns", ref Settings.realTownNames,
                "Regional factions always name their bases after their towns. With this on, the other factions' bases "
                + "take their town's name too. Applies to worlds created afterwards.");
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

            var bases = world.worldObjects.AllWorldObjects.OfType<Settlement>()
                .Where(s => s.Faction != null && !s.Faction.IsPlayer && s.Tile.Layer == surface).ToList();
            Diag.Note($"[Real Earth] {world.worldObjects.AllWorldObjects.Count} world objects, {bases.Count} faction bases to place, {towns.Count} towns; population {world.info.overallPopulation}");
            if (bases.Count == 0) return;

            // Take them all off the map first so their random-world tiles don't block real ones
            var oldTile = new Dictionary<Settlement, PlanetTile>();
            foreach (Settlement s in bases) { oldTile[s] = s.Tile; world.worldObjects.Remove(s); }

            bool rename = RealEarthSettingsMod.Settings?.realTownNames ?? false;
            var usedNames = new HashSet<string>(world.worldObjects.AllWorldObjects.OfType<Settlement>().Select(s => s.Name));
            var usedTowns = new HashSet<int>();
            int atTowns = 0, elsewhere = 0, lost = 0, renamed = 0;
            Rand.PushState(GenText.StableStringHash(world.info?.seedString ?? "RealEarth") ^ 0x70A5);
            try
            {
                // The game's full check scans every world object, so run it once per town up front
                // (nothing is placed yet) and again only on the town actually drawn.
                towns = towns.Where(tw => TileFinder.IsValidTileForNewSettlement(new PlanetTile(tw.tile, surface))).ToList();
                foreach (Settlement s in bases.InRandomOrder().ToList())
                {
                    Faction f = s.Faction;
                    var options = new List<(Town town, float w)>();
                    foreach (Town tw in towns)
                    {
                        if (usedTowns.Contains(tw.tile)) continue;
                        float w = tw.weight * BaseWeight(f, surface, tw.tile);
                        if (w > 0f) options.Add((tw, w));
                    }
                    bool found = false; Town town = default;
                    while (options.Count > 0 && !found)
                    {
                        var pick = options.RandomElementByWeight(o => o.w);
                        options.Remove(pick);
                        if (TileFinder.IsValidTileForNewSettlement(new PlanetTile(pick.town.tile, surface))) { town = pick.town; found = true; }
                        else usedTowns.Add(pick.town.tile);   // a base placed off-town took its spot
                    }
                    if (found)
                    {
                        usedTowns.Add(town.tile);
                        s.Tile = new PlanetTile(town.tile, surface);
                        if (rename && !usedNames.Contains(town.name)) { s.Name = town.name; renamed++; }
                        atTowns++;
                    }
                    else
                    {
                        PlanetTile t = TileFinder.RandomSettlementTileFor(surface, f);
                        if (!t.Valid) { lost++; continue; }
                        s.Tile = t;
                        elsewhere++;
                    }
                    usedNames.Add(s.Name);
                    world.worldObjects.Add(s);
                }
            }
            finally { Rand.PopState(); }

            int moved = MoveStrandedObjects(world, surface, oldTile);
            Diag.Note($"[Real Earth] faction bases: {atTowns} at real towns, {elsewhere} elsewhere on the real land"
                + (lost > 0 ? $", {lost} with no room (removed)" : "")
                + (renamed > 0 ? $", {renamed} named after their town" : "")
                + (moved > 0 ? $"; {moved} faction objects moved off the water" : "") + ".");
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
        private static int MoveStrandedObjects(World world, SurfaceLayer surface, Dictionary<Settlement, PlanetTile> oldTile)
        {
            int moved = 0;
            foreach (WorldObject o in world.worldObjects.AllWorldObjects.ToList())
            {
                if (o is Settlement || o.Faction == null || o.Faction.IsPlayer || o.Tile.Layer != surface) continue;
                Tile tile = surface[o.Tile.tileId];
                if (!tile.WaterCovered && tile.hilliness != Hilliness.Impassable) continue;
                Settlement home = world.worldObjects.AllWorldObjects.OfType<Settlement>()
                    .Where(s => s.Faction == o.Faction).RandomElementWithFallback();
                if (home == null) continue;
                o.Tile = home.Tile;
                moved++;
            }
            return moved;
        }
    }
}
