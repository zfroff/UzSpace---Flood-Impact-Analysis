"""Exposure geometry helpers on synthetic data (no data pack needed).

Graded rule: exposed road length = geometry CLIPPED to the flood extent, in EPSG:32642.
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pytest
from affine import Affine
from shapely.geometry import LineString, box

from src.common import paths as P
from src.flood import exposure, io


def _roads():
    return gpd.GeoDataFrame(
        {
            "osm_id": [1, 2, 3, 4],
            "highway": ["primary", "track", "residential", "primary"],
            "is_drivable": [True, False, True, True],
        },
        geometry=[
            LineString([(-50, 50), (150, 50)]),  # 200 m long, 100 m inside the flood box
            LineString([(20, -30), (20, 130)]),  # 160 m long, 100 m inside
            LineString([(500, 500), (600, 500)]),  # far away: not exposed
            LineString([(10, 10), (90, 10)]),  # 80 m, fully inside
        ],
        crs=P.CRS,
    )


def _flood_box():
    return gpd.GeoDataFrame({"patch_id": [1], "area_ha": [1.0]}, geometry=[box(0, 0, 100, 100)], crs=P.CRS)


def test_clip_roads_keeps_only_the_flooded_part():
    out = exposure.clip_roads(_roads(), _flood_box())
    assert out.crs.to_epsg() == 32642
    assert set(out["osm_id"]) == {1, 2, 4}
    km = out.groupby("osm_id")["exposed_km"].sum()
    assert km[1] == pytest.approx(0.100)  # clipped, not the whole 0.2 km segment
    assert km[2] == pytest.approx(0.100)
    assert km[4] == pytest.approx(0.080)
    np.testing.assert_allclose(out["exposed_km"], out.length / 1000.0)
    assert out["is_drivable"].dtype == bool
    assert out.within(box(0, 0, 100, 100).buffer(1e-6)).all()


def test_clip_roads_empty_flood():
    empty = gpd.GeoDataFrame({"patch_id": [], "area_ha": []}, geometry=[], crs=P.CRS)
    out = exposure.clip_roads(_roads(), empty)
    assert len(out) == 0 and "exposed_km" in out.columns


def test_roads_by_class_lists_every_class_including_zero():
    roads = _roads()
    by = exposure.roads_by_class(roads, exposure.clip_roads(roads, _flood_box()))
    assert list(by.columns) == ["highway", "is_drivable", "exposed_km"]
    d = by.set_index("highway")
    assert set(d.index) == {"primary", "track", "residential"}
    assert d.loc["primary", "exposed_km"] == pytest.approx(0.18)
    assert d.loc["track", "exposed_km"] == pytest.approx(0.10)
    assert d.loc["residential", "exposed_km"] == 0.0
    assert not d.loc["track", "is_drivable"] and d.loc["primary", "is_drivable"]
    assert list(by["exposed_km"]) == sorted(by["exposed_km"], reverse=True)


def test_flood_polygons_area_equals_pixel_count(monkeypatch):
    monkeypatch.setattr(io, "grid_profile", lambda: {"transform": Affine(10, 0, 0, 0, -10, 100)})
    flood = np.zeros((10, 10), bool)
    flood[0:3, 0:3] = True  # 9 px
    flood[3, 3] = True      # diagonal touch -> same 8-connected patch (10 px)
    flood[7:9, 6:9] = True  # 6 px, separate patch
    g = exposure.flood_polygons(flood)
    assert g.crs.to_epsg() == 32642
    assert list(g.columns) == ["patch_id", "area_ha", "geometry"]
    assert list(g["patch_id"]) == [1, 2]
    assert list(g["area_ha"]) == pytest.approx([0.10, 0.06])
    assert g.area.sum() / 10_000 == pytest.approx(flood.sum() * io.PIXEL_AREA_HA)
    assert g.is_valid.all()


def test_flood_polygons_empty():
    g = exposure.flood_polygons(np.zeros((5, 5), bool))
    assert len(g) == 0
