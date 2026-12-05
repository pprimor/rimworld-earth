# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""How well known each Natural Earth name is around the world, not only in English: page views
of its article in the ten most-read Wikipedias, as a share of that language's readers of all
the names, averaged over the languages (each language counts the same).

    uv run tools/rank_names.py [N]   ->  data/ne_pageviews_multi.json, out/top_natural_earth.txt (top N, default 300)

Articles come from each feature's WIKIDATAID (Wikidata sitelinks). Views are the last 60 days,
scaled to a year. Resumes from data/.pageviews_multi_cache.json if interrupted."""
import json, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGS = ["en", "es", "de", "ja", "ru", "fr", "zh", "pt", "it", "ar"]
UA = {"User-Agent": "rimworld-earth-preset-builder/0.1 (map labels; non-commercial)"}
CACHE = ROOT / "data/.pageviews_multi_cache.json"
OUT = ROOT / "data/ne_pageviews_multi.json"
SOURCES = [("ne_10m_geography_regions_polys", "NAME", "NAME_EN", "FEATURECLA", "WIKIDATAID"),
           ("ne_10m_geography_marine_polys", "name", "name_en", "featurecla", "wikidataid"),
           ("ne_10m_lakes", "name", "name_en", "featurecla", "wikidataid")]


def nice(n):
    n = " ".join((n or "").split())
    if n.isupper():
        small = {"of", "the", "de", "del", "and", "da", "do", "al"}
        n = " ".join(w if i and w in small else w.capitalize() for i, w in enumerate(n.lower().split()))
    n = re.sub(r"\bIs\.$", "Islands", n); n = re.sub(r"\bI\.$", "Island", n)
    return n[:1].upper() + n[1:]


def key(n): return re.sub(r"[^a-z0-9]", "", nice(n).lower())


def get(url, data=None):
    for attempt in range(10):
        try:
            req = urllib.request.Request(url, data=data, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(float(e.headers.get("retry-after") or 5 * (attempt + 1)) + 1)
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5 * (attempt + 1))
    raise SystemExit(f"gave up on {url[:80]}")


def sitelinks(qids):
    """{qid: {lang: title}} for LANGS."""
    out = {}
    sites = " ".join(f"<https://{l}.wikipedia.org/>" for l in LANGS)
    for i in range(0, len(qids), 300):
        q = ("SELECT ?item ?site ?title WHERE { VALUES ?item { " + " ".join("wd:" + x for x in qids[i:i + 300]) +
             " } VALUES ?site { " + sites + " } ?a schema:about ?item ; schema:isPartOf ?site ; schema:name ?title }")
        rows = get("https://query.wikidata.org/sparql", urllib.parse.urlencode({"query": q, "format": "json"}).encode())["results"]["bindings"]
        for b in rows:
            lang = b["site"]["value"].split("//")[1].split(".")[0]
            out.setdefault(b["item"]["value"].rsplit("/", 1)[1], {})[lang] = b["title"]["value"]
        print(f"  sitelinks {min(i + 300, len(qids))}/{len(qids)}", flush=True); time.sleep(1)
    return out


def views(lang, titles):
    """{title: views a year} on one Wikipedia, 50 titles a request."""
    out = {}
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        q = {"action": "query", "prop": "pageviews", "titles": "|".join(batch), "redirects": 1, "format": "json", "formatversion": 2}
        alias, per = {t: t for t in batch}, {}
        while True:
            r = get(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(q)) or {}
            qr = r.get("query", {})
            for x in qr.get("normalized", []) + qr.get("redirects", []):
                for t, a in alias.items():
                    if a == x["from"]: alias[t] = x["to"]
            for pg in qr.get("pages", []):
                pv = pg.get("pageviews")
                if pv: per[pg["title"]] = round(sum(v or 0 for v in pv.values()) * 365 / len(pv))
            if "continue" not in r: break
            q.update(r["continue"]); time.sleep(0.3)
        for t in batch: out[t] = per.get(alias[t], 0)
        time.sleep(0.3)
    return out


feat = {}
for fn, nk, ek, ck, qk in SOURCES:
    for f in json.load(open(ROOT / f"data/{fn}.geojson"))["features"]:
        p = f["properties"]
        n = nice(p.get(ek) or p.get(nk) or "")
        if not n or not f["geometry"]: continue
        e = feat.setdefault(key(n), {"name": n, "cls": str(p.get(ck) or "").lower(), "qids": []})
        if p.get(qk) and p[qk] not in e["qids"]: e["qids"].append(p[qk])
qids = sorted({q for e in feat.values() for q in e["qids"]})
print(f"{len(feat)} names, {len(qids)} Wikidata items", flush=True)

cache = json.load(open(CACHE)) if CACHE.exists() else {}
if "titles" not in cache:
    cache["titles"] = sitelinks(qids); json.dump(cache, open(CACHE, "w"))
for lang in LANGS:
    if lang in cache: continue
    t2q = {}
    for q, ts in cache["titles"].items():
        if lang in ts: t2q.setdefault(ts[lang], []).append(q)
    v = views(lang, list(t2q))
    cache[lang] = {q: v[t] for t, qs in t2q.items() for q in qs}
    json.dump(cache, open(CACHE, "w")); print(f"  {lang}: {len(t2q)} articles", flush=True)

per_q = {q: {l: cache[l].get(q, 0) for l in LANGS} for q in qids}
json.dump({"source": f"Wikipedia page views a year in {', '.join(LANGS)} (last 60 days, scaled), fetched {time.strftime('%Y-%m-%d')}, by Natural Earth WIKIDATAID",
           "views": per_q}, open(OUT, "w"), indent=0)

# a name's views per language = its best item (some names have several polygons / items)
tot = {l: sum(v[l] for v in per_q.values()) or 1 for l in LANGS}
for e in feat.values():
    e["lang"] = {l: max([per_q[q][l] for q in e["qids"]] or [0]) for l in LANGS}
    e["score"] = sum(e["lang"][l] / tot[l] for l in LANGS) / len(LANGS)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 300
have = {key(l["name"]) for l in json.load(open(ROOT / "data/labels_manual.json"))["labels"]}
top = sorted(feat.values(), key=lambda e: -e["score"])[:N]
(ROOT / "out").mkdir(exist_ok=True)
with open(ROOT / "out/top_natural_earth.txt", "w") as o:
    o.write("rank\tname\tclass\tscore_per_million\ten_views\tlanguages_with_article\thave\n")
    for i, e in enumerate(top, 1):
        o.write(f"{i}\t{e['name']}\t{e['cls']}\t{e['score'] * 1e6:.0f}\t{e['lang']['en']}\t{sum(1 for l in LANGS if e['lang'][l])}\t{'HAVE' if key(e['name']) in have else ''}\n")
print(f"top {N} -> out/top_natural_earth.txt ({sum(key(e['name']) in have for e in top)} already labelled)")
