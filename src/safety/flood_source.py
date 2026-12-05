"""Where the product layer gets its flood mask from.

The real mask is outputs/flood_mask.tif, written by the analysis core (Dev A).
Until it exists, a *provisional* mask is built with the crude rule from config/params.yaml
(no speckle filter, no patch cleanup) so the map, routing and bot can be developed and shown.
The provisional mask is cached in app/cache/ and is never used for reported numbers.
"""
import geo_env  # noqa: F401  (must be imported before rasterio)

from dataclasses import dataclass

import numpy as np
import rasterio
import yaml
from affine import Affine

from src.common import paths

PROVISIONAL_PATH = paths.ROOT / "app" / "cache" / "provisional_flood_mask.tif"


@dataclass
class FloodMask:
    data: np.ndarray  # uint8: 1 flood, 0 dry, 255 outside AOI / NoData
    transform: Affine
    crs: str
    provisional: bool
    source: str


def _build_provisional() -> None:
    params = yaml.safe_load(paths.CONFIG_PATH.read_text(encoding="utf-8"))["change_detection"]
    with rasterio.open(paths.PRE_VV) as a, rasterio.open(paths.POST_VV) as b, \
            rasterio.open(paths.PERMANENT_WATER) as w:
        pre, post, perm, profile = a.read(1), b.read(1), w.read(1), a.profile
    valid = (pre != paths.SAR_NODATA) & (post != paths.SAR_NODATA)
    flood = ((post - pre) < params["vv_diff_max_db"]) & (post < params["post_vv_max_db"]) & (perm != 1)
    mask = np.where(valid, flood, 255).astype("uint8")
    profile.update(dtype="uint8", nodata=255, compress="deflate")
    PROVISIONAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(PROVISIONAL_PATH, "w", **profile) as dst:
        dst.write(mask, 1)


def load_flood_mask() -> FloodMask:
    if paths.OUT_FLOOD_MASK.exists():
        path, provisional = paths.OUT_FLOOD_MASK, False
    else:
        if not PROVISIONAL_PATH.exists():
            _build_provisional()
        path, provisional = PROVISIONAL_PATH, True
    with rasterio.open(path) as src:
        return FloodMask(src.read(1), src.transform, str(src.crs), provisional, str(path))


def mask_mtime() -> float:
    """Changes whenever the real mask appears or is rewritten (used as a cache key)."""
    p = paths.OUT_FLOOD_MASK
    return p.stat().st_mtime if p.exists() else -1.0
