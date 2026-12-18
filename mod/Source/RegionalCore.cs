using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Xml;

// Regional factions, the parts that need no game: the land/power pool, the per-world draw, matching
// generated factions back to their powers, base quotas, town records and people's names.
// Unit-tested in mod/Tests (they compile this file alone), so no RimWorld or Unity types here.
namespace RealEarth.Core
{
    /// A weighted random draw over a big, fixed pool (tens of thousands of towns): binary search over
    /// cumulative weights, retried until `accept` takes the item; after `tries` refusals, a weighted
    /// random pass over the rest so a nearly full pool still finds its last free item, or -1.
    public sealed class WeightedDraw
    {
        private readonly int[] items;
        private readonly float[] weights;
        private readonly double[] cumulative;

        public WeightedDraw(IReadOnlyList<int> items, IReadOnlyList<float> weights)
        {
            var it = new List<int>();
            var w = new List<float>();
            for (int i = 0; i < items.Count; i++)
                if (weights[i] > 0f) { it.Add(items[i]); w.Add(weights[i]); }
            this.items = it.ToArray();
            this.weights = w.ToArray();
            cumulative = new double[this.items.Length];
            double sum = 0;
            for (int i = 0; i < cumulative.Length; i++) { sum += this.weights[i]; cumulative[i] = sum; }
        }

        public int Count => items.Length;

        public int Draw(Func<float> uniform01, Func<int, bool> accept, int tries = 64)
        {
            if (items.Length == 0) return -1;
            double total = cumulative[cumulative.Length - 1];
            var refused = new HashSet<int>();
            for (int n = 0; n < tries; n++)
            {
                int i = Array.BinarySearch(cumulative, uniform01() * total);
                if (i < 0) i = ~i;
                if (i >= items.Length) i = items.Length - 1;
                if (refused.Contains(i)) continue;
                if (accept(items[i])) return items[i];
                refused.Add(i);
            }
            // weighted random order of the rest (key u^(1/w), largest first)
            var rest = new List<(double key, int i)>();
            for (int i = 0; i < items.Length; i++)
                if (!refused.Contains(i)) rest.Add((Math.Pow(Math.Max(uniform01(), 1e-12), 1.0 / weights[i]), i));
            rest.Sort((a, b) => b.key.CompareTo(a.key));
            foreach (var r in rest)
                if (accept(items[r.i])) return items[r.i];
            return -1;
        }
    }

    public record Land(string Id, string Continent, double Survive, IReadOnlyDictionary<string, double> Peoples);

    public record Power(string[] Lands, string Def, string Fallback, string Name, string FallbackName)
    {
        public bool IsUnion => Lands.Length > 1;
    }

    /// Home: the lands its name belongs to, where its bases go first.
    public record Raider(string Continent, string Def, string Fallback, string Name, string FallbackName, string[] Home);

    /// One faction a world will have: a power (its lands) or a continent's raiders (no lands).
    public record Slot(string Def, string Name, string[] Lands, string Continent, bool UsedFallback, string[] Home = null)
    {
        public string[] Home { get; init; } = Home ?? new string[0];
    }

    public record TownRecord(int Tile, float Pop, string Land, string Name);

    public class FactionPool
    {
        public IReadOnlyList<Land> Lands { get; private set; }
        public IReadOnlyList<Power> Powers { get; private set; }
        public IReadOnlyList<Raider> Raiders { get; private set; }
        public double UnionChance { get; private set; }

        public static FactionPool Parse(XmlDocument doc)
        {
            XmlElement root = doc.DocumentElement;
            string Attr(XmlElement e, string name) => e.HasAttribute(name) ? e.GetAttribute(name) : null;
            double Num(string s) => double.Parse(s, CultureInfo.InvariantCulture);

            var lands = new List<Land>();
            foreach (XmlElement e in root.SelectNodes("land"))
            {
                var peoples = new Dictionary<string, double>();
                foreach (string w in (Attr(e, "peoples") ?? "").Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries))
                {
                    string[] kv = w.Split(':');
                    peoples[kv[0]] = kv.Length > 1 ? Num(kv[1]) : 1.0;
                }
                lands.Add(new Land(Attr(e, "id"), Attr(e, "continent"), Num(Attr(e, "survive") ?? "1"), peoples));
            }
            var powers = new List<Power>();
            foreach (XmlElement e in root.SelectNodes("power"))
                powers.Add(new Power(Attr(e, "lands").Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries), Attr(e, "def"),
                    Attr(e, "fallback"), Attr(e, "name"), Attr(e, "fallbackName") ?? Attr(e, "name")));
            var raiders = new List<Raider>();
            foreach (XmlElement e in root.SelectNodes("raider"))
                raiders.Add(new Raider(Attr(e, "continent"), Attr(e, "def"), Attr(e, "fallback"), Attr(e, "name"), Attr(e, "fallbackName") ?? Attr(e, "name"),
                    (Attr(e, "home") ?? "").Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries)));
            return new FactionPool
            {
                Lands = lands, Powers = powers, Raiders = raiders,
                UnionChance = Num(Attr(root, "unionChance") ?? "0.4"),
            };
        }

        /// Every faction def the pool may use, preferred or fallback: these leave the game's own list.
        public ISet<string> AllDefs()
        {
            var defs = new HashSet<string>();
            foreach (Power p in Powers) { defs.Add(p.Def); if (p.Fallback != null) defs.Add(p.Fallback); }
            foreach (Raider r in Raiders) { defs.Add(r.Def); if (r.Fallback != null) defs.Add(r.Fallback); }
            return defs;
        }

        public Land LandById(string id) => Lands.FirstOrDefault(l => l.Id == id);
    }

    /// One people's names (Factions/Names/<people>.xml): whitespace separated, "_" for a space inside a name.
    public class NameList
    {
        public string Id { get; private set; }
        public string[] Male { get; private set; }
        public string[] Female { get; private set; }
        public string[] Last { get; private set; }
        /// Women's forms of Last, entry for entry (Petrov/Petrova); empty when surnames do not change.
        public string[] LastFemale { get; private set; }

        public static NameList Parse(XmlDocument doc)
        {
            XmlElement root = doc.DocumentElement;
            string[] Words(string tag) => (root.SelectSingleNode(tag)?.InnerText ?? "")
                .Split(new[] { ' ', '\t', '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries).Select(w => w.Replace('_', ' ')).ToArray();
            return new NameList { Id = root.GetAttribute("id"), Male = Words("male"), Female = Words("female"), Last = Words("last"), LastFemale = Words("lastFemale") };
        }
    }

    public static class Regional
    {
        /// FNV-1a over UTF-8: the same seed text gives the same world on every machine and run.
        public static uint StableHash(string s)
        {
            uint h = 2166136261;
            foreach (byte b in Encoding.UTF8.GetBytes(s ?? "")) { h ^= b; h *= 16777619; }
            return h;
        }

        /// The factions of one world: which lands survive, which unions form, the local powers of
        /// the rest, one raider per continent; then each slot's faction type and name.
        public static List<Slot> Draw(FactionPool pool, string seed, bool vary, Func<string, bool> defLoaded, Func<string, bool> oneOfAKind)
        {
            var rng = new Random((int)StableHash(seed));
            var alive = new HashSet<string>();
            foreach (Land l in pool.Lands)
                if (!vary || rng.NextDouble() < l.Survive) alive.Add(l.Id);

            var chosen = new List<(string def, string fallback, string name, string fallbackName, string[] lands, string continent, string[] home)>();
            var held = new HashSet<string>();
            if (vary)
            {
                var unions = pool.Powers.Where(p => p.IsUnion).ToList();
                for (int i = unions.Count - 1; i > 0; i--) { int j = rng.Next(i + 1); (unions[i], unions[j]) = (unions[j], unions[i]); }
                foreach (Power u in unions)
                {
                    if (!u.Lands.All(l => alive.Contains(l) && !held.Contains(l))) continue;
                    if (rng.NextDouble() >= pool.UnionChance) continue;
                    foreach (string l in u.Lands) held.Add(l);
                    chosen.Add((u.Def, u.Fallback, u.Name, u.FallbackName, u.Lands, pool.LandById(u.Lands[0])?.Continent, null));
                }
            }
            foreach (Land l in pool.Lands)
            {
                if (!alive.Contains(l.Id) || held.Contains(l.Id)) continue;
                var locals = pool.Powers.Where(p => !p.IsUnion && p.Lands[0] == l.Id).ToList();
                if (locals.Count == 0) continue;
                Power local = vary ? locals[rng.Next(locals.Count)] : locals[0];
                held.Add(l.Id);
                chosen.Add((local.Def, local.Fallback, local.Name, local.FallbackName, local.Lands, l.Continent, null));
            }
            foreach (var group in pool.Raiders.GroupBy(r => r.Continent))
            {
                var cands = group.ToList();
                Raider r = vary ? cands[rng.Next(cands.Count)] : cands[0];
                chosen.Add((r.Def, r.Fallback, r.Name, r.FallbackName, new string[0], r.Continent, r.Home));
            }

            var unique = new HashSet<string>();
            var slots = new List<Slot>();
            foreach (var c in chosen)
            {
                bool usable = defLoaded(c.def) && !(oneOfAKind(c.def) && unique.Contains(c.def));
                if (usable || c.fallback == null)
                {
                    if (oneOfAKind(c.def)) unique.Add(c.def);
                    slots.Add(new Slot(c.def, c.name, c.lands, c.continent, false, c.home));
                }
                else slots.Add(new Slot(c.fallback, c.fallbackName, c.lands, c.continent, true, c.home));
            }
            return slots;
        }

        /// The game's faction list with every pool def taken out (those factions come from the draw),
        /// then one entry per slot: the Empire and other mods' factions stay as they were.
        public static List<string> BuildFactionList(IReadOnlyList<string> original, IReadOnlyList<Slot> slots, ISet<string> poolDefs)
        {
            var list = original.Where(d => !poolDefs.Contains(d)).ToList();
            list.AddRange(slots.Select(s => s.Def));
            return list;
        }

        /// The game creates factions in list order, so the k-th slot of a def is the k-th faction of
        /// that def by load id.
        public static Dictionary<int, Slot> MatchSlots(IReadOnlyList<Slot> slots, IReadOnlyList<(int loadId, string def)> factions)
        {
            var queues = factions.GroupBy(f => f.def).ToDictionary(g => g.Key, g => new Queue<int>(g.Select(f => f.loadId).OrderBy(x => x)));
            var match = new Dictionary<int, Slot>();
            foreach (Slot s in slots)
                if (queues.TryGetValue(s.Def, out var q) && q.Count > 0) match[q.Dequeue()] = s;
            return match;
        }

        /// Bases per faction: factions that are not powers keep their count; powers share the rest by
        /// the towns in their lands (largest remainder), each at least one.
        public static Dictionary<int, int> Quotas(int totalBases, IReadOnlyDictionary<int, int> currentBases,
            IReadOnlyDictionary<int, string[]> landsOf, IReadOnlyDictionary<string, int> townsPerLand)
        {
            var q = new Dictionary<int, int>();
            int rest = totalBases;
            foreach (var kv in currentBases)
                if (!landsOf.ContainsKey(kv.Key)) { q[kv.Key] = kv.Value; rest -= kv.Value; }
            var powers = landsOf.Keys.OrderBy(k => k).ToList();
            if (powers.Count == 0) return q;
            rest = Math.Max(rest, powers.Count);
            var weight = powers.ToDictionary(p => p, p => (double)landsOf[p].Sum(l => townsPerLand.TryGetValue(l, out int n) ? n : 0));
            double total = weight.Values.Sum();
            if (total <= 0) foreach (int p in powers) weight[p] = 1;
            total = weight.Values.Sum();
            var exact = powers.ToDictionary(p => p, p => rest * weight[p] / total);
            foreach (int p in powers) q[p] = (int)Math.Floor(exact[p]);
            int left = rest - powers.Sum(p => q[p]);
            foreach (int p in powers.OrderByDescending(p => exact[p] - Math.Floor(exact[p])).ThenBy(p => p).Take(left)) q[p]++;
            foreach (int p in powers.Where(p => q[p] == 0).ToList())
            {
                int donor = powers.OrderByDescending(x => q[x]).ThenBy(x => x).First();
                if (q[donor] <= 1) break;
                q[donor]--; q[p] = 1;
            }
            return q;
        }

        /// The peoples of a power: each of its lands' peoples, weighted by the land's share of the
        /// power's towns. Raiders have none.
        public static Dictionary<string, double> PeopleMix(Slot slot, FactionPool pool, IReadOnlyDictionary<string, int> townsPerLand)
        {
            var mix = new Dictionary<string, double>();
            if (slot.Lands.Length == 0) return mix;
            double W(string land) => townsPerLand.TryGetValue(land, out int n) ? n : 0;
            double total = slot.Lands.Sum(W);
            foreach (string id in slot.Lands)
            {
                Land land = pool.LandById(id);
                if (land == null) continue;
                double share = total > 0 ? W(id) / total : 1.0 / slot.Lands.Length;
                foreach (var kv in land.Peoples)
                    mix[kv.Key] = (mix.TryGetValue(kv.Key, out double v) ? v : 0) + share * kv.Value;
            }
            double sum = mix.Values.Sum();
            if (sum > 0) foreach (string k in mix.Keys.ToList()) mix[k] /= sum;
            return mix;
        }

        /// A first and last name from one people, drawn by weight among the peoples that have a list.
        public static (string first, string last)? PickName(IReadOnlyDictionary<string, double> mix, IReadOnlyDictionary<string, NameList> lists, bool female, Random rng)
        {
            var usable = mix.Where(kv => kv.Value > 0 && lists.TryGetValue(kv.Key, out var l)
                && (female ? l.Female : l.Male).Length > 0 && l.Last.Length > 0).OrderBy(kv => kv.Key).ToList();
            if (usable.Count == 0) return null;
            double r = rng.NextDouble() * usable.Sum(kv => kv.Value);
            var pick = usable[usable.Count - 1];
            foreach (var kv in usable) { if (r < kv.Value) { pick = kv; break; } r -= kv.Value; }
            NameList list = lists[pick.Key];
            string[] firsts = female ? list.Female : list.Male;
            string first = firsts[rng.Next(firsts.Length)];
            int li = rng.Next(list.Last.Length);
            bool femaleForm = female && list.LastFemale.Length == list.Last.Length;
            return (first, femaleForm ? list.LastFemale[li] : list.Last[li]);
        }

        /// A town line of RealEarthClimate.xml: "tile pop land name" (land "-" when unknown), or the
        /// older "tile pop name". Null when the line is not a town.
        public static TownRecord ParseTown(string text)
        {
            string[] parts = (text ?? "").Trim().Split(new[] { ' ' }, 4);
            if (parts.Length < 3 || !int.TryParse(parts[0], out int tile)) return null;
            float.TryParse(parts[1], NumberStyles.Float, CultureInfo.InvariantCulture, out float pop);
            if (parts.Length == 4 && IsLandToken(parts[2]))
                return new TownRecord(tile, pop, parts[2] == "-" ? null : parts[2], parts[3]);
            return new TownRecord(tile, pop, null, string.Join(" ", parts.Skip(2)));
        }

        private static bool IsLandToken(string s) => s == "-" || (s.Length > 0 && s.All(c => (c >= 'a' && c <= 'z') || c == '_'));
    }
}
