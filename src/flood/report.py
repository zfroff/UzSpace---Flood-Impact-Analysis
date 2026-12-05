"""Write outputs/summary_metrics.csv in the exact shape of the template (plan task A10).

Run:  python -m src.flood.report   (runs validation, reuses exposure results if available)
"""
from __future__ import annotations

import geo_env  # noqa: F401

import math

import pandas as pd

from src.common import paths as P

# metric name in the template -> key in the metrics dict from exposure.run()
METRIC_KEYS = {
    "likely_newly_flooded_area": "likely_newly_flooded_area_ha",
    "potentially_exposed_cropland": "potentially_exposed_cropland_ha",
    "potentially_exposed_drivable_roads": "potentially_exposed_drivable_roads_km",
    "potentially_exposed_all_roads": "potentially_exposed_all_roads_km",
}
DIAG_KEYS = {
    "diag_correctly_detected_flooding": "correctly_detected_flooding",
    "diag_false_positives": "false_positives",
    "diag_missed_flooding": "missed_flooding",
    "diag_correctly_non_flooded": "correctly_non_flooded",
    "diag_uncertain_cases": "uncertain_cases",
}

SAR_CONTEXT = f"S1A gamma0 RTC dB, pre {P.PRE_DATE} vs post {P.POST_DATE} (breach {P.BREACH_DATE})"
EXTRA_NOTES = {
    "likely_newly_flooded_area": (
        f"{SAR_CONTEXT}; backscatter decrease rule (frozen, tuned on the 10 dev points only: Lee 5x5; "
        "dVV < -3 dB, post VV < -15 dB, dVH < -1 dB; patches < 20 px removed); "
        "permanent_water_mask == 1 excluded (no reservoir drawdown); inside pilot_boundary, EPSG:32642; "
        "extent 4 days after breach, not necessarily the peak"
    ),
    "potentially_exposed_cropland": (
        "ESA WorldCover 2020 class 40 inside the new-flood mask; potentially exposed, not confirmed damage"
    ),
    "potentially_exposed_drivable_roads": (
        "indicative: OSM geometry postdates May 2020; length clipped to the new-flood extent in EPSG:32642; "
        "motorway..residential/living_street and _link only"
    ),
    "potentially_exposed_all_roads": (
        "indicative: OSM geometry postdates May 2020; length clipped to the new-flood extent in EPSG:32642; "
        "includes service/track/path/footway/construction (see exposed_roads_by_class.csv)"
    ),
    "diag_uncertain_cases": (
        "exactly the 8 points with suggested_label == uncertain, whatever the map says"
    ),
}
DIAG_NOTE = (
    "36 validation points vs S2 L2A 2020-04-19/2020-05-04 reference; sample check only, not area-wide "
    "accuracy; thresholds tuned on the 10 dev points only; S2 4 May vs S1 5 May (1-day gap)"
)


def _fmt(value, unit: str) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    if unit == "count":
        return str(int(value))
    return f"{float(value):.2f}"


def write_summary(metrics: dict, diag_counts: dict) -> None:
    tpl = pd.read_csv(P.TEMPLATE_SUMMARY, dtype=str, keep_default_na=False)
    values, notes = [], []
    for _, row in tpl.iterrows():
        m, unit, note = row["metric"], row["unit"], row["notes"]
        if m in METRIC_KEYS:
            values.append(_fmt(metrics.get(METRIC_KEYS[m]), unit))
            notes.append(f"{note}. {EXTRA_NOTES[m]}" if note else EXTRA_NOTES[m])
        elif m in DIAG_KEYS:
            values.append(_fmt(diag_counts.get(DIAG_KEYS[m]), unit))
            extra = f"{EXTRA_NOTES[m]}; {DIAG_NOTE}" if m in EXTRA_NOTES else DIAG_NOTE
            notes.append(f"{note}. {extra}" if note else extra)
        else:
            values.append(row["value"])
            notes.append(note)
    out = tpl.copy()
    out["value"] = values
    out["notes"] = notes
    assert list(out.columns) == ["metric", "value", "unit", "notes"]
    P.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out.to_csv(P.OUT_SUMMARY, index=False)
    print(f"summary_metrics.csv written ({len(out)} rows)")


def main() -> None:
    from src.flood import io, validate

    params = io.load_params()
    val = validate.run(params)

    metrics: dict = {}
    try:
        from src.flood import exposure  # noqa: WPS433

        metrics = exposure.run(params)
    except ImportError:
        flood, _ = io.read_flood_mask()
        metrics = {"likely_newly_flooded_area_ha": float(flood.sum() * io.PIXEL_AREA_HA)}
        print("exposure.py not available yet: only the flood area is filled in")
    write_summary(metrics, val["counts"])


if __name__ == "__main__":
    main()
