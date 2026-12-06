using System.Xml;
using RealEarth.Core;
using Xunit;
using Xunit.Abstractions;

public class NamesTests
{
    static readonly string NamesDir = Path.Combine(AppContext.BaseDirectory, "../../../../Factions/Names");
    static readonly string[] Pilots = { "portuguese", "castilian", "catalan", "japanese", "korean" };
    private readonly ITestOutputHelper output;
    public NamesTests(ITestOutputHelper output) { this.output = output; }

    static NameList List(string xml) { var d = new XmlDocument(); d.LoadXml(xml); return NameList.Parse(d); }
    static NameList Load(string id) { var d = new XmlDocument(); d.Load(Path.Combine(NamesDir, id + ".xml")); return NameList.Parse(d); }

    static FactionPool TwoLands() { var d = new XmlDocument(); d.LoadXml(@"<RealEarthFactions>
        <land id='a' continent='europe' survive='1' peoples='x:1'/>
        <land id='b' continent='europe' survive='1' peoples='y:1'/></RealEarthFactions>"); return FactionPool.Parse(d); }

    [Fact]
    public void PeopleMix_WeightsByTowns()
    {
        var slot = new Slot("OutlanderCivil", "AB", new[] { "a", "b" }, "europe", false);
        var mix = Regional.PeopleMix(slot, TwoLands(), new Dictionary<string, int> { ["a"] = 30, ["b"] = 10 });
        Assert.Equal(0.75, mix["x"], 3);
        Assert.Equal(0.25, mix["y"], 3);
    }

    [Fact]
    public void PeopleMix_EmptyForRaiders()
    {
        var slot = new Slot("Pirate", "R", new string[0], "europe", false);
        Assert.Empty(Regional.PeopleMix(slot, TwoLands(), new Dictionary<string, int>()));
    }

    [Fact]
    public void PickName_SamePeopleForFirstAndLast()
    {
        var lists = new Dictionary<string, NameList>
        {
            ["x"] = List("<people id='x'><male>Ax Bx</male><female>Cx Dx</female><last>Ex Fx</last></people>"),
            ["y"] = List("<people id='y'><male>Ay By</male><female>Cy Dy</female><last>Ey Fy</last></people>"),
        };
        var mix = new Dictionary<string, double> { ["x"] = 0.5, ["y"] = 0.5 };
        var rng = new Random(1);
        for (int i = 0; i < 200; i++)
        {
            var n = Regional.PickName(mix, lists, i % 2 == 0, rng).Value;
            Assert.Equal(n.first[^1], n.last[^1]);
        }
    }

    [Fact]
    public void PickName_SpacesFromUnderscores()
    {
        var lists = new Dictionary<string, NameList> { ["x"] = List("<people id='x'><male>Jo_Ann</male><female>Jo_Ann</female><last>da_Silva</last></people>") };
        var n = Regional.PickName(new Dictionary<string, double> { ["x"] = 1 }, lists, false, new Random(1)).Value;
        Assert.Equal("Jo Ann", n.first);
        Assert.Equal("da Silva", n.last);
    }

    [Fact]
    public void PickName_FemaleSurnameForm()
    {
        var lists = new Dictionary<string, NameList> { ["r"] = List("<people id='r'><male>Ivan</male><female>Olga</female><last>Petrov Sokolov</last><lastFemale>Petrova Sokolova</lastFemale></people>") };
        var mix = new Dictionary<string, double> { ["r"] = 1 };
        var rng = new Random(3);
        for (int i = 0; i < 50; i++)
        {
            Assert.Contains(Regional.PickName(mix, lists, true, rng).Value.last, new[] { "Petrova", "Sokolova" });
            Assert.Contains(Regional.PickName(mix, lists, false, rng).Value.last, new[] { "Petrov", "Sokolov" });
        }
    }

    [Fact]
    public void PickName_NullWithoutLists()
    {
        Assert.Null(Regional.PickName(new Dictionary<string, double> { ["z"] = 1 }, new Dictionary<string, NameList>(), true, new Random(1)));
    }

    [Fact]
    public void Names_PilotsParse()
    {
        foreach (string id in Pilots)
        {
            var l = Load(id);
            Assert.Equal(id, l.Id);
            Assert.True(l.Male.Length >= 40, id + " male " + l.Male.Length);
            Assert.True(l.Female.Length >= 40, id + " female " + l.Female.Length);
            Assert.True(l.Last.Length >= 60, id + " last " + l.Last.Length);
        }
    }

    [Fact]
    public void Names_AllPeoplesShipped()
    {
        var d = new XmlDocument();
        d.Load(Path.Combine(NamesDir, "../Factions.xml"));
        var pool = FactionPool.Parse(d);
        var missing = new List<string>();
        foreach (var land in pool.Lands)
            Assert.InRange(land.Peoples.Values.Sum(), 0.99, 1.01);
        foreach (string id in pool.Lands.SelectMany(l => l.Peoples.Keys).Distinct().OrderBy(x => x))
        {
            if (!File.Exists(Path.Combine(NamesDir, id + ".xml"))) { missing.Add(id); continue; }
            var l = Load(id);
            Assert.Equal(id, l.Id);
            Assert.True(l.Male.Length >= 40, id + " male " + l.Male.Length);
            Assert.True(l.Female.Length >= 40, id + " female " + l.Female.Length);
            Assert.True(l.Last.Length >= 60, id + " last " + l.Last.Length);
            Assert.True(l.LastFemale.Length == 0 || l.LastFemale.Length == l.Last.Length, id + " lastFemale does not match last");
            Assert.True(l.Male.Distinct().Count() == l.Male.Length && l.Female.Distinct().Count() == l.Female.Length && l.Last.Distinct().Count() == l.Last.Length, id + " has duplicates");
        }
        Assert.True(missing.Count == 0, "missing: " + string.Join(" ", missing));
    }

    [Fact]
    public void Samples()
    {
        var rng = new Random(7);
        foreach (string id in Directory.GetFiles(NamesDir, "*.xml").Select(Path.GetFileNameWithoutExtension).OrderBy(x => x))
        {
            var lists = new Dictionary<string, NameList> { [id] = Load(id) };
            var mix = new Dictionary<string, double> { [id] = 1 };
            output.WriteLine(id + ": " + string.Join(", ", Enumerable.Range(0, 6).Select(i => { var n = Regional.PickName(mix, lists, i % 2 == 1, rng).Value; return n.first + " " + n.last; })));
        }
    }
}
