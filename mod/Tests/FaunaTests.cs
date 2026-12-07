using System.Xml;
using RealEarth.Core;
using Xunit;

public class FaunaTests
{
    static readonly string RangesXml = Path.Combine(AppContext.BaseDirectory, "../../../../Fauna/AnimalRanges.xml");

    static FaunaRanges Ranges(string xml) { var d = new XmlDocument(); d.LoadXml(xml); return FaunaRanges.Parse(d); }

    [Fact]
    public void Unlisted_AllowedEverywhere()
    {
        var r = Ranges("<RealEarthFauna><animal race='AEXP_Koala' continents='oceania'/></RealEarthFauna>");
        Assert.True(r.Allowed("Cow", "europe", 40));
    }

    [Fact]
    public void Listed_OnlyOnItsContinents()
    {
        var r = Ranges("<RealEarthFauna><animal race='AEXP_Koala' continents='oceania'/><animal race='AEXP_Alligator' continents='americas asia'/></RealEarthFauna>");
        Assert.False(r.Allowed("AEXP_Koala", "europe", 40));
        Assert.True(r.Allowed("AEXP_Koala", "oceania", -30));
        Assert.False(r.Allowed("AEXP_Alligator", "europe", 40));
        Assert.True(r.Allowed("AEXP_Alligator", "asia", 31));
    }

    [Fact]
    public void Hemisphere_Limits()
    {
        var r = Ranges("<RealEarthFauna><animal race='AEXP_Penguin' continents='americas antarctica' hemisphere='south'/></RealEarthFauna>");
        Assert.False(r.Allowed("AEXP_Penguin", "americas", 60));
        Assert.True(r.Allowed("AEXP_Penguin", "americas", -50));
    }

    [Fact]
    public void Continent_AntarcticaBelow60South()
    {
        Assert.Equal("antarctica", FaunaRanges.ContinentFor("oceania", -70));
        Assert.Equal("oceania", FaunaRanges.ContinentFor("oceania", -40));
        Assert.Null(FaunaRanges.ContinentFor(null, 10));
    }

    [Fact]
    public void Unknown_ContinentAllowsAll()
    {
        var r = Ranges("<RealEarthFauna><animal race='AEXP_Koala' continents='oceania'/></RealEarthFauna>");
        Assert.True(r.Allowed("AEXP_Koala", null, 40));
    }

    [Fact]
    public void Shipped_KnownContinentsAndCoversTheComplaints()
    {
        var d = new XmlDocument(); d.Load(RangesXml);
        var r = FaunaRanges.Parse(d);
        var known = new HashSet<string> { "europe", "asia", "africa", "americas", "oceania", "antarctica" };
        Assert.All(r.All, kv => Assert.All(kv.Value.Continents, c => Assert.Contains(c, known)));
        Assert.False(r.Allowed("AEXP_Koala", "europe", 40));
        Assert.False(r.Allowed("AEXP_Alligator", "europe", 40));
        Assert.True(r.Allowed("WildBoar", "europe", 40));
    }
}
