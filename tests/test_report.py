"""report.write_summary writes the template shape exactly (no data pack needed)."""
from __future__ import annotations

import pandas as pd
import pytest

from src.common import paths as P
from src.flood import report
from tests._templates import SUMMARY_COLUMNS, SUMMARY_METRICS, SUMMARY_TEMPLATE_CSV, SUMMARY_UNITS

METRICS = {
    "likely_newly_flooded_area_ha": 1234.5,
    "potentially_exposed_cropland_ha": 600.004,
    "potentially_exposed_drivable_roads_km": 12.3456,
    "potentially_exposed_all_roads_km": 40.0,
}
COUNTS = {
    "correctly_detected_flooding": 10,
    "false_positives": 1,
    "missed_flooding": 4,
    "correctly_non_flooded": 13,
    "uncertain_cases": 8,
}


@pytest.fixture
def summary_env(tmp_path, monkeypatch):
    tpl = tmp_path / "summary_metrics_template.csv"
    tpl.write_text(SUMMARY_TEMPLATE_CSV, encoding="utf-8")
    out_dir = tmp_path / "outputs"
    monkeypatch.setattr(P, "TEMPLATE_SUMMARY", tpl)
    monkeypatch.setattr(P, "OUTPUT_DIR", out_dir)
    monkeypatch.setattr(P, "OUT_SUMMARY", out_dir / "summary_metrics.csv")
    return tpl, out_dir / "summary_metrics.csv"


def _read(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def test_write_summary_matches_template_shape(summary_env):
    tpl_path, out_path = summary_env
    report.write_summary(METRICS, COUNTS)
    out, tpl = _read(out_path), _read(tpl_path)

    assert list(out.columns) == SUMMARY_COLUMNS
    assert list(out["metric"]) == SUMMARY_METRICS == list(tpl["metric"])
    assert list(out["unit"]) == SUMMARY_UNITS
    # template note text is kept at the start of every note
    for got, want in zip(out["notes"], tpl["notes"]):
        assert got.startswith(want), (got, want)


def test_write_summary_values_and_formats(summary_env):
    _, out_path = summary_env
    report.write_summary(METRICS, COUNTS)
    v = dict(zip(*(_read(out_path)[c] for c in ("metric", "value"))))
    assert v["likely_newly_flooded_area"] == "1234.50"
    assert v["potentially_exposed_cropland"] == "600.00"
    assert v["potentially_exposed_drivable_roads"] == "12.35"
    assert v["potentially_exposed_all_roads"] == "40.00"
    assert v["diag_correctly_detected_flooding"] == "10"
    assert v["diag_false_positives"] == "1"
    assert v["diag_missed_flooding"] == "4"
    assert v["diag_correctly_non_flooded"] == "13"
    assert v["diag_uncertain_cases"] == "8"
    diag = [int(v[m]) for m in SUMMARY_METRICS if m.startswith("diag_")]
    assert sum(diag) == 36


def test_write_summary_road_notes_say_indicative(summary_env):
    _, out_path = summary_env
    report.write_summary(METRICS, COUNTS)
    out = _read(out_path)
    for metric in ("potentially_exposed_drivable_roads", "potentially_exposed_all_roads"):
        note = out.loc[out["metric"] == metric, "notes"].item()
        assert "indicative" in note.lower(), note
    crop = out.loc[out["metric"] == "potentially_exposed_cropland", "notes"].item()
    assert "potentially exposed" in crop


def test_write_summary_missing_metric_is_blank_not_nan(summary_env):
    _, out_path = summary_env
    report.write_summary({"likely_newly_flooded_area_ha": 1.0}, COUNTS)
    v = dict(zip(*(_read(out_path)[c] for c in ("metric", "value"))))
    assert v["likely_newly_flooded_area"] == "1.00"
    assert v["potentially_exposed_cropland"] == ""
    assert "nan" not in " ".join(v.values()).lower()
