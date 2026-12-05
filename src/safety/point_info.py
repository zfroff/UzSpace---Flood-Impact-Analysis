"""Everything we know about one point: radar before/after, flood decision, land cover, water, roads.

Shared by the web app (click on the map) and the Telegram bot. Reads pixel windows straight from
the GeoTIFFs, so it holds almost nothing in memory. Values are what the data says on the 10 m grid;
"potentially exposed" wording is up to the caller.

    from src.safety.point_info import point_info
    info = point_info(68.49, 40.56)
"""
import geo_env  # noqa: F401  (must be imported before rasterio/geopandas)

from functools import lru_cache

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from rasterio.windows import Window
from shapely import STRtree
from shapely.geometry import Point
from shapely.ops import nearest_points

from src.common import paths
from src.safety.flood_source import PROVISIONAL_PATH

TO_UTM = Transformer.from_crs(paths.CRS_LATLON, paths.CRS, always_xy=True)
TO_LATLON = Transformer.from_crs(paths.CRS, paths.CRS_LATLON, always_xy=True)

WINDOW = 5  # SAR values are also given as the median of a 5x5 window (50 m), which damps speckle

WORLDCOVER_CLASSES = {
    10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland", 50: "Built-up",
    60: "Bare / sparse vegetation", 70: "Snow and ice", 80: "Permanent water bodies",
    90: "Herbaceous wetland", 95: "Mangroves", 100: "Moss and lichen",
}


def _read(path, x: float, y: float, size: int = 1):
    """Pixel value and a size x size window around (x, y) in EPSG:32642; None outside the raster."""
    with rasterio.open(path) as src:
        row, col = src.index(x, y)
        if not (0 <= row < src.height and 0 <= col < src.width):
            return None, None, src.nodata
        half = size // 2
        win = Window(col - half, row - half, size, size)
        block = src.read(1, window=win, boundless=True, fill_value=src.nodata if src.nodata is not None else 0)
        return block[half, half].item(), block, src.nodata


def _sar(path, x, y) -> dict:
    value, block, nodata = _read(path, x, y, WINDOW)
    if value is None or value == nodata:
        return {"db": None, "db_median_5x5": None}
    valid = block[block != nodata]
    return {"db": round(float(value), 2), "db_median_5x5": round(float(np.median(valid)), 2) if valid.size else None}


def _flood_mask_path():
    if paths.OUT_FLOOD_MASK.exists():
        return paths.OUT_FLOOD_MASK, False
    return (PROVISIONAL_PATH, True) if PROVISIONAL_PATH.exists() else (None, True)


@lru_cache(maxsize=1)
def _roads():
    roads = gpd.read_file(paths.ROADS)
    return roads, STRtree(roads.geometry.values)


@lru_cache(maxsize=4)
def _csv_points(path_str: str, mtime: float):
    df = pd.read_csv(path_str)
    return df


def _nearest_row(df: pd.DataFrame, lon: float, lat: float, lon_col="lon", lat_col="lat"):
    if df is None or df.empty or lon_col not in df or lat_col not in df:
        return None, None
    xs, ys = TO_UTM.transform(df[lon_col].to_numpy(), df[lat_col].to_numpy())
    x, y = TO_UTM.transform(lon, lat)
    d = np.hypot(np.asarray(xs) - x, np.asarray(ys) - y)
    i = int(np.argmin(d))
    return df.iloc[i], float(d[i])


def _maybe_csv(path):
    return _csv_points(str(path), path.stat().st_mtime) if path.exists() else None


def point_info(lon: float, lat: float) -> dict:
    x, y = TO_UTM.transform(lon, lat)
    info: dict = {"lon": lon, "lat": lat, "x_utm": round(x, 1), "y_utm": round(y, 1),
                  "pre_date": paths.PRE_DATE, "post_date": paths.POST_DATE, "breach_date": paths.BREACH_DATE}

    # --- radar before / after ---
    pre_vv, post_vv = _sar(paths.PRE_VV, x, y), _sar(paths.POST_VV, x, y)
    pre_vh, post_vh = _sar(paths.PRE_VH, x, y), _sar(paths.POST_VH, x, y)
    info["sar"] = {"pre_vv": pre_vv, "post_vv": post_vv, "pre_vh": pre_vh, "post_vh": post_vh}

    def diff(a, b, key):
        return None if a[key] is None or b[key] is None else round(b[key] - a[key], 2)

    info["sar"]["vv_change_db"] = diff(pre_vv, post_vv, "db")
    info["sar"]["vv_change_db_median_5x5"] = diff(pre_vv, post_vv, "db_median_5x5")
    info["sar"]["vh_change_db"] = diff(pre_vh, post_vh, "db")
    info["sar"]["vh_change_db_median_5x5"] = diff(pre_vh, post_vh, "db_median_5x5")
    info["in_area"] = pre_vv["db"] is not None and post_vv["db"] is not None

    # --- flood decision ---
    mask_path, provisional = _flood_mask_path()
    flood = None
    if mask_path is not None:
        v, _, _ = _read(mask_path, x, y)
        flood = None if v in (None, 255) else bool(v == 1)
    info["flood"] = {"likely_new_flood": flood, "provisional_mask": provisional}

    # --- water context ---
    perm, _, _ = _read(paths.PERMANENT_WATER, x, y)
    occ, _, _ = _read(paths.JRC_OCCURRENCE, x, y)
    info["water"] = {
        "permanent_water": None if perm in (None, 255) else bool(perm == 1),
        "jrc_occurrence_pct": None if occ in (None, 255) else int(occ),
    }

    # --- land cover ---
    wc, _, _ = _read(paths.WORLDCOVER, x, y)
    crop, _, _ = _read(paths.CROPLAND, x, y)
    info["land"] = {
        "worldcover_code": None if wc in (None, 0) else int(wc),
        "worldcover_class": None if wc in (None, 0) else WORLDCOVER_CLASSES.get(int(wc), f"class {wc}"),
        "cropland": None if crop in (None, 255) else bool(crop == 1),
    }

    # --- nearest road ---
    roads, tree = _roads()
    pt = Point(x, y)
    i = int(tree.nearest(pt))
    road = roads.iloc[i]
    on_road = nearest_points(road.geometry, pt)[0]
    road_flood = None
    if mask_path is not None:
        v, _, _ = _read(mask_path, on_road.x, on_road.y)
        road_flood = None if v in (None, 255) else bool(v == 1)
    rlon, rlat = TO_LATLON.transform(on_road.x, on_road.y)

    def text(v) -> str:  # OSM attributes can be NaN/None; NaN is truthy, so test explicitly
        return str(v) if pd.notna(v) and str(v).strip() else ""

    info["nearest_road"] = {
        "distance_m": round(pt.distance(road.geometry)),
        "name": text(road["name"]) or text(road["ref"]),
        "highway": text(road["highway"]),
        "is_drivable": bool(road["is_drivable"]),
        "surface": text(road["surface"]),
        "nearest_point_flooded": road_flood,
        "lat": rlat, "lon": rlon,
    }

    # --- nearest priority location and validation point (if the core outputs exist) ---
    row, d = _nearest_row(_maybe_csv(paths.OUT_PRIORITY), lon, lat)
    def clean(v):  # numpy scalars -> python, NaN -> None
        v = v.item() if hasattr(v, "item") else v
        return None if isinstance(v, float) and np.isnan(v) else v

    info["nearest_priority"] = None if row is None else {**{k: clean(v) for k, v in row.items()},
                                                         "distance_m": round(d)}
    val = _maybe_csv(paths.VAL_POINTS_CSV)
    row, d = _nearest_row(val, lon, lat)
    if row is not None:
        nv = {"point_id": clean(row.get("point_id")), "suggested_label": clean(row.get("suggested_label")),
              "distance_m": round(d)}
        res = _maybe_csv(paths.OUT_VALIDATION)
        if res is not None and "point_id" in res:
            hit = res[res["point_id"] == nv["point_id"]]
            if not hit.empty:
                nv["model_output"] = clean(hit.iloc[0].get("model_output"))
                nv["category"] = clean(hit.iloc[0].get("category"))
        info["nearest_validation"] = nv
    else:
        info["nearest_validation"] = None
    return info


if __name__ == "__main__":
    import json
    import time

    for lon, lat in [(68.4913, 40.563), (68.30, 40.45), (68.10, 40.30)]:
        t = time.time()
        r = point_info(lon, lat)
        print(f"{time.time() - t:.3f}s", json.dumps(r, ensure_ascii=False, default=str, indent=1))
