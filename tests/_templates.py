"""Template headers copied verbatim from the data pack (06_templates/), which is not on CI.

Keep in sync with data/uzspace_ch1_sardoba_flood_pack/06_templates/*.csv;
tests/test_data_pack.py::test_hardcoded_templates_match_data_pack checks this when the pack is present.
"""

SUMMARY_TEMPLATE_CSV = """\
metric,value,unit,notes
likely_newly_flooded_area,,ha,Exclude permanent_water_mask == 1 and Sardoba Reservoir drawdown
potentially_exposed_cropland,,ha,Intersect flood mask with cropland_mask_2020.tif
potentially_exposed_drivable_roads,,km,osm_roads.gpkg where is_drivable == True (label indicative)
potentially_exposed_all_roads,,km,All highway classes in osm_roads.gpkg (label indicative)
diag_correctly_detected_flooding,,count,Reference=flooded / Map=flooded (from 36 validation points)
diag_false_positives,,count,Reference=non_flooded / Map=flooded
diag_missed_flooding,,count,Reference=flooded / Map=non_flooded
diag_correctly_non_flooded,,count,Reference=non_flooded / Map=non_flooded
diag_uncertain_cases,,count,Reference=uncertain or ambiguous
"""

SUMMARY_COLUMNS = ["metric", "value", "unit", "notes"]
SUMMARY_METRICS = [
    "likely_newly_flooded_area",
    "potentially_exposed_cropland",
    "potentially_exposed_drivable_roads",
    "potentially_exposed_all_roads",
    "diag_correctly_detected_flooding",
    "diag_false_positives",
    "diag_missed_flooding",
    "diag_correctly_non_flooded",
    "diag_uncertain_cases",
]
SUMMARY_UNITS = ["ha", "ha", "km", "km", "count", "count", "count", "count", "count"]

PRIORITY_COLUMNS = [
    "location_id", "lat", "lon", "asset_type", "priority_rank", "priority_reason", "confidence", "notes",
]
