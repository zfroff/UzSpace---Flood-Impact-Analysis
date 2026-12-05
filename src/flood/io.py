"""Shared raster/vector helpers for the analysis core.

Every module in src/flood reads inputs through these helpers so NoData handling,
the AOI clip and output georeferencing are identical everywhere.
"""
from __future__ import annotations

import geo_env  # noqa: F401  (must run before rasterio/geopandas/pyproj)

from functools import lru_cache
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
import yaml
from rasterio.features import geometry_mask

from src.common import paths as P

MASK_NODATA = 255
PIXEL_AREA_HA = 0.01  # 10 m x 10 m = 100 m2 = 0.01 ha


def load_params() -> dict:
    with open(P.CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=None)
def _grid_profile() -> dict:
    with rasterio.open(P.PRE_VV) as r:
        return r.profile.copy()


def grid_profile() -> dict:
    """Profile of the data pack grid (taken from the pre-event VV raster).

    Returns a fresh copy on every call: callers .update() it for writing, and a shared
    cached dict would leak dtype/nodata changes (uint8 / 255) into every later caller.
    """
    return _grid_profile().copy()


def read_float(path: Path) -> np.ndarray:
    """Read band 1 as float32 with the file's NoData turned into NaN."""
    with rasterio.open(path) as r:
        a = r.read(1).astype("float32")
        if r.nodata is not None:
            a[a == r.nodata] = np.nan
    return a


def read_uint8(path: Path) -> tuple[np.ndarray, int | None]:
    """Read band 1 as-is, returning (array, nodata)."""
    with rasterio.open(path) as r:
        return r.read(1), r.nodata


@lru_cache(maxsize=None)
def aoi_gdf() -> gpd.GeoDataFrame:
    return gpd.read_file(P.AOI_GPKG).to_crs(P.CRS)


@lru_cache(maxsize=None)
def aoi_mask() -> np.ndarray:
    """Boolean grid, True inside the pilot boundary."""
    prof = grid_profile()
    return ~geometry_mask(aoi_gdf().geometry, (prof["height"], prof["width"]), prof["transform"])


def write_mask(path: Path, mask: np.ndarray, valid: np.ndarray) -> None:
    """Write a uint8 mask on the pack grid: 1/0 where valid, 255 elsewhere."""
    prof = grid_profile()
    out = np.where(valid, mask.astype("uint8"), MASK_NODATA).astype("uint8")
    prof.update(dtype="uint8", nodata=MASK_NODATA, count=1, compress="lzw", predictor=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(out, 1)


def read_flood_mask() -> tuple[np.ndarray, np.ndarray]:
    """Read outputs/flood_mask.tif -> (flood bool, valid bool)."""
    a, _ = read_uint8(P.OUT_FLOOD_MASK)
    return a == 1, a != MASK_NODATA
