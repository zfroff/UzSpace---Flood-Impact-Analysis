"""Flood recession (src/flood/recession.py): duration logic, offline behaviour, committed outputs.

The Sentinel-1 time series is downloaded on demand and is not available on CI, so only the
pure logic, the "no data -> {}" path and the committed outputs/ files are tested there.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import rasterio

from src.common import paths as P
from src.flood import recession

CSV = P.OUTPUT_DIR / "flood_recession.csv"
TIF = P.OUTPUT_DIR / "flood_duration.tif"


def test_duration_counts_consecutive_only():
    first = np.array([[1, 1, 1, 1, 0]], dtype=bool)
    m2 = np.array([[0, 1, 1, 0, 1]], dtype=bool)
    m3 = np.array([[1, 0, 1, 1, 1]], dtype=bool)  # pixel 0 and 3 come back: not consecutive
    dur = recession.duration_counts(first, [m2, m3])
    assert dur.dtype == np.uint8
    assert dur.tolist() == [[1, 2, 3, 1, 0]]


def test_duration_counts_no_later_passes():
    first = np.array([[True, False]])
    assert recession.duration_counts(first, []).tolist() == [[1, 0]]


def test_run_returns_empty_dict_without_data(monkeypatch):
    monkeypatch.setattr(recession, "fetch", lambda *a, **k: None)
    assert recession.run({"speckle_filter": {}}, make_figures=False) == {}


@pytest.fixture(scope="module")
def rec():
    if not CSV.exists():
        pytest.skip("outputs/flood_recession.csv not built (needs the Sentinel-1 download)")
    return pd.read_csv(CSV)


def test_recession_csv_schema(rec):
    need = ["date", "days_after_breach", "flooded_ha", "flooded_cropland_ha",
            "still_flooded_share_of_5may", "notes"]
    assert list(rec.columns[: len(need)]) == need
    assert (rec.role == "control").sum() == 1
    post = rec[rec.role == "post-breach"].sort_values("date")
    assert post.date.iloc[0] == P.POST_DATE
    assert post.still_flooded_share_of_5may.iloc[0] == pytest.approx(1.0)
    assert (post.flooded_cropland_ha <= post.flooded_ha).all()
    assert (post.days_after_breach > 0).all()


def test_recession_5may_matches_summary(rec):
    s = pd.read_csv(P.OUTPUT_DIR / "summary_metrics.csv")
    area = float(s.loc[s.metric == "likely_newly_flooded_area", "value"].iloc[0])
    r05 = rec[(rec.role == "post-breach") & (rec.date == P.POST_DATE)].iloc[0]
    assert r05.flooded_ha == pytest.approx(area, abs=0.05)


def test_duration_raster_contract(rec):
    with rasterio.open(TIF) as r, rasterio.open(P.OUT_FLOOD_MASK) as f:
        assert (r.width, r.height, r.crs.to_epsg()) == (f.width, f.height, 32642)
        assert r.transform == f.transform and r.nodata == 255 and r.dtypes[0] == "uint8"
        d, m = r.read(1), f.read(1)
    n_post = int((rec.role == "post-breach").sum())
    assert set(np.unique(d)) <= set(range(n_post + 1)) | {255}
    assert ((d >= 1) & (d != 255)).sum() == (m == 1).sum()  # every 5 May pixel has >= 1
    assert ((d == 255) == (m == 255)).all()
