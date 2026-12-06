"""Rebuild every file in outputs/ from the data pack in one command.

    python -m src.flood.run_pipeline

Steps (all areas/lengths in EPSG:32642, clipped to the pilot boundary):
  1. detect    -> outputs/flood_mask.tif (hand-off file for the app)
  2. exposure  -> new_flood_extent.gpkg, exposed_cropland.tif,
                  exposed_roads.gpkg, exposed_roads_by_class.csv
  3. validate  -> validation_results.csv (+ validation_details.csv),
                  validation_wilson.csv (detection / false-alarm rate, Wilson 95 % CI; sample only)
  4. priority  -> priority_locations.csv / .geojson
  4b. confidence -> flood_confidence.tif, flood_area_range.csv (high / likely / possible)
  5. landcover -> flooded_by_landcover.csv (bonus: flooded ha per WorldCover class)
  6. terrain   -> terrain_check.csv (bonus: Copernicus DEM plausibility check; optional)
  6b. s2_crosscheck -> s2_crosscheck.csv (bonus: area-wide Sentinel-2 MNDWI agreement, incl. the
                   conservative / headline / liberal extents), s2_misses.csv (why SAR misses S2 water);
                   report-only, needs flood_confidence.tif from step 4b
  6d. people    -> people_buildings_exposure.csv, exposed_buildings.gpkg (bonus; indicative)
  6c. benchmark -> benchmark_comparison.csv (bonus: vs Copernicus EMS GFM, same S1 pass, incl. the
                   three extents; report-only)
  6e. recession -> flood_recession.csv, flood_duration.tif (bonus: 17 / 29 May S1 passes, same frozen
                   rule vs 23 Apr, plus an 11 -> 23 Apr pre-breach control; report-only, optional download)
  7. report    -> summary_metrics.csv
  8. check     -> PASS/FAIL checklist (src/flood/check_outputs.py), nothing written
Report-only steps run without figures here; run a module on its own (e.g.
python -m src.flood.benchmark) to redraw its notebooks/figures/ PNG.
Parameters come from config/params.yaml (tuned on the 10 dev points only).
"""
from __future__ import annotations

import time

from src.common import paths as P
from src.flood import benchmark, check_outputs, confidence, detect, exposure, io, landcover, people, priority, recession, report, s2_crosscheck, terrain, validate


def _print_extents(name: str, extents) -> None:
    """One log line per extent. s2_crosscheck returns {name: scores}, benchmark a list of dicts."""
    if not extents:
        print(f"[{name}] no extent scores (flood_confidence.tif missing?)")
        return
    rows = [{"extent": k, **v} for k, v in extents.items()] if isinstance(extents, dict) else extents
    for r in rows:
        scores = ", ".join(f"{k} {float(r[k]):.3f}" for k in ("iou", "precision", "recall", "f1") if k in r)
        print(f"[{name}] {r.get('extent', '?')}: {scores}")


def main() -> dict:
    missing = P.missing_inputs()
    if missing:
        raise SystemExit(
            "Data pack files missing (unzip the pack into data/uzspace_ch1_sardoba_flood_pack/ "
            "or set FLOOD_DATA_DIR):\n  " + "\n  ".join(map(str, missing))
        )
    params = io.load_params()
    t0 = time.time()

    def step(name, fn):
        t = time.time()
        out = fn(params)
        print(f"[{name}] done in {time.time() - t:.1f}s")
        return out

    sar = step("speckle", detect.load_sar)
    step("detect", lambda p: detect.run(p, sar=sar))
    metrics = step("exposure", exposure.run)
    val = step("validate", lambda p: validate.run(p, sar=sar))  # also writes validation_wilson.csv
    diag = val["counts"]
    step("priority", lambda p: priority.run(p, sar=sar))
    step("confidence", lambda p: confidence.run(p, sar=sar))
    lc = step("landcover", landcover.run)
    try:  # optional: needs a one-off GLO-30 download (cached in data/extra/)
        step("terrain", lambda p: terrain.run(p, make_figures=False))
    except Exception as e:  # noqa: BLE001
        print(f"[terrain] skipped: {e}")
    try:  # optional, report-only: area-wide Sentinel-2 MNDWI comparison (downloads once, cached in data/extra/s2/)
        s2 = step("s2_crosscheck", lambda p: s2_crosscheck.run(p, make_figure=False))  # + s2_misses.csv
        _print_extents("s2_crosscheck", s2.get("extents"))
    except Exception as e:  # noqa: BLE001
        print(f"[s2_crosscheck] skipped: {e}")
    try:  # optional, report-only: Copernicus EMS GFM flood extent for the same S1 pass
        gfm = step("benchmark", lambda p: benchmark.run(p, make_figure=False))
        _print_extents("benchmark", gfm.get("extents"))
    except Exception as e:  # noqa: BLE001
        print(f"[benchmark] skipped: {e}")
    try:  # optional: GHSL / WorldPop population and OSM buildings in the flood (downloads once)
        step("people", lambda p: people.run(p, make_figures=False))
    except Exception as e:  # noqa: BLE001
        print(f"[people] skipped: {e}")
    try:  # optional, report-only: later S1 passes through the frozen rule (downloads once, data/extra/s1/)
        step("recession", lambda p: recession.run(p, make_figures=False))
    except Exception as e:  # noqa: BLE001
        print(f"[recession] skipped: {e}")
    report.write_summary(metrics, diag)
    print(f"[report] summary_metrics.csv written")
    chk = check_outputs.run(params)
    print(f"[check] {chk['passed']} checks passed, {len(chk['failed'])} failed {chk['failed'] or ''}")
    print(f"All outputs in {P.OUTPUT_DIR} ({time.time() - t0:.1f}s total)")
    return {**metrics, **diag, **lc}


if __name__ == "__main__":
    main()
