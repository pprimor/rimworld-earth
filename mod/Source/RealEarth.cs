using System;
using System.IO;
using System.Xml;
using HarmonyLib;
using RimWorld;
using RimWorld.Planet;
using UnityEngine;
using Verse;
using Worldbuilder;

namespace RealEarth
{
    [StaticConstructorOnStartup]
    public static class RealEarthMod
    {
        static RealEarthMod()
        {
            new Harmony("primor.realearth").PatchAll(typeof(RealEarthMod).Assembly);
            // Vanilla breaks every map label wider than 150 UI pixels onto two lines
            // (WorldFeatures.TextWrapThreshold, a dev tweak value), whatever the label's size on
            // the globe: "Hawaiian / Islands" along its chain. Labels break only where their name
            // says so instead (see Patch_LabelLineBreaks).
            var wrap = AccessTools.Field(typeof(WorldFeatures), "TextWrapThreshold");
            if (wrap != null) wrap.SetValue(null, Patch_LabelLineBreaks.Threshold);
            else Log.Warning("[Real Earth] WorldFeatures.TextWrapThreshold not found; map labels may wrap");
        }
    }

    /// Real Earth's own report of the last world it set up, also in <SaveData>/RealEarth.log
    /// (1.7 keeps no log file of its own), so a problem can be read back without dev mode.
    internal static class Diag
    {
        private static string Path => System.IO.Path.Combine(GenFilePaths.SaveDataFolderPath, "RealEarth.log");

        public static void Start()
        {
            try { File.WriteAllText(Path, $"Real Earth {DateTime.Now:yyyy-MM-dd HH:mm:ss}\n"); } catch { }
        }

        public static void Note(string msg)
        {
            Log.Message(msg);
            try { File.AppendAllText(Path, msg + "\n"); } catch { }
        }

        public static void Error(string msg)
        {
            Log.Error(msg);
            try { File.AppendAllText(Path, "ERROR " + msg + "\n"); } catch { }
        }
    }

    /// Map labels break where their name has a line break: saved as \n in the world file (the
    /// game turns it into a break on load), or typed as \n into Worldbuilder's name field (shown
    /// as a break right away). Only map labels are wrapped at Threshold, so other text is untouched.
    [HarmonyPatch(typeof(GenText), nameof(GenText.WordWrapAt))]
    public static class Patch_LabelLineBreaks
    {
        public const float Threshold = 100000f;

        static bool Prefix(string text, float length, ref string __result)
        {
            if (length != Threshold) return true;
            __result = text?.Replace("\\n", "\n");
            return false;
        }
    }

    /// Per-tile real climate ranges, saved with the game. Empty on worlds that are not Real Earth.
    public class WorldComponent_RealEarthClimate : WorldComponent
    {
        public const ushort NoData = 0xFFFF;
        public static WorldComponent_RealEarthClimate Current;

        private byte[] seasonalRaw, dailyRaw;   // ushort per tile, value*100, NoData = vanilla
        private ushort[] seasonal, daily;
        // Stone types (GLiM lithology): 3 bytes per tile, indices into stoneNames, 0xFF = none
        private byte[] stonesRaw;
        private System.Collections.Generic.List<string> stoneNames;
        private ThingDef[] stoneDefs;           // resolved stoneNames; null where the def is not loaded
        private readonly System.Collections.Generic.Dictionary<int, System.Collections.Generic.List<ThingDef>> stoneCache =
            new System.Collections.Generic.Dictionary<int, System.Collections.Generic.List<ThingDef>>();

        public WorldComponent_RealEarthClimate(World world) : base(world) { Current = this; }

        public bool Active => seasonal != null;

        /// River-mouth tiles of real deltas, from the preset; used once at world creation.
        public int[] DeltaTiles;

        /// Tiles given a biome from another mod at world creation (for the summary log line).
        public static int ModBiomeTiles;

        /// Salt-pan tiles (land in the preset), from the preset; used once at world creation.
        public int[] DryLakeTiles;

        private static int[] TileList(XmlDocument doc, string xpath, int n)
        {
            XmlNode node = doc.SelectSingleNode(xpath);
            if (node == null) return null;
            var list = new System.Collections.Generic.List<int>();
            foreach (string w in node.InnerText.Split(new[] { ' ', '\n', '\t', '\r' }, StringSplitOptions.RemoveEmptyEntries))
                if (int.TryParse(w, out int t) && t >= 0 && t < n) list.Add(t);
            return list.ToArray();
        }

        /// Regional factions of this world: faction loadID -> "power|lands|peoples" or "raider|continent|".
        public System.Collections.Generic.Dictionary<int, string> factionSlot = new System.Collections.Generic.Dictionary<int, string>();

        public override void ExposeData()
        {
            base.ExposeData();
            Scribe_Collections.Look(ref factionSlot, "realEarthFactionSlot", LookMode.Value, LookMode.Value);
            if (factionSlot == null) factionSlot = new System.Collections.Generic.Dictionary<int, string>();
            DataExposeUtility.LookByteArray(ref seasonalRaw, "realEarthSeasonal");
            DataExposeUtility.LookByteArray(ref dailyRaw, "realEarthDaily");
            DataExposeUtility.LookByteArray(ref stonesRaw, "realEarthStones");
            Scribe_Collections.Look(ref stoneNames, "realEarthStoneNames", LookMode.Value);
            if (Scribe.mode == LoadSaveMode.PostLoadInit) Decode();
        }

        public override void FinalizeInit(bool fromLoad)
        {
            base.FinalizeInit(fromLoad);
            Current = this;
            TileDump.TryDump();
        }

        /// A preset can come from anyone: no DTDs or external entities.
        public static XmlDocument LoadXml(string path)
        {
            var doc = new XmlDocument { XmlResolver = null };
            var settings = new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null };
            using (XmlReader reader = XmlReader.Create(path, settings)) doc.Load(reader);
            return doc;
        }

        public void LoadFrom(string climateXmlPath, SurfaceLayer surface)
        {
            var doc = LoadXml(climateXmlPath);
            int n = int.Parse(doc.SelectSingleNode("//tilesCount").InnerText);
            if (n != surface.TilesCount)
            {
                Log.Error($"[Real Earth] climate data is for {n} tiles but this world has {surface.TilesCount}; using vanilla temperatures.");
                return;
            }
            seasonalRaw = Inflate(doc.SelectSingleNode("//seasonalAmplitudeDeflate").InnerText, n * 2);
            dailyRaw = Inflate(doc.SelectSingleNode("//dailyAmplitudeDeflate").InnerText, n * 2);
            if (seasonalRaw.Length != n * 2 || dailyRaw.Length != n * 2)
            {
                Log.Error("[Real Earth] climate data has the wrong size; using vanilla temperatures.");
                seasonalRaw = dailyRaw = null; return;
            }
            XmlNode stonesNode = doc.SelectSingleNode("//stonesDeflate");
            if (stonesNode != null)
            {
                stonesRaw = Inflate(stonesNode.InnerText, n * 3);
                stoneNames = new System.Collections.Generic.List<string>();
                foreach (XmlNode li in doc.SelectNodes("//stoneNames/li")) stoneNames.Add(li.InnerText);
                if (stonesRaw.Length != n * 3 || stoneNames.Count == 0 || stoneNames.Count > 64)
                {
                    Log.Error("[Real Earth] stone data has the wrong size; using vanilla stone types.");
                    stonesRaw = null; stoneNames = null;
                }
            }
            ModBiomeTiles = 0;
            ApplyModBiomes(doc, surface, n);
            DeltaTiles = TileList(doc, "//deltaTiles", n);
            DryLakeTiles = TileList(doc, "//dryLakeTiles", n);
            Decode();
        }

        /// The preset holds core biomes only. Where a richer pick needs a biome mod (Realistic
        /// Planets' savanna, steppe, permafrost...; Medieval Overhaul's dark forest), switch the
        /// tile to it if that mod is loaded. The biome is then saved with the world as usual.
        private static void ApplyModBiomes(XmlDocument doc, SurfaceLayer surface, int n)
        {
            XmlNode node = doc.SelectSingleNode("//biomesDeflate");
            if (node == null) return;
            var names = new System.Collections.Generic.List<string>();
            foreach (XmlNode li in doc.SelectNodes("//biomeNames/li")) names.Add(li.InnerText);
            byte[] raw = Inflate(node.InnerText, n);
            if (raw.Length != n || names.Count == 0 || names.Count > 254)
            {
                Log.Error("[Real Earth] biome data has the wrong size; keeping the core biomes.");
                return;
            }
            var defs = new BiomeDef[names.Count];
            for (int i = 0; i < names.Count; i++) defs[i] = DefDatabase<BiomeDef>.GetNamedSilentFail(names[i]);
            var applied = new int[names.Count];
            for (int t = 0; t < n; t++)
            {
                int i = raw[t];
                if (i >= names.Count || defs[i] == null) continue;
                Tile tile = surface[t];
                if (tile == null) continue;   // the builder indexes land tiles only
                tile.PrimaryBiome = defs[i];
                applied[i]++;
            }
            int total = 0;
            for (int i = 0; i < names.Count; i++) total += applied[i];
            ModBiomeTiles = total;
            var parts = new System.Collections.Generic.List<string>();
            for (int i = 0; i < names.Count; i++) parts.Add(names[i] + (defs[i] == null ? " (not loaded)" : "=" + applied[i]));
            Diag.Note("[Real Earth] mod biomes: " + string.Join(", ", parts));
        }

        /// Raw-deflate decode, refusing to expand past maxBytes (a crafted file could otherwise
        /// inflate to gigabytes).
        private static byte[] Inflate(string b64, int maxBytes)
        {
            byte[] packed = Convert.FromBase64String(b64.RemoveLineBreaks());
            using (var input = new MemoryStream(packed))
            using (var deflate = new System.IO.Compression.DeflateStream(input, System.IO.Compression.CompressionMode.Decompress))
            using (var output = new MemoryStream())
            {
                var buf = new byte[81920];
                int read;
                while ((read = deflate.Read(buf, 0, buf.Length)) > 0)
                {
                    if (output.Length + read > maxBytes) throw new InvalidDataException("compressed layer is larger than the world");
                    output.Write(buf, 0, read);
                }
                return output.ToArray();
            }
        }

        private void Decode()
        {
            if (seasonalRaw == null || dailyRaw == null) return;
            seasonal = DataSerializeUtility.DeserializeUshort(seasonalRaw);
            daily = DataSerializeUtility.DeserializeUshort(dailyRaw);
            stoneDefs = null; stoneCache.Clear();
        }

        /// Real stone types for a surface tile, or false to keep the game's own pick. Stones whose
        /// def is not loaded (clay without Medieval Overhaul) are dropped; a tile left with fewer
        /// than two is topped up from the game's pick.
        public bool TryGetStones(PlanetTile tile, System.Collections.Generic.IEnumerable<ThingDef> vanilla, out System.Collections.Generic.List<ThingDef> rocks)
        {
            rocks = null;
            if (stonesRaw == null || stoneNames == null || !tile.Valid || tile.Layer != Find.WorldGrid.Surface) return false;
            int id = tile.tileId;
            if (id < 0 || id * 3 + 2 >= stonesRaw.Length) return false;
            if (stoneCache.TryGetValue(id, out rocks)) return rocks != null;
            if (stoneDefs == null)
            {
                stoneDefs = new ThingDef[stoneNames.Count];
                for (int i = 0; i < stoneNames.Count; i++)
                {
                    ThingDef d = DefDatabase<ThingDef>.GetNamedSilentFail(stoneNames[i]);
                    stoneDefs[i] = d != null && d.IsNonResourceNaturalRock ? d : null;
                }
            }
            var list = new System.Collections.Generic.List<ThingDef>(3);
            for (int k = 0; k < 3; k++)
            {
                int ix = stonesRaw[id * 3 + k];
                if (ix == 0xFF || ix >= stoneDefs.Length || stoneDefs[ix] == null || list.Contains(stoneDefs[ix])) continue;
                list.Add(stoneDefs[ix]);
            }
            if (list.Count == 0) { stoneCache[id] = null; return false; }
            if (list.Count < 2 && vanilla != null)
                foreach (ThingDef d in vanilla) { if (list.Count >= 2) break; if (!list.Contains(d)) list.Add(d); }
            stoneCache[id] = list; rocks = list;
            return true;
        }

        public bool TryGet(PlanetTile tile, bool wantSeasonal, out float value)
        {
            value = 0f;
            if (seasonal == null || !tile.Valid || tile.Layer != Find.WorldGrid.Surface) return false;
            ushort[] arr = wantSeasonal ? seasonal : daily;
            if (tile.tileId >= arr.Length) return false;
            ushort v = arr[tile.tileId];
            if (v == NoData) return false;
            value = v / 100f;
            return true;
        }
    }

    /// After Worldbuilder restores a preset's terrain: if the preset is a Real Earth one,
    /// load its climate ranges and run the game's own tile-feature (mutator) assignment,
    /// which Worldbuilder skips. That gives coasts, caves, mountains, river features and
    /// Geological Landforms features from the real terrain.
    [HarmonyPatch]
    public static class Patch_RestoreWorld
    {
        public const string ClimateFile = "RealEarthClimate.xml";

        private static System.Reflection.MethodBase target;

        // Worldbuilder's own method: if an update renames it, say so instead of failing silently
        public static bool Prepare()
        {
            target ??= AccessTools.Method(AccessTools.TypeByName("Worldbuilder.World_FinalizeInit_Patch"), "RestoreWorld");
            if (target == null)
                Log.Error("[Real Earth] this Worldbuilder version has no World_FinalizeInit_Patch.RestoreWorld; "
                    + "Real Earth worlds will load without their climate, labels and tile features. Please report it.");
            return target != null;
        }

        public static System.Reflection.MethodBase TargetMethod() => target;

        // RestoreWorld is static but its first parameter is literally named "__instance", which
        // Harmony reserves (null for static methods). Take the arguments by position instead.
        public static void Postfix(World __0, WorldPreset __1)
        {
            World __instance = __0; WorldPreset preset = __1;
            string step = "locate climate file";
            try
            {
                string terrainPath = preset?.TerrainDataFilePath;
                string dir = string.IsNullOrEmpty(terrainPath) ? null : Path.GetDirectoryName(terrainPath);
                if (dir == null) return;
                string climate = Path.Combine(dir, ClimateFile);
                if (!File.Exists(climate)) return;
                Diag.Start();

                // Look the component up directly: GetComponent<T> is rewritten by Performance
                // Optimizer and is not safe this early in world creation.
                step = "find climate component";
                WorldComponent_RealEarthClimate comp = null;
                foreach (WorldComponent c in __instance.components)
                    if (c is WorldComponent_RealEarthClimate rc) { comp = rc; break; }
                if (comp == null)
                {
                    comp = new WorldComponent_RealEarthClimate(__instance);
                    __instance.components.Add(comp);
                }
                WorldComponent_RealEarthClimate.Current = comp;

                step = "load climate ranges";
                comp.LoadFrom(climate, __instance.grid.Surface);

                SurfaceLayer surface = __instance.grid.Surface;

                // Map labels (oceans, seas, deserts, ranges...) come with the preset, each with its
                // drawCenter at the real label point. Worldbuilder re-centres any feature whose
                // layer is null on its lowest-numbered tile (a corner of the Sahara), so claim them
                // for the surface layer first. Then move the ID counter past ours so features the
                // game makes later never reuse an ID.
                step = "place map labels";
                int maxFeatureId = 0, labels = 0;
                foreach (WorldFeature f in __instance.features.features)
                {
                    if (f.drawCenter != Vector3.zero) { f.layer = surface; labels++; }
                    maxFeatureId = Math.Max(maxFeatureId, f.uniqueID);
                }
                var idField = AccessTools.Field(typeof(UniqueIDsManager), "nextWorldFeatureID");
                UniqueIDsManager ids = Current.Game?.uniqueIDsManager;
                if (idField != null && ids != null && (int)idField.GetValue(ids) <= maxFeatureId)
                    idField.SetValue(ids, maxFeatureId + 1);
                __instance.features.textsCreated = false;
                // Rimworld Exploration keeps one "learned" flag per feature, sized for the random
                // world's features; pad it so our labels don't index past its end (they then
                // appear as their tiles are explored, as that mod intends).
                foreach (WorldComponent c in __instance.components)
                {
                    if (c.GetType().FullName != "RimworldExploration.WorldFeatureManager") continue;
                    var lf = AccessTools.Field(c.GetType(), "learnedFeatures");
                    if (lf?.GetValue(c) is System.Collections.Generic.List<bool> learned)
                        while (learned.Count < __instance.features.features.Count) learned.Add(false);
                }


                step = "add tile features";
                // Geological Landforms caches per-tile info and mutators; it was filled from the
                // random world before Worldbuilder swapped the terrain in. Refresh it before and after.
                Compat.InvalidateGL();
                // Real deltas: pin Geological Landforms' RiverDelta on the big rivers' mouth tiles
                // (it otherwise picks deltas at random among coastal landforms)
                int deltas = Compat.PinLandform(__instance, comp.DeltaTiles, "RiverDelta");
                if (deltas > 0) Compat.InvalidateGL();
                // Salt pans: GL's dry lake (it would otherwise be a rare random pick on dry flats)
                int dryLakes = Compat.PinLandform(__instance, comp.DryLakeTiles, "DryLake");
                if (dryLakes > 0) Compat.InvalidateGL();
                foreach (Tile t in surface.Tiles) t.mutatorsNullable = null;
                Rand.PushState(GenText.StableStringHash(__instance.info?.seedString ?? "RealEarth") ^ 0x5EA);
                try { WorldGenStep_Mutators.AddMutatorsFromTile(surface); }
                finally { Rand.PopState(); }

                Compat.InvalidateGL();

                step = "regional factions";
                XmlDocument climateDoc = WorldComponent_RealEarthClimate.LoadXml(climate);
                try { RegionalFactions.Assign(__instance, climateDoc); }
                catch (Exception e) { Diag.Error("[Real Earth] regional factions: could not name the factions: " + e); }

                step = "place faction bases";
                TownPlacement.PlaceBases(__instance, preset, climateDoc);

                int withMutators = 0, riverTiles = 0;
                var counts = new System.Collections.Generic.Dictionary<string, int>();
                foreach (Tile t in surface.Tiles)
                {
                    if (t is SurfaceTile st && !st.Rivers.NullOrEmpty()) riverTiles++;
                    // t.Mutators is what the game actually uses: Geological Landforms adds its
                    // landforms here (and they replace vanilla Coast/River where they apply).
                    var effective = t.Mutators;
                    if (effective == null || effective.Count == 0) continue;
                    withMutators++;
                    foreach (var m in effective) counts[m.defName] = counts.TryGetValue(m.defName, out int c) ? c + 1 : 1;
                }
                if (Prefs.DevMode)
                    Log.Message("[Real Earth] river tiles: " + riverTiles + "; features: " + string.Join(", ", System.Linq.Enumerable.Select(counts, kv => kv.Key + "=" + kv.Value)));
                Diag.Note($"[Real Earth] '{preset.name}' loaded: real climate {(comp.Active ? "on" : "OFF")}, {labels} map labels, "
                    + $"{WorldComponent_RealEarthClimate.ModBiomeTiles} tiles with mod biomes, {deltas} river deltas, {dryLakes} dry lakes, tile features on {withMutators} tiles.");
            }
            catch (Exception e)
            {
                Diag.Error($"[Real Earth] failed at step '{step}': {e}");
            }
        }
    }

    /// A Real Earth preset is the whole planet on the standard grid: its tile ids only fit a world
    /// at the preset's coverage and scale. Worldbuilder's planet editor (Configure planet) lets the
    /// player lower either; world generation then fails on tiles past the end of the smaller grid
    /// and the game drops back to the editor. Keep both at the preset's values while it is selected.
    [HarmonyPatch(typeof(Page_CreateWorldParams), nameof(Page_CreateWorldParams.DoWindowContents))]
    public static class Patch_PinRealEarthGrid
    {
        private static WorldPreset checkedPreset;
        private static bool checkedIsRealEarth;
        private static float lastMessage = -10f;

        /// The selected Worldbuilder preset, if it is a Real Earth one (its climate file sits beside its terrain).
        private static WorldPreset SelectedRealEarth()
        {
            WorldPreset p = WorldPresetManager.CurrentlyLoadedPreset;
            if (p == null) return null;
            if (!ReferenceEquals(p, checkedPreset))
            {
                checkedPreset = p;
                string terrain = p.TerrainDataFilePath;
                string dir = string.IsNullOrEmpty(terrain) ? null : Path.GetDirectoryName(terrain);
                checkedIsRealEarth = p.saveTerrain && dir != null && File.Exists(Path.Combine(dir, Patch_RestoreWorld.ClimateFile));
            }
            return checkedIsRealEarth ? p : null;
        }

        private static void Pin(ref float planetCoverage)
        {
            WorldPreset preset = SelectedRealEarth();
            if (preset?.worldInfo == null) return;
            bool changed = false;
            float coverage = preset.worldInfo.planetCoverage;
            if (Mathf.Abs(planetCoverage - coverage) > 0.001f)
            {
                planetCoverage = coverage;
                if (World_ExposeData_Patch.worldGenerationData != null)
                    World_ExposeData_Patch.worldGenerationData.planetCoverage = coverage;
                changed = true;
            }
            var surface = PlanetLayerSettingsDefOf.Surface.settings;
            if (surface.subdivisions != preset.myLittlePlanetSubcount)
            {
                surface.subdivisions = preset.myLittlePlanetSubcount;
                changed = true;
            }
            if (changed && Time.realtimeSinceStartup - lastMessage > 3f)
            {
                lastMessage = Time.realtimeSinceStartup;
                Messages.Message("Real Earth is the whole planet tile for tile, so its coverage and scale can't be changed.",
                    MessageTypeDefOf.RejectInput, historical: false);
            }
        }

        // Before Worldbuilder draws the page (so its preview and Generate see the pinned values)
        // and after (so a slider moved this frame snaps back before its preview starts).
        [HarmonyPriority(Priority.First)]
        public static void Prefix(ref float ___planetCoverage) => Pin(ref ___planetCoverage);
        public static void Postfix(ref float ___planetCoverage) => Pin(ref ___planetCoverage);
    }

    internal static class Compat
    {
        private static System.Reflection.MethodInfo glInvalidate;
        private static bool glLooked;

        public static void InvalidateGL()
        {
            if (!glLooked)
            {
                glLooked = true;
                glInvalidate = AccessTools.TypeByName("GeologicalLandforms.WorldTileInfo")?.GetMethod("InvalidateCache", Type.EmptyTypes);
            }
            glInvalidate?.Invoke(null, null);
        }

        /// Pin a Geological Landforms landform on tiles through its per-tile LandformData (what its
        /// in-game tile editor writes), keeping each tile's computed topology. 0 without GL.
        public static int PinLandform(World world, int[] tiles, string landformId)
        {
            if (tiles == null || tiles.Length == 0) return 0;
            Type info = AccessTools.TypeByName("GeologicalLandforms.WorldTileInfo");
            Type iinfo = AccessTools.TypeByName("GeologicalLandforms.IWorldTileInfo");
            Type dataType = AccessTools.TypeByName("GeologicalLandforms.LandformData");
            Type tileData = dataType?.GetNestedType("TileData");
            if (info == null || iinfo == null || tileData == null) return 0;
            var get = AccessTools.Method(info, "Get", new[] { typeof(int), typeof(bool) });
            var ctor = AccessTools.Constructor(tileData, new[] { iinfo });
            var commit = AccessTools.Method(dataType, "CommitDirectly", new[] { typeof(int), tileData });
            var landforms = AccessTools.Field(tileData, "Landforms");
            object store = null;
            foreach (WorldComponent c in world.components) if (dataType.IsInstanceOfType(c)) { store = c; break; }
            if (get == null || ctor == null || commit == null || landforms == null || store == null)
            {
                Log.WarningOnce("[Real Earth] Geological Landforms API not as expected; river deltas and dry lakes left to chance.", 0x5EA1);
                return 0;
            }
            int done = 0;
            foreach (int t in tiles)
            {
                object current = get.Invoke(null, new object[] { t, false });
                if (current == null) continue;
                object data = ctor.Invoke(new[] { current });
                landforms.SetValue(data, new System.Collections.Generic.List<string> { landformId });
                commit.Invoke(store, new object[] { t, data });
                done++;
            }
            return done;
        }
    }

    /// Real stone types per tile. Leaves alone biomes that force their own rocks and tiles whose
    /// stones were hand-edited in Worldbuilder's map editor.
    [HarmonyPatch(typeof(World), nameof(World.NaturalRockTypesIn))]
    public static class Patch_NaturalRockTypes
    {
        private static System.Reflection.MethodInfo wbHasOverride;
        private static bool wbLooked;

        [HarmonyPriority(Priority.Last)]
        public static void Postfix(World __instance, PlanetTile tile, ref System.Collections.Generic.IEnumerable<ThingDef> __result)
        {
            var c = WorldComponent_RealEarthClimate.Current;
            if (c == null || !c.Active || !tile.Valid) return;
            if (tile.Tile?.PrimaryBiome?.forceRockTypes != null) return;
            if (!wbLooked)
            {
                wbLooked = true;
                wbHasOverride = AccessTools.Method(AccessTools.TypeByName("Worldbuilder.RockOverrideService"), "HasOverride");
            }
            if (wbHasOverride != null && (bool)wbHasOverride.Invoke(null, new object[] { tile })) return;
            if (c.TryGetStones(tile, __result, out var rocks)) __result = rocks;
        }
    }

    /// Geological Landforms decides which of a tile's river links flow in by width: a link is an
    /// inflow unless a wider river lies upstream of it. A delta branch leaves a wider river at its
    /// fork, so every branch tile looked like it only flowed out and its map got no river. Our
    /// preset's riverDist grows strictly downstream (the sea is 0), so use it: the neighbour is
    /// upstream when its riverDist is lower. Equal values (the 255 cap) keep GL's own rule.
    [HarmonyPatch]
    public static class Patch_GLRiverInflow
    {
        private static System.Reflection.MethodBase target;

        public static bool Prepare()
        {
            target ??= AccessTools.Method(AccessTools.TypeByName("GeologicalLandforms.WorldTileUtils"), "IsRiverInflow");
            return target != null;
        }

        public static System.Reflection.MethodBase TargetMethod() => target;

        public static bool Prefix(WorldGrid grid, int tile, SurfaceTile.RiverLink link, ref bool __result)
        {
            var c = WorldComponent_RealEarthClimate.Current;
            if (c == null || !c.Active) return true;
            if (!(grid[tile] is SurfaceTile here) || !(grid[link.neighbor] is SurfaceTile there)) return true;
            if (there.WaterCovered) { __result = false; return false; }
            if (here.riverDist == there.riverDist) return true;
            __result = there.riverDist < here.riverDist;
            return false;
        }
    }

    [HarmonyPatch(typeof(GenTemperature), nameof(GenTemperature.SeasonalShiftAmplitudeAt))]
    public static class Patch_SeasonalAmplitude
    {
        [HarmonyPriority(Priority.Last)]
        public static void Postfix(PlanetTile tile, ref float __result)
        {
            var c = WorldComponent_RealEarthClimate.Current;
            if (c == null || !c.Active || !c.TryGet(tile, true, out float amp)) return;
            __result = Find.WorldGrid.LongLatOf(tile).y >= 0f ? amp : -amp;
        }
    }

    /// Realistic Planets 2 replaces the year's lowest/highest temperature with its own latitude
    /// model, which ignores the real climate (Kyushu showed 15.6 C average, -7 to 12 C). Put the
    /// game's own calculation back on Real Earth tiles: it walks the seasons through our real
    /// mean and amplitude. Used by the tile tooltip and where factions settle.
    [HarmonyPatch]
    public static class Patch_MinMaxTemperature
    {
        public static System.Collections.Generic.IEnumerable<System.Reflection.MethodBase> TargetMethods()
        {
            yield return AccessTools.Method(typeof(GenTemperature), nameof(GenTemperature.MinTemperatureAtTile));
            yield return AccessTools.Method(typeof(GenTemperature), nameof(GenTemperature.MaxTemperatureAtTile));
        }

        [HarmonyPriority(Priority.Last)]
        public static void Postfix(PlanetTile tile, ref float __result, System.Reflection.MethodBase __originalMethod)
        {
            var c = WorldComponent_RealEarthClimate.Current;
            if (c == null || !c.Active || !c.TryGet(tile, true, out _)) return;
            bool min = __originalMethod.Name == nameof(GenTemperature.MinTemperatureAtTile);
            float r = min ? float.MaxValue : float.MinValue;
            for (int i = 0; i < 3600000; i += 27000)
            {
                float t = GenTemperature.GetTemperatureFromSeasonAtTile(i, tile);
                r = min ? Mathf.Min(r, t) : Mathf.Max(r, t);
            }
            __result = r;
        }
    }

    [HarmonyPatch(typeof(GenTemperature), nameof(GenTemperature.OffsetFromSunCycle))]
    public static class Patch_DailyAmplitude
    {
        private const float VanillaDailyAmplitude = 7f;

        [HarmonyPriority(Priority.Last)]
        public static void Postfix(PlanetTile tile, ref float __result)
        {
            var c = WorldComponent_RealEarthClimate.Current;
            if (c == null || !c.Active || !c.TryGet(tile, false, out float amp)) return;
            __result = __result / VanillaDailyAmplitude * amp;
        }
    }
}
