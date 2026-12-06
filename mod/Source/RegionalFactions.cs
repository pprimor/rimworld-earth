using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Xml;
using HarmonyLib;
using RealEarth.Core;
using RimWorld;
using RimWorld.Planet;
using UnityEngine;
using Verse;
using Worldbuilder;

namespace RealEarth
{
    /// Regional factions in the game: swaps the faction list before a Real Earth world is generated,
    /// then names the generated factions, records their lands and renames their people.
    /// The decisions themselves (draw, matching, names) are in RegionalCore.cs.
    internal static class RegionalFactions
    {
        public static FactionPool Pool;
        public static readonly Dictionary<string, NameList> Names = new Dictionary<string, NameList>();
        /// The draw for the world being generated, from GenerateWorld until Assign.
        public static List<Slot> PendingSlots;
        public static string PendingSeed;

        public static bool Enabled => Pool != null && (RealEarthSettingsMod.Settings?.regionalFactions ?? true);

        public static void Load(string rootDir)
        {
            string dir = Path.Combine(rootDir, "Factions");
            string file = Path.Combine(dir, "Factions.xml");
            if (!File.Exists(file)) { Log.Warning("[Real Earth] no Factions/Factions.xml: regional factions off"); return; }
            try
            {
                Pool = FactionPool.Parse(WorldComponent_RealEarthClimate.LoadXml(file));
                string names = Path.Combine(dir, "Names");
                if (Directory.Exists(names))
                    foreach (string f in Directory.GetFiles(names, "*.xml"))
                    {
                        NameList list = NameList.Parse(WorldComponent_RealEarthClimate.LoadXml(f));
                        Names[list.Id] = list;
                    }
            }
            catch (Exception e) { Pool = null; Log.Error("[Real Earth] could not read the regional factions: " + e); }
        }

        public static bool IsRealEarthPreset(WorldPreset preset)
        {
            string terrain = preset?.TerrainDataFilePath;
            if (string.IsNullOrEmpty(terrain)) return false;
            return File.Exists(Path.Combine(Path.GetDirectoryName(terrain), Patch_RestoreWorld.ClimateFile));
        }

        /// Loaded, and a faction the game shows and gives bases to (VFE's merchant guild is neither).
        public static bool Usable(string defName)
        {
            FactionDef def = DefDatabase<FactionDef>.GetNamedSilentFail(defName);
            return def != null && !def.hidden && !def.isPlayer && def.settlementGenerationWeight > 0f;
        }

        public static bool OneOfAKind(string defName)
        {
            if (defName.StartsWith("VFEC_")) return true;
            FactionDef def = DefDatabase<FactionDef>.GetNamedSilentFail(defName);
            return def != null && (def.maxCountAtGameStart == 1 || def.maxConfigurableAtWorldCreation == 1);
        }

        /// Each land's summed town weight (the weight bases are placed by), from the preset's towns.
        public static Dictionary<string, int> LandWeights(XmlDocument climate)
        {
            var w = new Dictionary<string, double>();
            XmlNode node = climate?.SelectSingleNode("//towns");
            if (node != null)
                foreach (XmlNode li in node.SelectNodes("li"))
                {
                    TownRecord t = Regional.ParseTown(li.InnerText);
                    if (t?.Land == null) continue;
                    w[t.Land] = (w.TryGetValue(t.Land, out double v) ? v : 0) + Math.Sqrt(Math.Max(t.Pop, 10000f));
                }
            return w.ToDictionary(kv => kv.Key, kv => (int)Math.Round(kv.Value));
        }

        /// After the game generated the factions: match them to the drawn slots, name them, record
        /// them with the world and rename their existing people.
        public static void Assign(World world, XmlDocument climate)
        {
            List<Slot> slots = PendingSlots;
            string seed = PendingSeed ?? world.info?.seedString ?? "";
            PendingSlots = null; PendingSeed = null;
            if (slots == null || Pool == null) return;
            var comp = WorldComponent_RealEarthClimate.Current;
            if (comp == null) return;

            var factions = Find.FactionManager.AllFactionsListForReading.Where(f => !f.IsPlayer && !f.def.hidden).ToList();
            var match = Regional.MatchSlots(slots, factions.Select(f => (f.loadID, f.def.defName)).ToList());
            var weights = LandWeights(climate);
            comp.factionSlot.Clear();
            foreach (Faction f in factions)
            {
                if (!match.TryGetValue(f.loadID, out Slot s)) continue;
                f.Name = s.Name;
                var mix = Regional.PeopleMix(s, Pool, weights);
                comp.factionSlot[f.loadID] = Encode(s, mix);
                var rng = new System.Random((int)Regional.StableHash(seed + f.loadID));
                foreach (Pawn p in Find.WorldPawns.AllPawnsAliveOrDead.Where(p => p.Faction == f).Concat(f.leader != null ? new[] { f.leader } : new Pawn[0]).Distinct())
                    Rename(p, mix, rng);
                Diag.Note($"[Real Earth] {(s.Lands.Length > 0 ? string.Join("+", s.Lands) : s.Continent + " raiders")}: {s.Name} ({s.Def}{(s.UsedFallback ? ", fallback" : "")})");
            }
            int unmatched = slots.Count - match.Count;
            if (unmatched > 0) Diag.Error($"[Real Earth] {unmatched} drawn factions were not generated by the game");
            var held = new HashSet<string>(match.Values.SelectMany(s => s.Lands));   // as generated, not as drawn
            Diag.Note("[Real Earth] lost lands: " + string.Join(" ", Pool.Lands.Where(l => !held.Contains(l.Id)).Select(l => l.Id)));
        }

        private static void Rename(Pawn p, IReadOnlyDictionary<string, double> mix, System.Random rng)
        {
            if (p?.RaceProps == null || !p.RaceProps.Humanlike || !(p.Name is NameTriple)) return;
            var name = Regional.PickName(mix, Names, p.gender == Gender.Female, rng);
            if (name != null) p.Name = new NameTriple(name.Value.first, name.Value.first, name.Value.last);
        }

        // "power|lands+...|people:w,..." or "raider|continent||home+..."
        private static string Encode(Slot s, IReadOnlyDictionary<string, double> mix) =>
            (s.Lands.Length > 0 ? "power|" + string.Join("+", s.Lands) : "raider|" + s.Continent) + "|"
            + string.Join(",", mix.Select(kv => kv.Key + ":" + kv.Value.ToString("0.####", System.Globalization.CultureInfo.InvariantCulture)))
            + (s.Home.Length > 0 ? "|" + string.Join("+", s.Home) : "");

        /// The faction's lands (empty for raiders and factions that are not regional) and people mix.
        public static bool TryGet(Faction f, out string[] lands, out string continent, out Dictionary<string, double> mix)
        {
            lands = null; continent = null; mix = null;
            var comp = WorldComponent_RealEarthClimate.Current;
            if (f == null || comp == null || !comp.factionSlot.TryGetValue(f.loadID, out string code)) return false;
            string[] parts = code.Split('|');
            if (parts.Length < 3) return false;
            bool power = parts[0] == "power";
            lands = power ? parts[1].Split('+') : new string[0];
            continent = power ? Pool?.LandById(lands[0])?.Continent : parts[1];
            mix = new Dictionary<string, double>();
            foreach (string kv in parts[2].Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string[] p = kv.Split(':');
                if (p.Length == 2 && double.TryParse(p[1], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out double w)) mix[p[0]] = w;
            }
            return true;
        }

        /// A raider's home lands, where its bases go first; empty for everyone else.
        public static string[] HomeOf(Faction f)
        {
            var comp = WorldComponent_RealEarthClimate.Current;
            if (f == null || comp == null || !comp.factionSlot.TryGetValue(f.loadID, out string code)) return new string[0];
            string[] parts = code.Split('|');
            return parts.Length > 3 ? parts[3].Split(new[] { '+' }, StringSplitOptions.RemoveEmptyEntries) : new string[0];
        }

        public static void NameNewPawn(Pawn pawn, Faction faction)
        {
            if (!TryGet(faction, out _, out _, out var mix) || mix.Count == 0) return;
            Rename(pawn, mix, new System.Random(Rand.Int));
        }
    }

    /// Before a Real Earth world is generated: draw its factions and hand the game that list.
    [HarmonyPatch(typeof(WorldGenerator), nameof(WorldGenerator.GenerateWorld))]
    public static class Patch_RegionalFactionList
    {
        public static void Prefix(string __1, ref List<FactionDef> __6)
        {
            RegionalFactions.PendingSlots = null;
            try
            {
                if (!RegionalFactions.Enabled || !RegionalFactions.IsRealEarthPreset(WorldPresetManager.CurrentlyLoadedPreset) || __6 == null) return;
                bool vary = RealEarthSettingsMod.Settings?.varyFactions ?? true;
                var slots = Regional.Draw(RegionalFactions.Pool, __1 ?? "", vary,
                    RegionalFactions.Usable, RegionalFactions.OneOfAKind);
                var names = Regional.BuildFactionList(__6.Select(d => d.defName).ToList(), slots, RegionalFactions.Pool.AllDefs());
                __6 = names.Select(n => DefDatabase<FactionDef>.GetNamedSilentFail(n)).Where(d => d != null).ToList();
                RegionalFactions.PendingSlots = slots;
                RegionalFactions.PendingSeed = __1;
            }
            catch (Exception e) { Log.Error("[Real Earth] regional factions: could not build the faction list: " + e); }
        }
    }

    /// People generated for a regional faction take names from its peoples.
    [HarmonyPatch(typeof(PawnBioAndNameGenerator), nameof(PawnBioAndNameGenerator.GiveAppropriateBioAndNameTo))]
    public static class Patch_RegionalPawnNames
    {
        public static void Postfix(Pawn pawn, PawnGenerationRequest request)
        {
            try { RegionalFactions.NameNewPawn(pawn, request.Faction ?? pawn?.Faction); }
            catch (Exception e) { Log.ErrorOnce("[Real Earth] regional names: " + e, 0x5E61A1); }
        }
    }
}
