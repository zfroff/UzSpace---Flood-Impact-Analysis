"""Unit tests for src/flood/detect.py on synthetic arrays (no data pack needed)."""
from __future__ import annotations

import numpy as np
import pytest
from scipy import ndimage

from src.flood import detect, io

ENL = detect.ENL_IW_GRD


def speckle(shape, rng, enl=ENL):
    """Multiplicative gamma speckle (mean 1, ENL looks) like Sentinel-1 IW GRDH intensity."""
    return rng.gamma(enl, 1.0 / enl, shape)


# --------------------------------------------------------------------------- Lee filter

def test_lee_constant_image_stays_constant():
    db = np.full((40, 50), -12.5, dtype="float32")
    out = detect.lee_filter_db(db)
    assert out.dtype == np.float32
    np.testing.assert_allclose(out, -12.5, atol=1e-4)


def test_lee_constant_image_with_nan_hole_stays_constant_and_nan_stays_nan():
    db = np.full((40, 40), -9.0, dtype="float32")
    db[10:15, 20:30] = np.nan  # NoData block
    db[0, :] = np.nan  # NoData edge row
    out = detect.lee_filter_db(db)
    nan_in = np.isnan(db)
    assert np.array_equal(np.isnan(out), nan_in), "NaN must stay NaN and no new NaN may appear"
    # NaN neighbours must not drag valid pixels (they are excluded, not treated as 0 / -inf dB).
    np.testing.assert_allclose(out[~nan_in], -9.0, atol=1e-4)


def test_lee_reduces_speckle_variance_strongly():
    rng = np.random.default_rng(42)
    db = (-10.0 + 10.0 * np.log10(speckle((200, 200), rng))).astype("float32")
    out = detect.lee_filter_db(db, window=5)
    inner = (slice(10, -10), slice(10, -10))
    ratio = db[inner].var() / out[inner].var()
    assert ratio > 8.0, f"Lee 5x5 should cut dB variance by a large factor, got {ratio:.1f}x"
    # Lee preserves the linear-power mean, so the filtered dB level is close to the true -10 dB
    # (raw speckle in dB is biased low by ~0.5 dB).
    assert abs(float(out[inner].mean()) - (-10.0)) < 0.3


def test_lee_preserves_step_edge():
    """Water (-20 dB) | land (-8 dB) step: Lee keeps the edge where a plain box mean blurs it."""
    rng = np.random.default_rng(7)
    h, w, edge = 200, 200, 100
    true = np.where(np.arange(w)[None, :] < edge, -20.0, -8.0) * np.ones((h, 1))
    db = (true + 10.0 * np.log10(speckle((h, w), rng))).astype("float32")

    lee = detect.lee_filter_db(db, window=5)[10:-10].mean(axis=0)
    box = (10.0 * np.log10(ndimage.uniform_filter(10.0 ** (db / 10.0), 5)))[10:-10].mean(axis=0)

    # Far from the edge both sides keep their level.
    assert abs(lee[: edge - 3].mean() - (-20.0)) < 0.5
    assert abs(lee[edge + 3:].mean() - (-8.0)) < 0.5
    # The -14 dB midpoint crossing stays exactly at the true edge.
    assert lee[edge - 1] < -14.0 < lee[edge]
    # Contrast between the two pixels either side of the edge: most of the 12 dB step survives,
    # and clearly more than with a plain 5x5 mean.
    lee_jump, box_jump = lee[edge] - lee[edge - 1], box[edge] - box[edge - 1]
    assert lee_jump > 6.0, lee_jump
    assert lee_jump > 2 * box_jump, (lee_jump, box_jump)


def test_speckle_dispatch():
    db = np.full((10, 10), -5.0, dtype="float32")
    db[3, 3] = -25.0
    assert detect.speckle(db, {"method": "none"}) is db
    med = detect.speckle(db, {"method": "median", "window": 3})
    assert med[3, 3] == pytest.approx(-5.0)  # single outlier removed by the median
    lee = detect.speckle(db, {"method": "lee", "window": 5})
    assert lee.shape == db.shape and not np.isnan(lee).any()


# --------------------------------------------------------------------------- small patches

def test_remove_small_patches_threshold_inclusive():
    m = np.zeros((20, 20), dtype=bool)
    m[1:3, 1:3] = True       # 4 px  -> below 5, removed
    m[10:15, 10] = True      # 5 px  -> exactly 5, kept
    m[2:4, 15:18] = True     # 6 px  -> kept
    out = detect.remove_small_patches(m, min_pixels=5)
    assert out.dtype == bool and out.shape == m.shape
    assert not out[1:3, 1:3].any()
    assert out[10:15, 10].all()
    assert out[2:4, 15:18].all()
    assert out.sum() == 11


def test_remove_small_patches_connectivity_on_diagonal_pair():
    m = np.zeros((5, 5), dtype=bool)
    m[1, 1] = m[2, 2] = True  # touching only at a corner
    eight = detect.remove_small_patches(m, min_pixels=2, connectivity=8)
    four = detect.remove_small_patches(m, min_pixels=2, connectivity=4)
    assert eight.sum() == 2, "8-connectivity: diagonal pair is one 2-px patch -> kept"
    assert four.sum() == 0, "4-connectivity: two 1-px patches -> both removed"


def test_remove_small_patches_min_one_is_noop():
    m = np.eye(6, dtype=bool)
    assert np.array_equal(detect.remove_small_patches(m, min_pixels=1), m)
    assert not detect.remove_small_patches(np.zeros((4, 4), bool), 3).any()


# --------------------------------------------------------------------------- detect() decision rule

PARAMS = {
    "speckle_filter": {"method": "none"},
    "change_detection": {
        "vv_diff_max_db": -3.0,
        "post_vv_max_db": -15.0,
        "use_vh": True,
        "vh_diff_max_db": -1.0,
    },
    "permanent_water": {"exclude_mask": True},
    "cleanup": {"min_patch_pixels": 4, "connectivity": 8},
}

# 5x5 test blocks on a 40x40 scene; (row, col) of the top-left corner.
BLOCKS = {
    "water": (2, 2),            # clean new open water -> flood
    "increase": (2, 10),        # backscatter INCREASE (reservoir drawdown) -> never flood
    "bright_drop": (2, 18),     # decrease, but post VV brighter than post_vv_max -> not flood
    "perm_water": (2, 26),      # clean decrease on permanent_water_mask == 1 -> excluded
    "no_vh_drop": (10, 2),      # VV decrease, VH unchanged -> excluded when use_vh
    "outside_aoi": (10, 10),    # clean decrease outside the AOI -> not flood, not valid
    "small": (10, 18),          # clean decrease but only 3 px -> removed as small patch
    "nan": (10, 26),            # SAR NoData -> not valid
    "abs_diff_trap": (18, 2),   # |dVV| large and post dark, but dVV > 0 -> not flood
}
S = 5


def _blk(name, n=S):
    r, c = BLOCKS[name]
    return slice(r, r + n), slice(c, c + n)


def _scene():
    shape = (40, 40)
    sar = {
        "pre_vv": np.full(shape, -10.0, "float32"),
        "post_vv": np.full(shape, -10.0, "float32"),
        "pre_vh": np.full(shape, -17.0, "float32"),
        "post_vh": np.full(shape, -17.0, "float32"),
    }

    def put(name, pre_vv, post_vv, pre_vh, post_vh, n=S):
        b = _blk(name, n)
        sar["pre_vv"][b], sar["post_vv"][b] = pre_vv, post_vv
        sar["pre_vh"][b], sar["post_vh"][b] = pre_vh, post_vh

    water = (-8.0, -20.0, -15.0, -25.0)
    put("water", *water)
    put("increase", -20.0, -8.0, -25.0, -15.0)
    put("bright_drop", -2.0, -9.0, -10.0, -16.0)        # dVV -7 dB but post -9 dB > -15 dB
    put("perm_water", *water)
    put("no_vh_drop", -8.0, -20.0, -17.0, -17.0)
    put("outside_aoi", *water)
    sar["pre_vv"][_blk("small", S)] = -10.0  # background around the 3-px patch
    r, c = BLOCKS["small"]
    for rr, cc in [(r, c), (r, c + 1), (r + 1, c)]:
        sar["pre_vv"][rr, cc], sar["post_vv"][rr, cc] = -8.0, -20.0
        sar["pre_vh"][rr, cc], sar["post_vh"][rr, cc] = -15.0, -25.0
    put("nan", np.nan, np.nan, np.nan, np.nan)
    put("abs_diff_trap", -30.0, -18.0, -30.0, -20.0)    # +12 dB: an absolute-difference rule would flag it

    aoi = np.ones(shape, bool)
    aoi[_blk("outside_aoi")] = False
    perm = np.zeros(shape, "uint8")
    perm[_blk("perm_water")] = 1
    perm[4, 4] = 255  # NoData (255) inside the water block must not count as permanent water
    return sar, aoi, perm


@pytest.fixture
def scene(monkeypatch):
    sar, aoi, perm = _scene()
    monkeypatch.setattr(io, "aoi_mask", lambda: aoi)

    def fake_read_uint8(path):
        assert path == detect.P.PERMANENT_WATER, f"detect() read an unexpected raster: {path}"
        return perm, 255

    monkeypatch.setattr(io, "read_uint8", fake_read_uint8)
    return sar, aoi, perm


def test_detect_decision_rule(scene):
    sar, aoi, _ = scene
    res = detect.detect(PARAMS, sar={k: v.copy() for k, v in sar.items()})
    flood, valid = res["flood"], res["valid"]
    assert flood.dtype == bool and flood.shape == (40, 40)

    assert flood[_blk("water")].all(), "clean open-water decrease must be flood"
    assert not flood[_blk("increase")].any(), "backscatter increase (drawdown) must never be flood"
    assert not flood[_blk("abs_diff_trap")].any(), "rule must use the signed decrease, not |post - pre|"
    assert not flood[_blk("bright_drop")].any(), "decrease that stays brighter than post_vv_max is not flood"
    assert not flood[_blk("perm_water")].any(), "permanent water must be excluded"
    assert not flood[_blk("no_vh_drop")].any(), "with use_vh, a decrease without VH drop is excluded"
    assert not flood[_blk("outside_aoi")].any()
    assert not flood[_blk("small")].any(), "patches below min_patch_pixels must be removed"
    assert not flood[_blk("nan")].any()

    # Only the water block is flooded.
    assert flood.sum() == S * S

    # valid = inside AOI and SAR not NoData
    assert not valid[_blk("outside_aoi")].any()
    assert not valid[_blk("nan")].any()
    assert valid.sum() == aoi.sum() - S * S  # all AOI pixels except the NaN block
    assert not (flood & ~valid).any()

    np.testing.assert_allclose(res["d_vv"][_blk("water")], -12.0)


def test_detect_without_vh_keeps_vv_only_decrease(scene):
    sar, _, _ = scene
    params = {**PARAMS, "change_detection": {**PARAMS["change_detection"], "use_vh": False}}
    flood = detect.detect(params, sar=sar)["flood"]
    assert flood[_blk("no_vh_drop")].all()
    assert flood[_blk("water")].all()
    assert not flood[_blk("perm_water")].any()
    assert not flood[_blk("increase")].any()


def test_detect_permanent_water_switch(scene):
    sar, _, _ = scene
    params = {**PARAMS, "permanent_water": {"exclude_mask": False}}
    flood = detect.detect(params, sar=sar)["flood"]
    assert flood[_blk("perm_water")].all(), "the switch must be what removes permanent water"


def test_committed_params_follow_the_brief():
    """config/params.yaml: decrease-only thresholds, permanent water excluded (graded rules)."""
    p = io.load_params()
    cd = p["change_detection"]
    assert cd["vv_diff_max_db"] < 0, "new flood = backscatter DECREASE"
    if cd.get("use_vh"):
        assert cd["vh_diff_max_db"] <= 0
    assert cd["post_vv_max_db"] < 0
    assert p["permanent_water"]["exclude_mask"] is True
    assert p["cleanup"]["min_patch_pixels"] >= 1
    assert p["speckle_filter"]["method"] in {"lee", "median", "none"}
