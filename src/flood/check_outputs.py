"""Check every graded output requirement and print a PASS/FAIL checklist.

Reads outputs/ and the data pack only; it never writes anything. Every number is
recomputed independently from the files (raster pixel counts, clipped geometry
lengths, point sampling with rasterio's own sampler), so a mismatch between files
shows up here even if each writer is internally consistent.

    python -m src.flood.check_outputs        # exit code 1 if any check fails

From Python: run(params=None) -> {"passed": n, "failed": [names], "results": [...]}
(never raises; a check that crashes counts as FAIL with the error as detail).
"""
from __future__ import annotations

import geo_env  # noqa: F401  (must run before rasterio/geopandas/pyproj)

import re
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask

from src.common import paths as P

PIXEL_HA = 0.01
GRID_SHAPE = (3018, 2903)
NODATA = 255
AREA_TOL_HA = 0.01
ROAD_TOL_KM = 0.01
OUTSIDE_FLOOD_TOL_KM = 0.001  # total clipped road length allowed outside the flood polygons (1 m)
AOI_BBOX = (68.22, 40.35, 68.56, 40.62)  # lon_min, lat_min, lon_max, lat_max (data pack README)

REQUIRED_FILES = [
    P.OUT_SUMMARY, P.OUT_ROADS_BY_CLASS, P.OUT_VALIDATION, P.OUT_PRIORITY,
    P.OUT_PRIORITY.with_suffix(".geojson"), P.OUT_FLOOD_EXTENT, P.OUT_EXPOSED_ROADS,
    P.OUT_EXPOSED_CROPLAND, P.OUT_FLOOD_MASK,
]
ROAD_METRICS = {
    "drivable": "potentially_exposed_drivable_roads",
    "all": "potentially_exposed_all_roads",
}
DIAG_METRICS = {
    "diag_correctly_detected_flooding": "correctly_detected_flooding",
    "diag_false_positives": "false_positives",
    "diag_missed_flooding": "missed_flooding",
    "diag_correctly_non_flooded": "correctly_non_flooded",
    "diag_uncertain_cases": "uncertain_cases",
}
CATEGORY_OF = {  # (suggested_label, model_output) -> category, from docs/CONTRACT.md
    ("flooded", "flooded"): "correctly_detected_flooding",
    ("non_flooded", "flooded"): "false_positives",
    ("flooded", "non_flooded"): "missed_flooding",
    ("non_flooded", "non_flooded"): "correctly_non_flooded",
    ("uncertain", "flooded"): "uncertain_cases",
    ("uncertain", "non_flooded"): "uncertain_cases",
}
ASSET_TYPES = {"road", "cropland", "settlement_edge", "mixed"}
CONFIDENCE = {"high", "medium", "uncertain"}


class CheckFailed(Exception):
    pass


def need(cond: bool, msg: str) -> None:
    if not cond:
        raise CheckFailed(msg)


# ----------------------------------------------------------------------------- loaders (cached per run)

class Ctx:
    """Lazily loaded inputs/outputs shared by the checks of one run."""

    def __init__(self, params: dict | None):
        self.params = params
        self._c: dict = {}

    def _get(self, key, fn):
        if key not in self._c:
            self._c[key] = fn()
        return self._c[key]

    def csv(self, path):
        return self._get(("csv", str(path)),
                         lambda: pd.read_csv(path, dtype=str, keep_default_na=False))

    def raster(self, path):
        def load():
            with rasterio.open(path) as r:
                return {"a": r.read(1), "crs": r.crs, "transform": r.transform, "shape": (r.height, r.width),
                        "nodata": r.nodata, "dtype": r.dtypes[0], "count": r.count}
        return self._get(("ras", str(path)), load)

    @property
    def grid(self):
        def load():
            with rasterio.open(P.PRE_VV) as r:
                return {"crs": r.crs, "transform": r.transform, "shape": (r.height, r.width)}
        return self._get("grid", load)

    @property
    def aoi(self) -> gpd.GeoDataFrame:
        return self._get("aoi", lambda: gpd.read_file(P.AOI_GPKG).to_crs(P.CRS))

    @property
    def aoi_mask(self) -> np.ndarray:
        g = self.grid
        return self._get("aoi_mask", lambda: ~geometry_mask(self.aoi.geometry, g["shape"], g["transform"]))

    @property
    def summary(self) -> dict:
        def load():
            s = self.csv(P.OUT_SUMMARY)
            return {m: float(v) for m, v in zip(s["metric"], s["value"])}
        return self._get("summary", load)

    def gpkg(self, path):
        return self._get(("gpkg", str(path)), lambda: gpd.read_file(path))

    @property
    def roads_in(self) -> gpd.GeoDataFrame:
        return self._get("roads_in", lambda: gpd.read_file(P.ROADS).to_crs(P.CRS))

    @property
    def val_points(self) -> gpd.GeoDataFrame:
        return self._get("val_pts", lambda: gpd.read_file(P.VAL_POINTS_GPKG).to_crs(P.CRS))


def _num(s: pd.Series) -> pd.Series:
    out = pd.to_numeric(s, errors="coerce")
    need(out.notna().all(), f"non-numeric values: {s[out.isna()].tolist()[:5]}")
    return out


def _bool(s: pd.Series) -> pd.Series:
    m = s.astype(str).str.strip().map({"True": True, "False": False, "true": True, "false": False,
                                       "1": True, "0": False})
    need(m.notna().all(), f"non-boolean is_drivable values: {sorted(set(s[m.isna()].astype(str)))}")
    return m.astype(bool)


def _epsg(crs) -> int | None:
    return None if crs is None else crs.to_epsg()


# ----------------------------------------------------------------------------- checks

def check_files_exist(ctx):
    missing = [p.name for p in REQUIRED_FILES if not p.exists() or p.stat().st_size == 0]
    need(not missing, f"missing or empty: {missing}")
    return f"{len(REQUIRED_FILES)} files present"


# --- summary_metrics.csv

def check_summary_shape(ctx):
    s, t = ctx.csv(P.OUT_SUMMARY), ctx.csv(P.TEMPLATE_SUMMARY)
    need(list(s.columns) == list(t.columns), f"columns {list(s.columns)} != template {list(t.columns)}")
    need(list(s["metric"]) == list(t["metric"]), f"metric names/order differ from template: {list(s['metric'])}")
    need(list(s["unit"]) == list(t["unit"]), f"units differ from template: {list(s['unit'])}")
    kept = [m for m, n, tn in zip(s["metric"], s["notes"], t["notes"]) if not n.startswith(tn)]
    need(not kept, f"template note text not kept for {kept}")
    return f"{len(s)} rows, columns/metrics/units identical to template"


def check_summary_values(ctx):
    s = ctx.csv(P.OUT_SUMMARY)
    v = _num(s["value"])
    need(np.isfinite(v).all() and (v >= 0).all(), "values must be finite and >= 0")
    counts = v[s["unit"] == "count"]
    need((counts == counts.round()).all(), f"count rows must be integers: {counts.tolist()}")
    return "all values numeric, finite, >= 0; counts integer"


def check_summary_road_notes(ctx):
    s = ctx.csv(P.OUT_SUMMARY)
    rows = s[s["metric"].isin(ROAD_METRICS.values())]
    need(len(rows) == 2, "road metric rows missing")
    bad = rows.loc[~rows["notes"].str.lower().str.contains("indicative"), "metric"].tolist()
    need(not bad, f"road rows without 'indicative': {bad}")
    return "both road rows say 'indicative'"


def check_summary_diag(ctx):
    sm = ctx.summary
    vals = {k: sm[k] for k in DIAG_METRICS}
    need(sum(vals.values()) == 36, f"diag counts sum to {sum(vals.values())}, not 36")
    need(vals["diag_uncertain_cases"] == 8, f"diag_uncertain_cases = {vals['diag_uncertain_cases']}, not 8")
    v = ctx.csv(P.OUT_VALIDATION)
    vc = v["category"].value_counts().to_dict()
    diff = {k: (vals[k], vc.get(c, 0)) for k, c in DIAG_METRICS.items() if vals[k] != vc.get(c, 0)}
    need(not diff, f"summary diag != validation_results.csv counts: {diff}")
    return "diag counts sum to 36, uncertain = 8, match validation_results.csv"


def check_summary_area(ctx):
    fm = ctx.raster(P.OUT_FLOOD_MASK)["a"]
    px_ha = float((fm == 1).sum()) * PIXEL_HA
    got = ctx.summary["likely_newly_flooded_area"]
    need(abs(got - px_ha) <= AREA_TOL_HA, f"summary {got} ha != flood_mask pixels {px_ha:.2f} ha")
    return f"{got:.2f} ha == {int((fm == 1).sum())} flood px x 0.01"


def check_summary_cropland(ctx):
    ec = ctx.raster(P.OUT_EXPOSED_CROPLAND)["a"]
    px_ha = float((ec == 1).sum()) * PIXEL_HA
    got = ctx.summary["potentially_exposed_cropland"]
    need(abs(got - px_ha) <= AREA_TOL_HA, f"summary {got} ha != exposed_cropland pixels {px_ha:.2f} ha")
    fm = ctx.raster(P.OUT_FLOOD_MASK)["a"]
    crop = ctx.raster(P.CROPLAND)["a"]
    indep = float(((fm == 1) & (crop == 1)).sum()) * PIXEL_HA
    need(abs(got - indep) <= AREA_TOL_HA, f"summary {got} ha != (flood_mask==1 & cropland_mask==1) {indep:.2f} ha")
    return f"{got:.2f} ha == exposed_cropland==1 px x 0.01 == flood & cropland_mask"


# --- exposed_roads_by_class.csv

def check_roads_by_class(ctx):
    c = ctx.csv(P.OUT_ROADS_BY_CLASS)
    need(list(c.columns) == ["highway", "is_drivable", "exposed_km"], f"columns {list(c.columns)}")
    need(c["highway"].is_unique, "duplicate highway rows")
    km, drv = _num(c["exposed_km"]), _bool(c["is_drivable"])
    need((km >= 0).all(), "negative exposed_km")
    # is_drivable per class must match the data pack
    src = ctx.roads_in.groupby("highway")["is_drivable"].agg(lambda s: set(s.astype(bool)))
    missing = sorted(set(src.index) - set(c["highway"]))
    need(not missing, f"OSM highway classes missing from table: {missing}")
    extra = sorted(set(c["highway"]) - set(src.index))
    need(not extra, f"highway classes not in osm_roads.gpkg: {extra}")
    wrong = [h for h, d in zip(c["highway"], drv) if src[h] != {d}]
    need(not wrong, f"is_drivable disagrees with osm_roads.gpkg for {wrong}")
    sm = ctx.summary
    d_sum, a_sum = float(km[drv].sum()), float(km.sum())
    need(abs(d_sum - sm[ROAD_METRICS["drivable"]]) <= ROAD_TOL_KM,
         f"drivable sum {d_sum:.3f} km != summary {sm[ROAD_METRICS['drivable']]}")
    need(abs(a_sum - sm[ROAD_METRICS["all"]]) <= ROAD_TOL_KM,
         f"all-roads sum {a_sum:.3f} km != summary {sm[ROAD_METRICS['all']]}")
    return f"{len(c)} classes; drivable {d_sum:.3f} km, all {a_sum:.3f} km match summary"


def check_roads_gpkg_lengths(ctx):
    g = ctx.gpkg(P.OUT_EXPOSED_ROADS)
    c = ctx.csv(P.OUT_ROADS_BY_CLASS)
    need(_epsg(g.crs) == 32642, f"CRS {g.crs}")
    geom_km = g.geometry.length / 1000.0
    need(np.allclose(geom_km, g["exposed_km"].astype(float), atol=1e-6), "exposed_km column != geometry length")
    drv = g["is_drivable"].astype(bool)
    sm = ctx.summary
    need(abs(geom_km.sum() - sm[ROAD_METRICS["all"]]) <= ROAD_TOL_KM,
         f"gpkg all {geom_km.sum():.3f} km != summary {sm[ROAD_METRICS['all']]}")
    need(abs(geom_km[drv].sum() - sm[ROAD_METRICS["drivable"]]) <= ROAD_TOL_KM,
         f"gpkg drivable {geom_km[drv].sum():.3f} km != summary {sm[ROAD_METRICS['drivable']]}")
    per = geom_km.groupby(g["highway"]).sum()
    tab = dict(zip(c["highway"], _num(c["exposed_km"])))
    bad = {h: (round(per.get(h, 0.0), 3), tab[h]) for h in tab if abs(per.get(h, 0.0) - tab[h]) > ROAD_TOL_KM}
    need(not bad, f"per-class km gpkg vs csv differ: {bad}")
    total_in = ctx.roads_in.length.groupby(ctx.roads_in["highway"]).sum() / 1000.0
    over = [h for h in per.index if per[h] > total_in.get(h, 0.0) + 1e-6]
    need(not over, f"exposed length exceeds total OSM length for {over}")
    return f"{len(g)} features; geometry lengths match summary and per-class table"


# --- validation_results.csv

def check_validation_table(ctx):
    v = ctx.csv(P.OUT_VALIDATION)
    need(list(v.columns) == ["point_id", "suggested_label", "model_output", "category"], f"columns {list(v.columns)}")
    need(len(v) == 36, f"{len(v)} rows, not 36")
    need(v["point_id"].is_unique, "duplicate point_id")
    pts = ctx.val_points
    need(set(v["point_id"]) == set(pts["point_id"]), "point_ids differ from validation_points.gpkg")
    ref = dict(zip(pts["point_id"], pts["suggested_label"]))
    bad = v.loc[v["suggested_label"] != v["point_id"].map(ref), "point_id"].tolist()
    need(not bad, f"suggested_label differs from the data pack for {bad}")
    need(set(v["model_output"]) <= {"flooded", "non_flooded"}, f"model_output values {set(v['model_output'])}")
    need(set(v["category"]) <= set(DIAG_METRICS.values()), f"unknown categories {set(v['category'])}")
    expect = [CATEGORY_OF.get((s, m)) for s, m in zip(v["suggested_label"], v["model_output"])]
    bad = v.loc[v["category"] != pd.Series(expect, index=v.index), "point_id"].tolist()
    need(not bad, f"category inconsistent with (suggested_label, model_output) for {bad}")
    unc = v["category"] == "uncertain_cases"
    need(unc.sum() == 8, f"{unc.sum()} uncertain_cases, not 8")
    need((unc == (v["suggested_label"] == "uncertain")).all(), "uncertain_cases != suggested_label uncertain")
    return "36 unique points, labels from pack, categories consistent, 8 uncertain"


def check_validation_sampling(ctx):
    v = ctx.csv(P.OUT_VALIDATION)
    pts = ctx.val_points.set_index("point_id").loc[v["point_id"]]
    coords = list(zip(pts.geometry.x, pts.geometry.y))
    with rasterio.open(P.OUT_FLOOD_MASK) as r:
        vals = np.array([s[0] for s in r.sample(coords)])
    sampled = np.where(vals == 1, "flooded", "non_flooded")
    bad = [(pid, m, int(x)) for pid, m, s, x in zip(v["point_id"], v["model_output"], sampled, vals) if m != s]
    need(not bad, f"model_output != flood_mask.tif sample (point, csv, raster): {bad}")
    # the WGS84 lon/lat columns of the pack must point at the same pixels (catches lon/lat swaps upstream)
    ll = gpd.GeoSeries(gpd.points_from_xy(pts["lon"].astype(float), pts["lat"].astype(float)),
                       crs=P.CRS_LATLON).to_crs(P.CRS)
    far = float(np.max(np.hypot(ll.x.values - pts.geometry.x.values, ll.y.values - pts.geometry.y.values)))
    need(far < 5.0, f"pack lon/lat columns differ from geometry by up to {far:.1f} m")
    return f"model_output == flood_mask.tif at all 36 points ({int((vals == 1).sum())} flooded px)"


# --- priority_locations

def check_priority_csv(ctx):
    p, t = ctx.csv(P.OUT_PRIORITY), ctx.csv(P.TEMPLATE_PRIORITY)
    need(list(p.columns) == list(t.columns), f"columns {list(p.columns)} != template {list(t.columns)}")
    n = len(p)
    need(n >= 10, f"only {n} rows (need >= 10)")
    need(p["location_id"].is_unique, "duplicate location_id")
    need(all(re.fullmatch(r"FL-\d{3}", x) for x in p["location_id"]), "location_id not FL-NNN")
    need(sorted(p["location_id"]) == [f"FL-{i:03d}" for i in range(1, n + 1)], "location_id not FL-001..FL-n")
    rank = _num(p["priority_rank"])
    need((rank == rank.round()).all() and sorted(rank.astype(int)) == list(range(1, n + 1)),
         f"priority_rank not 1..{n} unique")
    need(set(p["asset_type"]) <= ASSET_TYPES, f"asset_type values {set(p['asset_type']) - ASSET_TYPES}")
    need(set(p["confidence"]) <= CONFIDENCE, f"confidence values {set(p['confidence']) - CONFIDENCE}")
    empty = p.loc[(p["priority_reason"].str.strip() == "") | (p["notes"].str.strip() == ""), "location_id"]
    need(empty.empty, f"empty priority_reason/notes for {empty.tolist()}")
    return f"{n} rows, template columns, ids/ranks 1..{n}, vocabularies ok"


def check_priority_location(ctx):
    p = ctx.csv(P.OUT_PRIORITY)
    lat, lon = _num(p["lat"]), _num(p["lon"])
    x0, y0, x1, y1 = AOI_BBOX
    out = p.loc[~(lon.between(x0, x1) & lat.between(y0, y1)), "location_id"].tolist()
    need(not out, f"outside AOI bbox {AOI_BBOX} (or lat/lon swapped): {out}")
    pts = gpd.GeoSeries(gpd.points_from_xy(lon, lat), crs=P.CRS_LATLON).to_crs(P.CRS)
    poly = ctx.aoi.geometry.union_all()
    outside = p.loc[~pts.within(poly).values, "location_id"].tolist()
    need(not outside, f"outside the AOI polygon: {outside}")
    return "all points inside the AOI bbox and pilot_boundary polygon"


def check_priority_geojson(ctx):
    p = ctx.csv(P.OUT_PRIORITY)
    g = gpd.read_file(P.OUT_PRIORITY.with_suffix(".geojson"))
    need(_epsg(g.crs) == 4326, f"geojson CRS {g.crs}")
    need(len(g) == len(p), f"geojson {len(g)} rows vs csv {len(p)}")
    missing = [c for c in p.columns if c not in g.columns]
    need(not missing, f"geojson missing properties {missing}")
    g = g.set_index("location_id").loc[p["location_id"]]
    for col in ["asset_type", "priority_reason", "confidence", "notes"]:
        diff = [i for i, a, b in zip(p["location_id"], p[col], g[col].astype(str)) if a != b]
        need(not diff, f"geojson {col} differs from csv for {diff}")
    need((g["priority_rank"].astype(int).values == p["priority_rank"].astype(int).values).all(), "rank differs")
    for col, gx in (("lat", g.geometry.y), ("lon", g.geometry.x)):
        need(np.allclose(gx.values, p[col].astype(float).values, atol=1e-6), f"geometry != csv {col}")
        need(np.allclose(g[col].astype(float).values, p[col].astype(float).values, atol=1e-9), f"{col} differs")
    return f"EPSG:4326, {len(g)} rows identical to csv, point geometry == lat/lon"


# --- GeoPackages

def check_flood_extent_gpkg(ctx):
    g = ctx.gpkg(P.OUT_FLOOD_EXTENT)
    need(_epsg(g.crs) == 32642, f"CRS {g.crs}")
    need({"patch_id", "area_ha"} <= set(g.columns), f"columns {list(g.columns)}")
    need(g["patch_id"].is_unique, "duplicate patch_id")
    need(g.geom_type.isin(["Polygon", "MultiPolygon"]).all(), f"geometry types {set(g.geom_type)}")
    need(g.is_valid.all() and (~g.is_empty).all(), f"{int((~g.is_valid).sum())} invalid / empty geometries")
    area = float(g["area_ha"].sum())
    sm = ctx.summary["likely_newly_flooded_area"]
    need(abs(area - sm) <= AREA_TOL_HA, f"sum(area_ha) {area:.2f} != summary {sm}")
    geo_area = float(g.geometry.area.sum()) / 1e4
    need(abs(geo_area - sm) <= AREA_TOL_HA, f"polygon area {geo_area:.4f} ha != summary {sm}")
    per = np.abs(g.geometry.area.values / 1e4 - g["area_ha"].astype(float).values).max()
    need(per <= 0.005 + 1e-9, f"area_ha differs from polygon area by up to {per:.4f} ha")
    return f"{len(g)} valid patches, sum(area_ha) = polygon area = {area:.2f} ha"


def check_exposed_roads_gpkg(ctx):
    g = ctx.gpkg(P.OUT_EXPOSED_ROADS)
    need(_epsg(g.crs) == 32642, f"CRS {g.crs}")
    need({"highway", "is_drivable", "exposed_km"} <= set(g.columns), f"columns {list(g.columns)}")
    need(g.geom_type.isin(["LineString", "MultiLineString"]).all(), f"geometry types {set(g.geom_type)}")
    need(g.is_valid.all() and (~g.is_empty).all(), "invalid / empty geometries")
    flood = ctx.gpkg(P.OUT_FLOOD_EXTENT).geometry.union_all()
    outside_km = float(g.geometry.difference(flood).length.sum()) / 1000.0
    need(outside_km <= OUTSIDE_FLOOD_TOL_KM, f"{outside_km * 1000:.2f} m of exposed road lies outside the flood")
    return f"{len(g)} valid lines, {outside_km * 1000:.3f} m outside the flood polygons (clipped)"


# --- rasters

def _check_grid(ctx, path, name):
    r, grid = ctx.raster(path), ctx.grid
    need(r["count"] == 1 and r["dtype"] == "uint8", f"{name}: {r['count']} band(s) {r['dtype']}")
    need(r["shape"] == GRID_SHAPE == grid["shape"], f"{name}: shape {r['shape']}")
    need(r["transform"].almost_equals(grid["transform"], precision=1e-6), f"{name}: transform {r['transform']}")
    need(_epsg(r["crs"]) == 32642, f"{name}: CRS {r['crs']}")
    need(r["nodata"] == NODATA, f"{name}: nodata {r['nodata']}")
    vals = set(np.unique(r["a"]).tolist())
    need(vals <= {0, 1, NODATA}, f"{name}: values {sorted(vals)}")
    outside = int(((r["a"] != NODATA) & ~ctx.aoi_mask).sum())
    need(outside == 0, f"{name}: {outside} data pixels outside the AOI")


def check_flood_mask_raster(ctx):
    _check_grid(ctx, P.OUT_FLOOD_MASK, "flood_mask.tif")
    a = ctx.raster(P.OUT_FLOOD_MASK)["a"]
    perm = ctx.raster(P.PERMANENT_WATER)["a"]
    on_perm = int(((a == 1) & (perm == 1)).sum())
    need(on_perm == 0, f"{on_perm} flood pixels on permanent_water_mask == 1")
    out_aoi = int(((a == 1) & ~ctx.aoi_mask).sum())
    need(out_aoi == 0, f"{out_aoi} flood pixels outside the AOI")
    need((a == 1).any(), "no flood pixels at all")
    return f"pack grid, nodata 255, values in {{0,1,255}}, 0 px on permanent water, 0 px outside AOI"


def check_cropland_raster(ctx):
    _check_grid(ctx, P.OUT_EXPOSED_CROPLAND, "exposed_cropland.tif")
    ec = ctx.raster(P.OUT_EXPOSED_CROPLAND)["a"]
    fm = ctx.raster(P.OUT_FLOOD_MASK)["a"]
    crop = ctx.raster(P.CROPLAND)["a"]
    need(((ec == NODATA) == (fm == NODATA)).all(), "NoData footprint differs from flood_mask.tif")
    need(((ec == 1) == ((fm == 1) & (crop == 1))).all(), "exposed_cropland != (flood_mask==1 & cropland_mask==1)")
    return "pack grid, nodata 255, == flood_mask==1 & cropland_mask==1"


def check_flood_is_decrease(ctx):
    """Every flood pixel must satisfy the decrease rule on the filtered SAR (no absolute difference)."""
    from src.flood import detect, io

    params = ctx.params or io.load_params()
    cd = params["change_detection"]
    sar = detect.load_sar(params)
    fm = ctx.raster(P.OUT_FLOOD_MASK)["a"] == 1
    d_vv = sar["post_vv"] - sar["pre_vv"]
    with np.errstate(invalid="ignore"):
        bad = int((fm & ~(d_vv < cd["vv_diff_max_db"])).sum())
    need(bad == 0, f"{bad} flood pixels without a VV decrease below {cd['vv_diff_max_db']} dB")
    return f"all flood pixels have filtered dVV < {cd['vv_diff_max_db']} dB (decrease only)"



# --- report-only extras (validation CIs, S2 cross-check, GFM benchmark)

OUT_WILSON = P.OUTPUT_DIR / "validation_wilson.csv"
OUT_S2 = P.OUTPUT_DIR / "s2_crosscheck.csv"
OUT_S2_MISSES = P.OUTPUT_DIR / "s2_misses.csv"
OUT_BENCHMARK = P.OUTPUT_DIR / "benchmark_comparison.csv"
EXTENTS = ("conservative", "headline", "liberal")
WILSON_COLUMNS = ["metric", "successes", "trials", "rate", "ci95_low", "ci95_high", "notes"]
BENCHMARK_COLUMNS = ["metric", "extent", "value", "unit", "notes", "iou", "precision", "recall", "f1"]
SCORE_TOL = 1e-3  # values are stored rounded to 4 decimals


def _optional(path) -> bool:
    """True if a report-only output exists. These steps are optional in run_pipeline (they need downloads)."""
    return path.exists() and path.stat().st_size > 0


def _check_scores(name, iou, prec, rec, f1):
    for k, x in (("iou", iou), ("precision", prec), ("recall", rec), ("f1", f1)):
        need(0.0 <= x <= 1.0, f"{name}: {k} = {x} not in [0, 1]")
    want = 2 * prec * rec / (prec + rec) if prec + rec > 0 else 0.0
    need(abs(f1 - want) <= SCORE_TOL, f"{name}: f1 {f1} != 2PR/(P+R) {want:.4f}")
    need(iou <= min(prec, rec) + SCORE_TOL, f"{name}: iou {iou} > min(precision, recall)")


def check_wilson(ctx):
    need(OUT_WILSON.exists(), f"{OUT_WILSON.name} missing (written by validate.run)")
    w = ctx.csv(OUT_WILSON)
    need(list(w.columns) == WILSON_COLUMNS, f"columns {list(w.columns)}")
    need(list(w["metric"]) == ["detection_rate", "false_alarm_rate"], f"metrics {list(w['metric'])}")
    vc = ctx.csv(P.OUT_VALIDATION)["category"].value_counts().to_dict()
    tp, fn = vc.get("correctly_detected_flooding", 0), vc.get("missed_flooding", 0)
    fp, tn = vc.get("false_positives", 0), vc.get("correctly_non_flooded", 0)
    unc = vc.get("uncertain_cases", 0)
    expect = {"detection_rate": (tp, tp + fn), "false_alarm_rate": (fp, fp + tn)}
    from src.flood.validate import wilson_ci
    for row in w.itertuples(index=False):
        k, n = int(row.successes), int(row.trials)
        need((k, n) == expect[row.metric], f"{row.metric}: {k}/{n} != validation_results.csv {expect[row.metric]}")
        rate, lo, hi = float(row.rate), float(row.ci95_low), float(row.ci95_high)
        need(0.0 <= lo <= rate <= hi <= 1.0, f"{row.metric}: not 0 <= low <= rate <= high <= 1 ({lo}, {rate}, {hi})")
        need(abs(rate - k / n) <= SCORE_TOL, f"{row.metric}: rate {rate} != {k}/{n}")
        wl, wh = wilson_ci(k, n)
        need(abs(lo - wl) <= SCORE_TOL and abs(hi - wh) <= SCORE_TOL,
             f"{row.metric}: CI ({lo}, {hi}) != Wilson ({wl:.4f}, {wh:.4f})")
        need("sample only" in row.notes, f"{row.metric}: note must say 'sample only'")
    need(tp + fn + fp + tn + unc == 36, f"trials + uncertain = {tp + fn + fp + tn + unc}, not 36")
    return (f"detection {tp}/{tp + fn}, false alarm {fp}/{fp + tn} (+{unc} uncertain = 36 points); "
            "rates and Wilson CIs in [0,1]")


def check_s2_crosscheck(ctx):
    if not _optional(OUT_S2):
        return f"skipped: {OUT_S2.name} not present (optional step)"
    s = ctx.csv(OUT_S2)
    need(list(s.columns) == ["metric", "value", "unit", "notes"], f"columns {list(s.columns)}")
    # (sar_only_post_mndwi_median is written twice with the same value, so names are not checked unique)
    v = dict(zip(s["metric"], s["value"]))
    ext_names = s.loc[s["metric"].str.startswith("extent_"), "metric"]
    need(ext_names.is_unique, "duplicate extent rows")
    keys = [f"extent_{e}_{m}" for e in EXTENTS for m in ("sar_ha", "both_ha", "iou", "precision", "recall", "f1")]
    missing = [k for k in keys if k not in v]
    need(not missing, f"missing extent rows: {missing}")
    f = {k: float(v[k]) for k in keys}
    for e in EXTENTS:
        _check_scores(f"S2 {e}", *(f[f"extent_{e}_{m}"] for m in ("iou", "precision", "recall", "f1")))
        need(f[f"extent_{e}_both_ha"] <= f[f"extent_{e}_sar_ha"] + AREA_TOL_HA, f"S2 {e}: both_ha > sar_ha")
    a = [f[f"extent_{e}_sar_ha"] for e in EXTENTS]
    r = [f[f"extent_{e}_recall"] for e in EXTENTS]
    need(a == sorted(a) and r == sorted(r), f"extents not nested: areas {a}, recall {r}")
    need(abs(f["extent_headline_sar_ha"] - float(v["t0.0_clean_sar_flood_ha"])) <= AREA_TOL_HA,
         "headline extent area != t0.0_clean_sar_flood_ha")
    need(abs(f["extent_headline_iou"] - float(v["t0.0_clean_iou"])) <= SCORE_TOL, "headline IoU != t0.0_clean_iou")
    return "3 extents; scores in [0,1], F1 = 2PR/(P+R), nested; headline == t0.0_clean rows: " + ", ".join(
        f"{e} F1 {f[f'extent_{e}_f1']:.3f}" for e in EXTENTS)


def check_s2_misses(ctx):
    if not _optional(OUT_S2_MISSES):
        return f"skipped: {OUT_S2_MISSES.name} not present (optional step)"
    m = ctx.csv(OUT_S2_MISSES)
    need(list(m.columns) == ["metric", "value", "unit", "notes"], f"columns {list(m.columns)}")
    need(m["metric"].is_unique, "duplicate metric names")
    num = m[m["unit"] != "text"]
    val = _num(num["value"])
    need(np.isfinite(val).all(), "non-finite values")
    pct = val[num["unit"] == "%"]
    need(((pct >= 0) & (pct <= 100)).all(), f"% values outside [0, 100]: {pct[(pct < 0) | (pct > 100)].tolist()}")
    v = dict(zip(num["metric"], val))
    for k in ("s2_new_water_ha", "miss_ha", "miss_pct_of_s2_new_water"):
        need(k in v, f"missing row {k}")
    expect = 100 * v["miss_ha"] / v["s2_new_water_ha"] if v["s2_new_water_ha"] > 0 else 0.0
    need(abs(v["miss_pct_of_s2_new_water"] - expect) <= 0.01, "miss_pct != miss_ha / s2_new_water_ha")
    if _optional(OUT_S2):
        s = dict(zip(ctx.csv(OUT_S2)["metric"], ctx.csv(OUT_S2)["value"]))
        need(abs(v["miss_ha"] - float(s["s2_only_ha"])) <= AREA_TOL_HA, "miss_ha != s2_crosscheck s2_only_ha")
        rec = float(s["extent_headline_recall"])
        need(abs(v["miss_pct_of_s2_new_water"] / 100 - (1 - rec)) <= SCORE_TOL, "miss_pct != 1 - headline recall")
    return f"{len(m)} rows; % in [0,100]; miss {v['miss_ha']:.2f} ha = {v['miss_pct_of_s2_new_water']:.2f} % = 1 - recall"


def check_benchmark(ctx):
    if not _optional(OUT_BENCHMARK):
        return f"skipped: {OUT_BENCHMARK.name} not present (optional step)"
    b = ctx.csv(OUT_BENCHMARK)
    need(list(b.columns) == BENCHMARK_COLUMNS, f"columns {list(b.columns)}")
    ext = b[b["metric"] == "extent_vs_gfm"]
    need(list(ext["extent"]) == list(EXTENTS), f"extent_vs_gfm rows {list(ext['extent'])}")
    need((b.loc[b["metric"] != "extent_vs_gfm", ["extent", "iou", "precision", "recall", "f1"]] == "").all().all(),
         "score columns filled on non-extent rows")
    sc = {e: [float(x) for x in r] for e, *r in ext[["extent", "iou", "precision", "recall", "f1"]].itertuples(index=False)}
    for e in EXTENTS:
        _check_scores(f"GFM {e}", *sc[e])
    area = dict(zip(ext["extent"], _num(ext["value"])))
    a = [area[e] for e in EXTENTS]
    need(a == sorted(a), f"extent areas not nested: {a}")
    need(abs(area["headline"] - ctx.summary["likely_newly_flooded_area"]) <= AREA_TOL_HA,
         f"headline extent {area['headline']} ha != summary flood area")
    need(abs(sc["headline"][0] - float(dict(zip(b["metric"], b["value"]))["all_iou"])) <= SCORE_TOL,
         "headline IoU != all_iou")
    return "3 extents; scores in [0,1], F1 = 2PR/(P+R), nested; headline = summary area: " + ", ".join(
        f"{e} F1 {sc[e][3]:.3f}" for e in EXTENTS)


CHECKS = [
    ("required outputs exist", check_files_exist),
    ("summary: template columns/metrics/units/notes", check_summary_shape),
    ("summary: values numeric", check_summary_values),
    ("summary: road notes 'indicative'", check_summary_road_notes),
    ("summary: diag counts (36, uncertain 8)", check_summary_diag),
    ("summary: area == flood_mask px x 0.01", check_summary_area),
    ("summary: cropland == exposed_cropland px x 0.01", check_summary_cropland),
    ("roads_by_class: columns, classes, sums", check_roads_by_class),
    ("exposed_roads.gpkg: lengths match tables", check_roads_gpkg_lengths),
    ("validation: table, vocabulary, categories", check_validation_table),
    ("validation: model_output == flood_mask sample", check_validation_sampling),
    ("priority: template columns, ids, ranks, vocab", check_priority_csv),
    ("priority: lat/lon inside AOI", check_priority_location),
    ("priority: geojson EPSG:4326 == csv", check_priority_geojson),
    ("new_flood_extent.gpkg: CRS, schema, area", check_flood_extent_gpkg),
    ("exposed_roads.gpkg: CRS, schema, clipped", check_exposed_roads_gpkg),
    ("flood_mask.tif: grid, values, perm water, AOI", check_flood_mask_raster),
    ("exposed_cropland.tif: grid, values, consistency", check_cropland_raster),
    ("flood_mask: decrease-only rule", check_flood_is_decrease),
    ("validation_wilson.csv: counts, rates, Wilson CIs", check_wilson),
    ("s2_crosscheck.csv: 3 extents (report-only)", check_s2_crosscheck),
    ("s2_misses.csv: schema, % range, = 1 - recall", check_s2_misses),
    ("benchmark_comparison.csv: 3 extents vs GFM", check_benchmark),
]


def run(params: dict | None = None, verbose: bool = True) -> dict:
    """Run every check; never raises. Returns {"passed": n, "failed": [names], "results": [...]}."""
    ctx = Ctx(params)
    results = []
    files_ok = True
    for name, fn in CHECKS:
        if not files_ok and fn is not check_files_exist:
            ok, detail = False, "skipped: required outputs missing"
        else:
            try:
                ok, detail = True, fn(ctx)
            except CheckFailed as e:
                ok, detail = False, str(e)
            except Exception as e:  # noqa: BLE001  (a crashing check is a FAIL, not a crash)
                ok, detail = False, f"{type(e).__name__}: {e}"
            if fn is check_files_exist:
                files_ok = ok
        results.append({"check": name, "ok": ok, "detail": detail})
        if verbose:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
    failed = [r["check"] for r in results if not r["ok"]]
    passed = len(results) - len(failed)
    if verbose:
        print(f"\n{passed}/{len(results)} checks passed" + (f"; FAILED: {failed}" if failed else ""))
    return {"passed": passed, "failed": failed, "results": results}


if __name__ == "__main__":
    res = run()
    sys.exit(1 if res["failed"] else 0)
