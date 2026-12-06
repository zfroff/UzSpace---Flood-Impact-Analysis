# Flood Impact Analysis: Sardoba Dam Breach, 1 May 2020

Uzspace Hackathon (organiser Uzcosmos, partner Latvian IT Cluster), **Challenge 1: Flood Impact Analysis, Flood Extent and Exposed Assets**.

The Sardoba dam in Syrdarya Region, Uzbekistan, failed on 1 May 2020. We compare two Copernicus Sentinel-1A radar images, **23 April 2020** (before) and **5 May 2020** (after), to map **likely new flooding** with permanent water removed. We then estimate **potentially exposed cropland and roads** inside the pilot boundary and rank **15 places to inspect first**. A web map and a Telegram bot let responders and residents check any location against the mapped flood. Intended users: emergency teams (MChS), district khokimiyats, water-management, road and agriculture agencies, and residents.

- **Live web demo:** https://uzspace.raxel.uz
- **Telegram bot:** [@uzsp_h_bot](https://t.me/uzsp_h_bot)
- **Repository:** https://github.com/zfroff/UzSpace---Flood-Impact-Analysis
- **Full method and evidence:** [docs/METHODS.md](docs/METHODS.md) (also in [Russian](docs/METHODS_ru.md) and [Uzbek](docs/METHODS_uz.md)). Details moved out of this README are in [its last section](docs/METHODS.md#11-details-moved-from-the-readme).
- **How we meet the brief:** [docs/BRIEF_COMPLIANCE.md](docs/BRIEF_COMPLIANCE.md). **Demo script and pitch:** [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/PITCH.md](docs/PITCH.md)

## Results

Computed inside `01_aoi/pilot_boundary.gpkg` (87,612.54 ha) in EPSG:32642. From [`outputs/summary_metrics.csv`](outputs/summary_metrics.csv) and [`outputs/flood_area_range.csv`](outputs/flood_area_range.csv).

| Metric | Headline | Range (high confidence only to incl. "possible") |
|---|---:|---|
| Likely newly flooded area | **10,230.30 ha** | 5,085.2 – 11,827.0 ha |
| Potentially exposed cropland | **5,306.99 ha** | 2,718.2 – 6,229.4 ha |
| Potentially exposed drivable roads | **32.34 km, indicative** | `is_drivable == True`, clipped to the flood |
| Potentially exposed roads, all classes | **75.77 km, indicative** | 39.01 km of it is `track` ([by class](outputs/exposed_roads_by_class.csv)) |

The flood extent is the water still standing on 5 May, 4 days after the breach, not the peak. Read the area as about 10,200 ha, not an exact figure. "Potentially exposed" means inside the mapped footprint, not confirmed damage. Road totals are indicative because the OpenStreetMap roads postdate May 2020. The 15 ranked places are in [`outputs/priority_locations.csv`](outputs/priority_locations.csv).

More results (roads by class, land cover, confidence classes, people and buildings, top 5 priority places): [METHODS, moved details](docs/METHODS.md#results-in-detail).

## Team

| Member | Role | What they built |
|---|---|---|
| **Zafarbek Soipov** | Dev A, analysis core | SAR change detection and flood mask, exposure, 36-point validation, priority locations, confidence range, Sentinel-2 and GFM checks, people/buildings, terrain, recession, tests and CI, METHODS (en/ru/uz). `src/flood/`, `config/`, `outputs/`, `tests/`, `notebooks/` |
| **Elyorbek Raxmatullaev** | Dev B, product | Web demo (swipe compare, click-a-place report, safe places and dry-road routes, two modes), Telegram bot, server deployment, README, demo script, pitch. `app/`, `bot/`, `src/safety/`, `deploy/` |

## Method

Code: `src/flood/detect.py`. Parameters: [`config/params.yaml`](config/params.yaml). Full reasoning and sensitivity table: [docs/METHODS.md §3–4](docs/METHODS.md#3-method).

- **Sensor and dates:** Sentinel-1A IW GRD gamma0 RTC, VV and VH in dB, 10 m. Pre 2020-04-23, post 2020-05-05, same orbit (151 descending, 01:30 UTC).
- **Speckle filter: Lee 5 × 5.** Without it the rule gives 25,597 mostly one-pixel patches; with it the area barely changes, so it removes noise, not flood.
- **ΔVV (post − pre) < −3 dB, decreases only.** New open water makes backscatter drop; −3 dB is the label-free Kittler–Illingworth value (−3.13 dB) and the strictest value that keeps flooded dev point DEV-01. An absolute difference would count drained reservoir margins and crop growth.
- **Post VV < −15 dB.** The pixel must look like open water: 88.5 % of permanent water is below −15 dB; automatic thresholds land at −14.4 to −14.6 dB, and we stay slightly stricter.
- **ΔVH < −1 dB.** Both polarisations must darken; this guards against wet irrigated soil (removes 291 ha, changes no dev point).
- **Permanent water excluded:** `03_water/permanent_water_mask.tif == 1`. With the decrease-only rule, reservoir drawdown can never count as new flood.
- **Minimum patch 20 px = 0.2 ha** (8-connectivity): patch count falls steeply up to ~20 px; 10–50 px changes the area by only +0.4 / −1.0 %.
- **Tuning:** only the 10 dev points (`dev_examples.gpkg`, column `label`) and unlabelled histograms. The 36 validation points, Sentinel-2 and GFM were compared only after the thresholds were frozen. Dev result: 4/5 flooded, 4/4 non-flooded.

## Validation (36 points)

Reference: the organisers' 36 points (`suggested_label`, from Sentinel-2 L2A, 19 Apr vs 4 May 2020). The 5 categories do not overlap and sum to 36. Per point: [`outputs/validation_results.csv`](outputs/validation_results.csv).

| Correctly detected flooding | False positives | Missed flooding | Correctly non-flooded | Uncertain cases | Total |
|---:|---:|---:|---:|---:|---:|
| 10 | 0 | 4 | 14 | 8 | 36 |

On the 14 labelled flooded and 14 labelled non-flooded points: detection rate 10/14 = 71 % (95 % Wilson interval 45–88 %), false-alarm rate 0/14 = 0 % (0–22 %). Wide intervals: a sample check, not area-wide accuracy ([`outputs/validation_wilson.csv`](outputs/validation_wilson.csv)).

These counts describe the 36 points only, **not** area-wide accuracy. "Uncertain" is exactly the 8 points with `suggested_label == uncertain`. The 4 misses:

- **VAL-04** (cropland): VV *rose* 5.0 dB, fits shallow water among emerging crops (double bounce).
- **VAL-06** (ΔVV +1.1 dB, MNDWI 0.36): weak optical signal too; likely saturated soil or thin water gone by 5 May.
- **VAL-07** (ΔVV +0.1 dB, MNDWI 0.19): same pattern as VAL-06.
- **VAL-13**: ΔVV −1.5 dB, post VV −12.7 dB; probably a flood edge or water under vegetation.

All four are water hidden by vegetation or too shallow to darken the radar, so the area is more likely an underestimate. Examples per category: [METHODS §5](docs/METHODS.md#5-validation-36-points-report-only).

## Comparison with Sentinel-2 and Copernicus GFM

Report-only, after the thresholds were frozen; Sentinel-2 is never an input to detection. Details: [METHODS §5b–5c](docs/METHODS.md#5b-area-wide-cross-check-with-sentinel-2-report-only).

Sentinel-2 new water (MNDWI, 19 Apr vs 4 May) on the 75,338 ha clear on both dates, and the GFM ensemble flood (7,611 ha, same 5 May radar pass) over the whole AOI. From [`outputs/s2_crosscheck.csv`](outputs/s2_crosscheck.csv) and [`outputs/benchmark_comparison.csv`](outputs/benchmark_comparison.csv):

| Our extent | Area | vs Sentinel-2: precision / recall / F1 | vs GFM: precision / recall / F1 |
|---|---:|---|---|
| High confidence only | 5,085.2 ha | 0.97 / 0.35 / 0.52 | 0.83 / 0.55 / 0.66 |
| **Headline** (`flood_mask.tif`) | **10,230.3 ha** | **0.94 / 0.67 / 0.78** (IoU 0.64) | **0.70 / 0.94 / 0.80** (IoU 0.67) |
| Incl. "possible" | 11,827.0 ha | 0.91 / 0.73 / 0.81 | 0.63 / 0.98 / 0.77 |

Of the 3,917 ha of Sentinel-2 new water we miss, half shows no VV drop of even 1 dB and 86 % stayed brighter than −15 dB on 5 May: the radar saw no open water there. 52 % lies within 50 m of our flood edge and 58 % is cropland, which fits water that drained in the ~19 h between the two passes or shallow water under crops ([`outputs/s2_misses.csv`](outputs/s2_misses.csv)).

94 % of what we map is confirmed new open water by Sentinel-2. Against Sentinel-2 we map conservatively: our upper estimate (11,827 ha) agrees with it better than our headline (F1 0.81 vs 0.78). Against Copernicus GFM the headline agrees best (F1 0.80 vs 0.77) and already covers 94 % of the GFM flood.

## Data, dates and coverage gaps

| Data | Date | Coverage and condition |
|---|---|---|
| Sentinel-1A VV/VH, gamma0 RTC dB | 2020-04-23 and 2020-05-05, 01:30 UTC | Whole pilot boundary (87,612.54 ha valid) |
| Permanent water (JRC GSW occurrence ≥ 80 % or WorldCover 2020 water) | 1984–2020 / 2020 | JRC alone misses most of the new Sardoba reservoir; WorldCover covers it |
| WorldCover 2020 cropland (class 40) | 2020 | Matches the event year |
| OpenStreetMap roads (data pack) | current extract | **Postdates May 2020: road totals indicative** |
| Sentinel-2 L2A (validation labels, report-only check) | 2020-04-19, 2020-05-04 | 4 May partly cloudy: 18 % of the SAR flood could not be compared |
| Copernicus EMS GFM (benchmark) | 2020-05-05, same S1 pass | 100 % of the AOI; GFM excludes 2,019 ha (urban, dense vegetation, shadow) |

### Timing gaps

- **4 days between breach and radar.** Dam failed 1 May; post pass 5 May 01:30 UTC. The map shows water still standing on 5 May, **not the peak**. Water that drained before 5 May is missed.
- **1 day between Sentinel-2 reference and radar.** S2 4 May 06:16 UTC vs radar 5 May 01:30 UTC (~19 h). Some validation disagreements are timing, not detection error.
- **12 days between the two radar images.** Crops grew and irrigation started, which is why only decreases count.

## Limitations and uncertainty

- **Wet irrigated soil.** May irrigation darkens fields without open water. The −15 dB and ΔVH rules reduce this (VAL-20 correctly rejected); single-field patches on the south-western plain may still be irrigation.
- **Double bounce near vegetation and buildings.** Water under crops, trees or between buildings can *raise* backscatter, so it is missed (DEV-02, VAL-04, VAL-06). Settlements are the weakest part of the map.
- **Smooth asphalt and other smooth surfaces.** Dark on both dates, so the decrease rule rejects them; a risk remains where a surface became smoother between dates.
- **OSM postdates 2020.** Some roads may not have existed then and others may be missing; road totals are indicative. Clipped length shows exposure, not closure.
- **Shallow water near −15 dB** is the main area uncertainty, about ±10 % per dB. More (radar shadow, permanent-water mask, web map and bot): [METHODS §6](docs/METHODS.md#6-uncertainty-and-limitations) and [moved details](docs/METHODS.md#limitations-of-the-web-map-and-bot).

## How to run

Python 3.11 (CI uses 3.11; newer versions also work). Everything runs locally, no Earth Engine or Colab.

```bash
git clone https://github.com/zfroff/UzSpace---Flood-Impact-Analysis.git
cd UzSpace---Flood-Impact-Analysis
python -m venv .venv && .venv\Scripts\activate     # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

**Data pack:** download `uzspace_ch1_sardoba_flood_pack.zip` (~88 MB, link in the challenge brief) and unzip it to `data/uzspace_ch1_sardoba_flood_pack/` (folders `01_aoi/` … `06_templates/`), or set `FLOOD_DATA_DIR`. Check with `python -m src.common.paths`. `data/` is git-ignored; never commit the pack.

```bash
python -m src.flood.run_pipeline    # rebuilds outputs/, then runs 23 output checks (core ~20–35 s)
python -m pytest -q                 # tests; those marked `data` need the pack
streamlit run app/streamlit_app.py  # web demo at http://localhost:8501
python bot/bot.py                   # Telegram bot; needs TELEGRAM_BOT_TOKEN in .env
```

Optional steps, deployment and the repository layout: [METHODS, moved details](docs/METHODS.md#how-to-run-details).

## Outputs

All in `outputs/`. Analysis layers are EPSG:32642; priority locations are EPSG:4326. Full table: [METHODS](docs/METHODS.md#files-in-outputs).

- Required: `summary_metrics.csv`, `exposed_roads_by_class.csv`, `validation_results.csv`, `priority_locations.csv` / `.geojson`, `new_flood_extent.gpkg`, `exposed_roads.gpkg`, `exposed_cropland.tif`
- Hand-off raster: `flood_mask.tif` (1 flood, 0 dry, 255 NoData)
- Validation: `validation_details.csv`, `validation_by_confidence.csv`, `validation_wilson.csv` (Wilson intervals), `s2_misses.csv` (Sentinel-2 new water we miss)
- Range and checks: `flood_confidence.tif`, `flood_area_range.csv`, `flooded_by_landcover.csv`, `s2_crosscheck.csv`, `benchmark_comparison.csv`, `terrain_check.csv`, `flood_recession.csv`, `flood_duration.tif`
- Bonus (indicative): `people_buildings_exposure.csv`, `exposed_settlements.csv`, `exposed_buildings.gpkg`

## Data sources and attribution

- Contains modified **Copernicus Sentinel-1 and Sentinel-2** data [2020], processed via Microsoft Planetary Computer.
- **ESA WorldCover 2020** © ESA WorldCover project, CC BY 4.0. **JRC Global Surface Water**: Pekel et al. (2016), *Nature* 540, 418–422.
- **OpenStreetMap** © OpenStreetMap contributors, ODbL 1.0.
- **Copernicus EMS GFM**: generated using Copernicus Emergency Management Service information 2020.
- **JRC GHSL** © European Union, CC BY 4.0; **WorldPop** 2020, CC BY 4.0; **Copernicus DEM GLO-30** © DLR e.V. and Airbus, provided under COPERNICUS by the EU and ESA; **Esri World Imagery** basemap, display only.

Scene IDs and full table: [METHODS](docs/METHODS.md#data-sources-full-table).

## AI-use disclosure

Both team members used Claude Code to draft and refactor code and documentation. No AI or ML model is used inside the flood detection; it is a transparent threshold rule. No AI tool labelled data or produced any validation reference.

- **Zafarbek Soipov:** Claude Code drafted and refactored `src/flood/`, the tests, the sensitivity study and METHODS drafts. He chose the method and every parameter, confirmed tuning used only the 10 dev points, ran the pipeline and checked the numbers.
- **Elyorbek Raxmatullaev:** Claude Code drafted the web demo, safety and routing module, bot, deployment scripts, and drafts of this README, demo script and pitch. He defined the features and safety rules (500 m buffer, 1 ha minimum patch, 20 % flooded-edge rule), tested the app and bot, and checked the numbers against `outputs/`.

## Licence

Code is MIT (see [LICENSE](LICENSE)); data keep their own licences (Copernicus Sentinel, ESA WorldCover CC BY 4.0, JRC GSW, OSM ODbL).
