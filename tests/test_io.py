"""Unit tests for src/flood/io.py on a tiny synthetic GeoTIFF (no data pack needed)."""
from __future__ import annotations

import numpy as np
import pytest
import rasterio
from affine import Affine

from src.common import paths as P
from src.flood import io


@pytest.fixture
def fake_grid(tmp_path, monkeypatch):
    """A 6 x 8 float32 'pre VV' raster on a 10 m EPSG:32642 grid, used as the pack grid."""
    path = tmp_path / "pre_vv.tif"
    a = np.full((6, 8), -10.0, "float32")
    a[0, 0] = P.SAR_NODATA
    prof = {
        "driver": "GTiff", "dtype": "float32", "nodata": P.SAR_NODATA, "count": 1,
        "height": 6, "width": 8, "crs": P.CRS, "transform": Affine(10, 0, 433760, 0, -10, 4496870),
    }
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(a, 1)
    monkeypatch.setattr(P, "PRE_VV", path)
    io._grid_profile.cache_clear()
    yield path
    io._grid_profile.cache_clear()  # never leak the fake grid into other tests


def test_grid_profile_returns_independent_copy(fake_grid):
    """Regression: callers .update() the profile for writing; that must not leak into later calls."""
    p1 = io.grid_profile()
    assert p1["dtype"] == "float32" and p1["nodata"] == P.SAR_NODATA
    p1.update(dtype="uint8", nodata=255, compress="lzw")
    p1["height"] = 1
    p2 = io.grid_profile()
    assert p2 is not p1
    assert p2["dtype"] == "float32"
    assert p2["nodata"] == P.SAR_NODATA
    assert p2["height"] == 6
    assert "compress" not in p2 or p2["compress"] != "lzw"


def test_write_mask_does_not_change_grid_profile(fake_grid, tmp_path):
    before = io.grid_profile()
    mask = np.zeros((6, 8), bool)
    mask[2:4, 3:5] = True
    valid = np.ones((6, 8), bool)
    valid[:, 0] = False
    out = tmp_path / "mask.tif"
    io.write_mask(out, mask, valid)

    assert io.grid_profile() == before, "write_mask must not mutate the cached pack-grid profile"
    with rasterio.open(out) as r:
        assert r.dtypes[0] == "uint8"
        assert r.nodata == io.MASK_NODATA
        assert r.crs.to_epsg() == 32642
        assert r.transform == before["transform"]
        a = r.read(1)
    assert set(np.unique(a)) == {0, 1, 255}
    assert (a[:, 0] == 255).all()
    assert (a[2:4, 3:5] == 1).all()
    assert int((a == 1).sum()) == 4


def test_read_float_turns_nodata_into_nan(fake_grid):
    a = io.read_float(fake_grid)
    assert a.dtype == np.float32
    assert np.isnan(a[0, 0])
    assert np.isnan(a).sum() == 1
    assert np.nanmax(a) == pytest.approx(-10.0)


@pytest.mark.data
def test_grid_profile_on_data_pack_is_pack_grid():
    io._grid_profile.cache_clear()
    p = io.grid_profile()
    assert (p["height"], p["width"]) == (3018, 2903)
    assert p["crs"].to_epsg() == 32642
    assert abs(p["transform"].a) == 10 and abs(p["transform"].e) == 10
    p.update(dtype="uint8", nodata=255)
    assert io.grid_profile()["nodata"] == P.SAR_NODATA
