"""Diagnostic sample check on the 36 validation points (plan task A8).

The reference labels (suggested_label) come from Sentinel-2 L2A 2020-04-19 vs 2020-05-04.
They are used ONLY for reporting. No threshold or parameter is tuned on them; tuning uses
the 10 dev points (05_validation/dev_examples.gpkg) only.

Outputs:
  outputs/validation_results.csv  point_id,suggested_label,model_output,category (36 rows)
  outputs/validation_details.csv  extra per-point diagnostics (SAR values, neighbourhood, note)
  outputs/validation_wilson.csv   detection and false-alarm rates with Wilson 95 % intervals

Run:  python -m src.flood.validate
"""
from __future__ import annotations

import geo_env  # noqa: F401

import math

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

from src.common import paths as P
from src.flood import detect, io

CATEGORIES = [
    "correctly_detected_flooding",
    "false_positives",
    "missed_flooding",
    "correctly_non_flooded",
    "uncertain_cases",
]


def categorize(reference: str, model: str) -> str:
    if reference == "uncertain":
        return "uncertain_cases"
    if reference == "flooded":
        return "correctly_detected_flooding" if model == "flooded" else "missed_flooding"
    if reference == "non_flooded":
        return "false_positives" if model == "flooded" else "correctly_non_flooded"
    raise ValueError(f"unknown suggested_label {reference!r}")


def auto_note(row: pd.Series, cd: dict) -> str:
    """Short physical reading of the SAR values at the point."""
    d_vv, post_vv, d_vh = row["d_vv_db"], row["post_vv_db"], row["d_vh_db"]
    parts = []
    if np.isnan(d_vv):
        return "no SAR data at point"
    if d_vv >= 1.0:
        parts.append(f"VV rose {d_vv:+.1f} dB (crop growth or flooded-vegetation double-bounce, not open water)")
    elif d_vv >= -1.0:
        parts.append(f"VV about unchanged ({d_vv:+.1f} dB)")
    elif d_vv >= cd["vv_diff_max_db"]:
        parts.append(f"VV drop {d_vv:+.1f} dB too small for the {cd['vv_diff_max_db']} dB rule")
    else:
        parts.append(f"VV drop {d_vv:+.1f} dB")
    if post_vv >= cd["post_vv_max_db"]:
        parts.append(f"post VV {post_vv:.1f} dB not dark enough for open water")
    else:
        parts.append(f"post VV {post_vv:.1f} dB dark (water-like)")
    if not np.isnan(d_vh):
        parts.append(f"VH {d_vh:+.1f} dB")
    if row["perm_water"] == 1:
        parts.append("permanent water (excluded)")
    if 0 < row["nbhd_flood_frac"] < 1:
        parts.append(f"flood edge ({row['nbhd_flood_frac']:.0%} of 3x3 flooded)")
    return "; ".join(parts)


def sample_diagnostics(counts: dict) -> dict:
    """Precision/recall/F1 on the 28 points with a flooded/non_flooded reference.

    Sample diagnostics only: 28 points cannot estimate area-wide accuracy.
    """
    tp = counts["correctly_detected_flooding"]
    fp = counts["false_positives"]
    fn = counts["missed_flooding"]
    tn = counts["correctly_non_flooded"]
    precision = tp / (tp + fp) if tp + fp else float("nan")
    recall = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else float("nan")
    return {
        "n_labelled": tp + fp + fn + tn,
        "sample_precision": precision,
        "sample_recall": recall,
        "sample_f1": f1,
        "sample_agreement": (tp + tn) / (tp + fp + fn + tn),
    }


Z95 = 1.959963984540054  # two-sided 95 % normal quantile
OUT_WILSON = P.OUTPUT_DIR / "validation_wilson.csv"
WILSON_NOTE = "sample only, not area-wide accuracy; Wilson score interval, 95 %"


def wilson_ci(successes: int, trials: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion. Returns (low, high); NaN if trials == 0."""
    if trials <= 0:
        return float("nan"), float("nan")
    if not 0 <= successes <= trials:
        raise ValueError(f"successes {successes} not in 0..{trials}")
    p = successes / trials
    z2 = z * z
    denom = 1 + z2 / trials
    centre = (p + z2 / (2 * trials)) / denom
    half = z * math.sqrt(p * (1 - p) / trials + z2 / (4 * trials * trials)) / denom
    lo = 0.0 if successes == 0 else max(0.0, centre - half)
    hi = 1.0 if successes == trials else min(1.0, centre + half)
    return lo, hi


def wilson_table(counts: dict) -> pd.DataFrame:
    """Detection rate and false-alarm rate on the labelled validation points, with Wilson 95 % CIs."""
    tp = counts["correctly_detected_flooding"]
    fn = counts["missed_flooding"]
    fp = counts["false_positives"]
    tn = counts["correctly_non_flooded"]
    rows = []
    for metric, k, n in (("detection_rate", tp, tp + fn), ("false_alarm_rate", fp, fp + tn)):
        lo, hi = wilson_ci(k, n)
        rows.append({
            "metric": metric,
            "successes": k,
            "trials": n,
            "rate": k / n if n else float("nan"),
            "ci95_low": lo,
            "ci95_high": hi,
            "notes": WILSON_NOTE,
        })
    return pd.DataFrame(rows, columns=["metric", "successes", "trials", "rate", "ci95_low", "ci95_high", "notes"])


def write_wilson(counts: dict | None = None, path=None) -> pd.DataFrame:
    """Write outputs/validation_wilson.csv. Without counts, reads outputs/validation_results.csv."""
    if counts is None:
        cats = pd.read_csv(P.OUT_VALIDATION)["category"]
        counts = {k: int((cats == k).sum()) for k in CATEGORIES}
    df = wilson_table(counts)
    out = df.copy()
    out[["rate", "ci95_low", "ci95_high"]] = out[["rate", "ci95_low", "ci95_high"]].round(4)
    path = path or OUT_WILSON
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    return df


def run(params: dict | None = None, sar: dict | None = None) -> dict:
    params = params or io.load_params()
    cd = params["change_detection"]

    pts = gpd.read_file(P.VAL_POINTS_GPKG).to_crs(P.CRS).sort_values("point_id").reset_index(drop=True)
    flood, valid = io.read_flood_mask()
    transform = io.grid_profile()["transform"]
    rows, cols = rasterio.transform.rowcol(transform, pts.geometry.x.values, pts.geometry.y.values)
    rows, cols = np.asarray(rows), np.asarray(cols)
    h, w = flood.shape

    sar = sar if sar is not None else detect.load_sar(params)
    perm, _ = io.read_uint8(P.PERMANENT_WATER)

    recs = []
    for i, pt in pts.iterrows():
        r, c = rows[i], cols[i]
        inside = 0 <= r < h and 0 <= c < w
        is_flood = bool(inside and valid[r, c] and flood[r, c])
        if inside:
            win = flood[max(r - 1, 0): r + 2, max(c - 1, 0): c + 2]
            nb = float(win.mean())
            vals = {k: float(sar[k][r, c]) for k in ("pre_vv", "post_vv", "pre_vh", "post_vh")}
            pw = int(perm[r, c])
        else:
            nb, pw = float("nan"), -1
            vals = {k: float("nan") for k in ("pre_vv", "post_vv", "pre_vh", "post_vh")}
        model = "flooded" if is_flood else "non_flooded"
        recs.append({
            "point_id": pt["point_id"],
            "suggested_label": pt["suggested_label"],
            "model_output": model,
            "category": categorize(pt["suggested_label"], model),
            "stratum": pt["stratum"],
            "worldcover_class": pt["worldcover_class"],
            "near_road_m": pt["near_road_m"],
            "s2_pre_mndwi": pt["s2_pre_mndwi"],
            "s2_post_mndwi": pt["s2_post_mndwi"],
            "pre_vv_db": vals["pre_vv"],
            "post_vv_db": vals["post_vv"],
            "d_vv_db": vals["post_vv"] - vals["pre_vv"],
            "pre_vh_db": vals["pre_vh"],
            "post_vh_db": vals["post_vh"],
            "d_vh_db": vals["post_vh"] - vals["pre_vh"],
            "perm_water": pw,
            "nbhd_flood_frac": nb,
            "lon": pt["lon"],
            "lat": pt["lat"],
        })

    df = pd.DataFrame(recs)
    df["note"] = df.apply(auto_note, axis=1, cd=cd)

    counts = {k: int((df["category"] == k).sum()) for k in CATEGORIES}
    assert len(df) == 36, f"expected 36 validation points, got {len(df)}"
    assert sum(counts.values()) == 36, counts
    assert counts["uncertain_cases"] == 8, counts

    P.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df[["point_id", "suggested_label", "model_output", "category"]].to_csv(P.OUT_VALIDATION, index=False)
    detail_cols = [c for c in df.columns if c not in ("suggested_label",)]
    details = df[["point_id", "suggested_label"] + detail_cols[1:]].copy()
    num = [c for c in details.select_dtypes("number").columns if c not in ("lon", "lat")]
    details[num] = details[num].round(3)
    details.to_csv(
        P.OUTPUT_DIR / "validation_details.csv", index=False
    )

    diag = sample_diagnostics(counts)
    wilson = write_wilson(counts)
    print("Validation categories (36 points):")
    for k in CATEGORIES:
        print(f"  {k:30s} {counts[k]:3d}")
    print(
        f"Sample diagnostics on {diag['n_labelled']} labelled points (not area-wide accuracy): "
        f"precision {diag['sample_precision']:.2f}, recall {diag['sample_recall']:.2f}, "
        f"F1 {diag['sample_f1']:.2f}"
    )
    for r in wilson.itertuples():
        print(f"  {r.metric}: {r.successes}/{r.trials} = {r.rate:.3f} (Wilson 95 % CI {r.ci95_low:.3f}-{r.ci95_high:.3f})")
    return {"counts": counts, "diagnostics": diag, "wilson": wilson, "table": df}


if __name__ == "__main__":
    run()
