# Flood Impact Analysis: Sardoba Dam Breach, 1 May 2020

Uzspace Hackathon (organiser Uzcosmos, partner Latvian IT Cluster), **Challenge 1: Flood Impact Analysis, Flood Extent and Exposed Assets**.

We compare two Copernicus Sentinel-1A radar images of the Sardoba breach outflow plain (Syrdarya Region, Uzbekistan), taken on **23 April 2020** (before) and **5 May 2020** (after). From the pair we map **likely new flooding**, remove permanent water, and estimate **potentially exposed cropland and roads** inside the pilot boundary. A web map and a Telegram bot let responders and residents look up the mapped flood after the event.

- **Live demo:** https://uzspace.raxel.uz
- **Method details:** [docs/METHODS.md](docs/METHODS.md) (written by the analysis core)
- **Output schemas:** [docs/CONTRACT.md](docs/CONTRACT.md)
- **Demo and pitch scripts:** [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md), [docs/PITCH.md](docs/PITCH.md)

## Results at a glance

All numbers are computed inside `01_aoi/pilot_boundary.gpkg`, in EPSG:32642. Source: [`outputs/summary_metrics.csv`](outputs/summary_metrics.csv).

| Metric | Value | Note |
|---|---|---|
| Likely newly flooded area | `[TODO core: X ha]` | Permanent water and Sardoba reservoir drawdown excluded. Extent on 5 May, 4 days after the breach. |
| Potentially exposed cropland | `[TODO core: X ha]` | ESA WorldCover 2020 class 40 inside the new-flood extent. |
| Potentially exposed drivable roads | `[TODO core: X km]` | **Indicative.** `is_drivable == True`, length clipped to the flood extent. |
| Potentially exposed roads, all classes | `[TODO core: X km]` | **Indicative.** Breakdown by OSM `highway` class in [`outputs/exposed_roads_by_class.csv`](outputs/exposed_roads_by_class.csv). |
| Priority locations to inspect | `[TODO core: N]` (at least 10) | [`outputs/priority_locations.csv`](outputs/priority_locations.csv), ranked, each with a reason. |

Sample check on the 36 validation points ([`outputs/validation_results.csv`](outputs/validation_results.csv)):

| Correctly detected flooding | False positives | Missed flooding | Correctly non-flooded | Uncertain cases | Total |
|---|---|---|---|---|---|
| `[TODO core]` | `[TODO core]` | `[TODO core]` | `[TODO core]` | `[TODO core: 8]` | 36 |

These counts describe the 36 checked points only. They are **not** an area-wide accuracy estimate. "Potentially exposed" means the asset lies inside the mapped flood footprint. It does not mean confirmed damage, road closure, or that people were present.

## Team

| Member | Role |
|---|---|
| `TODO: name` | Dev A: SAR flood mapping, exposure analysis, validation, priority list (`src/flood/`, `outputs/`, `docs/METHODS.md`) |
| `TODO: name` | Dev B: web demo, safe places and routing, Telegram bot, deployment, documentation (`app/`, `bot/`, `src/safety/`, `deploy/`, `README.md`) |

## What it does

1. **Flood mapping.** Sentinel-1A VV backscatter before and after the breach (same relative orbit 151, descending). New open water is smooth and reflects the radar signal away from the sensor, so backscatter **drops**. A pixel counts as likely new flooding when the drop passes a negative threshold and the post-event image is dark enough to be water. Pixels in the permanent-water mask are removed. We use a directional decrease, never an absolute difference, so drained reservoir margins (where backscatter went *up*) are never counted.
2. **Exposure.** The flood extent is intersected with WorldCover 2020 cropland and OpenStreetMap roads. Road length is the geometry clipped to the flood extent, reported for drivable roads, for all roads, and per `highway` class.
3. **Priority locations.** At least 10 ranked places to inspect first, such as flooded drivable road stretches, large flooded cropland blocks, and settlements (WorldCover class 50) at the flood margin. Each has a reason and a confidence level.
4. **Sample check.** The map is compared with the 36 reference points and the results are sorted into the 5 categories the brief defines.
5. **Product layer (web map and Telegram bot).** This is a **post-event lookup**, not a forecast or a live warning system. For a given location it answers: is this inside the mapped 5 May flood? How far is the nearest mapped water? Which nearby school, clinic or public building is outside the flood, and which road route avoids flooded segments? Routes are indicative and are meant for responders to check, not as confirmed passable roads.

## Data sources and attribution

The hackathon data pack is **not** in this repository (see [Get the data pack](#get-the-data-pack)). Scene IDs, file inventory and licences are in the data pack's own `README.md`.

| Data | Use | Dates | Licence / attribution |
|---|---|---|---|
| Copernicus Sentinel-1A IW GRD, gamma0 RTC, dB, VV and VH, relative orbit 151 descending. Pre: `S1A_IW_GRDH_1SDV_20200423T012955_20200423T013020_032248_03BAF3_rtc`. Post: `S1A_IW_GRDH_1SDV_20200505T012956_20200505T013021_032423_03C11E_rtc` | Flood detection | 2020-04-23 01:30 UTC, 2020-05-05 01:30 UTC | Contains modified Copernicus Sentinel data [2020], processed via Microsoft Planetary Computer. Free and open under the Copernicus data policy. |
| Copernicus Sentinel-2 L2A, tile 42TVK (`S2A_MSIL2A_20200419T061631_R034_T42TVK_20200924T031600`, `S2B_MSIL2A_20200504T061629_R034_T42TVK_20200920T121328`) | Source of the organisers' validation labels only. `[TODO core: confirm Sentinel-2 is not used in detection; if it is, state it here, because the sample check is then not independent]` | 2020-04-19, 2020-05-04 | Contains modified Copernicus Sentinel data [2020]. |
| ESA WorldCover 2020 v100 (`ESA_WorldCover_10m_2020_v100_N39E066`), incl. the derived cropland mask (class 40) | Cropland exposure, built-up (class 50) for settlement-edge priorities, permanent water (class 80) | 2020 | © ESA WorldCover project 2020 / Contains modified Copernicus Sentinel data (2020) processed by ESA WorldCover consortium. CC BY 4.0. |
| European Commission JRC Global Surface Water, occurrence (`60E_50Nv1_3_2020`) | Permanent-water mask (occurrence ≥ 80 % or WorldCover == 80) | 1984–2020 | EC JRC / Google, Pekel et al. (2016), *Nature* 540, 418–422. Free reuse with attribution. |
| OpenStreetMap roads (`04_exposure/osm_roads.gpkg`, from the data pack) | Road exposure, routing graph | Current OSM, postdates May 2020 | © OpenStreetMap contributors, ODbL 1.0. |
| OpenStreetMap points of interest (`app/assets/osm_pois.geojson`, 110 schools, clinics, hospitals, kindergartens, public buildings) fetched by us from the Overpass API with `python -m src.safety.fetch_pois`, bbox pilot area + ~5 km | Candidate safe places in the web map and bot | Fetched December 2026 | © OpenStreetMap contributors, ODbL 1.0. The file is a derived database under ODbL. |
| Esri World Imagery (web map basemap only) | Visual context | Current imagery, **not** May 2020 | © Esri and its data providers. Display only, not used in any calculation. |
| `[TODO core: confirm]` Copernicus DEM GLO-30 (tile `Copernicus_DSM_COG_10_N40_00_E068_00_DEM`) | Optional terrain plausibility check, report only, does not change the flood mask | – | © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the European Union and ESA. |

## Repository layout

```
src/common/paths.py   all input/output paths and event dates (single source of truth)
src/flood/            analysis core: speckle filter, change detection, exposure, validation,
                      priority list, summary report; entry point run_pipeline.py
src/safety/           product layer: OSM POI fetch, safe places, flood-aware routing
app/                  Streamlit web demo (streamlit_app.py, previews.py, assets/osm_pois.geojson)
bot/                  Telegram bot (bot.py)
config/params.yaml    detection parameters (tuned on the 10 dev points only)
deploy/               server setup, nginx, systemd units, auto-update timer
docs/                 METHODS.md, CONTRACT.md, DEMO_SCRIPT.md, PITCH.md
notebooks/            exploration and figures
outputs/              required deliverables (committed)
geo_env.py            PROJ/GDAL environment fix, imported before rasterio/geopandas
```

Required deliverables in `outputs/`:

| File | Content | CRS |
|---|---|---|
| `summary_metrics.csv` | 4 required numbers + 5 sample-check counts, template format | – |
| `exposed_roads_by_class.csv` | `highway,is_drivable,exposed_km` | – |
| `validation_results.csv` | `point_id,suggested_label,model_output,category`, 36 rows | – |
| `priority_locations.csv` (+ `.geojson`) | ≥ 10 ranked locations with reason and confidence | EPSG:4326 |
| `new_flood_extent.gpkg` | likely new flood polygons, `patch_id`, `area_ha` | EPSG:32642 |
| `exposed_roads.gpkg` | road geometry clipped to the flood extent | EPSG:32642 |
| `exposed_cropland.tif` | 1 = cropland inside the flood extent | EPSG:32642 |
| `flood_mask.tif` | hand-off raster read by the app and bot: 1 flood, 0 dry, 255 NoData | EPSG:32642 |

`[TODO core: list any extra outputs, e.g. validation_details.csv, flooded_by_landcover.csv, terrain_check.csv]`

## Installation

Python 3.11 or newer (developed on 3.13). Everything runs locally on a laptop. No Google Earth Engine or Colab account is needed.

```bash
git clone https://github.com/zfroff/UzSpace---Flood-Impact-Analysis.git
cd UzSpace---Flood-Impact-Analysis
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux / macOS
pip install -r requirements.txt
```

Main dependencies (pinned minimums in [`requirements.txt`](requirements.txt)): numpy, pandas, scipy, rasterio, geopandas, pyogrio, shapely, pyproj, scikit-image, matplotlib, pyyaml for the analysis; streamlit, streamlit-folium, folium, networkx for the web demo and routing; aiogram and python-dotenv for the bot.

If PostgreSQL/PostGIS is installed on your machine, it may set `PROJ_LIB`/`GDAL_DATA` to an old PROJ database. Every script imports `geo_env.py` first to fix this. Nothing needs to be done by hand.

## Get the data pack

1. Download `uzspace_ch1_sardoba_flood_pack.zip` (~88 MB) from the Challenge 1 Local Data Pack folder on Google Drive (link in the challenge brief) or from hackathon.uzspace.uz.
2. Unzip it so that the folders sit directly under `data/uzspace_ch1_sardoba_flood_pack/`:
   ```
   data/uzspace_ch1_sardoba_flood_pack/
     01_aoi/  02_sar/  03_water/  04_exposure/  05_validation/  06_templates/  README.md
   ```
   To keep the pack somewhere else, set the environment variable `FLOOD_DATA_DIR` to the unzipped folder.
3. Check that all 13 input files are found:
   ```bash
   python -m src.common.paths
   ```

`data/` and `*.zip` are git-ignored. Never commit the pack.

## How to run

### 1. Analysis pipeline (rebuilds every file in `outputs/`)

```bash
python -m src.flood.run_pipeline
```

`[TODO core: confirm the command, runtime on a laptop, and which optional steps need internet (e.g. the GLO-30 DEM download for the terrain check). The pipeline must run from a clean clone plus the data pack.]`

### 2. Web demo

```bash
streamlit run app/streamlit_app.py
```

Opens at http://localhost:8501. The app only reads files: SAR evidence comes straight from the data pack, numbers and layers from `outputs/`. Tabs:

- **Map:** before / after / change radar layers with acquisition dates, permanent water (excluded), likely new flooding, exposed roads (drivable highlighted), priority locations with their reasoning, validation points coloured by category.
- **Impact numbers:** the 4 required numbers, the road breakdown by class, the priority table.
- **Validation:** 5-category counts and per-point results.
- **How the flood boundary was found:** the method steps and the histogram of backscatter change.
- `[TODO Dev B: safe places / route panel, once merged]`

On first start the app renders map previews into `app/cache/` (git-ignored), which takes a few seconds. If `outputs/flood_mask.tif` does not exist yet, the safety module builds a crude **provisional** mask from `config/params.yaml` so the product layer can be developed. The provisional mask is never used for reported numbers.

### 3. Telegram bot

```bash
# .env in the repository root (git-ignored):
#   TELEGRAM_BOT_TOKEN=<token from @BotFather>
python bot/bot.py
```

Send the bot a location (or `[TODO Dev B: other input, e.g. coordinates]`). It replies whether the point is inside the mapped 5 May flood, the distance to the nearest mapped water, the nearest safe place, and an indicative road route. Bot handle: `[TODO Dev B: @bot_name]`.

### 4. Live deployment

https://uzspace.raxel.uz runs the same Streamlit app on a small Ubuntu server behind nginx (HTTPS via certbot).

- `deploy/setup_server.sh <branch> <domain>` does the one-time setup: venv, systemd service, nginx reverse proxy with websockets, certificate. The data pack is copied to the server separately.
- `deploy/uzspace-update.timer` runs `deploy/update.sh` every 2 minutes. It pulls the deployed branch (currently `feature/demo-app`) and restarts the app only when there are new commits. It reinstalls requirements only when `requirements.txt` changed.
- `[TODO team: switch the deployed branch to main before submission, or state which branch the live site shows]`

## Method

The full description is in [docs/METHODS.md](docs/METHODS.md). Summary of what the brief asks to be stated in this README:

| Item | Choice | How it was chosen |
|---|---|---|
| Input | Sentinel-1A VV, gamma0 RTC dB, 10 m, pre 2020-04-23, post 2020-05-05 | Supplied pair, same orbit and geometry |
| Polarisation | VV `[TODO core: VH used or not, and why]` | `[TODO core]` |
| Speckle filter | `[TODO core: e.g. Lee, window size]` | `[TODO core: compared on dev points]` |
| Change threshold (post − pre) | `[TODO core: X dB]` | `[TODO core: dev points only, plus any histogram/Otsu check]` |
| Post-event darkness threshold | `[TODO core: post VV < X dB]` | `[TODO core]` |
| Permanent water | `03_water/permanent_water_mask.tif == 1` excluded (JRC occurrence ≥ 80 % or WorldCover 2020 == 80) | Default rule from the brief. Together with the directional decrease, it keeps reservoir drawdown out of the totals. |
| Minimum flood-patch size | `[TODO core: N pixels = X ha, 8-connectivity]` | `[TODO core]` |
| Terrain filter | `[TODO core: none applied / report-only DEM check]` | `[TODO core]` |
| CRS | All areas and lengths in EPSG:32642 (WGS 84 / UTM 42N). EPSG:4326 only for exported lat/lon and web display. | Brief requirement |
| Road exposure | Geometry clipped to the flood extent (not full length of touching segments). Drivable = `is_drivable == True`. | Brief definition |
| Cropland | `04_exposure/cropland_mask_2020.tif == 1` (WorldCover 2020 class 40) | Brief definition; matches the event year |

**Tuning rule.** Thresholds and parameters were tuned **only** on the 10 development points (`05_validation/dev_examples.gpkg`, column `label`). The 36 validation points were used only for the final sample check. `[TODO core: confirm, and describe what was tried on the dev points]`

## Validation

Reference: the organisers' 36 validation points (`suggested_label`), derived from cloud-filtered Sentinel-2 L2A, 2020-04-19 vs 2020-05-04. The 5 categories are mutually exclusive and sum to 36. "Uncertain cases" are exactly the 8 points whose reference label is `uncertain`. Team doubts about `flooded` / `non_flooded` points are written in the notes and do not move points into "uncertain".

| Category | Reference | Map | Count | Example and notes |
|---|---|---|---|---|
| Correctly detected flooding | flooded | flooded | `[TODO core]` | `[TODO core: point_id, short note]` |
| False positives | non_flooded | flooded | `[TODO core]` | `[TODO core]` |
| Missed flooding | flooded | non_flooded | `[TODO core]` | `[TODO core: e.g. why missed: vegetation, edge, 1-day gap]` |
| Correctly non-flooded | non_flooded | non_flooded | `[TODO core]` | `[TODO core]` |
| Uncertain cases | uncertain | any | `[TODO core: 8]` | `[TODO core]` |
| **Total** | | | **36** | |

Limits of this check: 36 points cannot measure area-wide accuracy, and the optical reference is one day earlier than the radar image (see below).

## Limitations

- **Timing, 4-day gap.** The dam breached on 1 May. The post-event radar image is from 5 May 01:30 UTC. The map shows water on 5 May, not necessarily the peak extent at every place. Some areas may have drained before the pass, and water may have spread further.
- **Timing, 1-day gap in validation.** The Sentinel-2 reference is from 4 May, the radar from 5 May. Water may have spread or receded in between, so some disagreements are timing, not detection errors.
- **Wet irrigated soil.** Active May irrigation on cotton and wheat fields lowers backscatter on fields that are not flooded and can cause false positives.
- **Double-bounce near vegetation and buildings.** Water under crops, trees or between buildings can *raise* backscatter, so flooding there can be missed. Settlement exposure is likely underestimated.
- **Smooth surfaces.** Asphalt, runways and very smooth bare soil also look dark to radar. Because we require a *decrease*, surfaces that were already dark on 23 April are not flagged. The risk remains where a surface became smoother between the two dates, for example freshly levelled or rolled fields.
- **Radar shadow and layover** are minor here (flat plain) but not zero.
- **Permanent-water mask.** JRC occurrence alone misses most of the recently filled Sardoba reservoir. The supplied mask adds WorldCover 2020 water. Any reservoir area missing from both could be misread. The directional-decrease rule limits this, because drawdown raises backscatter.
- **Roads are indicative.** Current OSM geometry postdates May 2020: roads built or re-mapped later are counted, and roads that existed then may be missing. Clipped length shows exposure, not closure.
- **"Potentially exposed" is not damage.** Being inside the mapped footprint does not confirm damage, closure, or that people were present.
- **Sample counts are not accuracy.** The 36-point check describes those points only. No parameter was tuned on them.
- **Product layer.**
  - The web map and bot are a **post-event lookup** based on one flood snapshot (5 May 2020). They are not a forecast or a live warning.
  - Safe places come from current OSM POIs and may be incomplete or out of date. A place counts as "safe" when it is outside the mapped flood and at least 500 m from flood patches of 1 ha or more. Smaller patches are ignored for safety and routing only, so single noisy pixels do not block roads.
  - Routes use the OSM road graph clipped to the pilot boundary. A road piece is removed when more than 20 % of it lies in mapped flood. Routes are indicative, need confirming on the ground, and cannot leave the pilot area.

## AI disclosure

Draft. Each member confirms or corrects their rows before submission.

| Part | Who did what | Confirmed by |
|---|---|---|
| Method choice (directional VV decrease, permanent-water exclusion, dev-only tuning, no trained model) | Team decision, based on the brief and SAR flood-mapping practice | `TODO Dev A` |
| Parameter values (filter, thresholds, min patch size) | Chosen by the team on the 10 dev points. AI tools were not used to pick the values. `[TODO core: confirm]` | `TODO Dev A` |
| Analysis code (`src/flood/`) | Drafted with AI coding assistants (Claude Code) under team direction. The team reviewed it, ran it, and checked the outputs against the data. | `TODO Dev A` |
| Web demo, safety/routing, bot, deploy scripts (`app/`, `src/safety/`, `bot/`, `deploy/`) | Drafted with AI coding assistants (Claude Code) under team direction. The team defined the features and safety rules, then reviewed and tested them. | `TODO Dev B` |
| Documentation (README, METHODS, demo script, pitch) | First drafts with AI assistance. The team edited and checked every number against `outputs/`. | `TODO both` |
| Validation interpretation and priority reasoning | `[TODO core]` | `TODO Dev A` |

No AI or ML model is used *inside* the flood detection. It is a transparent threshold rule.

## Licence

`[TODO team: choose a licence for our code, e.g. MIT]`. Third-party data keep their own licences (see [Data sources](#data-sources-and-attribution)). Redistributing `app/assets/osm_pois.geojson` is subject to ODbL.
