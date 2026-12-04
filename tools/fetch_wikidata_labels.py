# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fetch named natural features from Wikidata (CC0) -> data/wikidata_labels.json.

One query per feature class: items that are an instance of the class (or a subclass), with
coordinates, an English label, their area when known, and their sitelink count (how many
Wikipedias have an article: the importance rank). build_preset.py merges these with the
Natural Earth labels. Re-run to refresh; the result is cached, the build never goes online.

usage: fetch_wikidata_labels.py [min_sitelinks]"""
import json, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_SL = int(sys.argv[1]) if len(sys.argv) > 1 else 20
CLASSES = {   # wikidata class -> our kind (instances of the class or of its direct subclasses)
    "Q4421": "forest", "Q46831": "range", "Q8514": "desert", "Q75520": "plateau", "Q160091": "plain",
    "Q170321": "wetland", "Q166735": "wetland", "Q1970725": "region", "Q34763": "peninsula",
    "Q33837": "archipelago", "Q39816": "valley", "Q190429": "depression",
}
SUBCLASSES = "SELECT ?c WHERE { ?c wdt:P279 wd:%s }"
QUERY = """
SELECT ?item ?label ?coord ?area ?unit ?sl WHERE {
  VALUES ?t { %s }
  ?item wdt:P31 ?t ; wikibase:sitelinks ?sl . FILTER(?sl >= %d)
  # not a country, province or city (island countries are "archipelagos" too)
  FILTER NOT EXISTS { ?item wdt:P31/wdt:P279* wd:Q56061 }
  FILTER NOT EXISTS { ?item wdt:P31/wdt:P279* wd:Q486972 }
  FILTER NOT EXISTS { ?item wdt:P31/wdt:P279* wd:Q6256 }
  ?item wdt:P625 ?coord .
  ?item rdfs:label ?label . FILTER(LANG(?label) = "en")
  OPTIONAL { ?item p:P2046/psv:P2046 [ wikibase:quantityAmount ?area ; wikibase:quantityUnit ?unit ] . }
}"""
UNIT_KM2 = {"http://www.wikidata.org/entity/Q712226": 1.0, "http://www.wikidata.org/entity/Q35852": 0.01,
            "http://www.wikidata.org/entity/Q25343": 1e-6, "http://www.wikidata.org/entity/Q232291": 2.59}


def run(q):
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": "rimworld-earth-preset-builder/0.1 (map labels; non-commercial)"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["results"]["bindings"]
        except Exception as e:
            print(f"   retry after {e}"); time.sleep(10 * (attempt + 1))
    return []


out = {}
for cls, kind in CLASSES.items():
    subs = [b["c"]["value"].rsplit("/", 1)[1] for b in run(SUBCLASSES % cls)]
    types = " ".join("wd:" + c for c in [cls] + subs[:150])
    rows = run(QUERY % (types, MIN_SL))
    n0 = len(out)
    for b in rows:
        qid = b["item"]["value"].rsplit("/", 1)[1]
        pt = b["coord"]["value"]
        if not pt.startswith("Point("): continue
        lon, lat = map(float, pt[6:-1].split())
        area = None
        if "area" in b and b.get("unit", {}).get("value") in UNIT_KM2:
            area = float(b["area"]["value"]) * UNIT_KM2[b["unit"]["value"]]
        e = out.setdefault(qid, dict(qid=qid, name=b["label"]["value"], kind=kind, lon=lon, lat=lat, area_km2=None, sitelinks=int(b["sl"]["value"])))
        if area and (e["area_km2"] is None or area > e["area_km2"]): e["area_km2"] = area
    print(f"{kind:12s} {cls} (+{len(subs)} subclasses): {len(rows)} rows, {len(out) - n0} new items", flush=True)
    time.sleep(2)
dst = ROOT / "data/wikidata_labels.json"
json.dump({"source": "Wikidata (CC0), fetched by tools/fetch_wikidata_labels.py", "min_sitelinks": MIN_SL,
           "items": sorted(out.values(), key=lambda e: -e["sitelinks"])}, open(dst, "w"), ensure_ascii=False, indent=0)
print(f"{len(out)} items -> {dst}")
