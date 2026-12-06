"""Checks on the committed outputs/ (they are in git, so these run on CI without the data pack).

Schemas follow docs/CONTRACT.md and the data-pack templates (hard-coded in tests/_templates.py
because 06_templates/ is not on CI). Golden numbers below are the submitted results: if the
method is changed on purpose, rerun the pipeline and update them here in the same commit.
"""
from __future__ import annotations

from io import StringIO

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio

from src.common import paths as P
from src.flood import check_outputs, validate
from tests._templates import (
    PRIORITY_COLUMNS, SUMMARY_COLUMNS, SUMMARY_METRICS, SUMMARY_TEMPLATE_CSV, SUMMARY_UNITS,
)

GOLDEN_FLOOD_AREA_HA = "10230.30"
GRID_SHAPE = (3018, 2903)
LON_MIN, LAT_MIN, LON_MAX, LAT_MAX = check_outputs.AOI_BBOX


def _csv(path):
    assert path.exists(), f"{path.name} missing from outputs/ (run python -m src.flood.run_pipeline)"
    return pd.read_csv(path, dtype=str, keep_default_na=False)


@pytest.fixture(scope="module")
def summary():
    return _csv(P.OUT_SUMMARY)


@pytest.fixture(scope="module")
def sval(summary):
    return {m: float(v) for m, v in zip(summary["metric"], summary["value"])}


@pytest.fixture(scope="module")
def flood_mask():
    with rasterio.open(P.OUT_FLOOD_MASK) as r:
        return {"a": r.read(1), "crs": r.crs, "nodata": r.nodata, "dtype": r.dtypes[0],
                "shape": (r.height, r.width), "res": r.res}


# --------------------------------------------------------------------------- summary_metrics.csv

def test_summary_matches_template(summary):
    tpl = pd.read_csv(StringIO(SUMMARY_TEMPLATE_CSV), dtype=str, keep_default_na=False)
    assert list(summary.columns) == SUMMARY_COLUMNS
    assert list(summary["metric"]) == SUMMARY_METRICS
    assert list(summary["unit"]) == SUMMARY_UNITS
    for got, want in zip(summary["notes"], tpl["notes"]):
        assert got.startswith(want)


def test_summary_values(summary, sval):
    v = pd.to_numeric(summary["value"], errors="raise")
    assert np.isfinite(v).all() and (v >= 0).all()
    assert summary.loc[summary["metric"] == "likely_newly_flooded_area", "value"].item() == GOLDEN_FLOOD_AREA_HA
    assert sval["potentially_exposed_cropland"] <= sval["likely_newly_flooded_area"]
    assert sval["potentially_exposed_drivable_roads"] <= sval["potentially_exposed_all_roads"]
    diag = [sval[m] for m in SUMMARY_METRICS if m.startswith("diag_")]
    assert all(d == int(d) for d in diag)
    assert sum(diag) == 36
    assert sval["diag_uncertain_cases"] == 8


def test_summary_road_notes_indicative(summary):
    roads = summary[summary["metric"].str.contains("roads")]
    assert len(roads) == 2
    assert roads["notes"].str.lower().str.contains("indicative").all()


# --------------------------------------------------------------------------- validation_results.csv

def test_validation_results(sval):
    v = _csv(P.OUT_VALIDATION)
    assert list(v.columns) == ["point_id", "suggested_label", "model_output", "category"]
    assert len(v) == 36 and v["point_id"].is_unique
    assert set(v["suggested_label"]) <= {"flooded", "non_flooded", "uncertain"}
    assert set(v["model_output"]) <= {"flooded", "non_flooded"}
    assert set(v["category"]) <= set(validate.CATEGORIES)
    for ref, model, cat in v[["suggested_label", "model_output", "category"]].itertuples(index=False):
        assert validate.categorize(ref, model) == cat
    counts = v["category"].value_counts()
    assert counts.sum() == 36
    assert counts.get("uncertain_cases", 0) == 8 == int((v["suggested_label"] == "uncertain").sum())
    for metric, cat in check_outputs.DIAG_METRICS.items():
        assert sval[metric] == counts.get(cat, 0), metric


# --------------------------------------------------------------------------- roads

def test_roads_by_class(sval):
    r = _csv(P.OUT_ROADS_BY_CLASS)
    assert list(r.columns) == ["highway", "is_drivable", "exposed_km"]
    assert r["highway"].is_unique
    assert set(r["is_drivable"]) <= {"True", "False"}
    km = pd.to_numeric(r["exposed_km"])
    assert (km >= 0).all()
    drivable = km[r["is_drivable"] == "True"].sum()
    assert drivable == pytest.approx(sval["potentially_exposed_drivable_roads"], abs=0.01)
    assert km.sum() == pytest.approx(sval["potentially_exposed_all_roads"], abs=0.01)


def test_exposed_roads_gpkg(sval):
    g = gpd.read_file(P.OUT_EXPOSED_ROADS)
    assert g.crs.to_epsg() == 32642
    assert {"highway", "is_drivable", "exposed_km"} <= set(g.columns)
    assert g.geom_type.isin(["LineString", "MultiLineString"]).all()
    np.testing.assert_allclose(g["exposed_km"], g.length / 1000.0, atol=1e-6)
    drv = g["is_drivable"].astype(bool)
    assert g.loc[drv, "exposed_km"].sum() == pytest.approx(sval["potentially_exposed_drivable_roads"], abs=0.01)
    assert g["exposed_km"].sum() == pytest.approx(sval["potentially_exposed_all_roads"], abs=0.01)


# --------------------------------------------------------------------------- flood extent / rasters

def test_flood_mask_handoff_contract(flood_mask, sval):
    fm = flood_mask
    assert fm["crs"].to_epsg() == 32642
    assert fm["shape"] == GRID_SHAPE
    assert fm["res"] == (10.0, 10.0)
    assert fm["dtype"] == "uint8" and fm["nodata"] == 255
    assert set(np.unique(fm["a"]).tolist()) <= {0, 1, 255}
    area = int((fm["a"] == 1).sum()) * 0.01
    assert f"{area:.2f}" == GOLDEN_FLOOD_AREA_HA
    assert area == pytest.approx(sval["likely_newly_flooded_area"], abs=0.01)


def test_exposed_cropland_raster(flood_mask, sval):
    with rasterio.open(P.OUT_EXPOSED_CROPLAND) as r:
        assert r.crs.to_epsg() == 32642 and (r.height, r.width) == GRID_SHAPE
        assert r.dtypes[0] == "uint8" and r.nodata == 255
        c = r.read(1)
    assert set(np.unique(c).tolist()) <= {0, 1, 255}
    assert not ((c == 1) & (flood_mask["a"] != 1)).any(), "exposed cropland outside the flood mask"
    assert np.array_equal(c == 255, flood_mask["a"] == 255)
    assert int((c == 1).sum()) * 0.01 == pytest.approx(sval["potentially_exposed_cropland"], abs=0.01)


def test_new_flood_extent_gpkg(sval):
    g = gpd.read_file(P.OUT_FLOOD_EXTENT)
    assert g.crs.to_epsg() == 32642
    assert {"patch_id", "area_ha"} <= set(g.columns)
    assert g["patch_id"].is_unique
    assert g.is_valid.all()
    assert g["area_ha"].sum() == pytest.approx(sval["likely_newly_flooded_area"], abs=0.5)
    assert g.area.sum() / 10_000 == pytest.approx(sval["likely_newly_flooded_area"], abs=0.01)


# --------------------------------------------------------------------------- priority locations

def test_priority_csv():
    p = _csv(P.OUT_PRIORITY)
    assert list(p.columns) == PRIORITY_COLUMNS
    n = len(p)
    assert n >= 10
    assert sorted(p["location_id"]) == [f"FL-{i:03d}" for i in range(1, n + 1)]
    assert sorted(pd.to_numeric(p["priority_rank"]).astype(int)) == list(range(1, n + 1))
    assert set(p["asset_type"]) <= check_outputs.ASSET_TYPES
    assert set(p["confidence"]) <= check_outputs.CONFIDENCE
    assert (p["priority_reason"].str.strip() != "").all() and (p["notes"].str.strip() != "").all()
    lat, lon = pd.to_numeric(p["lat"]), pd.to_numeric(p["lon"])
    assert lat.between(LAT_MIN, LAT_MAX).all(), "lat outside AOI (EPSG:4326 expected; lat/lon swapped?)"
    assert lon.between(LON_MIN, LON_MAX).all(), "lon outside AOI (EPSG:4326 expected; lat/lon swapped?)"


def test_priority_geojson_is_wgs84_and_matches_csv():
    g = gpd.read_file(P.OUT_PRIORITY.with_suffix(".geojson"))
    p = _csv(P.OUT_PRIORITY)
    assert g.crs.to_epsg() == 4326
    assert len(g) == len(p)
    g = g.set_index("location_id").loc[p["location_id"]]
    np.testing.assert_allclose(g.geometry.x.values, pd.to_numeric(p["lon"]).values, atol=1e-6)
    np.testing.assert_allclose(g.geometry.y.values, pd.to_numeric(p["lat"]).values, atol=1e-6)


# --------------------------------------------------------------------------- report-only extras
# Wilson CIs, S2 cross-check (3 extents + misses), GFM benchmark (3 extents). These read CSVs only,
# so the check_outputs checks run here without the data pack.

EXTENTS = list(check_outputs.EXTENTS)


@pytest.fixture(scope="module")
def ctx():
    return check_outputs.Ctx(None)


def test_validation_wilson(ctx):
    w = _csv(check_outputs.OUT_WILSON)
    assert list(w.columns) == check_outputs.WILSON_COLUMNS
    assert list(w["metric"]) == ["detection_rate", "false_alarm_rate"]
    for c in ("rate", "ci95_low", "ci95_high"):
        assert pd.to_numeric(w[c]).between(0, 1).all(), c
    assert w["notes"].str.contains("sample only").all()
    check_outputs.check_wilson(ctx)


def test_s2_crosscheck_extents(ctx):
    s = _csv(check_outputs.OUT_S2)
    assert list(s.columns) == ["metric", "value", "unit", "notes"]
    v = dict(zip(s["metric"], s["value"]))
    for e in EXTENTS:
        for k in ("sar_ha", "both_ha", "iou", "precision", "recall", "f1"):
            assert f"extent_{e}_{k}" in v, f"extent_{e}_{k}"
    check_outputs.check_s2_crosscheck(ctx)


def test_s2_misses(ctx):
    m = _csv(check_outputs.OUT_S2_MISSES)
    assert list(m.columns) == ["metric", "value", "unit", "notes"]
    assert {"s2_new_water_ha", "miss_ha", "miss_pct_of_s2_new_water", "miss_on_cropland_pct"} <= set(m["metric"])
    check_outputs.check_s2_misses(ctx)


def test_benchmark_extents(ctx, sval):
    b = _csv(check_outputs.OUT_BENCHMARK)
    assert list(b.columns) == check_outputs.BENCHMARK_COLUMNS
    ext = b[b["metric"] == "extent_vs_gfm"]
    assert list(ext["extent"]) == EXTENTS
    assert float(ext.loc[ext["extent"] == "headline", "value"].item()) == pytest.approx(
        sval["likely_newly_flooded_area"], abs=0.01)
    check_outputs.check_benchmark(ctx)
