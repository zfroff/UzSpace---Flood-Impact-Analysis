"""Swipe compare: one map, a draggable divider, a different layer on each side.

The map is a small bidirectional Streamlit component (app/components/swipe_map/index.html,
plain Leaflet, no build step). Each side's layer lives in its own Leaflet pane, clipped with
CSS `clip` at the divider (the leaflet-side-by-side technique, which also works for image
overlays). A click on the map is sent back to Python as {"lat", "lon", "t"}.

Overlays are the cached PNG previews from app/previews.py. With static serving on (see
.streamlit/config.toml) the component gets short URLs and the browser caches the images;
otherwise it falls back to data URLs.
"""
from __future__ import annotations

import html
from pathlib import Path

import numpy as np
import streamlit as st
import streamlit.components.v1 as components
from matplotlib import colormaps

from app import previews
from app.theme import GEO
from src.common import paths
from src.safety import flood_source

COMPONENT_DIR = Path(__file__).resolve().parent / "components" / "swipe_map"
_swipe_map = components.declare_component("swipe_map", path=str(COMPONENT_DIR))

# Map colours (theme.GEO), shared with the folium map in streamlit_app.py


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


FLOOD_RGB = _rgb(GEO["flood"])                    # likely new flooding: strong cyan-blue
PROVISIONAL_FLOOD_RGB = _rgb(GEO["provisional"])  # provisional mask, never mistaken for the final one
PERMANENT_WATER_RGB = _rgb(GEO["perm"])           # permanent water: muted navy blue
CROPLAND_RGB = _rgb(GEO["cropland"])              # cropland: amber

ESRI_IMAGERY = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESRI_DARK = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
ESRI_IMAGERY_ATTR = "Imagery &copy; Esri, Maxar, Earthstar Geographics (present day, not May 2020)"
ESRI_DARK_ATTR = "Basemap &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors"
OSM_ATTR = "&copy; OpenStreetMap contributors (present day)"

BASEMAPS = {
    "Satellite (Esri, present day)": {"url": ESRI_IMAGERY, "attr": ESRI_IMAGERY_ATTR, "max_zoom": 19},
    "Dark (Esri)": {"url": ESRI_DARK, "attr": ESRI_DARK_ATTR, "max_zoom": 16},
}

PRE = "23 Apr 2020"
POST = "5 May 2020"


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(c) for c in rgb[:3])


def _steps(cmap: str, stops: int = 9) -> list[str]:
    """A stepped ramp for the legend: the colour map in `stops` flat classes."""
    return [_hex(c * 255) for c in colormaps[cmap](np.linspace(0, 1, stops))]


def flood_is_provisional() -> bool:
    return not paths.OUT_FLOOD_MASK.exists()


def layer_options() -> dict[str, str]:
    """key -> label shown in the selectors, in display order."""
    flood_label = "Likely new flood" + (" (provisional)" if flood_is_provisional() else "")
    return {
        "pre_vv": f"Radar before: VV, {PRE}",
        "post_vv": f"Radar after: VV, {POST}",
        "pre_vh": f"Radar before: VH, {PRE}",
        "post_vh": f"Radar after: VH, {POST}",
        "change": "VV change (after − before, dB)",
        "flood": flood_label,
        "perm": "Permanent water",
        "cropland": "Cropland (2020)",
        "worldcover": "ESA WorldCover 2020",
        "esri": "Satellite basemap (Esri, present day)",
        "osm": "Street map (OpenStreetMap, present day)",
    }


# ---------- legends and side labels ----------

def _sar_legend(lo: float, hi: float) -> dict:
    return {"type": "ramp", "steps": _steps("gray"), "min": f"{lo:.0f} dB".replace("-", "\u2212"),
            "max": f"{hi:.0f} dB".replace("-", "\u2212"), "note": "Dark = smooth, e.g. water"}


def _meta(key: str) -> dict:
    """Title, subtitle and legend for one layer (no image data)."""
    prov = flood_is_provisional()
    worldcover_items = [[_hex(previews.WORLDCOVER_COLORS[c]), n] for c, n in [
        (40, "Cropland"), (50, "Built-up"), (30, "Grassland"), (10, "Tree cover"), (20, "Shrubland"),
        (60, "Bare / sparse"), (80, "Water"), (90, "Wetland")]]
    lo, hi = previews.DIFF_RANGE_DB
    table = {
        "pre_vv": ("Radar before", f"Sentinel-1A VV, {PRE}", _sar_legend(*previews.SAR_RANGE_DB)),
        "post_vv": ("Radar after", f"Sentinel-1A VV, {POST}, 4 days after the breach",
                    _sar_legend(*previews.SAR_RANGE_DB)),
        "pre_vh": ("Radar VH before", f"Sentinel-1A VH, {PRE}", _sar_legend(*previews.VH_RANGE_DB)),
        "post_vh": ("Radar VH after", f"Sentinel-1A VH, {POST}", _sar_legend(*previews.VH_RANGE_DB)),
        "change": ("VV change", f"After minus before, {PRE} to {POST}",
                   {"type": "ramp", "steps": _steps(previews.CHANGE_CMAP),
                    "min": f"{lo:+.0f} dB".replace("-", "−"), "max": f"{hi:+.0f} dB",
                    "note": "Blue = darker after"}),
        "flood": ("Likely new flooding" + (" (provisional)" if prov else ""),
                  ("Crude threshold rule, final analysis pending" if prov
                   else f"Radar decrease rule, {POST}"),
                  {"type": "swatches", "items": [[_hex(PROVISIONAL_FLOOD_RGB if prov else FLOOD_RGB),
                                                  "Likely new flooding" + (" (provisional)" if prov else "")]]}),
        "perm": ("Permanent water", "JRC occurrence 80 % or more, or WorldCover water",
                 {"type": "swatches", "items": [[_hex(PERMANENT_WATER_RGB), "Permanent water, never counted"]]}),
        "cropland": ("Cropland 2020", "ESA WorldCover 2020, class 40",
                     {"type": "swatches", "items": [[_hex(CROPLAND_RGB), "Cropland"]]}),
        "worldcover": ("Land cover 2020", "ESA WorldCover, 10 m", {"type": "swatches", "items": worldcover_items}),
        "esri": ("Satellite basemap", "Esri World Imagery, present day, not May 2020", None),
        "osm": ("Street map", "OpenStreetMap, present day", None),
    }
    title, sub, legend = table[key]
    return {"title": title, "sub": sub, "legend": legend}


# ---------- image sources ----------

def _sources(key: str) -> list[Path]:
    flood_path = paths.OUT_FLOOD_MASK if paths.OUT_FLOOD_MASK.exists() else flood_source.PROVISIONAL_PATH
    return {
        "pre_vv": [paths.PRE_VV], "post_vv": [paths.POST_VV],
        "pre_vh": [paths.PRE_VH], "post_vh": [paths.POST_VH],
        "change": [paths.PRE_VV, paths.POST_VV],
        "flood": [flood_path], "perm": [paths.PERMANENT_WATER],
        "cropland": [paths.CROPLAND], "worldcover": [paths.WORLDCOVER],
    }[key]


def _build_png(key: str) -> tuple[Path, list]:
    if key == "pre_vv":
        return previews.sar_preview(paths.PRE_VV, "pre_vv")
    if key == "post_vv":
        return previews.sar_preview(paths.POST_VV, "post_vv")
    if key == "pre_vh":
        return previews.sar_preview(paths.PRE_VH, "pre_vh", previews.VH_RANGE_DB)
    if key == "post_vh":
        return previews.sar_preview(paths.POST_VH, "post_vh", previews.VH_RANGE_DB)
    if key == "change":
        return previews.change_preview(paths.PRE_VV, paths.POST_VV, "change_vv")
    if key == "flood":
        if paths.OUT_FLOOD_MASK.exists():
            return previews.mask_preview(paths.OUT_FLOOD_MASK, "flood_mask", FLOOD_RGB)
        if not flood_source.PROVISIONAL_PATH.exists():
            flood_source.load_flood_mask()  # builds and caches the provisional mask
        return previews.mask_preview(flood_source.PROVISIONAL_PATH, "provisional_flood_mask", PROVISIONAL_FLOOD_RGB)
    if key == "perm":
        return previews.mask_preview(paths.PERMANENT_WATER, "permanent_water", PERMANENT_WATER_RGB)
    if key == "cropland":
        return previews.mask_preview(paths.CROPLAND, "cropland", CROPLAND_RGB, alpha=150)
    if key == "worldcover":
        return previews.worldcover_preview(paths.WORLDCOVER, "worldcover")
    raise ValueError(key)


def _mtimes(key: str) -> tuple:
    return tuple(p.stat().st_mtime if p.exists() else 0.0 for p in _sources(key))


@st.cache_data(show_spinner="Preparing map layer…", max_entries=32)
def _image_src(key: str, mtime_key: tuple, use_static: bool) -> tuple[str, list]:
    png, bounds = _build_png(key)
    return (previews.static_url(png) if use_static else previews.as_data_url(png)), bounds


def static_serving() -> bool:
    try:
        return bool(st.get_option("server.enableStaticServing"))
    except Exception:  # noqa: BLE001
        return False


def layer_spec(key: str) -> dict:
    """Everything the component needs to draw one side."""
    spec = {"key": key, **_meta(key)}
    if key == "esri":
        spec.update(kind="tile", url=ESRI_IMAGERY, attr=ESRI_IMAGERY_ATTR, max_zoom=19)
    elif key == "osm":
        spec.update(kind="tile", url=OSM_TILES, attr=OSM_ATTR, max_zoom=19)
    else:
        src, bounds = _image_src(key, _mtimes(key), static_serving())
        spec.update(kind="image", url=src, bounds=bounds)
        if key == "flood" and flood_is_provisional():
            spec["key"] = "flood_provisional"
    return spec


# ---------- the component ----------

def swipe_map(left: str, right: str, *, basemap: str, opacity: float, aoi_geojson: dict | None,
              point: dict | None, center: list | None, zoom: int | None, view_token: int,
              height: int = 640, key: str = "swipe", on_change=None, route: dict | None = None) -> dict | None:
    """Render the swipe map. Returns the last click as {"lat", "lon", "t"} (or None).

    route: {"line": [[lat, lon], ...], "dest": {"lat", "lon", "name"}} drawn from the point.
    """
    base = BASEMAPS.get(basemap, BASEMAPS["Satellite (Esri, present day)"])
    return _swipe_map(
        left=layer_spec(left), right=layer_spec(right),
        basemap=base, opacity=float(opacity), aoi=aoi_geojson, point=point, route=route,
        center=center, zoom=zoom, view_token=int(view_token), height=int(height),
        key=key, default=None, on_change=on_change,
    )


# ---------- mini before/after swipe for one point ----------

_MINI_TEMPLATE = (Path(__file__).resolve().parent / "components" / "mini_swipe.html")


@st.cache_data(show_spinner=False, max_entries=64)
def mini_swipe_html(lat: float, lon: float, half_m: float, mtime_key: tuple) -> str | None:
    """Self-contained HTML of a before/after image slider centred on (lat, lon)."""
    from src.safety.point_info import TO_UTM

    x, y = TO_UTM.transform(lon, lat)
    pre = previews.sar_crop(paths.PRE_VV, x, y, half_m)
    post = previews.sar_crop(paths.POST_VV, x, y, half_m)
    if pre is None or post is None:
        return None
    page = _MINI_TEMPLATE.read_text(encoding="utf-8")
    return (page.replace("__PRE_SRC__", pre).replace("__POST_SRC__", post)
            .replace("__PRE_LABEL__", html.escape(f"Before, {PRE.rsplit(' ', 1)[0]}"))    # "Before, 23 Apr"
            .replace("__POST_LABEL__", html.escape(f"After, {POST.rsplit(' ', 1)[0]}"))
            .replace("__SPAN_M__", str(int(2 * half_m))))


def render_mini_swipe(lat: float, lon: float, half_m: float = 1250.0, height: int = 340) -> bool:
    page = mini_swipe_html(round(lat, 6), round(lon, 6), half_m,
                           (paths.PRE_VV.stat().st_mtime, paths.POST_VV.stat().st_mtime))
    if page is None:
        return False
    if hasattr(st, "iframe"):  # Streamlit >= 1.5x: components.v1.html is deprecated there
        st.iframe(page, height=height)
    else:
        components.html(page, height=height)
    return True
