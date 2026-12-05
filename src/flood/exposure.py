"""Exposure of cropland and roads to the likely new flooding (plan tasks A6 + A7).

Reads only outputs/flood_mask.tif (the hand-off file) plus data pack inputs, and writes
in EPSG:32642 (see docs/CONTRACT.md):
  - new_flood_extent.gpkg       one polygon per connected flood patch (patch_id, area_ha)
  - exposed_cropland.tif        1 = cropland_mask_2020 == 1 inside the flood, 0 other, 255 NoData
  - exposed_roads.gpkg          OSM roads clipped to the flood polygons (not whole segments)
  - exposed_roads_by_class.csv  highway,is_drivable,exposed_km for every OSM highway class

Assets inside the flood footprint are *potentially exposed* only. Road totals are
*indicative* because current OSM geometry postdates May 2020.

Run:  python -m src.flood.exposure
"""
from __future__ import annotations

import time

import geopandas as gpd
import numpy as np
import pandas as pd
from rasterio.features import shapes
from scipy import ndimage
from shapely.geometry import shape

from src.common import paths as P
from src.flood import io

EIGHT = np.ones((3, 3), dtype=bool)


def flood_polygons(flood: np.ndarray) -> gpd.GeoDataFrame:
    """One (multi)polygon per 8-connected flood patch, ranked by area (patch_id 1 = largest)."""
    labels, n = ndimage.label(flood, structure=EIGHT)
    if n == 0:
        return gpd.GeoDataFrame({"patch_id": [], "area_ha": []}, geometry=[], crs=P.CRS)

    transform = io.grid_profile()["transform"]
    recs = [
        (int(v), shape(geom))
        for geom, v in shapes(labels.astype("int32"), mask=flood, connectivity=8, transform=transform)
    ]
    gdf = gpd.GeoDataFrame(recs, columns=["label", "geometry"], crs=P.CRS)
    gdf["geometry"] = gdf.geometry.make_valid()
    gdf = gdf.dissolve(by="label").reset_index()

    # Area from pixel counts so the polygon total equals the raster total exactly.
    counts = np.bincount(labels.ravel(), minlength=n + 1)
    gdf["area_ha"] = np.round(counts[gdf["label"].to_numpy()] * io.PIXEL_AREA_HA, 2)
    gdf = gdf.sort_values("area_ha", ascending=False, ignore_index=True)
    gdf["patch_id"] = np.arange(1, len(gdf) + 1)
    return gdf[["patch_id", "area_ha", "geometry"]]


def exposed_cropland(flood: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Boolean grid of cropland pixels (WorldCover 2020 class 40) inside the flood."""
    crop, _ = io.read_uint8(P.CROPLAND)
    return flood & (crop == 1) & valid


def clip_roads(roads: gpd.GeoDataFrame, polys: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Intersect road geometry with the flood extent; keep only the clipped parts."""
    cols = [c for c in ["osm_id", "highway", "name", "ref", "surface", "is_drivable"] if c in roads]
    if polys.empty:
        return gpd.GeoDataFrame(columns=cols + ["exposed_km"], geometry=[], crs=P.CRS)

    # Prefilter by spatial index, then clip each candidate road against the flood union.
    hit = roads.sindex.query(polys.geometry, predicate="intersects")[1]
    cand = roads.iloc[np.unique(hit)].copy()
    flood_union = polys.union_all()
    cand["geometry"] = cand.geometry.intersection(flood_union)

    out = cand[cols + ["geometry"]].explode(index_parts=False, ignore_index=True)
    out = out[out.geom_type.isin(["LineString", "MultiLineString"]) & ~out.is_empty]
    out = out[out.length > 0].copy()
    out["is_drivable"] = out["is_drivable"].astype(bool)
    out["exposed_km"] = out.length / 1000.0
    return gpd.GeoDataFrame(out.reset_index(drop=True), geometry="geometry", crs=P.CRS)


def roads_by_class(roads: gpd.GeoDataFrame, exposed: gpd.GeoDataFrame) -> pd.DataFrame:
    """Exposed km per OSM highway class, including classes with zero exposure."""
    classes = roads.groupby("highway", as_index=False)["is_drivable"].first()
    classes["is_drivable"] = classes["is_drivable"].astype(bool)
    km = exposed.groupby("highway")["exposed_km"].sum()
    classes["exposed_km"] = classes["highway"].map(km).fillna(0.0).round(3)
    return classes.sort_values(["exposed_km", "highway"], ascending=[False, True], ignore_index=True)


def run(params: dict | None = None) -> dict:
    """Write the four exposure outputs and return the headline numbers."""
    t0 = time.perf_counter()
    flood, valid = io.read_flood_mask()

    polys = flood_polygons(flood)
    P.OUT_FLOOD_EXTENT.unlink(missing_ok=True)
    polys.to_file(P.OUT_FLOOD_EXTENT, layer="new_flood_extent", driver="GPKG")

    crop = exposed_cropland(flood, valid)
    io.write_mask(P.OUT_EXPOSED_CROPLAND, crop, valid)

    roads = gpd.read_file(P.ROADS).to_crs(P.CRS)
    roads["is_drivable"] = roads["is_drivable"].astype(bool)
    exposed = clip_roads(roads, polys)
    P.OUT_EXPOSED_ROADS.unlink(missing_ok=True)
    exposed.to_file(P.OUT_EXPOSED_ROADS, layer="exposed_roads", driver="GPKG")

    by_class = roads_by_class(roads, exposed)
    by_class.to_csv(P.OUT_ROADS_BY_CLASS, index=False)

    return {
        "likely_newly_flooded_area_ha": round(float(flood.sum() * io.PIXEL_AREA_HA), 2),
        "potentially_exposed_cropland_ha": round(float(crop.sum() * io.PIXEL_AREA_HA), 2),
        "potentially_exposed_drivable_roads_km": round(
            float(exposed.loc[exposed["is_drivable"], "exposed_km"].sum()), 3
        ),
        "potentially_exposed_all_roads_km": round(float(exposed["exposed_km"].sum()), 3),
        "n_patches": int(len(polys)),
        "runtime_s": round(time.perf_counter() - t0, 1),
    }


if __name__ == "__main__":
    print(run())
