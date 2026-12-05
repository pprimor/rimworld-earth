# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""How well known each map label is: English Wikipedia page views over a year (0 when there is
no English article).

- Wikidata labels: `views` in data/wikidata_labels.json
- Natural Earth regions, seas and lakes (by their WIKIDATAID): data/ne_pageviews.json {qid: views}

Sitelink counts overrate obscure places: bots wrote articles for every Antarctic range in
Cebuano, Swedish and Waray (Belgica Mountains has 15). Page views count readers.
Re-run after fetch_wikidata_labels.py; the build never goes online. Resumes from
data/.pageviews_cache.json if interrupted.

usage: fetch_pageviews.py [--ne-only]"""
import json, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data/wikidata_labels.json"
NE_OUT = ROOT / "data/ne_pageviews.json"
CACHE = ROOT / "data/.pageviews_cache.json"
UA = {"User-Agent": "rimworld-earth-preset-builder/0.1 (map labels; non-commercial)"}
# Natural Earth features the build may label (see build_labels: tier 2 reaches these ranks)
NE_FILES = [("ne_10m_geography_regions_polys", "WIKIDATAID", "SCALERANK", 5),
            ("ne_10m_geography_marine_polys", "wikidataid", "scalerank", 6),
            ("ne_10m_lakes", "wikidataid", "scalerank", 4)]


def get(url):
    """JSON, None for a missing page; waits out rate limits (HTTP 429) as long as it takes."""
    wait = 2.0
    while True:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if e.code == 429:                                  # anonymous clients get ~1 request/s
                time.sleep(float(e.headers.get("retry-after") or 2) + 0.5); continue
            if wait > 60: raise
        except (urllib.error.URLError, TimeoutError):
            if wait > 60: raise
        time.sleep(wait); wait = min(wait * 2, 120)


def titles_for(qids):
    """{qid: English Wikipedia title}, one SPARQL query per 400 items."""
    out = {}
    for i in range(0, len(qids), 400):
        q = ("SELECT ?item ?title WHERE { VALUES ?item { " + " ".join("wd:" + x for x in qids[i:i + 400]) +
             " } ?a schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?title }")
        body = urllib.parse.urlencode({"query": q, "format": "json"}).encode()
        for attempt in range(6):
            try:
                req = urllib.request.Request("https://query.wikidata.org/sparql", data=body, headers=UA)
                with urllib.request.urlopen(req, timeout=120) as r: rows = json.load(r)["results"]["bindings"]
                break
            except (urllib.error.URLError, TimeoutError) as e:
                print(f"  retry after {e}", flush=True); time.sleep(10 * (attempt + 1))
        else: raise SystemExit("Wikidata query service unavailable")
        for b in rows: out[b["item"]["value"].rsplit("/", 1)[1]] = b["title"]["value"]
        time.sleep(2)
    return out


def views_for(qids):
    """{qid: views a year}, from the last 60 days of daily views (prop=pageviews), 50 articles a
    request; the per-article REST API throttles anonymous clients to one request every few
    seconds. Cached so an interrupted run resumes."""
    got = json.load(open(CACHE)) if CACHE.exists() else {}
    todo = [q for q in dict.fromkeys(qids) if q not in got]
    titles = titles_for(todo)
    print(f"{len(todo)} to fetch, {len(titles)} with an English article", flush=True)
    for q in todo:
        if q not in titles: got[q] = 0
    by_title = {}
    for q, t in titles.items(): by_title.setdefault(t, []).append(q)
    names = list(by_title)
    for i in range(0, len(names), 50):
        batch = names[i:i + 50]
        params = {"action": "query", "prop": "pageviews", "titles": "|".join(batch), "redirects": 1,
                  "format": "json", "formatversion": 2}
        alias, sums = {t: t for t in batch}, {}
        while True:
            r = get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params))
            qr = r.get("query", {})
            for x in qr.get("normalized", []) + qr.get("redirects", []):
                for t, a_ in list(alias.items()):
                    if a_ == x["from"]: alias[t] = x["to"]
            for pg in qr.get("pages", []):
                pv = pg.get("pageviews") or {}
                sums[pg["title"]] = sums.get(pg["title"], 0) + sum(v or 0 for v in pv.values())
                sums.setdefault(pg["title"] + "#days", 0)
                sums[pg["title"] + "#days"] = max(sums[pg["title"] + "#days"], len(pv))
            if "continue" not in r: break
            params.update(r["continue"])
            time.sleep(1)
        for t in batch:
            v, days = sums.get(alias[t], 0), sums.get(alias[t] + "#days", 0)
            for q in by_title[t]: got[q] = round(v * 365 / days) if days else 0
        json.dump(got, open(CACHE, "w")); print(f"  {min(i + 50, len(names))}/{len(names)}", flush=True)
        time.sleep(1)
    return got


if "--ne-only" not in sys.argv:
    data = json.load(open(SRC))
    # only features the build can label: an area in range, or an area-less range, desert or forest
    items = [e for e in data["items"] if (e["area_km2"] is None and e["kind"] in ("range", "desert", "forest"))
             or (e["area_km2"] is not None and 500 <= e["area_km2"] <= 3e6)]
    got = views_for([e["qid"] for e in items])
    for e in items: e["views"] = got[e["qid"]]
    data["views"] = f"English Wikipedia page views a year (last 60 days, scaled), fetched {time.strftime('%Y-%m-%d')}"
    json.dump(data, open(SRC, "w"), ensure_ascii=False, indent=0)
    print(f"wikidata labels: {len(items)} with views", flush=True)

ne = []
for fn, qk, rk, max_rank in NE_FILES:
    for f in json.load(open(ROOT / f"data/{fn}.geojson"))["features"]:
        p = f["properties"]
        if p.get(qk) and p.get(rk) is not None and p[rk] <= max_rank: ne.append(p[qk])
got = views_for(ne)
json.dump({"source": f"English Wikipedia page views a year (last 60 days, scaled), fetched {time.strftime('%Y-%m-%d')}, by Natural Earth WIKIDATAID",
           "views": {q: got[q] for q in sorted(set(ne))}}, open(NE_OUT, "w"), indent=0)
print(f"natural earth: {len(set(ne))} features -> {NE_OUT}")
CACHE.unlink()
