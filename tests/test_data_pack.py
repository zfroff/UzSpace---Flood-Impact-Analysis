"""Integration tests against the real data pack. Skipped automatically when it is missing (CI).

These never write into outputs/: they recompute in memory and compare with the committed files.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.common import paths as P
from src.flood import check_outputs, detect, io
from tests._templates import PRIORITY_COLUMNS, SUMMARY_COLUMNS, SUMMARY_METRICS, SUMMARY_UNITS

pytestmark = pytest.mark.data


def test_all_inputs_present():
    assert P.missing_inputs() == []


def test_hardcoded_templates_match_data_pack():
    """tests/_templates.py is a copy of 06_templates/ for CI; it must stay identical."""
    s = pd.read_csv(P.TEMPLATE_SUMMARY, dtype=str, keep_default_na=False)
    assert list(s.columns) == SUMMARY_COLUMNS
    assert list(s["metric"]) == SUMMARY_METRICS
    assert list(s["unit"]) == SUMMARY_UNITS
    p = pd.read_csv(P.TEMPLATE_PRIORITY, dtype=str, keep_default_na=False)
    assert list(p.columns) == PRIORITY_COLUMNS


def test_check_outputs_all_pass():
    """The full graded-requirements checker (19 checks) passes on the committed outputs."""
    res = check_outputs.run(verbose=False)
    failed = {r["check"]: r["detail"] for r in res["results"] if not r["ok"]}
    assert not failed, failed
    assert res["passed"] == len(check_outputs.CHECKS)


def test_detection_reproduces_committed_flood_mask():
    """Reproducibility: rerunning detection from the data pack gives the committed mask bit for bit."""
    params = io.load_params()
    res = detect.detect(params)
    flood, valid = io.read_flood_mask()
    assert res["flood"].shape == flood.shape
    n_diff = int((res["flood"] != flood).sum())
    assert n_diff == 0, f"{n_diff} pixels differ from outputs/flood_mask.tif (rerun the pipeline?)"
    assert np.array_equal(res["valid"], valid)
    assert f"{res['flood'].sum() * io.PIXEL_AREA_HA:.2f}" == "10230.30"
