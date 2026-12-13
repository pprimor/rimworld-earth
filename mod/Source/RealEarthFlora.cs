using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using HarmonyLib;
using RealEarth.Core;
using RimWorld;
using Verse;

namespace RealEarth
{
    /// Wild plants keep to their real continents on a Real Earth world (Flora/PlantRanges.xml): no
    /// clivia in the Amazon, no cecropia in the Congo. Same continents as the animal ranges.
    internal static class RealEarthFlora
    {
        public static FaunaRanges Ranges;

        public static void Load(string rootDir)
        {
            string file = Path.Combine(rootDir, "Flora", "PlantRanges.xml");
            if (!File.Exists(file)) return;
            try { Ranges = FaunaRanges.Parse(WorldComponent_RealEarthClimate.LoadXml(file), "plant", "def"); }
            catch (Exception e) { Ranges = null; Log.Error("[Real Earth] could not read the plant ranges: " + e); }
        }

        // Each cache dictionary is filtered once; the game makes a new one when it rebuilds the cache.
        private static readonly ConditionalWeakTable<Dictionary<ThingDef, float>, object> filtered =
            new ConditionalWeakTable<Dictionary<ThingDef, float>, object>();

        public static void Filter(Map map, Dictionary<ThingDef, float> commonalities)
        {
            if (Ranges == null || map == null || commonalities == null) return;
            if (!(RealEarthSettingsMod.Settings?.nativePlants ?? true)) return;
            if (filtered.TryGetValue(commonalities, out _)) return;
            filtered.Add(commonalities, null);

            string continent = RealEarthFauna.ContinentOf(map.Tile);
            if (continent == null) return;
            float lat = Find.WorldGrid.LongLatOf(map.Tile).y;

            var banned = commonalities.Where(kv => kv.Value > 0f && !Ranges.Allowed(kv.Key.defName, continent, lat))
                .Select(kv => kv.Key).ToList();
            if (banned.Count == 0) return;

            // Never leave a map without trees: if every tree would go, the biome keeps its own.
            bool keepTrees = commonalities.Any(kv => kv.Value > 0f && kv.Key.plant?.IsTree == true)
                && !commonalities.Any(kv => kv.Value > 0f && kv.Key.plant?.IsTree == true && !banned.Contains(kv.Key));
            if (keepTrees) banned.RemoveAll(d => d.plant?.IsTree == true);

            foreach (ThingDef d in banned) commonalities[d] = 0f;
            Log.Message($"[Real Earth] plant ranges: map at tile {map.Tile} ({continent}) drops "
                + string.Join(", ", banned.Select(d => d.defName))
                + (keepTrees ? "; keeps its biome's trees, none of them is native here" : ""));
        }
    }

    // Every wild plant pick (map generation, regrowth, the cluster and choice weights) reads the
    // commonality cache this builds.
    [HarmonyPatch(typeof(WildPlantSpawner), "CachePlantCommonalitiesIfShould")]
    public static class Patch_Flora_Commonalities
    {
        public static void Postfix(Map ___map, Dictionary<ThingDef, float> ___cachedPlantCommonalities) =>
            RealEarthFlora.Filter(___map, ___cachedPlantCommonalities);
    }
}
