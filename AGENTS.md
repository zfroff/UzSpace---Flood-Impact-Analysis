# AGENTS.md: UzSpace Challenge 1, Sardoba flood impact analysis

Instructions for any coding agent (Claude Code, Codex, Cursor, …) and for humans working in this repo.

## What we are building

A local, reproducible prototype for the **Sardoba Dam breach (1 May 2020), Syrdarya, Uzbekistan**. It compares
Sentinel-1A radar from **2020-04-23** (before) and **2020-05-05** (after) to map likely *new* flooding, then reports
potentially exposed cropland and roads inside the pilot boundary. It is a 24-hour hackathon build. The spec is
`Flood Impact Analysis.pdf` (challenge brief) plus `data/uzspace_ch1_sardoba_flood_pack/README.md`.

**How we're judged:** read `docs/JUDGING.md` before starting work. It holds the jury rubric, the demo-gate rule,
the README must-haves, the pitch/video format and what never to claim. It applies to every branch.

## Team workflow

Two people build in parallel, each on their own branch. Several agent sessions may run on the same machine at once.

- **`main` only receives merges.** Don't commit feature work directly to it.
- **Agreed split** (full task list and timeline in `PLAN.md`, output schemas in `docs/CONTRACT.md`):

  | Branch | Owner | Scope |
  |---|---|---|
  | `main` | both | final merge only |
  | `dev` | both | integration: plan, contract, shared files; feature branches merge here at checkpoints |
  | `feature/core-analysis` | Dev A | flood mask, exposure totals, validation, priority list, all files in `outputs/` |
  | `feature/demo-app` | Dev B | Streamlit web demo, safe places and routing, Telegram bot, README |

  Dev A may split the core into sub-branches (e.g. `flood`, `exposure`) as long as they stay inside Dev A's folders.
- **One branch per task, one folder per branch.** On a machine running several agent sessions, give every branch its
  own git worktree.
- **Never `git checkout` / `git switch` another branch inside a worktree.** That changes files under every session
  using that folder. To work on another branch, open that branch's folder.
- **New task branch:** from `Desktop/UzSpace`, run
  `git worktree add ../UzSpace-worktrees/<name> -b <name>`, then link the data pack into it (PowerShell):
  `New-Item -ItemType Junction -Path ..\UzSpace-worktrees\<name>\data -Target <full path to UzSpace\data>`.
- **Stay in your lane:** edit only files your branch owns (ownership table in `PLAN.md`). Shared files (`geo_env.py`,
  `requirements.txt`, `AGENTS.md`, `PLAN.md`, `src/common/`, `docs/CONTRACT.md`) change through `dev` so both
  branches pick them up by merging `dev`.
- Push your branch and merge it into `dev` at checkpoints; merge `dev` back into your branch to pick up the other
  side. `dev` goes into `main` once, before submission.
- Don't commit or push unless the person you're working for asks you to.

## Environment

- Python 3.11 virtual env at `Desktop/UzSpace/.venv`, shared by all worktrees. Install with
  `pip install -r requirements.txt`. Add new dependencies to `requirements.txt` (via `main`).
- **`import geo_env` before rasterio / geopandas / pyproj in every script and notebook.** PostgreSQL/PostGIS on the main
  machine sets `PROJ_LIB` and `GDAL_DATA` system-wide to an old PROJ database. Without this import, EPSG lookups
  fail and CRSs come back without their EPSG code. It's harmless on machines without PostGIS.
- Everything must run locally on a laptop (Python and/or QGIS / ESA SNAP). Colab or Earth Engine may not be required.

## Data

- Data pack: `data/uzspace_ch1_sardoba_flood_pack/` (unzipped `uzspace_ch1_sardoba_flood_pack.zip`, ~88 MB).
  `data/` and `*.zip` are git-ignored. **Never commit the data pack.**
- 10 m grid, 2903 × 3018 px, EPSG:32642. SAR is gamma0 RTC in dB, NoData `-9999`. Masks use NoData `255`;
  WorldCover uses NoData `0`.

## Hard rules from the brief (graded)

- Do every area/length calculation in **EPSG:32642**, clipped to `01_aoi/pilot_boundary.gpkg`. Use EPSG:4326 only for
  exported lat/lon.
- **New flood** = backscatter **decrease** (post − pre below a negative threshold), never an absolute difference, **and**
  `03_water/permanent_water_mask.tif != 1`. Reservoir drawdown must never count as new flooding.
- **Cropland** = `04_exposure/cropland_mask_2020.tif == 1`.
- **Roads**: exposed length = geometry **clipped** to the flood extent. Report drivable (`is_drivable == True`), all
  roads, and a per-`highway` breakdown. Label road totals **indicative** (OSM postdates 2020).
- **No tuning on validation.** Tune thresholds only on the 10 points in `05_validation/dev_examples.gpkg` (column
  `label`). The 36 validation points (`suggested_label`) are for the final report only. They fall into 5 categories
  that don't overlap and sum to 36. "Uncertain" means exactly the 8 points with `suggested_label == uncertain`.
- Anything inside the flood footprint is **potentially exposed**, not confirmed damaged.

## Hand-off between branches

- The core produces **`outputs/flood_mask.tif`**: uint8, 1 = likely new flood, 0 = not, 255 = outside AOI / NoData, on
  the data pack's exact 10 m grid in EPSG:32642.
- Exposure, the web app and the bot read only that file, so they can be built against a test mask before the real
  one exists. All other output schemas are in `docs/CONTRACT.md`.
- Change this contract only by agreement, and update this section when you do.

## Required outputs (`outputs/`)

`summary_metrics.csv` (follow `06_templates/summary_metrics_template.csv`), `exposed_roads_by_class.csv`
(`highway,is_drivable,exposed_km`), `validation_results.csv` (`point_id,suggested_label,model_output,category`, 36 rows),
`priority_locations.csv` or `.geojson` (≥ 10 ranked locations, EPSG:4326, follow
`06_templates/priority_locations_template.csv`), `new_flood_extent.gpkg`, `exposed_roads.gpkg`, and
`exposed_cropland.gpkg` or `.tif` (all analysis layers in EPSG:32642).

## README must document

Thresholds and how they were chosen (dev points only), speckle filter, minimum flood-patch size, data dates and
coverage gaps, the 4-day gap between breach and SAR pass, the 1-day gap between the S2 reference (4 May) and SAR
(5 May), uncertainty sources (wet irrigated soil, double-bounce near vegetation and buildings, smooth asphalt), data
attribution, and an AI-use disclosure.
