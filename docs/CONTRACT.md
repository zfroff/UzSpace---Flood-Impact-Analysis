# Output contract between the analysis core and the app

The analysis core (`src/flood`, Dev A) writes these files into `outputs/`.
The web app, bot and safety module (`app/`, `bot/`, `src/safety`, Dev B) only read them.
Paths are defined once in `src/common/paths.py`. Change names or columns only on the
`dev` branch and only after both developers agree.

All analysis layers use **EPSG:32642** on the data pack grid
(2903 x 3018 px, 10 m, `xmin=433760, ymin=4466690, xmax=462790, ymax=4496870`).
Only `priority_locations.csv` uses EPSG:4326 lat/lon.

## Required by the brief

| File | Type | Content |
|---|---|---|
| `summary_metrics.csv` | CSV | Same rows and columns as `06_templates/summary_metrics_template.csv`: `metric,value,unit,notes`. Road rows carry "indicative" in `notes`. |
| `exposed_roads_by_class.csv` | CSV | `highway,is_drivable,exposed_km`. One row per OSM `highway` class, length clipped to the flood extent. |
| `validation_results.csv` | CSV | `point_id,suggested_label,model_output,category`. Exactly 36 rows. |
| `priority_locations.csv` | CSV | Template columns: `location_id,lat,lon,asset_type,priority_rank,priority_reason,confidence,notes`. At least 10 rows, `location_id` = `FL-001`... |
| `new_flood_extent.gpkg` | GPKG polygons | Likely new flooding, permanent water removed. Columns: `patch_id`, `area_ha`. |
| `exposed_roads.gpkg` | GPKG lines | Road geometry clipped to the flood extent. Columns: `highway`, `is_drivable`, `exposed_km`. |
| `exposed_cropland.tif` | GeoTIFF uint8 | `1` = cropland inside the flood extent, `0` = other, `255` = NoData. |

## Hand-off file (same as in AGENTS.md)

| File | Type | Content |
|---|---|---|
| `flood_mask.tif` | GeoTIFF uint8 | `1` = likely new flood, `0` = no new flood, `255` = outside AOI / NoData. Exact pack grid, EPSG:32642. |

Exposure, the app and the bot read only this file, so they can be built against a test mask
before the real one exists.

## Fixed vocabularies

- `model_output`: `flooded` or `non_flooded` (same words as `suggested_label`).
- `category` (mutually exclusive, counts sum to 36):
  - `correctly_detected_flooding`: reference `flooded`, map `flooded`
  - `false_positives`: reference `non_flooded`, map `flooded`
  - `missed_flooding`: reference `flooded`, map `non_flooded`
  - `correctly_non_flooded`: reference `non_flooded`, map `non_flooded`
  - `uncertain_cases`: reference `uncertain` (8 points), whatever the map says
- `asset_type`: `road`, `cropland`, `settlement_edge`, `mixed`.
- `confidence`: `high`, `medium`, `uncertain`.

## Interpretation rule

An asset inside the flood footprint is **potentially exposed**. This does not mean confirmed
damage, road closure or people present. Road totals are **indicative** because current OSM
geometry postdates May 2020.
