using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Xml;
using HarmonyLib;
using RealEarth.Core;
using RimWorld;
using RimWorld.Planet;
using UnityEngine;
using Verse;

namespace RealEarth
{
    /// Wild animals keep to their real continents on a Real Earth world (Fauna/AnimalRanges.xml).
    /// A tile's continent is that of its nearest real town; the towns come from the mod's own preset,
    /// which shares its tile grid with every Real Earth world, so older saves get ranges too.
    internal static class RealEarthFauna
    {
        public static FaunaRanges Ranges;
        private static string presetClimate;
        private static List<(Vector3 pos, string land)> towns;
        private static readonly Dictionary<int, string> continentCache = new Dictionary<int, string>();
        private static World cachedFor;

        public static void Load(string rootDir)
        {
            string file = Path.Combine(rootDir, "Fauna", "AnimalRanges.xml");
            presetClimate = Path.Combine(rootDir, "Worldbuilder", "Real Earth", Patch_RestoreWorld.ClimateFile);
            if (!File.Exists(file)) return;
            try { Ranges = FaunaRanges.Parse(WorldComponent_RealEarthClimate.LoadXml(file)); }
            catch (Exception e) { Ranges = null; Log.Error("[Real Earth] could not read the animal ranges: " + e); }
        }

        private static bool Active =>
            Ranges != null && RegionalFactions.Pool != null && Find.World != null
            && (WorldComponent_RealEarthClimate.Current?.Active ?? false);

        /// The continent of a surface tile, or null when unknown (not Real Earth, another layer, no data).
        public static string ContinentOf(PlanetTile tile)
        {
            if (!Active || !tile.Valid || tile.Layer != Find.WorldGrid.Surface) return null;
            if (cachedFor != Find.World) { continentCache.Clear(); cachedFor = Find.World; }
            if (continentCache.TryGetValue(tile.tileId, out string c)) return c;
            if (towns == null) LoadTowns();
            string land = null;
            if (towns.Count > 0)
            {
                Vector3 p = Find.WorldGrid.GetTileCenter(tile);
                float best = float.MaxValue;
                foreach (var t in towns)
                {
                    float d = (t.pos - p).sqrMagnitude;
                    if (d < best) { best = d; land = t.land; }
                }
            }
            c = FaunaRanges.ContinentFor(land == null ? null : RegionalFactions.Pool.LandById(land)?.Continent,
                Find.WorldGrid.LongLatOf(tile).y);
            continentCache[tile.tileId] = c;
            Log.Message($"[Real Earth] animal ranges: tile {tile.tileId} is in {c ?? "an unknown continent"}, nearest town's land {land ?? "none"}");
            return c;
        }

        private static void LoadTowns()
        {
            towns = new List<(Vector3, string)>();
            try
            {
                if (!File.Exists(presetClimate)) return;
                SurfaceLayer surface = Find.WorldGrid.Surface;
                XmlNode node = WorldComponent_RealEarthClimate.LoadXml(presetClimate).SelectSingleNode("//towns");
                if (node == null) return;
                foreach (XmlNode li in node.SelectNodes("li"))
                {
                    TownRecord t = Regional.ParseTown(li.InnerText);
                    if (t?.Land == null || t.Tile < 0 || t.Tile >= surface.TilesCount) continue;
                    towns.Add((Find.WorldGrid.GetTileCenter(new PlanetTile(t.Tile, surface)), t.Land));
                }
            }
            catch (Exception e) { towns.Clear(); Log.Error("[Real Earth] could not read the towns for animal ranges: " + e); }
        }

        public static bool AnimalsOn => RealEarthSettingsMod.Settings?.nativeAnimals ?? true;

        public static bool Allowed(PawnKindDef kind, PlanetTile tile)
        {
            if (kind?.race == null || !AnimalsOn) return true;
            string continent = ContinentOf(tile);
            if (continent == null) return true;
            return Ranges.Allowed(kind.race.defName, continent, Find.WorldGrid.LongLatOf(tile).y);
        }

        // The tile an animal is being chosen for, while inside one of the patched pickers.
        [ThreadStatic] public static PlanetTile? Context;
    }

    // Each picker below sets the tile it chooses for; the biome's animal list and weights then drop
    // animals from other continents while it runs.
    public static class FaunaContext
    {
        public static void Set(PlanetTile tile, out PlanetTile? state) { state = RealEarthFauna.Context; RealEarthFauna.Context = tile; }
        public static void Restore(PlanetTile? state) => RealEarthFauna.Context = state;
    }

    [HarmonyPatch(typeof(WildAnimalSpawner), nameof(WildAnimalSpawner.SpawnRandomWildAnimalAt))]
    public static class Patch_Fauna_Spawn
    {
        public static void Prefix(Map ___map, out PlanetTile? __state) => FaunaContext.Set(___map?.Tile ?? PlanetTile.Invalid, out __state);
        public static void Finalizer(PlanetTile? __state) => FaunaContext.Restore(__state);
    }

    [HarmonyPatch(typeof(WildAnimalSpawner), "CommonalityOfAnimalNow")]
    public static class Patch_Fauna_CommonalityNow
    {
        public static void Postfix(PawnKindDef def, Map ___map, ref float __result)
        {
            if (__result > 0f && ___map != null && !RealEarthFauna.Allowed(def, ___map.Tile)) __result = 0f;
        }
    }

    [HarmonyPatch(typeof(IncidentWorker_HerdMigration), "TryFindAnimalKind")]
    public static class Patch_Fauna_Herd
    {
        public static void Prefix(Map map, out PlanetTile? __state) => FaunaContext.Set(map?.Tile ?? PlanetTile.Invalid, out __state);
        public static void Finalizer(PlanetTile? __state) => FaunaContext.Restore(__state);
    }

    [HarmonyPatch]
    public static class Patch_Fauna_Aggressive
    {
        static IEnumerable<MethodBase> TargetMethods() =>
            typeof(AggressiveAnimalIncidentUtility).GetMethods(BindingFlags.Public | BindingFlags.Static)
                .Where(m => m.Name == nameof(AggressiveAnimalIncidentUtility.TryFindAggressiveAnimalKind));

        public static void Prefix(object[] __args, out PlanetTile? __state)
        {
            PlanetTile tile = __args[1] is Map map ? map.Tile : __args[1] is PlanetTile t ? t : PlanetTile.Invalid;
            FaunaContext.Set(tile, out __state);
        }
        public static void Finalizer(PlanetTile? __state) => FaunaContext.Restore(__state);
    }

    [HarmonyPatch(typeof(BiomeDef), nameof(BiomeDef.CommonalityOfAnimal))]
    public static class Patch_Fauna_BiomeCommonality
    {
        public static void Postfix(PawnKindDef animalDef, ref float __result)
        {
            PlanetTile? tile = RealEarthFauna.Context;
            if (__result > 0f && tile.HasValue && !RealEarthFauna.Allowed(animalDef, tile.Value)) __result = 0f;
        }
    }

    [HarmonyPatch(typeof(BiomeDef), nameof(BiomeDef.AllWildAnimals), MethodType.Getter)]
    public static class Patch_Fauna_BiomeAnimals
    {
        public static void Postfix(ref IEnumerable<PawnKindDef> __result)
        {
            PlanetTile? tile = RealEarthFauna.Context;
            if (!tile.HasValue || !tile.Value.Valid || !RealEarthFauna.AnimalsOn || RealEarthFauna.ContinentOf(tile.Value) == null) return;
            PlanetTile t = tile.Value;
            __result = __result.Where(k => RealEarthFauna.Allowed(k, t)).ToList();
        }
    }
}
