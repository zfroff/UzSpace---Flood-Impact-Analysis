"""Likely new flooding from the Sentinel-1A pair (2020-04-23 vs 2020-05-05).

Rule (parameters in config/params.yaml, tuned on the 10 dev points only):
  1. Lee speckle filter on each dB image (in linear power).
  2. New water = backscatter DECREASE: post_vv - pre_vv < vv_diff_max_db
     AND post_vv < post_vv_max_db (post image looks like open water).
     AND post_vh - pre_vh < vh_diff_max_db when use_vh is set (on in the
     final config: dVV < -3 dB, post VV < -15 dB, dVH < -1 dB).
  3. Exclude permanent_water_mask == 1, so reservoir drawdown (a backscatter
     increase over the drained margins) can never count as new flooding.
  4. Drop connected patches smaller than min_patch_pixels.
  5. Clip to the pilot boundary.

Run:  python -m src.flood.detect
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

from src.common import paths as P
from src.flood import io

ENL_IW_GRD = 4.4  # equivalent number of looks, Sentinel-1 IW GRDH


def lee_filter_db(db: np.ndarray, window: int = 5, enl: float = ENL_IW_GRD) -> np.ndarray:
    """Classic Lee filter applied in linear power, returned in dB. NaN stays NaN."""
    valid = ~np.isnan(db)
    lin = np.where(valid, 10.0 ** (db / 10.0), 0.0).astype("float64")
    n = ndimage.uniform_filter(valid.astype("float64"), window)
    n = np.maximum(n, 1e-9)
    mean = ndimage.uniform_filter(lin, window) / n
    mean_sq = ndimage.uniform_filter(lin * lin, window) / n
    var = np.maximum(mean_sq - mean * mean, 0.0)
    noise_var = mean * mean / enl
    k = np.clip((var - noise_var) / np.maximum(var, 1e-12), 0.0, 1.0)
    out = mean + k * (lin - mean)
    out = np.where(valid, np.maximum(out, 1e-6), np.nan)
    return (10.0 * np.log10(out)).astype("float32")


def median_filter_db(db: np.ndarray, window: int = 5) -> np.ndarray:
    filled = np.where(np.isnan(db), np.nanmedian(db), db)
    return np.where(np.isnan(db), np.nan, ndimage.median_filter(filled, window)).astype("float32")


def speckle(db: np.ndarray, cfg: dict) -> np.ndarray:
    method = cfg.get("method", "lee")
    if method == "lee":
        return lee_filter_db(db, cfg.get("window", 5))
    if method == "median":
        return median_filter_db(db, cfg.get("window", 5))
    return db


def remove_small_patches(mask: np.ndarray, min_pixels: int, connectivity: int = 8) -> np.ndarray:
    if min_pixels <= 1:
        return mask
    structure = np.ones((3, 3)) if connectivity == 8 else None
    labels, _ = ndimage.label(mask, structure=structure)
    sizes = np.bincount(labels.ravel())
    keep = sizes >= min_pixels
    keep[0] = False
    return keep[labels]


def load_sar(params: dict) -> dict[str, np.ndarray]:
    """Speckle-filtered dB images keyed pre_vv, post_vv, pre_vh, post_vh."""
    files = {"pre_vv": P.PRE_VV, "post_vv": P.POST_VV, "pre_vh": P.PRE_VH, "post_vh": P.POST_VH}
    return {k: speckle(io.read_float(f), params["speckle_filter"]) for k, f in files.items()}


def detect(params: dict, sar: dict[str, np.ndarray] | None = None) -> dict[str, np.ndarray]:
    """Return flood (bool), valid (bool) and the filtered VV/VH change rasters."""
    sar = sar if sar is not None else load_sar(params)
    cd = params["change_detection"]
    d_vv = sar["post_vv"] - sar["pre_vv"]
    d_vh = sar["post_vh"] - sar["pre_vh"]

    valid = io.aoi_mask() & ~np.isnan(d_vv)
    flood = valid & (d_vv < cd["vv_diff_max_db"]) & (sar["post_vv"] < cd["post_vv_max_db"])
    if cd.get("use_vh"):
        flood &= d_vh < cd["vh_diff_max_db"]

    if params["permanent_water"].get("exclude_mask", True):
        perm, _ = io.read_uint8(P.PERMANENT_WATER)
        flood &= perm != 1

    cl = params["cleanup"]
    flood = remove_small_patches(flood, cl["min_patch_pixels"], cl.get("connectivity", 8))
    return {"flood": flood, "valid": valid, "d_vv": d_vv, "d_vh": d_vh, **sar}


def run(params: dict | None = None, sar: dict[str, np.ndarray] | None = None) -> dict:
    params = params or io.load_params()
    res = detect(params, sar)
    io.write_mask(P.OUT_FLOOD_MASK, res["flood"], res["valid"])
    area_ha = float(res["flood"].sum() * io.PIXEL_AREA_HA)
    print(f"flood_mask.tif written: {area_ha:,.1f} ha likely newly flooded")
    return {"likely_newly_flooded_area_ha": area_ha}


if __name__ == "__main__":
    run()
