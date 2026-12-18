# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Download GeoNames' towns of 1,000+ people (cities1000) and its country table into
data/geonames/, for the faction base sites. GeoNames, geonames.org, CC BY 4.0."""
import io
import pathlib
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data/geonames"
BASE = "https://download.geonames.org/export/dump/"


def fetch(name):
    with urllib.request.urlopen(BASE + name, timeout=120) as r:
        return r.read()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if not (OUT / "cities1000.txt").exists():
        with zipfile.ZipFile(io.BytesIO(fetch("cities1000.zip"))) as z:
            z.extract("cities1000.txt", OUT)
    if not (OUT / "countryInfo.txt").exists():
        (OUT / "countryInfo.txt").write_bytes(fetch("countryInfo.txt"))
    print(f"{OUT}: " + ", ".join(f"{p.name} {p.stat().st_size // 1024} KB" for p in sorted(OUT.iterdir())))


if __name__ == "__main__":
    main()
