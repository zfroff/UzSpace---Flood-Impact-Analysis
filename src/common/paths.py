"""Single source of truth for input and output paths.

Shared by the analysis core (src/flood) and the product layer (app/, bot/, src/safety).
Change this file only on the `dev` branch and tell the other developer.
Output file names and schemas are documented in docs/CONTRACT.md.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# The data pack is not committed. Unzip it into data/uzspace_ch1_sardoba_flood_pack/
# or point FLOOD_DATA_DIR to wherever it lives on your machine.
DATA_DIR = Path(
    os.environ.get("FLOOD_DATA_DIR", ROOT / "data" / "uzspace_ch1_sardoba_flood_pack")
)
OUTPUT_DIR = ROOT / "outputs"
CONFIG_PATH = ROOT / "config" / "params.yaml"

# Event facts (from the data pack README)
CRS = "EPSG:32642"  # WGS 84 / UTM 42N, all areas and lengths are computed here
CRS_LATLON = "EPSG:4326"  # only for priority_locations.csv and web maps
SAR_NODATA = -9999.0
BREACH_DATE = "2020-05-01"
PRE_DATE = "2020-04-23"  # S1A_IW_GRDH_1SDV_20200423T012955_..._rtc
POST_DATE = "2020-05-05"  # S1A_IW_GRDH_1SDV_20200505T012956_..._rtc

# Inputs
AOI_GPKG = DATA_DIR / "01_aoi" / "pilot_boundary.gpkg"
PRE_VV = DATA_DIR / "02_sar" / "s1a_pre_20200423_vv_db.tif"
PRE_VH = DATA_DIR / "02_sar" / "s1a_pre_20200423_vh_db.tif"
POST_VV = DATA_DIR / "02_sar" / "s1a_post_20200505_vv_db.tif"
POST_VH = DATA_DIR / "02_sar" / "s1a_post_20200505_vh_db.tif"
JRC_OCCURRENCE = DATA_DIR / "03_water" / "jrc_gsw_occurrence_2020.tif"  # 0-100, NoData 255
PERMANENT_WATER = DATA_DIR / "03_water" / "permanent_water_mask.tif"  # 1 water, 0 land, NoData 255
WORLDCOVER = DATA_DIR / "04_exposure" / "worldcover_2020_10m.tif"  # ESA classes, NoData 0
CROPLAND = DATA_DIR / "04_exposure" / "cropland_mask_2020.tif"  # 1 cropland, NoData 255
ROADS = DATA_DIR / "04_exposure" / "osm_roads.gpkg"
DEV_POINTS = DATA_DIR / "05_validation" / "dev_examples.gpkg"  # tune here only (column `label`)
VAL_POINTS_GPKG = DATA_DIR / "05_validation" / "validation_points.gpkg"  # never tune on these
VAL_POINTS_CSV = DATA_DIR / "05_validation" / "validation_points.csv"
TEMPLATE_SUMMARY = DATA_DIR / "06_templates" / "summary_metrics_template.csv"
TEMPLATE_PRIORITY = DATA_DIR / "06_templates" / "priority_locations_template.csv"

# Required outputs (see docs/CONTRACT.md)
OUT_SUMMARY = OUTPUT_DIR / "summary_metrics.csv"
OUT_ROADS_BY_CLASS = OUTPUT_DIR / "exposed_roads_by_class.csv"
OUT_VALIDATION = OUTPUT_DIR / "validation_results.csv"
OUT_PRIORITY = OUTPUT_DIR / "priority_locations.csv"
OUT_FLOOD_EXTENT = OUTPUT_DIR / "new_flood_extent.gpkg"
OUT_EXPOSED_ROADS = OUTPUT_DIR / "exposed_roads.gpkg"
OUT_EXPOSED_CROPLAND = OUTPUT_DIR / "exposed_cropland.tif"

# Hand-off file (AGENTS.md): the flood mask as a raster on the pack grid.
# Exposure, the app and the bot read only this file.
OUT_FLOOD_MASK = OUTPUT_DIR / "flood_mask.tif"

INPUTS = [
    AOI_GPKG, PRE_VV, PRE_VH, POST_VV, POST_VH, JRC_OCCURRENCE, PERMANENT_WATER,
    WORLDCOVER, CROPLAND, ROADS, DEV_POINTS, VAL_POINTS_GPKG, VAL_POINTS_CSV,
]


def missing_inputs() -> list[Path]:
    """Return the input files that are not where we expect them."""
    return [p for p in INPUTS if not p.exists()]


if __name__ == "__main__":
    missing = missing_inputs()
    if missing:
        print(f"Data dir: {DATA_DIR}\nMissing {len(missing)} file(s):")
        for p in missing:
            print("  -", p)
        raise SystemExit(1)
    print(f"All {len(INPUTS)} input files found in {DATA_DIR}")
