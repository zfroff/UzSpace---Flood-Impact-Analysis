"""Shared test setup.

- Puts the repo root on sys.path and imports geo_env before rasterio/geopandas/pyproj
  (see AGENTS.md: PostGIS PROJ_LIB/GDAL_DATA override on the main machine).
- Tests marked @pytest.mark.data need the data pack (git-ignored, not on GitHub CI).
  They are skipped automatically when src.common.paths.missing_inputs() is non-empty.
  To simulate CI locally: set FLOOD_DATA_DIR to an empty folder.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import geo_env  # noqa: E402,F401  (must run before rasterio/geopandas/pyproj)

import pytest  # noqa: E402

from src.common import paths as P  # noqa: E402

MISSING = P.missing_inputs()


def pytest_report_header(config):
    if MISSING:
        return f"data pack: MISSING ({len(MISSING)} files) in {P.DATA_DIR} -> 'data' tests skipped"
    return f"data pack: found in {P.DATA_DIR}"


def pytest_collection_modifyitems(config, items):
    if not MISSING:
        return
    skip = pytest.mark.skip(reason=f"data pack not found in {P.DATA_DIR} (set FLOOD_DATA_DIR)")
    for item in items:
        if item.get_closest_marker("data") is not None:
            item.add_marker(skip)
