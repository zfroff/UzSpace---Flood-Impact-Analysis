"""Validation category mapping (docs/CONTRACT.md) and sample diagnostics. No data pack needed."""
from __future__ import annotations

import math

import pytest

from src.flood import check_outputs, validate

CASES = [
    ("flooded", "flooded", "correctly_detected_flooding"),
    ("non_flooded", "flooded", "false_positives"),
    ("flooded", "non_flooded", "missed_flooding"),
    ("non_flooded", "non_flooded", "correctly_non_flooded"),
    ("uncertain", "flooded", "uncertain_cases"),
    ("uncertain", "non_flooded", "uncertain_cases"),
]


@pytest.mark.parametrize("reference,model,expected", CASES)
def test_categorize_all_six_combinations(reference, model, expected):
    assert validate.categorize(reference, model) == expected


def test_categories_are_the_five_contract_categories():
    assert validate.CATEGORIES == [
        "correctly_detected_flooding",
        "false_positives",
        "missed_flooding",
        "correctly_non_flooded",
        "uncertain_cases",
    ]
    assert {c for _, _, c in CASES} == set(validate.CATEGORIES)


def test_categorize_agrees_with_independent_checker_table():
    """check_outputs.py keeps its own copy of the mapping; the two must never drift apart."""
    for (ref, model), cat in check_outputs.CATEGORY_OF.items():
        assert validate.categorize(ref, model) == cat
    assert len(check_outputs.CATEGORY_OF) == 6


def test_categorize_rejects_unknown_label():
    with pytest.raises(ValueError):
        validate.categorize("maybe", "flooded")


def test_sample_diagnostics():
    counts = {
        "correctly_detected_flooding": 10,
        "false_positives": 0,
        "missed_flooding": 4,
        "correctly_non_flooded": 14,
        "uncertain_cases": 8,
    }
    d = validate.sample_diagnostics(counts)
    assert d["n_labelled"] == 28  # uncertain points are not part of the diagnostics
    assert d["sample_precision"] == pytest.approx(1.0)
    assert d["sample_recall"] == pytest.approx(10 / 14)
    assert d["sample_f1"] == pytest.approx(2 * (10 / 14) / (1 + 10 / 14))
    assert d["sample_agreement"] == pytest.approx(24 / 28)


def test_sample_diagnostics_no_positive_predictions_is_nan_not_crash():
    counts = dict.fromkeys(validate.CATEGORIES, 0)
    counts["missed_flooding"] = 3
    counts["correctly_non_flooded"] = 5
    d = validate.sample_diagnostics(counts)
    assert math.isnan(d["sample_precision"])
    assert d["sample_recall"] == 0.0


def test_wilson_10_of_14():
    lo, hi = validate.wilson_ci(10, 14)
    # Reference: Wilson score interval, z = 1.96 (e.g. statsmodels proportion_confint method="wilson")
    assert lo == pytest.approx(0.4535, abs=5e-4)
    assert hi == pytest.approx(0.8828, abs=5e-4)


def test_wilson_0_of_14():
    lo, hi = validate.wilson_ci(0, 14)
    assert lo == pytest.approx(0.0, abs=1e-12)
    assert hi == pytest.approx(0.2153, abs=5e-4)  # = z^2 / (n + z^2)
    assert hi == pytest.approx(validate.Z95**2 / (14 + validate.Z95**2))


def test_wilson_zero_trials_is_nan():
    assert all(math.isnan(v) for v in validate.wilson_ci(0, 0))


def test_wilson_table_and_csv(tmp_path):
    counts = {
        "correctly_detected_flooding": 10,
        "false_positives": 0,
        "missed_flooding": 4,
        "correctly_non_flooded": 14,
        "uncertain_cases": 8,
    }
    path = tmp_path / "validation_wilson.csv"
    validate.write_wilson(counts, path=path)
    import pandas as pd

    df = pd.read_csv(path)
    assert list(df.columns) == ["metric", "successes", "trials", "rate", "ci95_low", "ci95_high", "notes"]
    det = df.set_index("metric").loc["detection_rate"]
    fa = df.set_index("metric").loc["false_alarm_rate"]
    assert (det.successes, det.trials) == (10, 14)
    assert (fa.successes, fa.trials) == (0, 14)
    assert "not area-wide accuracy" in det.notes and "Wilson" in det.notes


def test_characterise_misses_zero_misses_keeps_required_rows():
    """No misses: the rows check_outputs needs are still written (miss_pct = 0)."""
    import numpy as np

    from src.flood import s2_crosscheck

    s2_new = np.zeros((4, 4), bool)
    s2_new[1, 1] = True
    common = np.ones((4, 4), bool)
    params = {"change_detection": {"vv_diff_max_db": -3.0, "post_vv_max_db": -15.0, "vh_diff_max_db": -1.0},
              "cleanup": {"min_patch_pixels": 20}, "speckle_filter": {"method": "lee", "window": 5}}
    df = s2_crosscheck.characterise_misses(s2_new, common, sar_head=s2_new.copy(), conf=np.zeros((4, 4), "uint8"),
                                           crop=np.zeros((4, 4), bool), m_post=np.zeros((4, 4), "float32"),
                                           params=params, sar_db={})
    v = dict(zip(df["metric"], df["value"]))
    assert v["miss_ha"] == 0 and v["miss_pct_of_s2_new_water"] == 0
