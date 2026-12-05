"""Optional terrain check with Copernicus DEM GLO-30 (does NOT change the flood mask).

Flooded pixels that sit on steep slopes or well above the surrounding flood water
are physically implausible and would point to false positives (radar shadow,
smooth surfaces). This module measures how much of the mapped flood falls into
those classes so we can decide whether a terrain filter is worth adding.

Steps:
  1. download(): fetch the public GLO-30 COG tile covering the AOI into data/extra/.
  2. Resample the DEM (bilinear) onto the data pack grid (10 m, EPSG:32642).
  3. Slope (degrees) from the resampled DEM.
  4. "Height above local flood water" (HAND-like proxy without a drainage network):
     the 10th percentile of flooded-pixel elevation in 100 m blocks, gaps filled from
     the nearest block, smoothed with a 1 km moving minimum-of-percentiles, then
     elevation minus that local water level.
  5. Write outputs/terrain_check.csv and figures in notebooks/figures/.

GLO-30 is a surface model (includes trees and buildings) with ~30 m posting and a few
metres of vertical noise, so thresholds here must be generous.

Run:  python -m src.flood.terrain
"""
from __future__ import annotations

import urllib.request
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import Resampling, reproject
from scipy import ndimage

from src.common import paths as P
from src.flood import io

TILE = "Copernicus_DSM_COG_10_N40_00_E068_00_DEM"
DEM_URL = f"https://copernicus-dem-30m.s3.amazonaws.com/{TILE}/{TILE}.tif"
EXTRA_DIR = P.ROOT / "data" / "extra"
DEM_PATH = EXTRA_DIR / f"{TILE}.tif"
OUT_TERRAIN = P.OUTPUT_DIR / "terrain_check.csv"
FIG_DIR = P.ROOT / "notebooks" / "figures"

SLOPE_LIMITS_DEG = (2.0, 5.0)
HEIGHT_LIMITS_M = (3.0, 5.0, 10.0)


def download(force: bool = False) -> Path | None:
    """Fetch the GLO-30 tile (≈ 30 MB). Returns the path, or None if offline."""
    if DEM_PATH.exists() and not force:
        return DEM_PATH
    EXTRA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DEM_PATH.with_suffix(".part")
    try:
        urllib.request.urlretrieve(DEM_URL, tmp)
        tmp.replace(DEM_PATH)
        return DEM_PATH
    except Exception as exc:  # no internet, proxy, etc.
        print(f"[terrain] DEM download failed ({exc}); terrain check skipped.")
        tmp.unlink(missing_ok=True)
        return None


def dem_on_grid(dem_path: Path) -> np.ndarray:
    prof = io.grid_profile()
    out = np.full((prof["height"], prof["width"]), np.nan, dtype="float32")
    with rasterio.open(dem_path) as src:
        reproject(
            source=rasterio.band(src, 1),
            destination=out,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=src.nodata,
            dst_transform=prof["transform"],
            dst_crs=P.CRS,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
    return out


def slope_deg(dem: np.ndarray, res: float = 10.0) -> np.ndarray:
    gy, gx = np.gradient(dem, res)
    return np.degrees(np.arctan(np.hypot(gx, gy))).astype("float32")


def local_water_level(dem: np.ndarray, flood: np.ndarray, block: int = 10, window_blocks: int = 11) -> np.ndarray:
    """Local flood-water surface: block-wise p10 of flooded elevations, gap-filled, smoothed."""
    h, w = dem.shape
    hb, wb = -(-h // block), -(-w // block)
    pad = ((0, hb * block - h), (0, wb * block - w))
    z = np.pad(np.where(flood, dem, np.nan), pad, constant_values=np.nan)
    blocks = z.reshape(hb, block, wb, block).transpose(0, 2, 1, 3).reshape(hb, wb, -1)
    counts = np.sum(~np.isnan(blocks), axis=2)
    with warnings.catch_warnings():  # blocks with no flood pixels are all-NaN by design
        warnings.simplefilter("ignore", RuntimeWarning)
        p10 = np.nanpercentile(blocks, 10, axis=2)
    p10[counts < 5] = np.nan
    has = ~np.isnan(p10)
    if not has.any():
        return np.full_like(dem, np.nan)
    _, idx = ndimage.distance_transform_edt(~has, return_indices=True)
    filled = p10[idx[0], idx[1]]
    level = ndimage.minimum_filter(ndimage.uniform_filter(filled, 3), size=window_blocks)
    up = np.repeat(np.repeat(level, block, axis=0), block, axis=1)[:h, :w]
    return up.astype("float32")


def _plot(dem, flood, valid, hag, out_dir: Path) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    step = 4
    d = np.where(valid, dem, np.nan)[::step, ::step]
    f = np.where(flood, 1.0, np.nan)[::step, ::step]
    fig, ax = plt.subplots(figsize=(8, 8))
    im = ax.imshow(d, cmap="terrain")
    ax.imshow(f, cmap="Blues", vmin=0, vmax=1.3, alpha=0.75)
    ax.set_title("Copernicus DEM GLO-30 (m) with likely new flooding (blue)")
    ax.set_axis_off()
    fig.colorbar(im, ax=ax, shrink=0.7, label="Elevation (m)")
    p = out_dir / "terrain_dem_flood.png"
    fig.savefig(p, dpi=120, bbox_inches="tight")
    plt.close(fig)
    paths.append(p)

    fig, ax = plt.subplots(figsize=(7, 4))
    vals = hag[flood & np.isfinite(hag)]
    ax.hist(np.clip(vals, -10, 20), bins=120, color="#2b6cb0")
    for lim in HEIGHT_LIMITS_M:
        ax.axvline(lim, color="crimson", ls="--", lw=1)
    ax.set_xlabel("Height above local flood-water level (m, clipped to [-10, 20])")
    ax.set_ylabel("Flooded pixels (10 m)")
    ax.set_title("Flooded pixels vs. height above local water")
    p = out_dir / "terrain_height_above_water.png"
    fig.savefig(p, dpi=120, bbox_inches="tight")
    plt.close(fig)
    paths.append(p)
    return paths


def run(params: dict | None = None, make_figures: bool = True) -> dict:
    dem_path = download()
    if dem_path is None:
        return {"terrain_check": "skipped (DEM unavailable)"}

    dem = dem_on_grid(dem_path)
    flood, valid = io.read_flood_mask()
    valid &= np.isfinite(dem)
    flood &= valid
    land = valid & ~flood
    slope = slope_deg(dem)
    hag = dem - local_water_level(dem, flood)

    rows = []

    def add(metric, value, unit, note=""):
        rows.append({"metric": metric, "value": round(float(value), 2), "unit": unit, "notes": note})

    for name, m in (("flooded", flood), ("non_flooded_land", land)):
        z = dem[m]
        add(f"elevation_p50_{name}", np.median(z), "m", "Copernicus DEM GLO-30 (DSM), bilinear to 10 m")
        add(f"elevation_p05_{name}", np.percentile(z, 5), "m")
        add(f"elevation_p95_{name}", np.percentile(z, 95), "m")
        add(f"slope_p95_{name}", np.percentile(slope[m], 95), "deg")
    flood_ha = flood.sum() * io.PIXEL_AREA_HA
    add("flooded_area_checked", flood_ha, "ha")
    for lim in SLOPE_LIMITS_DEG:
        ha = (flood & (slope > lim)).sum() * io.PIXEL_AREA_HA
        add(f"flooded_on_slope_gt_{lim:g}deg", ha, "ha", f"{100 * ha / flood_ha:.2f}% of flooded area")
    for lim in HEIGHT_LIMITS_M:
        ha = (flood & (hag > lim)).sum() * io.PIXEL_AREA_HA
        add(f"flooded_gt_{lim:g}m_above_local_water", ha, "ha", f"{100 * ha / flood_ha:.2f}% of flooded area")

    # Dev points only (never validation labels).
    import geopandas as gpd

    dev = gpd.read_file(P.DEV_POINTS).to_crs(P.CRS)
    prof = io.grid_profile()
    r, c = rasterio.transform.rowcol(prof["transform"], dev.geometry.x, dev.geometry.y)
    dev_rows = []
    for (_, d), ri, ci in zip(dev.iterrows(), r, c):
        dev_rows.append(
            {
                "point_id": d.get("point_id"),
                "label": d["label"],
                "elev_m": round(float(dem[ri, ci]), 1),
                "slope_deg": round(float(slope[ri, ci]), 2),
                "height_above_local_water_m": round(float(hag[ri, ci]), 2),
                "mapped_flood": bool(flood[ri, ci]),
            }
        )

    OUT_TERRAIN.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(OUT_TERRAIN, index=False)
    figs = _plot(dem, flood, valid, hag, FIG_DIR) if make_figures else []
    return {"summary": pd.DataFrame(rows), "dev_points": pd.DataFrame(dev_rows), "figures": figs}


if __name__ == "__main__":
    res = run()
    if "summary" in res:
        print(res["summary"].to_string(index=False))
        print(res["dev_points"].to_string(index=False))
        print("figures:", *res["figures"], sep="\n  ")
    else:
        print(res)
