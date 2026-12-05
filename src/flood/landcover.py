"""Likely new flooding broken down by ESA WorldCover 2020 land-cover class.

Reads outputs/flood_mask.tif (hand-off file) and 04_exposure/worldcover_2020_10m.tif,
both on the data pack grid in EPSG:32642, and writes outputs/flooded_by_landcover.csv.

Run:  python -m src.flood.landcover
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.common import paths as P
from src.flood import io

WORLDCOVER_CLASSES = {
    10: "Tree cover",
    20: "Shrubland",
    30: "Grassland",
    40: "Cropland",
    50: "Built-up",
    60: "Bare/sparse vegetation",
    70: "Snow and ice",
    80: "Permanent water bodies",
    90: "Herbaceous wetland",
    95: "Mangroves",
    100: "Moss and lichen",
}

OUT_LANDCOVER = P.OUTPUT_DIR / "flooded_by_landcover.csv"


def run(params: dict | None = None) -> dict:
    flood, valid = io.read_flood_mask()
    wc, wc_nodata = io.read_uint8(P.WORLDCOVER)
    in_aoi = valid & (wc != (wc_nodata if wc_nodata is not None else 0))

    rows = []
    for cls, name in WORLDCOVER_CLASSES.items():
        cls_px = in_aoi & (wc == cls)
        total = int(cls_px.sum())
        flooded = int((cls_px & flood).sum())
        if total == 0 and flooded == 0:
            continue
        rows.append(
            {
                "worldcover_class": cls,
                "class_name": name,
                "flooded_ha": round(flooded * io.PIXEL_AREA_HA, 2),
                "class_total_ha_in_aoi": round(total * io.PIXEL_AREA_HA, 2),
                "share_flooded_pct": round(100.0 * flooded / total, 2) if total else 0.0,
            }
        )
    df = pd.DataFrame(rows).sort_values("flooded_ha", ascending=False)
    OUT_LANDCOVER.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_LANDCOVER, index=False)

    # Cross-check: cropland here must match the cropland_mask_2020-based number.
    crop, _ = io.read_uint8(P.CROPLAND)
    cropland_mask_ha = float((flood & (crop == 1)).sum() * io.PIXEL_AREA_HA)
    wc_crop_ha = float(df.loc[df.worldcover_class == 40, "flooded_ha"].sum())
    builtup_ha = float(df.loc[df.worldcover_class == 50, "flooded_ha"].sum())
    unclassified_ha = float((flood & ~in_aoi).sum() * io.PIXEL_AREA_HA)

    return {
        "potentially_exposed_builtup_ha": builtup_ha,
        "flooded_cropland_worldcover_ha": wc_crop_ha,
        "flooded_cropland_mask_ha": cropland_mask_ha,
        "flooded_no_worldcover_ha": unclassified_ha,
    }


if __name__ == "__main__":
    res = run()
    print(pd.read_csv(OUT_LANDCOVER).to_string(index=False))
    print(res)
