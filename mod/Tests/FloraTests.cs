using System.Xml;
using RealEarth.Core;
using Xunit;

public class FloraTests
{
    static readonly string RangesXml = Path.Combine(AppContext.BaseDirectory, "../../../../Flora/PlantRanges.xml");

    static FaunaRanges Shipped() { var d = new XmlDocument(); d.Load(RangesXml); return FaunaRanges.Parse(d, "plant", "def"); }

    [Fact]
    public void Clivia_OnlyInSouthernAfrica()
    {
        var r = Shipped();
        Assert.True(r.Allowed("Plant_Clivia", "africa", -30));   // KwaZulu-Natal
        Assert.False(r.Allowed("Plant_Clivia", "americas", -3)); // Amazon
        Assert.False(r.Allowed("Plant_Clivia", "africa", 2));    // Congo, north of the equator
    }

    [Fact]
    public void Rainforest_Trees_ByContinent()
    {
        var r = Shipped();
        Assert.True(r.Allowed("Plant_TreeCecropia", "americas", -3));
        Assert.False(r.Allowed("Plant_TreeCecropia", "africa", 0));
        Assert.False(r.Allowed("Plant_TreeTeak", "americas", -3));
        Assert.False(r.Allowed("Plant_Rafflesia", "americas", -3));
        Assert.True(r.Allowed("Plant_Rafflesia", "asia", 1));
        Assert.False(r.Allowed("VCE_OrangeTree", "americas", -3)); // Vanilla Plants Expanded, patched in
        Assert.False(r.Allowed("VCE_BananaTree", "americas", -3));
    }

    [Fact]
    public void Unlisted_GrowAnywhere()
    {
        var r = Shipped();
        Assert.True(r.Allowed("Plant_Grass", "oceania", -30));
        Assert.True(r.Allowed("Plant_HealrootWild", "americas", -3));
        Assert.True(r.Allowed("Plant_TreePalm", "africa", 0));
    }

    [Fact]
    public void Shipped_File_HasNoAnimalsOrDuplicates()
    {
        var d = new XmlDocument(); d.Load(RangesXml);
        var defs = d.DocumentElement.SelectNodes("plant").Cast<XmlElement>().Select(e => e.GetAttribute("def")).ToList();
        Assert.Equal(defs.Count, defs.Distinct().Count());
        Assert.All(defs, x => Assert.False(string.IsNullOrEmpty(x)));
        Assert.Equal(0, d.DocumentElement.SelectNodes("animal").Count);
    }
}
