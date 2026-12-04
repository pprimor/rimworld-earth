"""Decode a Worldbuilder TerrainData.xml: print per-layer byte length and value stats."""
import base64, sys, zlib, re, struct, collections
txt = open(sys.argv[1], encoding="utf-8-sig").read()
for name, body in re.findall(r"<(tile\w+Deflate)>(.*?)</\1>", txt, re.S):
    raw = base64.b64decode("".join(body.split()))
    try:
        data = zlib.decompress(raw, -15)
    except Exception as e:
        data = zlib.decompress(raw)
    print(f"{name:32s} compressed={len(raw):9d} raw={len(data):9d}  first={data[:12].hex()}")
