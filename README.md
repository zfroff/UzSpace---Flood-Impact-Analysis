# Flood Impact Analysis: Sardoba Dam Breach, 1 May 2020

Uzspace Hackathon (organiser Uzcosmos, partner Latvian IT Cluster), **Challenge 1: Flood Impact Analysis, Flood Extent and Exposed Assets**.

The Sardoba dam in Syrdarya Region, Uzbekistan, failed on 1 May 2020. We compare two Copernicus Sentinel-1A radar images of the breach outflow plain, taken on **23 April 2020** (before) and **5 May 2020** (after). From this pair we map **likely new flooding** with permanent water removed. We then estimate **potentially exposed cropland and roads** inside the pilot boundary and rank **15 places to inspect first**. A web map and a Telegram bot let responders and residents check any location against the mapped flood.

Intended users: emergency teams (MChS), district khokimiyats, water-management bodies, road and agriculture agencies, and residents of the flooded area.

- **Live web demo:** https://uzspace.raxel.uz
- **Telegram bot:** [@uzsp_h_bot](https://t.me/uzsp_h_bot)
- **Repository:** https://github.com/zfroff/UzSpace---Flood-Impact-Analysis
- **Full method and evidence:** [docs/METHODS.md](docs/METHODS.md) (also in [Russian](docs/METHODS_ru.md) and [Uzbek](docs/METHODS_uz.md))
- **Demo video script and pitch:** [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/PITCH.md](docs/PITCH.md)

## Results at a glance

All numbers were computed inside `01_aoi/pilot_boundary.gpkg` (87,612.54 ha) in EPSG:32642. They are copied from [`outputs/summary_metrics.csv`](outputs/summary_metrics.csv).

| Metric | Value | Note |
|---|---:|---|
| Likely newly flooded area | **10,230.30 ha** | 921 patches. Permanent water and Sardoba reservoir drawdown excluded. Shows the extent on 5 May, 4 days after the breach, which may not be the peak. |
| Potentially exposed cropland | **5,306.99 ha** | `cropland_mask_2020 == 1` (WorldCover 2020 class 40) inside the flood. 52 % of the flood, 8.3 % of all cropland in the pilot area. |
| Potentially exposed drivable roads | **32.34 km, indicative** | `is_drivable == True`, length clipped to the flood extent. |
| Potentially exposed roads, all classes | **75.77 km, indicative** | 39.01 km of it is `track`. Breakdown by class [below](#exposed-roads-by-osm-class-indicative). |
| Priority locations | **15** | [`outputs/priority_locations.csv`](outputs/priority_locations.csv), ranked, each with a reason and a confidence level. |

Sample check on the 36 validation points ([`outputs/validation_results.csv`](outputs/validation_results.csv)):

| Correctly detected flooding | False positives | Missed flooding | Correctly non-flooded | Uncertain cases | Total |
|---:|---:|---:|---:|---:|---:|
| 10 | 0 | 4 | 14 | 8 | 36 |

These counts describe the 36 checked points only. They are **not** an area-wide accuracy estimate.

Read the flooded area as about 10,200 ha, not as an exact figure. Moving the water threshold by ±1 dB gives 9,000 to 10,985 ha ([sensitivity](#how-the-parameters-were-chosen)). A confidence layer gives 5,085 ha (high confidence only) to 11,827 ha (including "possible") ([`outputs/flood_area_range.csv`](outputs/flood_area_range.csv)).

"Potentially exposed" means the asset lies inside the mapped flood footprint. It does not mean confirmed damage, road closure, or that people were present. Road totals are indicative because the OpenStreetMap roads postdate May 2020.

## Team

| Member | Role | What they built |
|---|---|---|
| **Zafarbek Soipov** | Dev A, analysis core | SAR change detection and the flood mask (Lee 5 × 5 filter, ΔVV < −3 dB, post VV < −15 dB, ΔVH < −1 dB, permanent water excluded, patches < 20 px removed, tuned on the 10 dev points only). Exposure (cropland, roads by class), validation on the 36 points, priority locations, confidence range, Sentinel-2 cross-check, Copernicus EMS GFM benchmark, people and buildings exposure, terrain check, flood recession time series, tests and GitHub Actions CI, METHODS in English, Russian and Uzbek. Code: `src/flood/`, `config/`, `outputs/`, `tests/`, `notebooks/`, `docs/METHODS*.md`. |
| **Elyorbek Raxmatullaev** | Dev B, product | Web demo: swipe comparison of before/after radar and other layers, a click-a-place evidence report, safe places and evacuation routes on dry roads, deep links. Telegram bot. Server deployment (nginx, HTTPS, systemd, auto-update). README, demo video script, pitch. Code: `app/`, `bot/`, `src/safety/`, `deploy/`, `README.md`, `docs/DEMO_SCRIPT.md`, `docs/PITCH.md`. |

## How this submission meets the brief

| Brief requirement | Where it is |
|---|---|
| **6.1** Map or notebook with pre/post SAR evidence, new flooding separated from permanent water, acquisition dates, method explanation | Web demo ([live](https://uzspace.raxel.uz), `app/streamlit_app.py`). The swipe map compares any two layers: radar VV/VH on 23 Apr and 5 May, VV change, likely new flood, permanent water, cropland, WorldCover. The header and sidebar show the dates and the method tab explains it. Notebook alternative: `notebooks/02_flood_pipeline_walkthrough.ipynb`. |
| **6.2** Summary table of the 4 numbers, marked indicative | [`outputs/summary_metrics.csv`](outputs/summary_metrics.csv), [Results at a glance](#results-at-a-glance), and the Responders view of the web demo (number cards, "Roads & validation" tab). |
| **6.3** Exportable flood and exposure layers, ≥ 10 ranked locations with reasoning | `outputs/new_flood_extent.gpkg`, `exposed_roads.gpkg`, `exposed_cropland.tif`, `flood_mask.tif`. There are 15 ranked locations in `priority_locations.csv` / `.geojson`, each with `priority_reason`, `confidence` and radar evidence in `notes`. See [Priority locations](#priority-locations). |
| **6.4** 36-point check: 5 exclusive categories summing to 36, per-point results, examples, limitations | `outputs/validation_results.csv` (36 rows: 10 / 0 / 4 / 14 / 8). Per-point radar and Sentinel-2 values are in `outputs/validation_details.csv`. See [Validation](#validation-36-points). |
| `outputs/summary_metrics.csv` follows the template | Same columns, metric order and units as `06_templates/summary_metrics_template.csv`. Each note starts with the template text. |
| `outputs/exposed_roads_by_class.csv` | Columns `highway,is_drivable,exposed_km`, one row per OSM class (15 rows). It sums to the summary totals (75.77 km all, 32.34 km drivable). |
| `outputs/validation_results.csv` | Columns `point_id,suggested_label,model_output,category`, 36 rows. Exactly the 8 points with `suggested_label == uncertain` are in "uncertain cases". |
| `outputs/priority_locations.csv` / `.geojson` follow the template, EPSG:4326 | Template columns, 15 rows, lat/lon in EPSG:4326. The GeoJSON is EPSG:4326 too. |
| `outputs/new_flood_extent.gpkg`, `exposed_roads.gpkg` in EPSG:32642 | EPSG:32642. `new_flood_extent` has 921 polygons (`patch_id`, `area_ha`). `exposed_roads` has 734 clipped line pieces. |
| `outputs/exposed_cropland.gpkg` or `.tif` in EPSG:32642 | `exposed_cropland.tif`, uint8, EPSG:32642, on the pack's 10 m grid. |
| All areas and lengths in EPSG:32642, inside the pilot boundary | `src/flood/exposure.py`. Checked by `src/flood/check_outputs.py`: 0 flood pixels outside the AOI. |
| Drivable roads = `is_drivable == True`. Exposed length = geometry clipped to the flood. Per-class breakdown. Indicative label | [Exposed roads](#exposed-roads-by-osm-class-indicative). Clipping matters here: counting every segment that only touches the flood would give 202 km instead of 75.77 km. |
| Permanent water: default rule, plus a directional decrease (no reservoir drawdown) | `permanent_water_mask == 1` excluded, and only a backscatter **decrease** counts. `check_outputs.py` verifies 0 flood pixels on permanent water and that every flood pixel is a decrease. See [Method](#method). |
| Cropland = `cropland_mask_2020.tif == 1` | `src/flood/exposure.py`. As a cross-check, WorldCover class 40 gives the same 5,306.99 ha (`outputs/flooded_by_landcover.csv`). |
| Data context: dates, coverage gaps, indicative labelling | [Data, dates and coverage gaps](#data-dates-and-coverage-gaps). |
| README documents thresholds and how they were chosen, incl. speckle filter and minimum patch size | [Method](#method) and [How the parameters were chosen](#how-the-parameters-were-chosen). |
| Tune on the 10 dev points only | All thresholds were frozen using the dev points and unlabelled image statistics. The 36 points, Sentinel-2 and GFM were only compared afterwards. |
| Sentinel-2 independence note | Detection uses only Sentinel-1. Sentinel-2 (19 Apr / 4 May) is used only in a report-only cross-check run after the thresholds were frozen. [Details](#data-dates-and-coverage-gaps). |
| 1-day gap (S2 4 May vs SAR 5 May) and 4-day gap (breach to SAR) | [Timing gaps](#timing-gaps). |
| Uncertainty: double bounce near vegetation and buildings, wet irrigated soil, radar shadow, smooth surfaces | [Limitations and uncertainty](#limitations-and-uncertainty). |
| Sample counts are not presented as area-wide accuracy | Stated next to every count table. A separate area-wide comparison with Sentinel-2 and GFM is reported as a consistency check, not as accuracy. |
| Data pack not committed; download and local-path instructions | `data/` and `*.zip` are in `.gitignore`. See [Get the data pack](#2-get-the-data-pack). |
| Runs locally on a laptop, no mandatory Colab or Earth Engine | Pure Python. The core pipeline takes about 20–35 s. Optional extra checks download public data once and are skipped if offline. |
| Prioritise Copernicus / ESA data | Sentinel-1, Sentinel-2, WorldCover, Copernicus DEM GLO-30, CEMS Global Flood Monitoring, JRC GHSL. |
| Stage 1 video (≤ 3 min) and Stage 2 demo path (≤ 60 s) | Scripts in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) (A and B). |
| Rubric: working solution and demo (30 %) | Live web demo, Telegram bot, priority list. |
| Rubric: data and methods (20 %) | [Method](#method), [Limitations and uncertainty](#limitations-and-uncertainty), [docs/METHODS.md](docs/METHODS.md). |
| Rubric: validation and quality of results (20 %) | [Validation](#validation-36-points), Sentinel-2 cross-check, GFM benchmark, confidence range. |
| Rubric: reproducibility and documentation (15 %) | One-command pipeline, 19 automatic output checks, unit tests in CI (`.github/workflows/ci.yml`), committed `outputs/`, this README. |
| Rubric: independent technical contribution (15 %) | [Parameter justification](#how-the-parameters-were-chosen) with a sensitivity table, `notebooks/tuning_study.py`, [AI disclosure](#ai-use-disclosure). |

## What it does

1. **Flood mapping.** Smooth open water reflects radar away from the satellite, so new water makes backscatter **drop**. A pixel counts as likely new flood when VV and VH both darken between 23 April and 5 May and the 5 May image is dark enough to be open water. Permanent water is removed. Because only decreases count, drained reservoir margins (where backscatter went *up*) are never counted.
2. **Exposure.** The flood extent is intersected with WorldCover 2020 cropland and OpenStreetMap roads. Road length is the geometry clipped to the flood. It is reported for drivable roads, for all roads, and per `highway` class.
3. **Priority locations.** 15 ranked places to inspect first: flooded drivable road stretches, large flooded cropland blocks, settlements at the flood edge, and one high-impact uncertain zone. Each has a reason and a confidence level.
4. **Checks.** The 36-point sample check in the brief's 5 categories. Report-only comparisons with Sentinel-2 and with Copernicus EMS GFM. A confidence range, a terrain plausibility check, and people and buildings exposure (indicative).
5. **Web demo** (https://uzspace.raxel.uz):
   - **Swipe compare.** Drag a divider between any two layers: radar before and after (VV, VH), the VV change, likely new flood, permanent water, cropland, WorldCover, or a present-day basemap.
   - **Click-a-place report.** Click any point, or type coordinates, to see what the data says there: radar values before and after, the change, whether the rule flagged it and why, land cover, the nearest road and the nearest safe place.
   - **Safe places and routes.** Shows the flood status of 110 schools, kindergartens, clinics, hospitals, community centres and public buildings from OSM. Gives an indicative route by dry road from the checked point to the nearest safe one.
   - **Two modes.** "I need help": use your location or tap the map to see whether you are in the flood zone, the nearest safe place and a route by dry roads (with a Google Maps link). "Responders": alert panel with a ready-to-send summary for emergency services, map & routes, swipe compare, roads & validation, and a short method.
   - **Deep links.** `https://uzspace.raxel.uz/?lat=40.563&lon=68.4913` opens a place directly.
6. **Telegram bot** ([@uzsp_h_bot](https://t.me/uzsp_h_bot)). Everything is done with inline buttons: demo points (one flooded, one dry), "check my location", overall impact, and about the data. You can also send a location or type `lat, lon`. The reply is a map and a short answer: inside or outside the mapped flood, distance to the water, the nearest safe place and a route. Buttons under the reply show the before/after radar for that point, all data for the point, and a link to the same place on the web map.

The web map and the bot are a **post-event lookup** based on one flood snapshot (5 May 2020). They are not a forecast or a live warning system.

## Method

Code: `src/flood/detect.py`. Parameters: [`config/params.yaml`](config/params.yaml). Full reasoning: [docs/METHODS.md §3–4](docs/METHODS.md).

| Step | Choice | Why |
|---|---|---|
| Input | Sentinel-1A IW GRD gamma0 RTC, dB, VV and VH, 10 m. Pre 2020-04-23, post 2020-05-05, both 01:30 UTC, relative orbit 151 descending | Supplied pair, same orbit and geometry |
| Speckle filter | **Lee 5 × 5**, in linear power (ENL 4.4), on all four images | See below |
| Change in VV (post − pre) | **< −3 dB**, decreases only | A 3 dB drop means the returned power halved. An absolute difference would also count the brightening of drained reservoir margins and growing crops. |
| Post-event darkness | **post VV < −15 dB** | The pixel must look like open water on 5 May |
| Change in VH (post − pre) | **< −1 dB** | Both polarisations darken over real open water. This guards against wet irrigated soil. |
| Permanent water | `03_water/permanent_water_mask.tif == 1` excluded (JRC occurrence ≥ 80 % or WorldCover 2020 == 80) | The brief's default rule. Combined with the decrease-only rule, reservoir drawdown cannot count as new flood. |
| Minimum flood patch | **20 pixels = 0.2 ha**, 8-connectivity | See below |
| Terrain filter | None applied. Copernicus DEM GLO-30 check is report-only. | A filter would remove only about 1 % of the area and change no dev point |
| CRS | All areas and lengths in EPSG:32642 (UTM 42N). EPSG:4326 only for exported lat/lon and web display. | Brief requirement |
| Model | Transparent threshold rule, no trained model | 10 dev points are too few to train on |

### How the parameters were chosen

Only the **10 development points** (`05_validation/dev_examples.gpkg`, column `label`: 5 flooded, 4 non-flooded, 1 uncertain) and **unlabelled** image histograms were used. The 36 validation points were not opened during tuning, and nothing was changed after looking at them. Ten points are too few to fit thresholds statistically. Each value therefore comes from radar physics and the image histograms, and the dev points check that the choice behaves sensibly. The study is reproduced by `python notebooks/tuning_study.py` (figures in `notebooks/figures/`).

- **Lee 5 × 5 speckle filter.** Without a filter the same rule gives 25,597 patches, mostly single-pixel speckle, and misses DEV-01 (raw change −2.3 dB, −3.3 dB after filtering). With the filter the area barely changes (10,619 vs 10,572 ha), so the filter removes noise, not flooding. Lee 7 × 7 blurs field edges over 70 m. A 5 × 5 median filter adds about 320 ha by spreading dark pixels into field borders.
- **Post VV < −15 dB.** Permanent water in the AOI has a median post VV of −17.4 dB, and 88.5 % of it is below −15 dB. Two automatic, label-free thresholds land just above: Kittler–Illingworth −14.55 dB, and Gaussian-mixture crossing −14.38 dB. Otsu (−12.0 dB) is biased when water is only about 15 % of the pixels. −15 dB is slightly stricter, to keep false alarms down.
- **ΔVV < −3 dB.** The label-free Kittler–Illingworth threshold on the ΔVV histogram is −3.13 dB. Over land, backscatter mostly rose (median +1.48 dB, crop growth), so only decreases count. On the dev points, −2 to −3 dB give identical results. At −3.5 dB DEV-01 is lost, so −3 dB is the strictest value that keeps it.
- **ΔVH < −1 dB.** The data pack README asks teams to check both polarisations because May irrigation darkens unflooded fields. The condition removes 291 ha (2.8 %), 183 ha of it cropland, and changes no dev point. Stricter values remove real flood quickly (−2 dB: −5.4 %, −3 dB: −18 %).
- **Minimum patch 20 px (0.2 ha).** Patch count falls steeply up to about 20 px (3,016 → 956) and slowly after that. 0.2 ha is two filter windows across and well below a typical irrigated field (1–5 ha). Any value from 10 to 50 px changes the total by only +0.4 % / −1.0 %.

Dev outcome with the final parameters: 4 of 5 flooded dev points mapped and 4 of 4 non-flooded points correct. DEV-02 (flooded) shows no radar change at all (ΔVV +0.7 dB) and is missed.

Sensitivity, one parameter at a time ([METHODS §4](docs/METHODS.md)):

| Change | Area (ha) | vs. final | Dev outcome |
|---|---:|---:|---|
| **Final** | **10,230** | – | 4/5 flooded, 4/4 non-flooded |
| ΔVV −2 dB | 10,569 | +3.3 % | same |
| ΔVV −4 dB | 9,413 | −8.0 % | DEV-01 lost |
| post VV −14 dB | 10,985 | +7.4 % | same |
| post VV −16 dB | 9,000 | −12.0 % | same |
| ΔVH 0 dB | 10,438 | +2.0 % | same |
| ΔVH −2 dB | 9,680 | −5.4 % | same |
| min patch 10 px | 10,276 | +0.4 % | same |
| min patch 50 px | 10,127 | −1.0 % | same |

The water threshold matters most, about ±10 % of the area per dB, because many flooded pixels are shallow or vegetated water at −14 to −16 dB.

## Results in detail

One connected body of **7,445 ha (73 %)** covers the outflow plain in the north-east of the pilot area. The rest is about 900 smaller patches, mostly single fields, scattered towards the south-west.

### Exposed roads by OSM class (indicative)

From [`outputs/exposed_roads_by_class.csv`](outputs/exposed_roads_by_class.csv). Length is clipped to the flood extent. OSM geometry postdates May 2020, so every road figure is **indicative**.

| `highway` | Drivable | Exposed km |
|---|---|---:|
| unclassified | yes | 24.192 |
| residential | yes | 4.809 |
| trunk | yes | 1.873 |
| secondary | yes | 1.139 |
| living_street | yes | 0.180 |
| tertiary | yes | 0.134 |
| trunk_link | yes | 0.010 |
| primary | yes | 0.007 |
| primary_link, secondary_link | yes | 0.000 |
| **Drivable total** | | **32.34** |
| track | no | 39.012 |
| service | no | 4.058 |
| path | no | 0.359 |
| footway | no | 0.002 |
| construction | no | 0.000 |
| **All classes total** | | **75.77** |

Major roads under water: trunk **A373a** (Tashkent–Jizzakh road, about 1.9 km including both carriageways), secondary **D045** (about 1.0 km), secondary KZ13-02 (0.1 km) and primary D034b (< 0.01 km). Most of the rest is unclassified farm roads and tracks.

### Flooded area by land cover

From [`outputs/flooded_by_landcover.csv`](outputs/flooded_by_landcover.csv) (ESA WorldCover 2020):

| Class | Flooded ha | Share of the class in the AOI |
|---|---:|---:|
| Cropland (40) | 5,306.99 | 8.3 % |
| Bare / sparse vegetation (60) | 3,500.72 | 22.3 % |
| Grassland (30) | 1,362.26 | 46.2 % |
| Built-up (50) | 41.93 | 1.8 % |
| Herbaceous wetland (90) | 16.34 | 55.8 % |
| Tree cover (10) | 2.06 | 1.2 % |
| Permanent water (80) | 0.00 | 0 % |

### Confidence range

[`outputs/flood_confidence.tif`](outputs/flood_confidence.tif), [`outputs/flood_area_range.csv`](outputs/flood_area_range.csv). Report-only, computed after the thresholds were frozen.

- **High confidence:** in the final mask and also ΔVV < −5 dB, post VV < −17 dB, ΔVH < −3 dB.
- **Likely:** the rest of the final mask.
- **Possible:** pixels outside the final mask that pass a rule loosened by one step (ΔVV < −2, post VV < −14, ΔVH < 0 dB).

| Estimate | Flooded (ha) | Cropland (ha) |
|---|---:|---:|
| Conservative (high only) | 5,085.2 | 2,718.2 |
| **Headline (final mask)** | **10,230.3** | **5,307.0** |
| Liberal (+ possible) | 11,827.0 | 6,229.4 |

Of the 10 correctly detected validation floods, 4 are "high" and 6 are "likely". None of the 14 non-flooded points reaches even "possible". The 4 missed floods also fail the loosened rule ([`outputs/validation_by_confidence.csv`](outputs/validation_by_confidence.csv)).

### People and buildings (indicative lower bound)

[`outputs/people_buildings_exposure.csv`](outputs/people_buildings_exposure.csv), [`outputs/exposed_settlements.csv`](outputs/exposed_settlements.csv), [`outputs/exposed_buildings.gpkg`](outputs/exposed_buildings.gpkg). These are bonus figures, not part of the 4 required numbers.

| Extent | Population, JRC GHSL 2020 | Population, WorldPop 2020 | OSM buildings touching the flood |
|---|---:|---:|---:|
| Conservative | 184 | 608 | 14 |
| **Headline** | **512** | **1,715** | **32** |
| Liberal | 718 | 2,266 | 54 |

Within 100 m of the headline flood edge there are 2,942 (GHSL) to 4,997 (WorldPop) people and 314 OSM buildings. These are **indicative lower bounds** and mean "potentially exposed", not affected:

- radar under-detects water among buildings (double bounce);
- OSM building mapping is incomplete (157 ha of OSM footprints against 846 ha of GHSL built-up surface);
- the 3× gap between the two population models shows how rough small-area modelled population is.

## Priority locations

All 15 locations are in [`outputs/priority_locations.csv`](outputs/priority_locations.csv) (also as [GeoJSON](outputs/priority_locations.geojson)), EPSG:4326. Scoring is asset weight × √(value / largest value of that type), with sites at least 500 m apart and a cap per asset type (`src/flood/priority.py`). "High" confidence means the nearby flood pixels average below −18 dB after the event and fell by more than 5 dB. The top 5:

| Rank | ID | Lat, lon | Type | Reason (from the CSV) | Confidence |
|---:|---|---|---|---|---|
| 1 | FL-001 | 40.50833, 68.55378 | mixed | Flooded 1.88 km of trunk road A373a (Toshkent–Jizzax road), drivable. Longest continuous flooded stretch 0.39 km, centred here. | medium |
| 2 | FL-002 | 40.50647, 68.51709 | settlement_edge | Settlement at the flood margin: 86.1 ha of built-up area within 100 m of mapped flooding, 10.2 ha of it inside the flood | medium |
| 3 | FL-003 | 40.50907, 68.53442 | road | Flooded 5.62 km of an unclassified road (OSM way 201668279), drivable. Longest continuous flooded stretch 1.48 km. | medium |
| 4 | FL-004 | 40.61368, 68.51774 | cropland | Contiguous flooded cropland block of 328.3 ha. Nearest drivable road is 817 m away. | high |
| 5 | FL-005 | 40.61361, 68.48015 | cropland | Contiguous flooded cropland block of 315.1 ha. Nearest drivable road is 364 m away. | high |

Each row's `notes` gives the radar evidence. For FL-001: "Lee 5x5 filtered mean dVV −6.1 dB, post VV −16.9 dB (6.1 ha flooded within 150 m); within 300 m: 0.71 km flooded drivable road, 10.2 ha flooded cropland". Rank 15 (FL-015) is a deliberately included **uncertain** zone: a marginal −2 to −3 dB drop beside secondary road D045, where a field check should tell wet road from flood.

## Validation (36 points)

Reference: the organisers' 36 validation points (`suggested_label`), derived from cloud-filtered Sentinel-2 L2A, 2020-04-19 vs 2020-05-04. The 5 categories are mutually exclusive and sum to 36. "Uncertain cases" are exactly the 8 points whose reference label is `uncertain`. The map was sampled at each point by `src/flood/validate.py`. Per-point radar and MNDWI values are in [`outputs/validation_details.csv`](outputs/validation_details.csv).

| Category | Reference | Map | Count | Example location and notes |
|---|---|---|---:|---|
| Correctly detected flooding | flooded | flooded | 10 | **VAL-12** (bare/sparse land): VV fell 11.2 dB to −19.8 dB, a clean change from rough land to smooth water. S2 MNDWI −0.24 → +0.69. **VAL-01** (cropland): VV −9.9 dB and VH −6.0 dB, so both polarisations agree. |
| False positives | non_flooded | flooded | 0 | None. Near miss **VAL-20** (cropland): VV dropped 5.1 dB but stayed at −12.7 dB, not dark enough for open water. This is the wet-irrigated-soil case, and the −15 dB threshold rejected it. |
| Missed flooding | flooded | non_flooded | 4 | **VAL-04** (cropland, post MNDWI only 0.27): VV *rose* 5.0 dB, which fits shallow water among emerging crops (double bounce). **VAL-06**, **VAL-07** (MNDWI 0.36, 0.19; ΔVV +1.1, +0.1 dB): weak optical signal too, likely saturated soil or thin water gone by 5 May. **VAL-13**: ΔVV −1.5 dB, post −12.7 dB, probably a flood edge or water under vegetation. |
| Correctly non-flooded | non_flooded | non_flooded | 14 | **VAL-17**, **VAL-22**: backscatter rose +4.4 and +5.1 dB in both polarisations, the crop-growth signal seen across the AOI. |
| Uncertain cases | uncertain | any (all 8 mapped non_flooded) | 8 | **VAL-31** (cropland): VV −3.5 dB to −13.1 dB, MNDWI −0.29. Wet or ponded soil just short of open-water darkness. |
| **Total** | | | **36** | |

On the 28 labelled points: precision 1.00, recall 0.71, F1 0.83. These are a diagnostic only. 36 stratified points cannot estimate area-wide accuracy, and the reference is optical and from one day earlier. All four misses follow one pattern: water hidden by vegetation, or too shallow or short-lived to darken the radar. That makes the flooded area more likely an **under**estimate than an overestimate.

### Area-wide cross-checks (report only, not used for tuning)

**Sentinel-2 new water** ([`outputs/s2_crosscheck.csv`](outputs/s2_crosscheck.csv), METHODS §5b). New water here means MNDWI > 0 on 4 May and ≤ 0 on 19 April. The comparison covers pixels clear on both dates: 75,338 ha, 86 % of the AOI.

- 94 % of the SAR flood is also new water in Sentinel-2. 67 % of the Sentinel-2 new water is mapped by SAR. IoU is 0.64, and 0.85 in the main flood body.
- 18 % of the SAR flood (1,844 ha) could not be checked because it was under cloud or shadow on 4 May.
- This uses the same optical scenes that labelled the validation points, so it is a consistency check, not ground truth.

**Copernicus EMS Global Flood Monitoring (GFM v3.1)** ([`outputs/benchmark_comparison.csv`](outputs/benchmark_comparison.csv), METHODS §5c). GFM is an ensemble flood extent from the **same** Sentinel-1A pass of 5 May, at 20 m, with permanent water removed. No official vector flood map exists for this event.

- GFM maps 7,611 ha. We map 94 % of the GFM flood, and 70 % of our flood lies inside GFM. IoU is 0.67, and 0.81 in the main north-east body.
- Our extra ~3,070 ha are mostly scattered field-scale patches. This fits our "likely" class and the wet-soil caveat.

**Terrain plausibility, Copernicus DEM GLO-30** ([`outputs/terrain_check.csv`](outputs/terrain_check.csv), METHODS §7). Not applied as a filter.

- Median elevation of flooded land is 264.6 m, against 272.9 m for other land.
- 95 % of flooded pixels are on slopes ≤ 1.65°, and only 0.87 % on slopes > 5°.
- 0 ha of the flood is more than 10 m above the local flood water level.

**Flood recession: how long the water stayed** ([`outputs/flood_recession.csv`](outputs/flood_recession.csv), [`outputs/flood_duration.tif`](outputs/flood_duration.tif), METHODS §5e). Report-only. We ran the same frozen rule on later Sentinel-1A passes of the same orbit (12-day repeat), always against the 23 April baseline.

| Pass | Days after breach | Flagged (ha) | Cropland (ha) | Share of the 5 May flood still flagged |
|---|---:|---:|---:|---:|
| Control: 11 → 23 Apr, both before the breach | – | 105 | 49 | – |
| 5 May | 4 | 10,230 | 5,307 | 100 % |
| 17 May | 16 | 2,543 | 1,279 | 22.1 % |
| 29 May | 28 | 1,128 | 636 | 7.4 % |

- The control pair flags 105 ha (about 1 % of the 5 May area). This is the false-alarm floor from irrigation and wet soil.
- 1,103 ha of cropland stayed flagged on every pass up to 17 May, and 264 ha up to 29 May (12+ and 24+ days after 5 May).
- Later dates share the 23 April baseline, so crop growth and irrigation timing affect them more. On 29 May, 368 ha are flagged outside the 5 May footprint, more likely irrigation than flood water.
- The downloaded 23 April and 5 May images match the pack exactly, and the rule reproduces `outputs/flood_mask.tif` with 0 pixels different.

![Flood recession](notebooks/figures/07_recession.png)

## Data, dates and coverage gaps

| Data | Date | Coverage and condition at the event date |
|---|---|---|
| Sentinel-1A VV/VH, gamma0 RTC dB | 2020-04-23 01:30 UTC (pre), 2020-05-05 01:30 UTC (post) | Covers the whole pilot boundary (87,612.54 ha valid). |
| Permanent-water mask (JRC GSW occurrence ≥ 80 % or WorldCover 2020 water) | 1984–2020 / 2020 | JRC occurrence alone misses most of the recently filled Sardoba reservoir. The WorldCover part covers it. |
| WorldCover 2020 cropland (class 40) | 2020 | Matches the event year, so cropland is not labelled indicative. |
| OpenStreetMap roads (from the pack) | Current extract | **Postdates May 2020, so road totals are indicative.** |
| Sentinel-2 L2A (validation reference and report-only cross-check) | 2020-04-19, 2020-05-04 | 4 May is cloudy over part of the AOI. 18 % of the SAR flood could not be compared. |
| Copernicus EMS GFM (benchmark) | 2020-05-05, same S1 pass | 100 % of the AOI. GFM does not map floods over 2,019 ha (urban, dense vegetation, shadow). |
| JRC GHSL / WorldPop 2020, OSM buildings (bonus) | 2020 / current | WorldPop covers only the Uzbek part of the AOI (part of the AOI lies in Kazakhstan). OSM buildings are current and incomplete. |
| Copernicus DEM GLO-30 (bonus) | static, pre-event | Terrain context only |

**Sentinel-2 independence.** Flood detection uses **only Sentinel-1**. The Sentinel-2 scenes from 2020-04-19 and 2020-05-04 are never an input to the mask. We use them only in the report-only area-wide cross-check above, computed after the thresholds were frozen. The 36-point sample check is therefore independent of the detection.

### Timing gaps

- **4 days between breach and radar.** The dam failed on 1 May. The post-event pass is 5 May, 01:30 UTC. The map shows water still standing on 5 May, **not the peak extent**. Areas that flooded and drained before 5 May are missed.
- **1 day between optical reference and radar.** Sentinel-2 is from 4 May, 06:16 UTC. The radar is from 5 May, 01:30 UTC, about 19 hours later. Water may have spread, drained or soaked in between, so some validation disagreements are timing, not detection error.
- **12 days between the two radar images.** Crops grew and irrigation started in this window. This is why only decreases count.

## Limitations and uncertainty

- **Double bounce near vegetation and buildings.** Water under crops, trees or between buildings can *raise* backscatter, so flooding there is missed (DEV-02, VAL-04, VAL-06). Settlements are the weakest part of the map: only 1.8 % of built-up land is mapped as flooded, which is probably an underestimate.
- **Wet irrigated soil.** Active May irrigation on cotton and wheat darkens fields without open water. The −15 dB water threshold and the VH condition reduce this (VAL-20 was correctly rejected). Rectangular single-field patches on the higher south-western plain could still be irrigation rather than flood water.
- **Smooth surfaces (asphalt, runways, calm bare soil).** These are dark on both dates, so the decrease rule rejects them. The risk remains where a surface became smoother between the two dates, for example a freshly levelled field.
- **Radar shadow and layover.** Negligible on this flat plain: the flooded land spans about 14 m of elevation. Not zero along canal banks.
- **Shallow or rough water near −15 dB.** The main source of area uncertainty, about ±10 % per dB.
- **Permanent-water mask is conservative.** 279 ha inside `permanent_water_mask == 1`, mostly small water bodies in the north-east plain, would pass the flood rule. By the brief's rule it is excluded.
- **Roads are indicative.** OSM is newer than 2020: some roads may not have existed then, and others may be missing. Tracks are the largest share of the total. Clipped length shows exposure, not closure.
- **"Potentially exposed" is not damage.** Being inside the footprint does not confirm damage, closure, or that people were present.
- **Sample counts are not accuracy.** The 36-point check describes those points only. No parameter was tuned on them.
- **Web map and bot.**
  - Safe places come from current OSM points of interest and may be incomplete or out of date. A place counts as safe when it is outside the mapped flood and at least 500 m from flood patches of 1 ha or more. Smaller patches are ignored for safety and routing only, so single noisy pixels do not block roads.
  - Routes use the OSM road graph clipped to the pilot boundary. A road piece is removed when more than 20 % of it lies in mapped flood. Routes are indicative, need confirming on the ground, and cannot leave the pilot area.
  - The basemaps (Esri imagery, OSM) are present-day, not May 2020. They are for display only.

## How to run

Python 3.11 or newer (developed on 3.13). Everything runs locally. No Google Earth Engine or Colab account is needed.

### 1. Install

```bash
git clone https://github.com/zfroff/UzSpace---Flood-Impact-Analysis.git
cd UzSpace---Flood-Impact-Analysis
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux / macOS
pip install -r requirements.txt
```

If PostgreSQL/PostGIS is installed, it may set `PROJ_LIB`/`GDAL_DATA` to an old PROJ database. Every script imports `geo_env.py` first to fix this. Nothing needs to be done by hand.

### 2. Get the data pack

1. Download `uzspace_ch1_sardoba_flood_pack.zip` (~88 MB) from the Challenge 1 Local Data Pack folder on Google Drive (link in the challenge brief) or from hackathon.uzspace.uz.
2. Unzip it so the folders sit directly under `data/uzspace_ch1_sardoba_flood_pack/`:
   ```
   data/uzspace_ch1_sardoba_flood_pack/
     01_aoi/  02_sar/  03_water/  04_exposure/  05_validation/  06_templates/  README.md
   ```
   To keep the pack elsewhere, set `FLOOD_DATA_DIR` to the unzipped folder (PowerShell: `$env:FLOOD_DATA_DIR="D:\packs\sardoba"`; Linux/macOS: `export FLOOD_DATA_DIR=...`).
3. Check that all input files are found:
   ```bash
   python -m src.common.paths
   ```
   Expected output: `All 13 input files found in <path>`.

`data/` and `*.zip` are git-ignored. Never commit the pack.

### 3. Rebuild every file in `outputs/`

```bash
python -m src.flood.run_pipeline
```

The script prints one line per step (`[speckle] done in …s`, `[detect]`, `[exposure]`, `[validate]`, `[priority]`, `[confidence]`, `[landcover]`, …). It then runs 19 output checks (one `[PASS]` line each), prints `[check] 19 checks passed, 0 failed` and the total time. The core steps take about 20–35 s on a laptop.

The optional report-only steps download public data once into `data/extra/` (git-ignored): `terrain` (Copernicus DEM GLO-30), `s2_crosscheck` (Sentinel-2 from Microsoft Planetary Computer), `benchmark` (CEMS GFM from the EODC STAC) and `people` (GHSL, WorldPop, OSM buildings). Without internet they print `skipped` and the committed CSVs stay unchanged. The required outputs need only the data pack. To run only the output checks: `python -m src.flood.check_outputs` (exits 1 on any failure).

Optional: `python notebooks/tuning_study.py` reproduces the parameter study. `notebooks/02_flood_pipeline_walkthrough.ipynb` walks through the pipeline with maps.

### 4. Tests

```bash
python -m pytest -q
```

Tests marked `data` need the data pack and are skipped without it. GitHub Actions runs the rest on every push (`.github/workflows/ci.yml`).

### 5. Web demo

```bash
streamlit run app/streamlit_app.py
```

Opens at http://localhost:8501. The app only reads files: SAR evidence comes from the data pack, numbers and layers from `outputs/`. On first start it renders map previews into `app/cache/` (git-ignored), which takes a few seconds.

### 6. Telegram bot

```bash
# .env in the repository root (git-ignored):
#   TELEGRAM_BOT_TOKEN=<token from @BotFather>
python bot/bot.py
```

The bot uses long polling, so no public URL is needed. `python bot/test_offline.py` exercises every button and sample reply without contacting Telegram.

### 7. Deployment

https://uzspace.raxel.uz runs the same Streamlit app, and @uzsp_h_bot runs the same bot, on a small Ubuntu server behind nginx with HTTPS (certbot).

- `deploy/setup_server.sh <branch> <domain>` does the one-time setup: venv, systemd services, nginx reverse proxy with websockets, and the certificate. The data pack is copied to the server separately.
- `deploy/uzspace-update.timer` runs `deploy/update.sh` every 2 minutes. It pulls the deployed branch, `main`, and restarts the app and bot only when there are new commits.

## Repository layout

```
src/common/paths.py    all input/output paths and event dates (single source of truth)
src/flood/             analysis core: detect, exposure, validate, priority, confidence, landcover,
                       terrain, s2_crosscheck, benchmark, people, report, check_outputs;
                       entry point run_pipeline.py
src/safety/            OSM POI fetch, safe places, flood-aware routing, per-point evidence
app/                   Streamlit web demo (streamlit_app.py, swipe compare, point report)
bot/                   Telegram bot (bot.py, offline test)
config/params.yaml     detection parameters (tuned on the 10 dev points only)
tests/                 pytest suite (unit tests + checks on committed outputs)
notebooks/             exploration, pipeline walkthrough, tuning study, figures
deploy/                server setup, nginx, systemd units, auto-update timer
docs/                  METHODS (en/ru/uz), CONTRACT, DEMO_SCRIPT, PITCH
outputs/               deliverables (committed)
geo_env.py             PROJ/GDAL environment fix, imported before rasterio/geopandas
```

Files in `outputs/`:

| File | Content | CRS |
|---|---|---|
| `summary_metrics.csv` | 4 required numbers + 5 sample-check counts, template format | – |
| `exposed_roads_by_class.csv` | `highway,is_drivable,exposed_km` | – |
| `validation_results.csv` | `point_id,suggested_label,model_output,category`, 36 rows | – |
| `priority_locations.csv`, `.geojson` | 15 ranked locations, template columns | EPSG:4326 |
| `new_flood_extent.gpkg` | likely new flood polygons, `patch_id`, `area_ha` | EPSG:32642 |
| `exposed_roads.gpkg` | road geometry clipped to the flood | EPSG:32642 |
| `exposed_cropland.tif` | 1 = cropland inside the flood, 0 = other, 255 = NoData | EPSG:32642 |
| `flood_mask.tif` | hand-off raster for the app and bot: 1 flood, 0 dry, 255 NoData | EPSG:32642 |
| `validation_details.csv` | per-point radar, MNDWI, land cover and a note | – |
| `validation_by_confidence.csv` | confidence class at each validation point | – |
| `flood_confidence.tif`, `flood_area_range.csv` | high / likely / possible classes and the area range | EPSG:32642 |
| `flooded_by_landcover.csv` | flooded ha per WorldCover class | – |
| `terrain_check.csv` | GLO-30 elevation and slope statistics of the flood | – |
| `s2_crosscheck.csv` | area-wide comparison with Sentinel-2 new water | – |
| `benchmark_comparison.csv` | comparison with Copernicus EMS GFM | – |
| `people_buildings_exposure.csv`, `exposed_settlements.csv`, `exposed_buildings.gpkg` | population and building exposure (indicative) | EPSG:32642 |

## Data sources and attribution

| Data | Use | Licence / attribution |
|---|---|---|
| Copernicus Sentinel-1A IW GRD, gamma0 RTC. Pre `S1A_IW_GRDH_1SDV_20200423T012955_20200423T013020_032248_03BAF3_rtc`, post `S1A_IW_GRDH_1SDV_20200505T012956_20200505T013021_032423_03C11E_rtc` | Flood detection | Contains modified Copernicus Sentinel data [2020], processed via Microsoft Planetary Computer. Copernicus data policy. |
| Copernicus Sentinel-2 L2A, tile 42TVK (`S2A_MSIL2A_20200419T061631_R034_T42TVK_20200924T031600`, `S2B_MSIL2A_20200504T061629_R034_T42TVK_20200920T121328`) | Organisers' validation labels; our report-only cross-check. Not used in detection. | Contains modified Copernicus Sentinel data [2020]. |
| ESA WorldCover 2020 v100 (`ESA_WorldCover_10m_2020_v100_N39E066`) and the derived cropland mask | Cropland exposure, land-cover breakdown, settlement edges | © ESA WorldCover project 2020 / Contains modified Copernicus Sentinel data (2020) processed by ESA WorldCover consortium. CC BY 4.0. |
| EC JRC Global Surface Water occurrence (`60E_50Nv1_3_2020`) | Permanent-water mask | EC JRC / Google, Pekel et al. (2016), *Nature* 540, 418–422. |
| OpenStreetMap roads (data pack), buildings and points of interest (Overpass API; `app/assets/osm_pois.geojson`, 110 places, via `python -m src.safety.fetch_pois`) | Road exposure, routing, building counts, safe places | © OpenStreetMap contributors, ODbL 1.0. |
| Copernicus EMS Global Flood Monitoring, ensemble flood extent (`ENSEMBLE_FLOOD_20200505T012956_VV_AS020M_E021N042T3`) | Report-only benchmark | Generated using Copernicus Emergency Management Service information 2020 (GFM); contains modified Copernicus Sentinel data 2020. |
| JRC GHSL GHS-POP and GHS-BUILT-S R2023A, epoch 2020 | Population and built-up exposure (indicative) | © European Union, CC BY 4.0. |
| WorldPop 2020 constrained, Uzbekistan 100 m | Population cross-check | CC BY 4.0. |
| Copernicus DEM GLO-30 (`Copernicus_DSM_COG_10_N40_00_E068_00_DEM`) | Terrain plausibility check, report only | © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the European Union and ESA. |
| Esri World Imagery | Web basemap only, present-day | © Esri and its data providers. Display only. |

## AI-use disclosure

Both team members used AI coding assistants (Claude Code) to draft and refactor code and documentation. No AI or ML model is used inside the flood detection. It is a transparent threshold rule. No AI tool labelled data or produced any validation reference.

- **Zafarbek Soipov (Dev A, analysis core).** AI assistants drafted and refactored the Python modules in `src/flood/`, the tests, the parameter-sensitivity study and the drafts of METHODS. He chose the method and every parameter value, confirmed that tuning used only the 10 dev points, ran the pipeline, and checked the numbers against the outputs. He reviewed and confirmed his part.
- **Elyorbek Raxmatullaev (Dev B, product).** AI assistants drafted the web demo, the safety and routing module, the Telegram bot, the deployment scripts, and the drafts of this README, the demo script and the pitch. He defined the features and safety rules (500 m buffer, 1 ha minimum patch, 20 % flooded-edge rule), tested the app and bot, and checked every number in this README against `outputs/`. He reviewed and confirmed his part.

## Licence

> **[TODO team]** Choose a licence for our code (for example MIT) and add a `LICENSE` file.

Third-party data keep their own licences (see [Data sources](#data-sources-and-attribution)). Redistribution of `app/assets/osm_pois.geojson` is subject to ODbL.
