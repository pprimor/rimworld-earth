# /// script
# dependencies = ["numpy", "rasterio"]
# ///
"""Aggregate GLWD v2 (Lehner et al. 2025, CC BY 4.0) to a coarse global grid of vegetated-wetland
cover -> data/glwd/<name>.npz with veg_pct and flood_pct (uint8, 0..100) and transform.
flood_pct leaves out the seasonally *saturated* classes (14, 15, 18, 19: waterlogged soil, no
standing water), which in drylands is mostly irrigated farmland (the Tigris at Kut).
A pixel counts area_pct/100 when its main class is a vegetated wetland (same classes as
WETLAND_VEG in build_preset.py); the coarse cell is the mean of its pixels. This is a derived
summary, so the full grid (which may not be redistributed whole) need not be kept.

usage: aggregate_glwd.py <src_dir> <name> <factor>   (factor 12 turns 15" pixels into 3' cells)"""
import sys, pathlib, numpy as np, rasterio
from rasterio.windows import Window

src_dir, name, f = sys.argv[1], sys.argv[2], int(sys.argv[3])
veg = np.zeros(256, bool); veg[8:20] = True; veg[22:32] = True
flood = veg.copy(); flood[[14, 15, 18, 19]] = False
d = f"{src_dir}/GLWD_v2_0_combined_classes/GLWD_v2_0_"
with rasterio.open(d + "area_pct.tif") as sp, rasterio.open(d + "main_class.tif") as sc:
    assert sp.shape == sc.shape and sp.transform == sc.transform
    H, W = sp.shape; t = sp.transform
    out = np.zeros((H // f, W // f), np.uint8); out_f = np.zeros_like(out)
    step = f * 100
    for r0 in range(0, (H // f) * f, step):
        h = min(step, (H // f) * f - r0)
        win = Window(0, r0, (W // f) * f, h)
        pct = sp.read(1, window=win).astype(np.float32)
        cls = sc.read(1, window=win)
        pct[pct > 100] = 0.0
        for arr, mask in ((out, veg), (out_f, flood)):
            blk = np.where(mask[cls], pct, 0.0).reshape(h // f, f, W // f, f).mean(axis=(1, 3))
            arr[r0 // f: r0 // f + h // f] = np.rint(blk).astype(np.uint8)
        print(f"\r{r0 + h}/{H}", end="", flush=True)
tr = np.array([t.a * f, 0.0, t.c, 0.0, t.e * f, t.f])
dst = pathlib.Path(__file__).resolve().parents[1] / "data/glwd" / f"{name}.npz"
np.savez_compressed(dst, veg_pct=out, flood_pct=out_f, transform=tr)
print(f"\n{dst} {out.shape} {dst.stat().st_size // 1_000_000} MB, mean {out.mean():.2f}%")
