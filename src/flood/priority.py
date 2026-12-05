"""Priority inspection locations (plan task A9).

Reads outputs/flood_mask.tif and the pack exposure layers and writes
outputs/priority_locations.csv and outputs/priority_locations.geojson with the
template columns (06_templates/priority_locations_template.csv), EPSG:4326.
No validation labels are used anywhere in this module.

Candidates (all computed on the 10 m pack grid, EPSG:32642)
-----------------------------------------------------------
a) road: every drivable OSM road (grouped by ref, else name, else osm_id) is
   sampled every 5 m; samples on flooded pixels give its flooded length and its
   contiguous flooded stretches. One point per road, at the midpoint of its
   longest flooded stretch. value = class_weight x flooded km, with
   class_weight trunk 1.0, primary 0.9, secondary 0.8, tertiary 0.6,
   unclassified 0.25, residential / living_street 0.15 (_link = parent class),
   so a short flooded trunk/primary crossing outranks a long rural lane. The
   class is the highest class among the road's FLOODED samples.
b) cropland: connected (8-neighbour) blocks of flooded cropland
   (flood & cropland_mask == 1). Point = block pixel nearest its centroid.
   value = block area (ha).
c) settlement_edge: WorldCover class 50 built-up pixels within 100 m of a
   flooded pixel, clustered by merging pixels less than ~200 m apart.
   Point = cluster pixel nearest its centroid. value = built-up ha near water.
d) uncertain: marginal change next to a major road, i.e. pixels NOT in the
   flood mask within 50 m of a trunk/primary/secondary road with filtered
   -3 < dVV <= -2 dB and post VV < -14 dB, clustered (>= 10 px).
   value = cluster area (ha). Always confidence = uncertain.

Score and selection
-------------------
score = type_weight x sqrt(value / max value of that type), with type_weight
road 1.0, settlement_edge 0.9, cropland 0.8, uncertain 0.35. The square root
stops one giant block from flattening every other candidate of its type.
Candidates are taken in score order (ties broken by value) and accepted when
they are >= 500 m from every accepted location and their type has not hit its
cap (road 6, settlement_edge 4, cropland 4, uncertain 2); at most 14 locations.
If no uncertain zone made the list, the best spaced one is appended (rank 15),
so field teams always get at least one "check this" site.

asset_type: the candidate type, except 'mixed' when, within 300 m, flooded
drivable road (>= 0.3 km) and built-up near water (>= 1 ha) both occur, or all
three asset kinds are significant (cropland >= 5 ha flooded).

confidence: 'uncertain' for type d; otherwise 'high' when the flooded pixels
within 150 m have mean post VV < -18 dB and mean dVV < -5 dB, else 'medium'.

Run:  python -m src.flood.priority
"""
from __future__ import annotations

import math

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from rasterio.transform import rowcol, xy
from scipy import ndimage
from shapely.geometry import Point

from src.common import paths as P
from src.flood import detect, io

SOURCE_NOTE = "S1A 2020-04-23 vs 2020-05-05"
STEP_M = 5.0
PX = 10.0

CLASS_WEIGHT = {
    "trunk": 1.0, "primary": 0.9, "secondary": 0.8, "tertiary": 0.6,
    "unclassified": 0.25, "residential": 0.15, "living_street": 0.15,
}
MAJOR = {"trunk", "primary", "secondary"}
TYPE_WEIGHT = {"road": 1.0, "settlement_edge": 0.9, "cropland": 0.8, "uncertain": 0.35}
TYPE_CAP = {"road": 6, "settlement_edge": 4, "cropland": 4, "uncertain": 2}
MAX_LOCATIONS = 14
MIN_SPACING_M = 500.0
COLUMNS = ["location_id", "lat", "lon", "asset_type", "priority_rank",
           "priority_reason", "confidence", "notes"]


def _base_class(highway: str) -> str:
    return highway[:-5] if highway.endswith("_link") else highway


def _road_label(ref, name, highway, osm_id=None) -> str:
    parts = []
    if isinstance(ref, str) and ref:
        parts.append(ref)
    if isinstance(name, str) and name:
        parts.append(f"({name})" if parts else name)
    if parts:
        return f"{highway} road {' '.join(parts)}"
    return f"unnamed {highway} road" + (f" (OSM way {osm_id})" if osm_id is not None else "")


def _sample_roads(roads: gpd.GeoDataFrame, flood: np.ndarray, transform) -> pd.DataFrame:
    """Points every STEP_M along each road part, flagged flooded or not."""
    parts = roads.explode(index_parts=False).reset_index(drop=True)
    rows = []
    for i, geom in enumerate(parts.geometry):
        n = max(int(geom.length // STEP_M), 1)
        d = (np.arange(n) + 0.5) * (geom.length / n)
        pts = shapely.line_interpolate_point(geom, d)
        rows.append(pd.DataFrame({"part": i, "seq": np.arange(n),
                                  "x": shapely.get_x(pts), "y": shapely.get_y(pts),
                                  "step": geom.length / n}))
    s = pd.concat(rows, ignore_index=True)
    r, c = rowcol(transform, s.x.values, s.y.values)
    r, c = np.asarray(r), np.asarray(c)
    inside = (r >= 0) & (r < flood.shape[0]) & (c >= 0) & (c < flood.shape[1])
    s["row"], s["col"] = np.clip(r, 0, flood.shape[0] - 1), np.clip(c, 0, flood.shape[1] - 1)
    s["flooded"] = inside & flood[s.row, s.col]
    attrs = parts[["osm_id", "highway", "name", "ref", "is_drivable"]]
    return s.join(attrs, on="part")


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """(start, end_exclusive) of contiguous True runs."""
    d = np.diff(np.concatenate([[0], flags.astype(int), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def _site_stats(r, c, flood, d_vv, post_vv, radius_px=15):
    r0, r1 = max(r - radius_px, 0), min(r + radius_px + 1, flood.shape[0])
    c0, c1 = max(c - radius_px, 0), min(c + radius_px + 1, flood.shape[1])
    f = flood[r0:r1, c0:c1]
    if not f.any():
        return np.nan, np.nan, 0.0
    return (float(np.nanmean(d_vv[r0:r1, c0:c1][f])), float(np.nanmean(post_vv[r0:r1, c0:c1][f])),
            float(f.sum() * io.PIXEL_AREA_HA))


def _snap_to_centroid(rr: np.ndarray, cc: np.ndarray) -> tuple[int, int]:
    i = np.argmin((rr - rr.mean()) ** 2 + (cc - cc.mean()) ** 2)
    return int(rr[i]), int(cc[i])


def _road_candidates(samples: pd.DataFrame) -> list[dict]:
    drv = samples[samples.is_drivable.astype(bool) & samples.highway.map(_base_class).isin(CLASS_WEIGHT)]
    drv = drv.assign(base=drv.highway.map(_base_class))
    drv["key"] = np.where(drv.ref.fillna("") != "", drv.ref.fillna(""),
                          np.where(drv.name.fillna("") != "", drv.name.fillna(""), "osm " + drv.osm_id.astype(str)))
    out = []
    for key, g in drv.groupby("key"):
        fl_km = float((g.flooded * g.step).sum() / 1000)
        if fl_km < 0.05:
            continue
        best = None  # longest flooded run over all parts of this road
        for _, pg in g.sort_values("seq").groupby("part"):
            flags = pg.flooded.values
            for a, b in _runs(flags):
                length = float(pg.step.iloc[a:b].sum())
                if best is None or length > best[0]:
                    best = (length, pg.iloc[a:b])
        run_len, run = best
        mid = run.iloc[len(run) // 2]
        fl = g[g.flooded]
        top = max(fl.base.unique(), key=lambda h: CLASS_WEIGHT[h])
        names = fl[fl.base == top]
        out.append({
            "type": "road", "row": int(mid.row), "col": int(mid.col),
            "value": CLASS_WEIGHT[top] * fl_km,
            "road_class": top, "flooded_km": fl_km, "run_km": run_len / 1000,
            "label": _road_label(names.ref.dropna().iloc[0] if names.ref.notna().any() else None,
                                 names.name.dropna().iloc[0] if names.name.notna().any() else None, top,
                                 names.osm_id.iloc[0]),
        })
    return out


def _cropland_candidates(flood, cropland, n=20) -> list[dict]:
    lab, _ = ndimage.label(flood & cropland, structure=np.ones((3, 3)))
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    out = []
    objs = ndimage.find_objects(lab)
    for idx in np.argsort(sizes)[::-1][:n]:
        if sizes[idx] < 50:  # < 0.5 ha
            break
        sl = objs[idx - 1]
        rr, cc = np.nonzero(lab[sl] == idx)
        r, c = _snap_to_centroid(rr + sl[0].start, cc + sl[1].start)
        out.append({"type": "cropland", "row": r, "col": c, "value": sizes[idx] * io.PIXEL_AREA_HA})
    return out


def _settlement_candidates(flood, built, valid, n=20) -> list[dict]:
    dist_m = ndimage.distance_transform_edt(~flood) * PX
    near = built & valid & (dist_m <= 100)
    merged = ndimage.binary_dilation(near, iterations=10)
    lab, _ = ndimage.label(merged, structure=np.ones((3, 3)))
    lab = np.where(near, lab, 0)
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    inside = np.bincount(lab.ravel(), weights=(near & flood).ravel(), minlength=len(sizes))
    out = []
    objs = ndimage.find_objects(lab)
    for idx in np.argsort(sizes)[::-1][:n]:
        if sizes[idx] < 20:  # < 0.2 ha of built-up near water
            break
        sl = objs[idx - 1]
        rr, cc = np.nonzero(lab[sl] == idx)
        r, c = _snap_to_centroid(rr + sl[0].start, cc + sl[1].start)
        out.append({"type": "settlement_edge", "row": r, "col": c,
                    "value": sizes[idx] * io.PIXEL_AREA_HA,
                    "built_in_flood_ha": float(inside[idx] * io.PIXEL_AREA_HA)})
    return out


def _uncertain_candidates(flood, valid, d_vv, post_vv, roads, transform, n=5) -> list[dict]:
    major = roads[roads.is_drivable.astype(bool) & roads.highway.map(_base_class).isin(MAJOR)]
    from rasterio.features import rasterize
    near_road = rasterize(((g.buffer(50), 1) for g in major.geometry), out_shape=flood.shape,
                          transform=transform, fill=0, dtype="uint8").astype(bool)
    with np.errstate(invalid="ignore"):
        marginal = valid & ~flood & near_road & (d_vv > -3) & (d_vv <= -2) & (post_vv < -14)
    lab, _ = ndimage.label(marginal, structure=np.ones((3, 3)))
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    out = []
    objs = ndimage.find_objects(lab)
    for idx in np.argsort(sizes)[::-1][:n]:
        if sizes[idx] < 10:
            break
        sl = objs[idx - 1]
        rr, cc = np.nonzero(lab[sl] == idx)
        rr, cc = rr + sl[0].start, cc + sl[1].start
        r, c = _snap_to_centroid(rr, cc)
        out.append({"type": "uncertain", "row": r, "col": c, "value": sizes[idx] * io.PIXEL_AREA_HA,
                    "dvv": float(np.nanmean(d_vv[rr, cc])), "post": float(np.nanmean(post_vv[rr, cc]))})
    return out


def _nearest_road(x, y, roads: gpd.GeoDataFrame) -> tuple[str, float]:
    drv = roads[roads.is_drivable.astype(bool)]
    p = Point(x, y)
    i = drv.sindex.nearest(p, return_all=False)[1][0]
    row = drv.iloc[i]
    return (_road_label(row.ref, row["name"], _base_class(row.highway), row.osm_id),
            float(row.geometry.distance(p)))


def _neighbourhood(x, y, samples, flood, cropland, built_near, transform, radius_m=300.0):
    """Flooded drivable road km, flooded cropland ha, built-up near water ha within radius."""
    s = samples[samples.flooded & samples.is_drivable.astype(bool)]
    sel = (s.x - x) ** 2 + (s.y - y) ** 2 <= radius_m ** 2
    road_km = float(s.step[sel].sum() / 1000)
    r, c = rowcol(transform, x, y)
    rad = int(radius_m / PX)
    r0, r1, c0, c1 = max(r - rad, 0), r + rad + 1, max(c - rad, 0), c + rad + 1
    yy, xx = np.ogrid[r0 - r:min(r1, flood.shape[0]) - r, c0 - c:min(c1, flood.shape[1]) - c]
    disk = yy ** 2 + xx ** 2 <= rad ** 2
    crop_ha = float((flood & cropland)[r0:r1, c0:c1][disk].sum() * io.PIXEL_AREA_HA)
    built_ha = float(built_near[r0:r1, c0:c1][disk].sum() * io.PIXEL_AREA_HA)
    return road_km, crop_ha, built_ha


def _reason(c: dict, nb: tuple[float, float, float], near_road: tuple[str, float]) -> str:
    road_km, crop_ha, built_ha = nb
    t = c["type"]
    if t == "road":
        drv = "drivable"
        return (f"Flooded {c['flooded_km']:.2f} km of {c['label']} ({drv}); longest continuous flooded "
                f"stretch {c['run_km']:.2f} km, centred here")
    if t == "cropland":
        return (f"Large contiguous flooded cropland block of {c['value']:.1f} ha "
                f"(WorldCover 2020 class 40); nearest drivable road: {near_road[0]} at {near_road[1]:.0f} m")
    if t == "settlement_edge":
        return (f"Settlement at the flood margin: {c['value']:.1f} ha of built-up area (WorldCover class 50) "
                f"within 100 m of mapped flooding, {c['built_in_flood_ha']:.1f} ha of it inside the flood")
    return (f"High-impact uncertain zone: {c['value']:.1f} ha of marginal backscatter drop "
            f"(-3 to -2 dB, below the flood threshold) beside {near_road[0]}; check if the road was wet or flooded")


def run(params: dict | None = None, sar: dict | None = None) -> dict:
    params = params or io.load_params()
    flood, valid = io.read_flood_mask()
    transform = io.grid_profile()["transform"]
    sar = sar if sar is not None else detect.load_sar(params)
    perm_water = io.read_uint8(P.PERMANENT_WATER)[0] == 1
    d_vv = sar["post_vv"] - sar["pre_vv"]
    post_vv = sar["post_vv"]

    wc, _ = io.read_uint8(P.WORLDCOVER)
    crop_raw, _ = io.read_uint8(P.CROPLAND)
    cropland = (crop_raw == 1) & valid
    built = (wc == 50) & valid
    built_near = built & (ndimage.distance_transform_edt(~flood) * PX <= 100)

    roads = gpd.read_file(P.ROADS).to_crs(P.CRS)
    samples = _sample_roads(roads, flood, transform)

    cands = (_road_candidates(samples) + _cropland_candidates(flood, cropland)
             + _settlement_candidates(flood, built, valid)
             + _uncertain_candidates(flood, valid & ~perm_water, d_vv, post_vv, roads, transform))
    vmax = {t: max([c["value"] for c in cands if c["type"] == t] or [1]) for t in TYPE_WEIGHT}
    for c in cands:
        c["score"] = TYPE_WEIGHT[c["type"]] * math.sqrt(c["value"] / vmax[c["type"]])
        c["x"], c["y"] = xy(transform, c["row"], c["col"])
    cands.sort(key=lambda c: (-c["score"], -c["value"]))

    chosen, counts = [], {t: 0 for t in TYPE_CAP}
    for c in cands:
        if len(chosen) >= MAX_LOCATIONS:
            break
        if counts[c["type"]] >= TYPE_CAP[c["type"]]:
            continue
        if any(math.hypot(c["x"] - o["x"], c["y"] - o["y"]) < MIN_SPACING_M for o in chosen):
            continue
        chosen.append(c)
        counts[c["type"]] += 1
    if counts["uncertain"] == 0:
        for c in cands:
            if c["type"] == "uncertain" and all(
                    math.hypot(c["x"] - o["x"], c["y"] - o["y"]) >= MIN_SPACING_M for o in chosen):
                chosen.append(c)
                break

    to_ll = Transformer.from_crs(P.CRS, P.CRS_LATLON, always_xy=True)
    records = []
    for rank, c in enumerate(chosen, start=1):
        nb = _neighbourhood(c["x"], c["y"], samples, flood, cropland, built_near, transform)
        near = _nearest_road(c["x"], c["y"], roads)
        road_sig, crop_sig, built_sig = nb[0] >= 0.3, nb[1] >= 5, nb[2] >= 1
        asset = c["type"]
        if asset != "uncertain" and ((road_sig and built_sig) or (road_sig and crop_sig and built_sig)):
            asset = "mixed"
        if c["type"] == "uncertain":
            dvv, post, fl_ha = c["dvv"], c["post"], 0.0
            conf, asset = "uncertain", "road"
        else:
            dvv, post, fl_ha = _site_stats(c["row"], c["col"], flood, d_vv, post_vv)
            conf = "high" if (post < -18 and dvv < -5) else "medium"
        lon, lat = to_ll.transform(c["x"], c["y"])
        evidence = (f"{SOURCE_NOTE}; Lee 5x5 filtered mean dVV {dvv:+.1f} dB, post VV {post:.1f} dB "
                    f"({'marginal pixels' if c['type'] == 'uncertain' else f'{fl_ha:.1f} ha flooded within 150 m'}); "
                    f"within 300 m: {nb[0]:.2f} km flooded drivable road, {nb[1]:.1f} ha flooded cropland, "
                    f"{nb[2]:.1f} ha built-up near water; nearest drivable road {near[0]} ({near[1]:.0f} m)")
        if c["type"] in ("road", "uncertain"):
            evidence += "; OSM roads postdate 2020 (indicative)"
        records.append({
            "location_id": f"FL-{rank:03d}", "lat": round(lat, 6), "lon": round(lon, 6),
            "asset_type": asset, "priority_rank": rank,
            "priority_reason": _reason(c, nb, near), "confidence": conf, "notes": evidence,
        })

    df = pd.DataFrame.from_records(records, columns=COLUMNS)
    P.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(P.OUT_PRIORITY, index=False, encoding="utf-8")
    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.lon, df.lat), crs=P.CRS_LATLON)
    geojson = P.OUT_PRIORITY.with_suffix(".geojson")
    if geojson.exists():
        geojson.unlink()
    gdf.to_file(geojson, driver="GeoJSON")
    print(f"priority_locations: {len(df)} locations written "
          f"({df.asset_type.value_counts().to_dict()}, confidence {df.confidence.value_counts().to_dict()})")
    return {"priority_locations": len(df)}


if __name__ == "__main__":
    run()
