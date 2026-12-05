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
