using System.Xml;
using RealEarth.Core;
using Xunit;

public class RegionalCoreTests
{
    static readonly string FactionsXml = Path.Combine(AppContext.BaseDirectory, "../../../../Factions/Factions.xml");

    static FactionPool Shipped()
    {
        var doc = new XmlDocument();
        doc.Load(FactionsXml);
        return FactionPool.Parse(doc);
    }

    static FactionPool Pool(string xml)
    {
        var doc = new XmlDocument();
        doc.LoadXml(xml);
        return FactionPool.Parse(doc);
    }

    static bool All(string _) => true;
    static bool None(string _) => false;

    [Fact]
    public void Parse_ReadsShippedPool()
    {
        var p = Shipped();
        Assert.Equal(67, p.Lands.Count);
        Assert.Equal(188, p.Powers.Count);
        Assert.Equal(20, p.Raiders.Count);
        Assert.Equal(0.9, p.UnionChance, 3);
        Assert.Contains("OutlanderCivil", p.AllDefs());
        Assert.Contains("VFEC_WesternRepublic", p.AllDefs());
    }

    [Fact]
    public void Shipped_NoHiddenOrBaselessDefs()
    {
        // VFEM2_MerchantGuild is hidden with settlementGenerationWeight 0: such a power never shows up
        Assert.DoesNotContain("VFEM2_MerchantGuild", Shipped().AllDefs());
    }

    [Fact]
    public void Draw_SameSeedSameResult()
    {
        var p = Shipped();
        var a = Regional.Draw(p, "Earth", true, All, None);
        var b = Regional.Draw(p, "Earth", true, All, None);
        Assert.Equal(a.Select(s => s.Name), b.Select(s => s.Name));
    }

    [Fact]
    public void Draw_DifferentSeedsDiffer()
    {
        var p = Shipped();
        var first = string.Join("|", Regional.Draw(p, "seed0", true, All, None).Select(s => s.Name));
        Assert.Contains(Enumerable.Range(1, 10), i => string.Join("|", Regional.Draw(p, "seed" + i, true, All, None).Select(s => s.Name)) != first);
    }

    [Fact]
    public void Draw_NoVaryAllLocals()
    {
        var slots = Regional.Draw(Shipped(), "Earth", false, All, None);
        var powers = slots.Where(s => s.Lands.Length > 0).ToList();
        Assert.Equal(67, powers.Count);
        Assert.All(powers, s => Assert.Single(s.Lands));
        Assert.Equal(5, slots.Count(s => s.Lands.Length == 0));
    }

    [Fact]
    public void Draw_LandsNeverShared()
    {
        var p = Shipped();
        for (int i = 0; i < 200; i++)
        {
            var lands = Regional.Draw(p, "s" + i, true, All, None).SelectMany(s => s.Lands).ToList();
            Assert.Equal(lands.Count, lands.Distinct().Count());
        }
    }

    [Fact]
    public void Draw_UnionOnlyWhenAllLandsSurvive()
    {
        var p = Pool(@"<RealEarthFactions unionChance='1'>
            <land id='a' continent='europe' survive='1' peoples='x:1'/>
            <land id='b' continent='europe' survive='0' peoples='x:1'/>
            <power lands='a' def='OutlanderCivil' name='A'/>
            <power lands='b' def='OutlanderCivil' name='B'/>
            <power lands='a b' def='OutlanderCivil' name='AB'/>
            <raider continent='europe' def='Pirate' name='R'/></RealEarthFactions>");
        for (int i = 0; i < 50; i++)
        {
            var names = Regional.Draw(p, "s" + i, true, All, None).Select(s => s.Name).ToList();
            Assert.DoesNotContain("AB", names);
            Assert.DoesNotContain("B", names);
            Assert.Contains("A", names);
        }
    }

    [Fact]
    public void Draw_FallbackWhenNotLoaded()
    {
        var slots = Regional.Draw(Shipped(), "Earth", false, d => !d.StartsWith("VFE"), None);
        Assert.DoesNotContain(slots, s => s.Def.StartsWith("VFE"));
        var castile = slots.Single(s => s.Lands.SequenceEqual(new[] { "castile" }));
        Assert.True(castile.UsedFallback);
        Assert.Equal("Castilian League", castile.Name);
        Assert.Equal("OutlanderCivil", castile.Def);
    }

    [Fact]
    public void Draw_OneOfAKindNeverTwice()
    {
        var p = Pool(@"<RealEarthFactions unionChance='0'>
            <land id='a' continent='europe' survive='1' peoples='x:1'/>
            <land id='b' continent='europe' survive='1' peoples='x:1'/>
            <power lands='a' def='VFEC_X' fallback='OutlanderCivil' name='A'/>
            <power lands='b' def='VFEC_X' fallback='OutlanderCivil' name='B'/>
            <raider continent='europe' def='Pirate' name='R'/></RealEarthFactions>");
        for (int i = 0; i < 50; i++)
        {
            var slots = Regional.Draw(p, "s" + i, true, All, d => d == "VFEC_X");
            Assert.Single(slots, s => s.Def == "VFEC_X");
        }
    }

    [Fact]
    public void Draw_PicksAmongLocalPowers()
    {
        var p = Pool(@"<RealEarthFactions unionChance='0'>
            <land id='a' continent='europe' survive='1' peoples='x:1'/>
            <power lands='a' def='OutlanderCivil' name='A1'/>
            <power lands='a' def='TribeCivil' name='A2'/>
            <raider continent='europe' home='a' def='Pirate' name='R'/></RealEarthFactions>");
        var seen = Enumerable.Range(0, 60).Select(i => Regional.Draw(p, "s" + i, true, All, None).Single(s => s.Lands.Length > 0).Name).ToHashSet();
        Assert.Equal(new HashSet<string> { "A1", "A2" }, seen);
        Assert.Equal("A1", Regional.Draw(p, "s", false, All, None).Single(s => s.Lands.Length > 0).Name);
    }

    [Fact]
    public void Shipped_TwoLocalPowersPerLandFourRaidersPerContinent()
    {
        var p = Shipped();
        Assert.All(p.Lands, l => Assert.Equal(2, p.Powers.Count(w => !w.IsUnion && w.Lands[0] == l.Id)));
        Assert.All(p.Raiders.GroupBy(r => r.Continent), g => Assert.Equal(4, g.Count()));
        Assert.Equal(p.Powers.Count, p.Powers.Select(w => w.Name).Distinct().Count());
    }

    [Fact]
    public void Draw_RaidersCarryHomeLands()
    {
        var p = Pool(@"<RealEarthFactions>
            <land id='a' continent='africa' survive='1' peoples='x:1'/>
            <raider continent='africa' home='nile_horn arabia' def='Pirate' name='Red Sea Pirates'/></RealEarthFactions>");
        var r = Regional.Draw(p, "s", true, All, None).Single(s => s.Lands.Length == 0);
        Assert.Equal(new[] { "nile_horn", "arabia" }, r.Home);
    }

    [Fact]
    public void Shipped_EveryRaiderHasKnownHome()
    {
        var p = Shipped();
        Assert.All(p.Raiders, r =>
        {
            Assert.NotEmpty(r.Home);
            Assert.All(r.Home, h => Assert.NotNull(p.LandById(h)));
        });
    }

    [Fact]
    public void Draw_ShippedPoolAverages25To35()
    {
        var p = Shipped();
        double mean = Enumerable.Range(0, 200).Average(i => Regional.Draw(p, "w" + i, true, All, None).Count(s => s.Lands.Length > 0));
        Assert.InRange(mean, 25, 35);
    }

    [Fact]
    public void BuildList_KeepsGlobalFactions()
    {
        var slots = new List<Slot> { new("TribeCivil", "T", new[] { "a" }, "europe", false), new("Pirate", "R", new string[0], "europe", false) };
        var list = Regional.BuildFactionList(new[] { "OutlanderCivil", "Empire", "Pirate", "VFEE_Deserters" }, slots,
            new HashSet<string> { "OutlanderCivil", "Pirate", "TribeCivil" });
        Assert.Equal(new[] { "Empire", "VFEE_Deserters", "TribeCivil", "Pirate" }, list);
    }

    [Fact]
    public void MatchSlots_ByDefAndLoadOrder()
    {
        var a = new Slot("OutlanderCivil", "A", new[] { "iberia" }, "europe", false);
        var b = new Slot("TribeCivil", "B", new[] { "sahel" }, "africa", false);
        var c = new Slot("OutlanderCivil", "C", new[] { "china" }, "asia", false);
        var m = Regional.MatchSlots(new[] { a, b, c }, new[] { (12, "OutlanderCivil"), (9, "TribeCivil"), (5, "OutlanderCivil") });
        Assert.Same(a, m[5]);
        Assert.Same(c, m[12]);
        Assert.Same(b, m[9]);
    }

    [Fact]
    public void Quotas_SumAndProportion()
    {
        var q = Regional.Quotas(100, new Dictionary<int, int> { [1] = 10, [2] = 40, [3] = 50 },
            new Dictionary<int, string[]> { [2] = new[] { "a" }, [3] = new[] { "b" } },
            new Dictionary<string, int> { ["a"] = 60, ["b"] = 30 });
        Assert.Equal(10, q[1]);
        Assert.Equal(60, q[2]);
        Assert.Equal(30, q[3]);
    }

    [Fact]
    public void Quotas_NeverZeroForPower()
    {
        var q = Regional.Quotas(10, new Dictionary<int, int> { [2] = 5, [3] = 5 },
            new Dictionary<int, string[]> { [2] = new[] { "a" }, [3] = new[] { "b" } },
            new Dictionary<string, int> { ["a"] = 100, ["b"] = 0 });
        Assert.Equal(1, q[3]);
        Assert.Equal(10, q[2] + q[3]);
    }

    [Fact]
    public void ParseTown_NewFormat()
    {
        var t = Regional.ParseTown("123 50000 portugal Lisbon");
        Assert.Equal(123, t.Tile);
        Assert.Equal(50000f, t.Pop);
        Assert.Equal("portugal", t.Land);
        Assert.Equal("Lisbon", t.Name);
    }

    [Fact]
    public void ParseTown_OldFormat()
    {
        var t = Regional.ParseTown("123 50000 Lisbon");
        Assert.Null(t.Land);
        Assert.Equal("Lisbon", t.Name);
    }

    [Fact]
    public void ParseTown_UnknownLand()
    {
        var t = Regional.ParseTown("123 5 - Sao Tome");
        Assert.Null(t.Land);
        Assert.Equal("Sao Tome", t.Name);
    }

    [Fact]
    public void WeightedDraw_FollowsWeights()
    {
        var d = new WeightedDraw(new[] { 10, 20 }, new[] { 1f, 3f });
        var rng = new System.Random(1);
        int twenty = Enumerable.Range(0, 4000).Count(_ => d.Draw(() => (float)rng.NextDouble(), _ => true) == 20);
        Assert.InRange(twenty, 2800, 3200);
    }

    [Fact]
    public void WeightedDraw_SkipsZeroWeightAndRejected()
    {
        var d = new WeightedDraw(new[] { 1, 2, 3 }, new[] { 0f, 5f, 1f });
        Assert.Equal(2, d.Count);
        var rng = new System.Random(2);
        Assert.Equal(3, d.Draw(() => (float)rng.NextDouble(), t => t != 2));
    }

    [Fact]
    public void WeightedDraw_FindsTheLastFreeItemInABigPool()
    {
        var items = Enumerable.Range(0, 100_000).ToArray();
        var d = new WeightedDraw(items, items.Select(_ => 1f).ToArray());
        var rng = new System.Random(3);
        Assert.Equal(77_777, d.Draw(() => (float)rng.NextDouble(), t => t == 77_777));
        Assert.Equal(-1, d.Draw(() => (float)rng.NextDouble(), _ => false));
    }

    [Fact]
    public void WeightedDraw_EmptyPool()
    {
        var d = new WeightedDraw(new int[0], new float[0]);
        Assert.Equal(0, d.Count);
        Assert.Equal(-1, d.Draw(() => 0.5f, _ => true));
    }
}
