"""Small PNG previews of the pack rasters for the web maps.

The analysis runs on the 10 m EPSG:32642 grid. The web map needs lat/lon images,
so each raster is reprojected to EPSG:4326 at a coarser preview resolution, coloured,
and cached as a PNG in app/cache/ (git-ignored, keyed on the source files' mtimes).
Numbers shown in the app never come from these previews: they come from the files in
outputs/ or straight from the 10 m rasters (src/safety/point_info.py).

Continuous rasters are written as 8-bit palette PNGs (one transparent index), which is
about four times smaller than RGBA. When Streamlit static serving is on, the PNGs are
also copied to app/static/layers/ so the browser fetches (and caches) them by URL
instead of receiving megabytes of base64 on every rerun.
"""
import geo_env  # noqa: F401  (must be imported before rasterio)

import base64
import io
import json
import shutil
from pathlib import Path

import numpy as np
import rasterio
from matplotlib import colormaps
from PIL import Image
from rasterio.warp import Resampling, calculate_default_transform, reproject
from rasterio.windows import Window

from src.common import paths

CACHE_DIR = paths.ROOT / "app" / "cache"
STATIC_DIR = paths.ROOT / "app" / "static" / "layers"
STATIC_URL = "/app/static/layers"
PREVIEW_SCALE = 4  # 10 m pixels -> ~40 m preview pixels (~725 x 755 px)
CACHE_VERSION = "p3"  # bump when the rendering changes, so stale previews are rebuilt (p3: geo palette)

# Display stretch for backscatter in dB. Open water is very dark (below about -18 dB in VV).
SAR_RANGE_DB = (-25.0, 0.0)
VH_RANGE_DB = (-30.0, -8.0)
DIFF_RANGE_DB = (-8.0, 8.0)
CHANGE_CMAP = "RdBu_r"  # diverging, colour-blind safe; low (decrease) = blue

# ESA WorldCover 2020 official colours
WORLDCOVER_COLORS = {
    10: (0, 100, 0), 20: (255, 187, 34), 30: (255, 255, 76), 40: (240, 150, 255),
    50: (250, 0, 0), 60: (180, 180, 180), 70: (240, 240, 240), 80: (0, 100, 200),
    90: (0, 150, 160), 95: (0, 207, 117), 100: (250, 230, 160),
}


# ---------- reprojection and colouring ----------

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
        del data
    west, north = transform.c, transform.f
    east, south = west + width * transform.a, north + height * transform.e
    return out, [[south, west], [north, east]]  # Leaflet / folium bounds order


def _palette_image(values: np.ndarray, vmin: float, vmax: float, cmap: str) -> Image.Image:
    """Continuous values -> 8-bit palette PNG: 255 colour levels, index 255 transparent (NaN)."""
    norm = np.clip((values - vmin) / (vmax - vmin), 0, 1)
    idx = np.round(np.nan_to_num(norm) * 254).astype("uint8")
    idx[np.isnan(values)] = 255
    colors = (colormaps[cmap](np.linspace(0, 1, 255))[:, :3] * 255).astype("uint8")
    palette = np.zeros((256, 3), dtype="uint8")
    palette[:255] = colors
    img = Image.fromarray(idx, mode="P")
    img.putpalette(palette.ravel().tolist())
    img.info["transparency"] = 255
    return img


def _rgba_from_mask(values: np.ndarray, color: tuple[int, int, int], alpha: int = 210) -> Image.Image:
    rgba = np.zeros((*values.shape, 4), dtype="uint8")
    hit = values == 1
    rgba[hit, :3] = color
    rgba[hit, 3] = alpha
    return Image.fromarray(rgba, mode="RGBA")


def _categorical_image(values: np.ndarray, colors: dict[int, tuple[int, int, int]]) -> Image.Image:
    rgba = np.zeros((*values.shape, 4), dtype="uint8")
    for code, rgb in colors.items():
        hit = values == code
        rgba[hit, :3] = rgb
        rgba[hit, 3] = 235
    return Image.fromarray(rgba, mode="RGBA")


# ---------- disk cache ----------

def _cache_key(name: str, sources: list[Path]) -> str:
    stamp = "_".join(str(int(p.stat().st_mtime)) for p in sources)
    return f"{name}_{CACHE_VERSION}_{stamp}"


def _cached(name: str, sources: list[Path], build) -> tuple[Path, list]:
    """Return (png_path, bounds), building the preview only when a source file changed."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = _cache_key(name, sources)
    png, meta = CACHE_DIR / f"{key}.png", CACHE_DIR / f"{key}.json"
    if not (png.exists() and meta.exists()):
        img, bounds = build()
        tmp = png.with_suffix(".tmp")
        img.save(tmp, format="PNG", optimize=True)
        tmp.replace(png)
        meta.write_text(json.dumps(bounds))
    return png, json.loads(meta.read_text())


# ---------- previews ----------

def sar_preview(src_path: Path, name: str, db_range: tuple[float, float] = SAR_RANGE_DB) -> tuple[Path, list]:
    """Greyscale backscatter image (dark = smooth surface such as open water)."""
    def build():
        values, bounds = _reproject_to_latlon(src_path, Resampling.average)
        return _palette_image(values, *db_range, "gray"), bounds
    return _cached(name, [src_path], build)


def change_preview(pre_path: Path, post_path: Path, name: str) -> tuple[Path, list]:
    """post - pre in dB, ColorBrewer RdBu reversed: blue = backscatter decrease (towards water), red = increase."""
    def build():
        pre, bounds = _reproject_to_latlon(pre_path, Resampling.average)
        post, _ = _reproject_to_latlon(post_path, Resampling.average)
        return _palette_image(post - pre, *DIFF_RANGE_DB, CHANGE_CMAP), bounds
    return _cached(name, [pre_path, post_path], build)


def mask_preview(src_path: Path, name: str, color: tuple[int, int, int], alpha: int = 210) -> tuple[Path, list]:
    """Binary mask (value 1) drawn in one colour, everything else transparent."""
    def build():
        values, bounds = _reproject_to_latlon(src_path, Resampling.nearest)
        return _rgba_from_mask(values, color, alpha), bounds
    return _cached(name, [src_path], build)


def worldcover_preview(src_path: Path, name: str) -> tuple[Path, list]:
    """ESA WorldCover 2020 classes in the official colours."""
    def build():
        values, bounds = _reproject_to_latlon(src_path, Resampling.nearest)
        return _categorical_image(values, WORLDCOVER_COLORS), bounds
    return _cached(name, [src_path], build)


def as_data_url(png_path: Path) -> str:
    """Embed a PNG in the page so the map works without serving static files."""
    return "data:image/png;base64," + base64.b64encode(png_path.read_bytes()).decode()


def static_url(png_path: Path) -> str:
    """Copy a cached PNG to app/static/layers/ (served by Streamlit) and return its URL.

    File names carry the source mtimes, so a URL never changes content and the browser
    may cache it. Older copies of the same preview are removed.
    """
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    target = STATIC_DIR / png_path.name
    if not target.exists():
        tmp = target.with_suffix(".tmp")
        shutil.copyfile(png_path, tmp)
        tmp.replace(target)
        base = png_path.stem.split(f"_{CACHE_VERSION}_")[0]
        for old in STATIC_DIR.glob("*.png"):
            if old != target and old.stem.split(f"_{CACHE_VERSION}_")[0] == base:
                old.unlink(missing_ok=True)
    return f"{STATIC_URL}/{target.name}"


def change_histogram(pre_path: Path, post_path: Path, bins: int = 120) -> tuple[np.ndarray, np.ndarray]:
    """Histogram of post - pre (dB) on the full 10 m grid, for the method tab."""
    with rasterio.open(pre_path) as pre_src, rasterio.open(post_path) as post_src:
        pre, post = pre_src.read(1), post_src.read(1)
    valid = (pre != paths.SAR_NODATA) & (post != paths.SAR_NODATA)
    diff = (post - pre)[valid]
    counts, edges = np.histogram(diff, bins=bins, range=(-15, 15))
    return counts, edges


# ---------- small crops around one point (mini before/after swipe) ----------

def sar_crop(src_path: Path, x: float, y: float, half_m: float = 1250.0,
             db_range: tuple[float, float] = SAR_RANGE_DB, upscale: int = 1) -> str | None:
    """A (2 * half_m) square crop of a 10 m SAR raster centred on (x, y) in EPSG:32642,
    as a greyscale PNG data URL (north up, native grid). None if the point is off the raster."""
    with rasterio.open(src_path) as src:
        row, col = src.index(x, y)
        if not (0 <= row < src.height and 0 <= col < src.width):
            return None
        half_px = int(round(half_m / abs(src.transform.a)))
        win = Window(col - half_px, row - half_px, 2 * half_px, 2 * half_px)
        block = src.read(1, window=win, boundless=True, fill_value=src.nodata).astype("float32")
        if src.nodata is not None:
            block[block == src.nodata] = np.nan
    norm = np.clip((block - db_range[0]) / (db_range[1] - db_range[0]), 0, 1)
    grey = (np.nan_to_num(norm, nan=0.0) * 255).astype("uint8")
    img = Image.fromarray(grey, mode="L")
    if upscale > 1:
        img = img.resize((img.width * upscale, img.height * upscale), Image.Resampling.NEAREST)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
