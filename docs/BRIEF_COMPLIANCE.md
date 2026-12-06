# How this submission meets the brief

Moved from the README. Links point to the [README](../README.md) and to [METHODS](METHODS.md).

| Brief requirement | Where it is |
|---|---|
| **6.1** Map or notebook with pre/post SAR evidence, new flooding separated from permanent water, acquisition dates, method explanation | Web demo ([live](https://uzspace.raxel.uz), `app/streamlit_app.py`). The swipe map compares any two layers: radar VV/VH on 23 Apr and 5 May, VV change, likely new flood, permanent water, cropland, WorldCover. The header and sidebar show the dates and the method tab explains it. Notebook alternative: `notebooks/02_flood_pipeline_walkthrough.ipynb`. |
| **6.2** Summary table of the 4 numbers, marked indicative | [`outputs/summary_metrics.csv`](../outputs/summary_metrics.csv), [README Results](../README.md#results), and the Responders view of the web demo (number cards, "Roads & validation" tab). |
| **6.3** Exportable flood and exposure layers, ≥ 10 ranked locations with reasoning | `outputs/new_flood_extent.gpkg`, `exposed_roads.gpkg`, `exposed_cropland.tif`, `flood_mask.tif`. 15 ranked locations in `priority_locations.csv` / `.geojson`, each with `priority_reason`, `confidence` and radar evidence in `notes`. See [Priority locations](METHODS.md#priority-locations-top-5). |
| **6.4** 36-point check: 5 exclusive categories summing to 36, per-point results, examples, limitations | `outputs/validation_results.csv` (36 rows: 10 / 0 / 4 / 14 / 8). Per-point radar and Sentinel-2 values in `outputs/validation_details.csv`. See [README Validation](../README.md#validation-36-points) and [examples](METHODS.md#validation-examples-by-category). |
| `outputs/summary_metrics.csv` follows the template | Same columns, metric order and units as `06_templates/summary_metrics_template.csv`. Each note starts with the template text. |
| `outputs/exposed_roads_by_class.csv` | Columns `highway,is_drivable,exposed_km`, one row per OSM class (15 rows). It sums to the summary totals (75.77 km all, 32.34 km drivable). |
| `outputs/validation_results.csv` | Columns `point_id,suggested_label,model_output,category`, 36 rows. Exactly the 8 points with `suggested_label == uncertain` are in "uncertain cases". |
| `outputs/priority_locations.csv` / `.geojson` follow the template, EPSG:4326 | Template columns, 15 rows, lat/lon in EPSG:4326. The GeoJSON is EPSG:4326 too. |
| `outputs/new_flood_extent.gpkg`, `exposed_roads.gpkg` in EPSG:32642 | EPSG:32642. `new_flood_extent` has 921 polygons (`patch_id`, `area_ha`). `exposed_roads` has 734 clipped line pieces. |
| `outputs/exposed_cropland.gpkg` or `.tif` in EPSG:32642 | `exposed_cropland.tif`, uint8, EPSG:32642, on the pack's 10 m grid. |
| All areas and lengths in EPSG:32642, inside the pilot boundary | `src/flood/exposure.py`. Checked by `src/flood/check_outputs.py`: 0 flood pixels outside the AOI. |
| Drivable roads = `is_drivable == True`. Exposed length = geometry clipped to the flood. Per-class breakdown. Indicative label | [Exposed roads by class](METHODS.md#results-in-detail). Clipping matters: counting every segment that only touches the flood would give 202 km instead of 75.77 km. |
| Permanent water: default rule, plus a directional decrease (no reservoir drawdown) | `permanent_water_mask == 1` excluded, and only a backscatter **decrease** counts. `check_outputs.py` verifies 0 flood pixels on permanent water and that every flood pixel is a decrease. See [README Method](../README.md#method). |
| Cropland = `cropland_mask_2020.tif == 1` | `src/flood/exposure.py`. As a cross-check, WorldCover class 40 gives the same 5,306.99 ha (`outputs/flooded_by_landcover.csv`). |
| Data context: dates, coverage gaps, indicative labelling | [README Data, dates and coverage gaps](../README.md#data-dates-and-coverage-gaps). |
| README documents thresholds and how they were chosen, incl. speckle filter and minimum patch size | [README Method](../README.md#method), [METHODS §4](METHODS.md#4-how-the-parameters-were-chosen-10-dev-points-only). |
| Tune on the 10 dev points only | All thresholds were frozen using the dev points and unlabelled image statistics. The 36 points, Sentinel-2 and GFM were only compared afterwards. |
| Sentinel-2 independence note | Detection uses only Sentinel-1. Sentinel-2 (19 Apr / 4 May) is used only in a report-only cross-check run after the thresholds were frozen. See [README comparison](../README.md#comparison-with-sentinel-2-and-copernicus-gfm). |
| 1-day gap (S2 4 May vs SAR 5 May) and 4-day gap (breach to SAR) | [README Timing gaps](../README.md#timing-gaps). |
| Uncertainty: double bounce near vegetation and buildings, wet irrigated soil, radar shadow, smooth surfaces | [README Limitations](../README.md#limitations-and-uncertainty), [METHODS §6](METHODS.md#6-uncertainty-and-limitations). |
| Sample counts are not presented as area-wide accuracy | Stated next to every count table. The area-wide comparison with Sentinel-2 and GFM is a consistency check, not accuracy. |
| Data pack not committed; download and local-path instructions | `data/` and `*.zip` are in `.gitignore`. See [README How to run](../README.md#how-to-run). |
| Runs locally on a laptop, no mandatory Colab or Earth Engine | Pure Python. The core pipeline takes about 20–35 s. Optional extra checks download public data once and are skipped if offline. |
| Prioritise Copernicus / ESA data | Sentinel-1, Sentinel-2, WorldCover, Copernicus DEM GLO-30, CEMS Global Flood Monitoring, JRC GHSL. |
| Stage 1 video (≤ 3 min) and Stage 2 demo path (≤ 60 s) | Scripts in [DEMO_SCRIPT.md](DEMO_SCRIPT.md) (A and B). |
| Rubric: working solution and demo (30 %) | Live web demo, Telegram bot, priority list. |
| Rubric: data and methods (20 %) | [README Method](../README.md#method), [README Limitations](../README.md#limitations-and-uncertainty), [METHODS](METHODS.md). |
| Rubric: validation and quality of results (20 %) | [README Validation](../README.md#validation-36-points), Sentinel-2 cross-check, GFM benchmark, confidence range. |
| Rubric: reproducibility and documentation (15 %) | One-command pipeline, 19 automatic output checks, unit tests in CI (`.github/workflows/ci.yml`), committed `outputs/`, README. |
| Rubric: independent technical contribution (15 %) | [Parameter justification](METHODS.md#parameter-choices-readme-summary) with a sensitivity table, `notebooks/tuning_study.py`, [AI disclosure](../README.md#ai-use-disclosure). |
