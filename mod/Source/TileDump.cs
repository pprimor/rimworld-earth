using System.Collections.Generic;
using System.IO;
using System.Text;
using RimWorld;
using RimWorld.Planet;
using Verse;

namespace RealEarth
{
    /// Dev aid for the preset generator: writes each surface tile's lon/lat/neighbours and
    /// the def short-hash table. Opt-in: only runs if <SaveData>/EarthDump/ already exists.
    public static class TileDump
    {
        public static void TryDump()
        {
            try
            {
                string dir = Path.Combine(GenFilePaths.SaveDataFolderPath, "EarthDump");
                if (!Directory.Exists(dir)) return;
                SurfaceLayer layer = Find.WorldGrid.Surface;
                int n = layer.TilesCount;
                string tilesPath = Path.Combine(dir, $"tiles_{n}.csv");
                if (!File.Exists(tilesPath))
                {
                    var sb = new StringBuilder(n * 48);
                    sb.Append("id,lon,lat,neighbours\n");
                    var nb = new List<PlanetTile>();
                    for (int i = 0; i < n; i++)
                    {
                        var ll = layer.LongLatOf(i);
                        nb.Clear();
                        layer.GetTileNeighbors(i, nb);
                        sb.Append(i).Append(',').Append(ll.x.ToString("R")).Append(',').Append(ll.y.ToString("R")).Append(',');
                        for (int k = 0; k < nb.Count; k++) { if (k > 0) sb.Append(' '); sb.Append(nb[k].tileId); }
                        sb.Append('\n');
                    }
                    File.WriteAllText(tilesPath, sb.ToString());
                }
                var bs = new StringBuilder("kind,defName,shortHash,mod\n");
                void Add<T>(string kind) where T : Def
                {
                    foreach (T d in DefDatabase<T>.AllDefs)
                        bs.Append(kind).Append(',').Append(d.defName).Append(',').Append(d.shortHash).Append(',').Append(d.modContentPack?.PackageId).Append('\n');
                }
                Add<BiomeDef>("biome");
                Add<TileMutatorDef>("mutator");
                Add<RoadDef>("road");
                Add<RiverDef>("river");
                File.WriteAllText(Path.Combine(dir, "defs.csv"), bs.ToString());
            }
            catch (System.Exception e) { Log.Error("[Real Earth] tile dump failed: " + e); }
        }
    }
}
