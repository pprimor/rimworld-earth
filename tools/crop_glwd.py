# /// script
# dependencies = ["numpy", "rasterio"]
# ///
"""Crop GLWD v2 (Lehner et al. 2025, CC BY 4.0) area_pct + main_class to a box -> data/glwd/<name>.npz.
The full grids are ~1 GB and may not be redistributed whole; only the crop is kept."""
import sys, numpy as np, rasterio, pathlib
from rasterio.windows import from_bounds
src_dir, name, x0, x1, y0, y1 = sys.argv[1], sys.argv[2], *map(float, sys.argv[3:7])
out = {}
for layer in ("area_pct", "main_class"):
    with rasterio.open(f"{src_dir}/GLWD_v2_0_combined_classes/GLWD_v2_0_{layer}.tif") as src:
        win = from_bounds(x0, y0, x1, y1, src.transform).round_offsets().round_lengths()
        out[layer] = src.read(1, window=win)
        t = src.window_transform(win)
out["transform"] = np.array([t.a, t.b, t.c, t.d, t.e, t.f])
dst = pathlib.Path(__file__).resolve().parents[1] / "data/glwd" / f"{name}.npz"
dst.parent.mkdir(exist_ok=True)
np.savez_compressed(dst, **out)
print(dst, out["area_pct"].shape, out["area_pct"].dtype, out["main_class"].dtype, dst.stat().st_size // 1_000_000, "MB")
