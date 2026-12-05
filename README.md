# Flood Impact Analysis: Sardoba Dam Breach, 1 May 2020

Uzspace Hackathon, Challenge 1: Flood Extent and Exposed Assets.

> Work in progress. Sections marked TODO are filled in during the hackathon.

## Team and roles

| Member | Role |
|---|---|
| TODO | Dev A: SAR flood mapping, exposure analysis, validation |
| TODO | Dev B: web demo, safe places and routing, Telegram bot, documentation |

## What it does

TODO: one paragraph. Maps likely new flooding from a Sentinel-1 pre/post pair
(2020-04-23 vs 2020-05-05), removes permanent water, estimates potentially exposed
cropland and roads inside the pilot boundary, and helps responders pick places to inspect first.

## Results

TODO: table from `outputs/summary_metrics.csv` (road totals are indicative).

## Data

The data pack is **not** in this repository.

1. Download `uzspace_ch1_sardoba_flood_pack.zip` (~88 MB) from the Challenge 1 Local Data Pack
   folder (Google Drive) or hackathon.uzspace.uz.
2. Unzip it so that the folders sit here:
   ```
   data/sardoba_pack/01_aoi/ ... data/sardoba_pack/06_templates/
   ```
   or set `FLOOD_DATA_DIR` to the unzipped folder.
3. Check: `python -m src.common.paths`

Sources: Copernicus Sentinel-1/2, ESA WorldCover 2020, EC JRC Global Surface Water,
OpenStreetMap contributors (ODbL). TODO: full attribution.

## Installation

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

## How to run

```bash
python -m src.flood.run_pipeline   # writes all files in outputs/
streamlit run app/app.py           # web demo
```

## Method

TODO: from `docs/METHODS.md` (speckle filter, thresholds and how they were chosen,
minimum flood-patch size, permanent water handling, CRS).

## Validation

TODO: 36-point sample check, 5 categories, examples and limitations.

## Limitations

TODO

## Repository layout

```
src/common/   shared paths and constants
src/flood/    flood mapping and exposure pipeline
src/safety/   safe places and routing
app/          Streamlit web demo
bot/          Telegram bot
config/       detection parameters
docs/         method notes and output contract
outputs/      required deliverables
```

## AI disclosure

TODO: which parts were written with AI tools and which by the team.
