"""Small PNG previews of the pack rasters for the web map.

The analysis runs on the 10 m EPSG:32642 grid. The web map needs lat/lon images,
so each raster is reprojected to EPSG:4326 at a coarser preview resolution, coloured,
and cached as a PNG in app/cache/ (git-ignored). Numbers shown in the app never come
from these previews: they come from the files in outputs/.
"""
import geo_env  # noqa: F401  (must be imported before rasterio)

import base64
import json
from pathlib import Path

import numpy as np
import rasterio
from matplotlib import colormaps
from PIL import Image
from rasterio.warp import Resampling, calculate_default_transform, reproject

from src.common import paths

CACHE_DIR = paths.ROOT / "app" / "cache"
PREVIEW_SCALE = 4  # 10 m pixels -> ~40 m preview pixels (~725 x 755 px)

# Display stretch for backscatter in dB. Open water is very dark (below about -18 dB in VV).
SAR_RANGE_DB = (-25.0, 0.0)
DIFF_RANGE_DB = (-8.0, 8.0)


def _reproject_to_latlon(src_path: Path, resampling: Resampling) -> tuple[np.ndarray, list]:
    """Read band 1, reproject to EPSG:4326 at preview scale. NoData becomes NaN."""
    with rasterio.open(src_path) as src:
        dst_w, dst_h = src.width // PREVIEW_SCALE, src.height // PREVIEW_SCALE
        transform, width, height = calculate_default_transform(
            src.crs, paths.CRS_LATLON, src.width, src.height, *src.bounds,
            dst_width=dst_w, dst_height=dst_h,
        )
        data = src.read(1).astype("float32")
        if src.nodata is not None:
            data[data == src.nodata] = np.nan
        out = np.full((height, width), np.nan, dtype="float32")
        reproject(
            data, out,
            src_transform=src.transform, src_crs=src.crs, src_nodata=np.nan,
            dst_transform=transform, dst_crs=paths.CRS_LATLON, dst_nodata=np.nan,
            resampling=resampling,
        )
    west, north = transform.c, transform.f
    east, south = west + width * transform.a, north + height * transform.e
    return out, [[south, west], [north, east]]  # folium bounds order


def _rgba_from_colormap(values: np.ndarray, vmin: float, vmax: float, cmap: str) -> np.ndarray:
    norm = np.clip((values - vmin) / (vmax - vmin), 0, 1)
    rgba = (colormaps[cmap](np.nan_to_num(norm)) * 255).astype("uint8")
    rgba[np.isnan(values)] = 0  # NoData fully transparent
    return rgba


def _rgba_from_mask(values: np.ndarray, color: tuple[int, int, int], alpha: int = 200) -> np.ndarray:
    rgba = np.zeros((*values.shape, 4), dtype="uint8")
    hit = values == 1
    rgba[hit, :3] = color
    rgba[hit, 3] = alpha
    return rgba


def _cache_key(name: str, sources: list[Path]) -> str:
    stamp = "_".join(str(int(p.stat().st_mtime)) for p in sources)
    return f"{name}_{stamp}"


def _cached(name: str, sources: list[Path], build) -> tuple[Path, list]:
    """Return (png_path, bounds), building the preview only when a source file changed."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = _cache_key(name, sources)
    png, meta = CACHE_DIR / f"{key}.png", CACHE_DIR / f"{key}.json"
    if not (png.exists() and meta.exists()):
        rgba, bounds = build()
        Image.fromarray(rgba, mode="RGBA").save(png, optimize=True)
        meta.write_text(json.dumps(bounds))
    return png, json.loads(meta.read_text())


def sar_preview(src_path: Path, name: str) -> tuple[Path, list]:
    """Greyscale backscatter image (dark = smooth surface such as open water)."""
    def build():
        values, bounds = _reproject_to_latlon(src_path, Resampling.average)
        return _rgba_from_colormap(values, *SAR_RANGE_DB, "gray"), bounds
    return _cached(name, [src_path], build)


def change_preview(pre_path: Path, post_path: Path, name: str) -> tuple[Path, list]:
    """post - pre in dB. Red = backscatter decrease (possible new water), blue = increase."""
    def build():
        pre, bounds = _reproject_to_latlon(pre_path, Resampling.average)
        post, _ = _reproject_to_latlon(post_path, Resampling.average)
        return _rgba_from_colormap(post - pre, *DIFF_RANGE_DB, "RdBu"), bounds
    return _cached(name, [pre_path, post_path], build)


def mask_preview(src_path: Path, name: str, color: tuple[int, int, int]) -> tuple[Path, list]:
    """Binary mask (value 1) drawn in one colour, everything else transparent."""
    def build():
        values, bounds = _reproject_to_latlon(src_path, Resampling.nearest)
        return _rgba_from_mask(values, color), bounds
    return _cached(name, [src_path], build)


def as_data_url(png_path: Path) -> str:
    """Embed a PNG in the page so the map works without serving static files."""
    return "data:image/png;base64," + base64.b64encode(png_path.read_bytes()).decode()


def change_histogram(pre_path: Path, post_path: Path, bins: int = 120) -> tuple[np.ndarray, np.ndarray]:
    """Histogram of post - pre (dB) on the full 10 m grid, for the method tab."""
    with rasterio.open(pre_path) as pre_src, rasterio.open(post_path) as post_src:
        pre, post = pre_src.read(1), post_src.read(1)
    valid = (pre != paths.SAR_NODATA) & (post != paths.SAR_NODATA)
    diff = (post - pre)[valid]
    counts, edges = np.histogram(diff, bins=bins, range=(-15, 15))
    return counts, edges
