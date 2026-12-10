using System;
using System.Collections.Generic;
using System.Xml;

namespace RealEarth.Core
{
    /// Where each animal lives on the real Earth, by continent (Fauna/AnimalRanges.xml). An animal
    /// that is not listed (pets, farm animals, fantasy creatures) may appear anywhere its biome allows.
    public class FaunaRanges
    {
        public record Range(HashSet<string> Continents, string Hemisphere);

        public IReadOnlyDictionary<string, Range> All => ranges;
        private readonly Dictionary<string, Range> ranges = new Dictionary<string, Range>();

        public static FaunaRanges Parse(XmlDocument doc) => Parse(doc, "animal", "race");

        /// The same format for any kind of def: plants are &lt;plant def="..."/&gt; (Flora/PlantRanges.xml).
        public static FaunaRanges Parse(XmlDocument doc, string element, string key)
        {
            var r = new FaunaRanges();
            foreach (XmlElement e in doc.DocumentElement.SelectNodes(element))
            {
                string race = e.GetAttribute(key);
                if (race.Length == 0) continue;
                var continents = new HashSet<string>(e.GetAttribute("continents").Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries));
                string hemi = e.GetAttribute("hemisphere");
                r.ranges[race] = new Range(continents, hemi.Length == 0 ? null : hemi);
            }
            return r;
        }

        /// May this race live at a place on this continent and latitude? Unknown continent: yes.
        public bool Allowed(string race, string continent, float lat)
        {
            if (continent == null || race == null || !ranges.TryGetValue(race, out Range range)) return true;
            if (range.Hemisphere == "south" && lat > 0) return false;
            if (range.Hemisphere == "north" && lat < 0) return false;
            return range.Continents.Contains(continent);
        }

        /// The continent of a place, from the continent of its nearest town's land; Antarctica has no towns.
        public static string ContinentFor(string nearestTownContinent, float lat)
        {
            if (lat < -60f) return "antarctica";
            return nearestTownContinent;
        }
    }
}
