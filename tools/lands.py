"""The 67 lands of the regional factions (docs/superpowers/specs/2026-12-06-regional-factions-design.md):
which land a town belongs to, from its country (Natural Earth ADM0_A3), province (ADM1NAME) and
position. Survival chances, peoples and powers live in mod/Factions/Factions.xml."""

_COUNTRIES = {
    # europe
    "portugal": "PRT", "france": "FRA MCO AND", "low_countries": "NLD BEL LUX",
    "britain": "GBR IMN", "ireland": "IRL", "germany": "DEU", "alpine": "CHE AUT LIE",
    "italy": "ITA SMR VAT MLT", "norden": "NOR SWE DNK ISL FRO SJM", "baltic": "FIN EST LVA LTU ALD",
    "poland": "POL", "danubia": "CZE SVK HUN SVN",
    "balkans": "HRV BIH SRB MNE MKD ALB KOS XKX ROU MDA BGR", "greece": "GRC CYP CYN",
    "ruthenia": "UKR BLR",
    # asia
    "anatolia": "TUR", "caucasus": "GEO ARM AZE", "levant": "SYR LBN ISR PSE PSX JOR",
    "mesopotamia": "IRQ KWT", "persia": "IRN", "arabia": "SAU YEM OMN ARE QAT BHR",
    "turan": "KAZ UZB TKM KGZ TJK", "khorasan": "AFG PAK", "bengal": "BGD", "mongolia": "MNG",
    "korea": "KOR PRK", "japan": "JPN", "indochina": "VNM LAO KHM THA MMR",
    "nusantara": "IDN MYS SGP BRN TLS", "philippines": "PHL",
    # africa
    "maghreb": "MAR DZA TUN ESH SAH LBY", "egypt": "EGY", "sahel": "MRT MLI NER TCD BFA",
    "guinea_coast": "SEN GMB GNB GIN SLE LBR CIV GHA TGO BEN CPV", "nigeria": "NGA CMR",
    "nile_horn": "SDN SSD ETH ERI DJI SOM SOL", "east_africa": "KEN TZA UGA RWA BDI",
    "congo": "COD COG CAF GAB GNQ AGO STP", "zambezi": "ZMB ZWE MWI MOZ MDG COM SYC MUS",
    "cape": "ZAF LSO SWZ NAM BWA",
    # americas
    "mexico": "MEX",
    "central_caribbean": "GTM BLZ SLV HND NIC CRI PAN ABW ATG BHS BRB BMU CUB CUW CYM DMA DOM GRD "
                         "HTI JAM KNA LCA PRI TCA TTO VCT VIR",
    "gran_colombia": "COL VEN ECU GUY SUR GUF", "andes": "PER BOL CHL", "plata": "ARG URY PRY FLK SGS",
    "far_north": "GRL",
    # oceania
    "australia": "AUS", "aotearoa": "NZL",
    "pacific": "PNG SLB VUT FJI NCL ASM COK FSM GUM KIR MHL MNP NIU PLW PYF TKL TON TUV WSM",
}
_BY_COUNTRY = {c: land for land, cs in _COUNTRIES.items() for c in cs.split()}

_CONTINENT = {
    "europe": "portugal castile catalonia france low_countries britain ireland germany alpine italy norden "
              "baltic poland danubia balkans greece ruthenia muscovy",
    "asia": "anatolia caucasus levant mesopotamia persia arabia turan khorasan hindustan deccan bengal mongolia "
            "inner_asia north_china south_china korea japan indochina nusantara philippines siberia_west siberia_east",
    "africa": "maghreb egypt sahel guinea_coast nigeria nile_horn east_africa congo zambezi cape",
    "americas": "us_northeast us_south us_plains us_west alaska canada far_north mexico central_caribbean "
                "gran_colombia andes plata brazil_coast amazon",
    "oceania": "australia aotearoa pacific",
}
LANDS = [{"id": land, "continent": cont} for cont, lands in _CONTINENT.items() for land in lands.split()]

_CATALONIA = {"Cataluña", "Comunidad Valenciana", "Islas Baleares", "Aragón"}
_INNER_ASIA = ("Xinjiang", "Xizang", "Qinghai")


def land_of(adm0, adm1, lon, lat):
    """Land id of a place, or None (Antarctica, unknown country)."""
    if adm0 == "GIB":
        return "castile"
    if adm0 == "ESP":
        return "catalonia" if adm1 in _CATALONIA else "castile"
    if adm0 == "RUS":
        if lon < 0 or lon >= 100: return "siberia_east"      # Chukotka crosses the antimeridian
        return "muscovy" if lon < 50 else "siberia_west"
    if adm0 == "USA":
        if lon < -130 and lat > 50: return "alaska"
        if lon <= -105 or lat < 25: return "us_west"          # Hawaii with the west
        if lat < 37: return "us_south"
        return "us_northeast" if lon > -90 else "us_plains"
    if adm0 == "CAN":
        return "far_north" if lat >= 60 else "canada"
    if adm0 == "IND":
        return "hindustan" if lat >= 21 else "deccan"
    if adm0 in ("NPL", "BTN"):
        return "hindustan"
    if adm0 in ("LKA", "MDV"):
        return "deccan"
    if adm0 == "BRA":
        return "brazil_coast" if lon > -50 else "amazon"
    if adm0 == "CHN":
        if (adm1 or "").startswith(_INNER_ASIA): return "inner_asia"
        return "north_china" if lat >= 32 else "south_china"
    if adm0 in ("TWN", "HKG", "MAC"):
        return "south_china"
    return _BY_COUNTRY.get(adm0)
