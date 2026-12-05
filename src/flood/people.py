"""Potentially exposed population and buildings (bonus layer, does NOT change the flood mask).

Inputs (downloaded on first run, cached under data/extra/, git-ignored):
  * JRC GHSL GHS-POP R2023A, epoch 2020, 3 arcsec (~100 m) WGS84 tile R5_C25
    (modelled residential population, census-disaggregated). (c) European Union (JRC), CC BY 4.0.
  * JRC GHSL GHS-BUILT-S R2023A, epoch 2020, same tile: built-up surface (m2 per cell), cross-check.
  * WorldPop 2020 constrained (BSGM) population for Uzbekistan, 100 m, cross-check. CC BY 4.0.
    It covers Uzbekistan only, so the small Kazakh part of the AOI has no WorldPop value.
  * Microsoft Global ML Building Footprints (dataset-links.csv -> zoom-9 quadkeys over the AOI,
    all countries, gzipped GeoJSON lines). ODbL. Imagery of varying dates, partly after 2020.
    They turned out to contain no buildings inside the AOI (coverage gap), so the module falls back
    to OpenStreetMap building polygons from the Overpass API (ODbL, current extract).
  * outputs/flood_mask.tif (headline) and outputs/flood_confidence.tif
    (0 none, 1 possible, 2 likely, 3 high): conservative = 3, headline = 2+3, liberal = 1+2+3.

Population rasters are moved onto the 10 m pack grid (EPSG:32642) mass-conservingly:
counts -> density (persons / m2, using the exact ellipsoidal area of each 3" cell) ->
nearest-neighbour onto the 10 m grid (each 10 m pixel takes the density of the source cell
containing its centre) -> x 100 m2. The AOI total is compared with the sum of source cells
whose centre lies inside the AOI (should agree within ~1 %).

Everything inside the flood is POTENTIALLY EXPOSED, not affected or damaged. Radar
under-detects water in settlements (double bounce off walls), so the counts are likely
lower bounds.

Outputs:
  outputs/people_buildings_exposure.csv  (metric,value,unit,notes)
  outputs/exposed_buildings.gpkg         (EPSG:32642, buildings touching the liberal extent)
  outputs/exposed_settlements.csv        (top 10 clusters of exposed buildings, lat/lon EPSG:4326)
  notebooks/figures/08_people_buildings.png

Run:  python -m src.flood.people
"""
from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from pyproj import Geod
from rasterio.features import shapes
from rasterio.transform import rowcol
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import from_bounds
from scipy import ndimage
from shapely.geometry import shape

from src.common import paths as P
from src.flood import io

EXTRA_DIR = P.ROOT / "data" / "extra"
GHSL_DIR = EXTRA_DIR / "ghsl"
BLD_DIR = EXTRA_DIR / "buildings"
FIG_DIR = P.ROOT / "notebooks" / "figures"

GHSL_FTP = "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL"
GHSL_TILE = "R5_C25"  # 10 x 10 deg tile 40-50N, 60-70E (WGS84 3 arcsec tiling)
GHS_POP_NAME = f"GHS_POP_E2020_GLOBE_R2023A_4326_3ss_V1_0_{GHSL_TILE}"
GHS_POP_URL = (
    f"{GHSL_FTP}/GHS_POP_GLOBE_R2023A/GHS_POP_E2020_GLOBE_R2023A_4326_3ss/V1-0/tiles/{GHS_POP_NAME}.zip"
)
GHS_BUILT_NAME = f"GHS_BUILT_S_E2020_GLOBE_R2023A_4326_3ss_V1_0_{GHSL_TILE}"
GHS_BUILT_URL = (
    f"{GHSL_FTP}/GHS_BUILT_S_GLOBE_R2023A/GHS_BUILT_S_E2020_GLOBE_R2023A_4326_3ss/V1-0/tiles/{GHS_BUILT_NAME}.zip"
)
WORLDPOP_URL = (
    "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/UZB/uzb_ppp_2020_constrained.tif"
)
WORLDPOP_PATH = EXTRA_DIR / "worldpop" / "uzb_ppp_2020_constrained.tif"
MS_LINKS_URL = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"
MS_ZOOM = 9
MIN_MS_BUILDINGS = 100
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

OUT_CSV = P.OUTPUT_DIR / "people_buildings_exposure.csv"
OUT_BUILDINGS = P.OUTPUT_DIR / "exposed_buildings.gpkg"
OUT_SETTLEMENTS = P.OUTPUT_DIR / "exposed_settlements.csv"
OUT_FIG = FIG_DIR / "08_people_buildings.png"
CONFIDENCE_TIF = P.OUTPUT_DIR / "flood_confidence.tif"

EXTENTS = {"conservative": 3, "headline": 2, "liberal": 1}  # confidence class >= value
EDGE_DIST_M = 100.0
CLUSTER_LINK_M = 150.0  # buildings closer than this (centroid to centroid) join one settlement cluster

CAVEAT_POP = (
    "GHSL GHS-POP R2023A epoch 2020 is modelled (census-disaggregated) residential population at 3 arcsec "
    "(~100 m), regridded mass-conservingly to 10 m; small-area counts are rough. Potentially exposed, not affected. "
    "Radar under-detects flooding in settlements (double bounce), so this is likely a lower bound."
)
CAVEAT_BLD = {
    "microsoft": "Microsoft Global ML Building Footprints (ODbL), imagery of varying dates incl. after 2020: "
                 f"indicative. Source: {MS_LINKS_URL}.",
    "osm": "OpenStreetMap building polygons (c) OpenStreetMap contributors, ODbL, via Overpass API, current "
           "extract (postdates 2020, mapping completeness unknown): indicative. Used because Microsoft ML "
           "footprints have no coverage over the AOI (0 buildings in zoom-9 quadkeys 123100001/123100003).",
}
CAVEAT_BLD_COMMON = (" Potentially exposed, not damaged; likely a lower bound (radar under-detects water among "
                     "buildings, and unmapped buildings are missing).")


# ----------------------------------------------------------------------------- downloads
def _fetch(url: str, dest: Path, label: str, timeout: int = 120) -> Path | None:
    """Download url to dest (cached). Tries urllib twice, then curl. Never raises."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    err = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "flood-analysis-prototype"})
            with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
                expected = int(r.headers.get("Content-Length") or 0)
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            if expected and tmp.stat().st_size != expected:
                raise OSError(f"incomplete download ({tmp.stat().st_size} of {expected} bytes)")
            tmp.replace(dest)
            return dest
        except Exception as exc:
            err = exc
            tmp.unlink(missing_ok=True)
    curl = shutil.which("curl")
    if curl:
        try:
            subprocess.run([curl, "-sSfL", "-m", "900", "-A", "flood-analysis-prototype", "-o", str(tmp), url],
                           check=True, capture_output=True, timeout=960)
            if tmp.exists() and tmp.stat().st_size > 0:
                tmp.replace(dest)
                return dest
        except Exception as exc:
            err = exc
        tmp.unlink(missing_ok=True)
    print(f"[people] {label} download failed ({err!r}); that part is skipped.")
    return None


def _ghsl_tif(url: str, name: str, label: str) -> Path | None:
    tif = GHSL_DIR / f"{name}.tif"
    if tif.exists():
        return tif
    z = _fetch(url, GHSL_DIR / f"{name}.zip", label)
    if z is None:
        return None
    try:
        with zipfile.ZipFile(z) as zf:
            member = next(m for m in zf.namelist() if m.lower().endswith(".tif"))
            with zf.open(member) as src, open(tif, "wb") as dst:
                dst.write(src.read())
        return tif
    except Exception as exc:
        print(f"[people] could not unpack {z.name} ({exc}); {label} skipped.")
        tif.unlink(missing_ok=True)
        return None


def _quadkey(lon: float, lat: float, z: int) -> str:
    n = 2**z
    x = int((lon + 180.0) / 360.0 * n)
    s = np.sin(np.radians(lat))
    y = int((0.5 - np.log((1 + s) / (1 - s)) / (4 * np.pi)) * n)
    qk = ""
    for i in range(z, 0, -1):
        mask = 1 << (i - 1)
        qk += str((1 if x & mask else 0) + (2 if y & mask else 0))
    return qk


def _aoi_quadkeys(bounds4326, z: int = MS_ZOOM) -> set[str]:
    w, s, e, n = bounds4326
    keys = set()
    for lon in np.linspace(w, e, 25):
        for lat in np.linspace(s, n, 25):
            keys.add(_quadkey(lon, lat, z))
    return keys


def _ms_buildings(aoi_ll: gpd.GeoDataFrame) -> gpd.GeoDataFrame | None:
    """Microsoft Global ML Building Footprints inside the AOI bbox (EPSG:4326), or None."""
    links_path = _fetch(MS_LINKS_URL, BLD_DIR / "dataset-links.csv", "Microsoft building index")
    if links_path is None:
        return None
    keys = _aoi_quadkeys(aoi_ll.total_bounds)
    links = pd.read_csv(links_path, dtype={"QuadKey": str})
    sel = links[links.QuadKey.isin(keys)]
    print(f"[people] Microsoft: AOI quadkeys (z{MS_ZOOM}) {sorted(keys)} -> {len(sel)} file(s) "
          f"({', '.join(sorted(set(sel.Location)))})")
    w, s, e, n = aoi_ll.total_bounds
    geoms = []
    for _, row in sel.iterrows():
        f = _fetch(row.Url, BLD_DIR / f"{row.Location}_{row.QuadKey}_{Path(row.Url).name}",
                   f"buildings {row.Location} {row.QuadKey}")
        if f is None:
            continue
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            for line in fh:
                g = shape(json.loads(line)["geometry"])
                x0, y0, x1, y1 = g.bounds
                if not (x1 < w or x0 > e or y1 < s or y0 > n):
                    geoms.append(g)
    return gpd.GeoDataFrame(geometry=geoms, crs=P.CRS_LATLON) if geoms else None


def _osm_buildings(aoi_ll: gpd.GeoDataFrame) -> gpd.GeoDataFrame | None:
    """OpenStreetMap building polygons in the AOI bbox via the Overpass API (cached JSON)."""
    from shapely.geometry import Polygon
    from shapely.ops import polygonize, unary_union

    w, s, e, n = aoi_ll.total_bounds
    q = (f"[out:json][timeout:180];(way[\"building\"]({s:.4f},{w:.4f},{n:.4f},{e:.4f});"
         f"relation[\"building\"]({s:.4f},{w:.4f},{n:.4f},{e:.4f}););out geom;")
    url = OVERPASS_URL + "?data=" + urllib.parse.quote(q)
    f = _fetch(url, BLD_DIR / "osm_buildings_overpass.json", "OSM buildings (Overpass)", timeout=240)
    if f is None:
        return None
    data = json.loads(f.read_text(encoding="utf-8"))
    geoms, osm_ids = [], []
    for el in data.get("elements", []):
        try:
            if el["type"] == "way" and len(el.get("geometry", [])) >= 4:
                g = Polygon([(p["lon"], p["lat"]) for p in el["geometry"]])
            elif el["type"] == "relation":
                lines = [[(p["lon"], p["lat"]) for p in m["geometry"]] for m in el.get("members", [])
                         if m.get("role") == "outer" and m.get("geometry")]
                g = unary_union(list(polygonize(lines)))
            else:
                continue
            if not g.is_valid:
                g = g.buffer(0)
            if not g.is_empty:
                geoms.append(g)
                osm_ids.append(f"{el['type']}/{el['id']}")
        except Exception:
            continue
    return gpd.GeoDataFrame({"osm_id": osm_ids}, geometry=geoms, crs=P.CRS_LATLON) if geoms else None


def load_buildings() -> tuple[gpd.GeoDataFrame | None, str]:
    """Building footprints inside the AOI, EPSG:32642, and a label naming their source.

    Microsoft ML footprints first (as requested). Their coverage over the Sardoba plain turned out
    to be essentially empty (zoom-9 quadkey 123100001 holds ~120 buildings, all west of the AOI), so
    if fewer than MIN_MS_BUILDINGS fall inside the AOI we fall back to OpenStreetMap buildings.
    """
    cache = BLD_DIR / "buildings_aoi_32642.gpkg"
    if cache.exists():
        b = gpd.read_file(cache)
        return b, str(b["source"].iloc[0]) if len(b) else "none"
    aoi = io.aoi_gdf()
    aoi_ll = aoi.to_crs(P.CRS_LATLON)
    aoi_geom = aoi.union_all()
    b, src = None, "none"
    ms = _ms_buildings(aoi_ll)
    if ms is not None:
        ms = ms.to_crs(P.CRS)
        ms = ms[ms.intersects(aoi_geom)]
    n_ms = 0 if ms is None else len(ms)
    print(f"[people] Microsoft footprints inside the AOI: {n_ms}")
    if n_ms >= MIN_MS_BUILDINGS:
        b, src = ms, "microsoft"
    else:
        print("[people] Microsoft ML footprints have (almost) no coverage here; using OpenStreetMap buildings.")
        osm = _osm_buildings(aoi_ll)
        if osm is not None:
            osm = osm.to_crs(P.CRS)
            b, src = osm[osm.intersects(aoi_geom)], "osm"
    if b is None or b.empty:
        return None, "none"
    b = b.reset_index(drop=True)
    b.insert(0, "building_id", np.arange(1, len(b) + 1, dtype="int64"))
    b["area_m2"] = b.geometry.area.round(1)
    b["source"] = src
    b["n_microsoft_in_aoi"] = n_ms
    b.to_file(cache, driver="GPKG")
    return b, src


# ----------------------------------------------------------------------------- population
def _count_raster_on_grid(path: Path, aoi_ll: gpd.GeoDataFrame) -> tuple[np.ndarray, float] | None:
    """Count raster (persons or m2 per cell, WGS84) -> 10 m pack grid, mass-conserving.

    Returns (counts per 10 m pixel, source total of cells whose centre is inside the AOI).
    """
    prof = io.grid_profile()
    w, s, e, n = aoi_ll.total_bounds
    pad = 0.02
    geod = Geod(ellps="WGS84")
    with rasterio.open(path) as src:
        if src.crs is None or not src.crs.is_geographic:
            raise ValueError(f"{path.name}: expected a geographic (EPSG:4326) raster, got {src.crs}")
        win = from_bounds(w - pad, s - pad, e + pad, n + pad, src.transform).round_offsets().round_lengths()
        a = src.read(1, window=win).astype("float64")
        tr = src.window_transform(win)
        nd = src.nodata
    if nd is not None:
        a[a == nd] = 0.0
    a[~np.isfinite(a) | (a < 0)] = 0.0
    if a.size == 0 or a.sum() == 0:
        return None
    # exact ellipsoidal area per row of cells
    dx, dy = tr.a, -tr.e
    lats_top = tr.f - dy * np.arange(a.shape[0])
    x0 = tr.c
    areas = np.array([
        abs(geod.polygon_area_perimeter([x0, x0 + dx, x0 + dx, x0], [lt, lt, lt - dy, lt - dy])[0])
        for lt in lats_top
    ])
    density = (a / areas[:, None]).astype("float32")
    dens10 = np.zeros((prof["height"], prof["width"]), dtype="float32")
    reproject(
        source=density, destination=dens10,
        src_transform=tr, src_crs="EPSG:4326",
        dst_transform=prof["transform"], dst_crs=P.CRS,
        resampling=Resampling.nearest, src_nodata=None, dst_nodata=0,
    )
    counts10 = dens10 * float(abs(prof["transform"].a * prof["transform"].e))
    # Source total over the AOI (cells whose centre is inside the AOI polygon).
    from rasterio.features import geometry_mask

    inside = ~geometry_mask(aoi_ll.geometry, a.shape, tr)
    return counts10, float(a[inside].sum())


# ----------------------------------------------------------------------------- helpers
def _polygons(mask: np.ndarray) -> gpd.GeoDataFrame:
    prof = io.grid_profile()
    geoms = [shape(g) for g, v in shapes(mask.astype("uint8"), mask=mask, transform=prof["transform"]) if v == 1]
    return gpd.GeoDataFrame(geometry=geoms, crs=P.CRS)


def _cluster(points: gpd.GeoSeries, link_m: float) -> np.ndarray:
    """Single-linkage clusters: buffer each point by link/2, union, label by the merged polygon."""
    if len(points) == 0:
        return np.array([], dtype=int)
    u = points.buffer(link_m / 2.0, 8).union_all()
    parts = list(u.geoms) if hasattr(u, "geoms") else [u]
    merged = gpd.GeoDataFrame(geometry=parts, crs=points.crs)
    j = gpd.sjoin(gpd.GeoDataFrame(geometry=points.values, crs=points.crs), merged, predicate="within", how="left")
    j = j[~j.index.duplicated()]
    return j["index_right"].to_numpy()


# ----------------------------------------------------------------------------- main
def run(params: dict | None = None, make_figures: bool = True) -> dict:
    t0 = time.time()
    rows: list[dict] = []

    def add(metric, value, unit, notes=""):
        rows.append({"metric": metric, "value": value, "unit": unit, "notes": notes})

    flood, valid = io.read_flood_mask()
    aoi = io.aoi_mask() & valid
    conf, _ = io.read_uint8(CONFIDENCE_TIF)
    conf = np.where(aoi, conf, 0)
    ext = {k: (conf >= v) & aoi for k, v in EXTENTS.items()}
    ext["headline"] = flood & aoi  # identical to conf >= 2 by construction; use the hand-off file
    dist_m = ndimage.distance_transform_edt(~ext["headline"]) * 10.0
    near_edge = (dist_m > 0) & (dist_m <= EDGE_DIST_M) & aoi  # dry ring within 100 m of the flood
    within_100 = ext["headline"] | near_edge
    aoi_ll = io.aoi_gdf().to_crs(P.CRS_LATLON)
    for k, m in ext.items():
        add(f"flood_area_{k}", round(m.sum() * io.PIXEL_AREA_HA, 1), "ha",
            f"confidence class >= {EXTENTS[k]} (outputs/flood_confidence.tif)")
    result: dict = {}

    # --- population (GHSL, then WorldPop cross-check)
    pop10 = None
    sources = [
        ("ghsl", lambda: _ghsl_tif(GHS_POP_URL, GHS_POP_NAME, "GHSL GHS-POP 2020"),
         f"JRC GHSL GHS-POP R2023A E2020 3ss tile {GHSL_TILE} ({GHS_POP_URL}); (c) European Union, CC BY 4.0. "),
        ("worldpop", lambda: _fetch(WORLDPOP_URL, WORLDPOP_PATH, "WorldPop 2020 constrained"),
         f"WorldPop 2020 constrained (BSGM) Uzbekistan 100 m ({WORLDPOP_URL}); CC BY 4.0; Uzbek part of AOI only. "),
    ]
    for key, getter, src_note in sources:
        try:
            path = getter()
            res = _count_raster_on_grid(path, aoi_ll) if path is not None else None
        except Exception as exc:
            print(f"[people] {key} population failed ({exc}); skipped.")
            res = None
        if res is None:
            continue
        c10, src_total = res
        tot10 = float(c10[aoi].sum())
        diff = 100.0 * (tot10 - src_total) / src_total if src_total else float("nan")
        note = src_note + (CAVEAT_POP if key == "ghsl" else "Cross-check of GHSL; same caveats.")
        add(f"population_aoi_total_{key}", round(tot10), "persons",
            f"10 m regridded total; source cells with centre in AOI = {src_total:,.0f} ({diff:+.2f} %). " + note)
        for k in ("conservative", "headline", "liberal"):
            add(f"population_exposed_{k}_{key}", round(float(c10[ext[k]].sum())), "persons",
                f"inside {k} flood extent. " + note)
        add(f"population_within_{EDGE_DIST_M:g}m_of_headline_flood_{key}", round(float(c10[within_100].sum())),
            "persons", f"headline flood plus dry ring within {EDGE_DIST_M:g} m of its edge. " + note)
        add(f"population_dry_ring_{EDGE_DIST_M:g}m_{key}", round(float(c10[near_edge].sum())), "persons",
            f"outside the headline flood but within {EDGE_DIST_M:g} m of it. " + note)
        result[f"pop_{key}"] = {k: float(c10[m].sum()) for k, m in ext.items()} | {
            "aoi": tot10, "src_aoi": src_total, "within_100m": float(c10[within_100].sum())}
        if key == "ghsl":
            pop10 = c10

    # --- GHS-BUILT-S 2020 cross-check (m2 built-up surface)
    try:
        bpath = _ghsl_tif(GHS_BUILT_URL, GHS_BUILT_NAME, "GHSL GHS-BUILT-S 2020")
        bres = _count_raster_on_grid(bpath, aoi_ll) if bpath is not None else None
    except Exception as exc:
        print(f"[people] GHS-BUILT-S failed ({exc}); skipped.")
        bres = None
    if bres is not None:
        b10, bsrc = bres
        bnote = (f"JRC GHSL GHS-BUILT-S R2023A E2020 3ss tile {GHSL_TILE} ({GHS_BUILT_URL}); (c) European Union, "
                 "CC BY 4.0; modelled built-up surface, cross-check of building footprints.")
        add("builtup_surface_aoi_total_ghsl", round(float(b10[aoi].sum()) / 1e4, 1), "ha",
            f"source cells with centre in AOI = {bsrc / 1e4:,.1f} ha. " + bnote)
        for k in ("conservative", "headline", "liberal"):
            add(f"builtup_surface_exposed_{k}_ghsl", round(float(b10[ext[k]].sum()) / 1e4, 2), "ha",
                f"inside {k} flood extent. " + bnote)

    # --- buildings
    bld, bsrc_label = None, "none"
    try:
        bld, bsrc_label = load_buildings()
    except Exception as exc:
        print(f"[people] building footprints failed ({exc}); skipped.")
    settlements = pd.DataFrame()
    if bld is not None and len(bld):
        prof = io.grid_profile()
        cen = bld.geometry.centroid
        r, c = rowcol(prof["transform"], cen.x.to_numpy(), cen.y.to_numpy())
        r = np.clip(np.asarray(r), 0, prof["height"] - 1)
        c = np.clip(np.asarray(c), 0, prof["width"] - 1)
        bld["confidence_class"] = conf[r, c].astype("int16")
        # footprint intersects the extent (exact, against the polygonised pixels)
        for k in ("conservative", "headline", "liberal"):
            polys = _polygons(ext[k])
            hit = gpd.sjoin(bld[["geometry"]], polys, predicate="intersects", how="inner").index.unique()
            bld[f"in_{k}"] = bld.index.isin(hit).astype("uint8")
        bld["max_confidence_class"] = np.select(
            [bld.in_conservative == 1, bld.in_headline == 1, bld.in_liberal == 1], [3, 2, 1], 0).astype("int16")
        bld_note = CAVEAT_BLD.get(bsrc_label, bsrc_label) + CAVEAT_BLD_COMMON
        result["building_source"] = bsrc_label
        add("buildings_aoi_total", len(bld), "buildings", bld_note)
        add("building_footprint_area_aoi_total", round(bld.area_m2.sum() / 1e4, 2), "ha", bld_note)
        for k in ("conservative", "headline", "liberal"):
            m = bld[f"in_{k}"] == 1
            ccount = int((bld.confidence_class >= EXTENTS[k]).sum())
            add(f"buildings_exposed_{k}", int(m.sum()), "buildings",
                f"footprint intersects the {k} flood; centroid inside: {ccount}. " + bld_note)
            add(f"building_footprint_area_exposed_{k}", round(bld.loc[m, "area_m2"].sum() / 1e4, 3), "ha",
                f"total footprint area of buildings touching the {k} flood. " + bld_note)
        bufd = dist_m[r, c]
        add(f"buildings_within_{EDGE_DIST_M:g}m_of_headline_flood", int(((bufd <= EDGE_DIST_M) | (bld.in_headline == 1)).sum()),
            "buildings", f"centroid within {EDGE_DIST_M:g} m of the headline flood or footprint touching it. " + bld_note)

        out = bld[bld.in_liberal == 1][["building_id", "area_m2", "confidence_class", "max_confidence_class",
                                         "in_conservative", "in_headline", "in_liberal", "geometry"]]
        OUT_BUILDINGS.parent.mkdir(parents=True, exist_ok=True)
        out.to_file(OUT_BUILDINGS, driver="GPKG", layer="exposed_buildings")

        # settlement clusters of headline-exposed buildings
        ex = bld[bld.in_headline == 1].copy()
        if len(ex):
            ex["cluster"] = _cluster(ex.geometry.centroid, CLUSTER_LINK_M)
            recs = []
            for cid, g in ex.groupby("cluster"):
                hull = g.geometry.centroid.union_all().convex_hull.buffer(CLUSTER_LINK_M / 2.0)
                cpt = g.geometry.centroid.union_all().centroid
                pop_est = pop_area = np.nan
                if pop10 is not None:
                    from rasterio.features import geometry_mask

                    inside = ~geometry_mask([hull], pop10.shape, prof["transform"])
                    pop_est = round(float(pop10[inside & ext["headline"]].sum()))
                    pop_area = round(float(pop10[inside].sum()))
                recs.append({"cx": cpt.x, "cy": cpt.y, "buildings_exposed": len(g),
                             "buildings_in_cluster_area": int(bld.intersects(hull).sum()),
                             "footprint_m2": round(g.area_m2.sum()),
                             "buildings_high_confidence": int((g.max_confidence_class >= 3).sum()),
                             "population_exposed_est": pop_est,
                             "population_cluster_area_est": pop_area,
                             "nearest_flood_confidence": int(g.max_confidence_class.max())})
            settlements = pd.DataFrame(recs).sort_values(["buildings_exposed", "footprint_m2"], ascending=False)
            settlements = settlements.head(10).reset_index(drop=True)
            ll = gpd.GeoSeries(gpd.points_from_xy(settlements.cx, settlements.cy), crs=P.CRS).to_crs(P.CRS_LATLON)
            settlements.insert(0, "cluster_id", np.arange(1, len(settlements) + 1))
            settlements.insert(1, "lat", ll.y.round(5).to_numpy())
            settlements.insert(2, "lon", ll.x.round(5).to_numpy())
            settlements["x_utm42n"] = settlements.cx.round(1)
            settlements["y_utm42n"] = settlements.cy.round(1)
            settlements = settlements.drop(columns=["cx", "cy"])
            settlements.to_csv(OUT_SETTLEMENTS, index=False)
            add("settlement_clusters_exposed", int(ex.cluster.nunique()), "clusters",
                f"headline-exposed buildings linked within {CLUSTER_LINK_M:g} m; top 10 in exposed_settlements.csv")
        result["buildings"] = bld
    else:
        print("[people] building part skipped (no footprints).")

    df = pd.DataFrame(rows)
    df.to_csv(OUT_CSV, index=False)
    result["summary"] = df
    result["settlements"] = settlements
    if make_figures:
        try:
            result["figure"] = _plot(conf, aoi, bld, result, OUT_FIG)
        except Exception as exc:
            print(f"[people] figure failed ({exc}).")
    result["runtime_s"] = round(time.time() - t0, 1)
    return result


def _plot(conf, aoi, bld, result, out: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    prof = io.grid_profile()
    t = prof["transform"]
    extent = (t.c, t.c + t.a * prof["width"], t.f + t.e * prof["height"], t.f)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig = plt.figure(figsize=(13, 8.5))
    ax = fig.add_axes([0.02, 0.05, 0.64, 0.9])
    bg = np.where(aoi, conf, np.nan).astype("float32")
    bg[bg == 0] = np.nan
    flood_cols = ["#c6dbef", "#6baed6", "#2171b5"]
    ax.imshow(np.where(aoi, 0.0, np.nan), extent=extent, cmap=ListedColormap(["#f3f1ea"]))
    ax.imshow(bg, extent=extent, cmap=ListedColormap(flood_cols), vmin=0.5, vmax=3.5, interpolation="nearest")
    io.aoi_gdf().boundary.plot(ax=ax, color="#555", lw=0.8)
    bcols = {0: "#9e9e9e", 1: "#fdae61", 2: "#f46d43", 3: "#a50026"}
    handles = [Patch(color=c, label=f"Flood: {n}") for c, n in zip(flood_cols, ["possible", "likely", "high"])]
    if bld is not None and len(bld):
        cen = bld.geometry.centroid
        dry = bld.max_confidence_class == 0
        ax.scatter(cen.x[dry], cen.y[dry], s=0.3, c=bcols[0], lw=0, alpha=0.6, rasterized=True)
        for k in (1, 2, 3):
            m = bld.max_confidence_class == k
            ax.scatter(cen.x[m], cen.y[m], s=10 + 6 * k, c=bcols[k], edgecolors="black", linewidths=0.4, zorder=5)
        handles += [Patch(color=bcols[0], label="Building, not in flood")]
        handles += [Patch(color=bcols[k], label=f"Building touching {n} flood ({int((bld.max_confidence_class == k).sum()):,})")
                    for k, n in ((1, "possible"), (2, "likely"), (3, "high-confidence"))]
    ax.legend(handles=handles, loc="lower left", fontsize=8, framealpha=0.9)
    src_name = {"microsoft": "Microsoft ML building footprints", "osm": "OpenStreetMap buildings"}.get(
        result.get("building_source"), "Building footprints")
    ax.set_title("Buildings potentially exposed to the 5 May 2020 flood (Sentinel-1)\n"
                 f"{src_name} (ODbL) over the flood-confidence map; EPSG:32642", fontsize=10)
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_xlim(extent[0], extent[1]); ax.set_ylim(extent[2], extent[3])

    bx = fig.add_axes([0.72, 0.55, 0.26, 0.33])
    names = ["conservative", "headline", "liberal"]
    pg = result.get("pop_ghsl")
    pw = result.get("pop_worldpop")
    xs = np.arange(3)
    if pg:
        v = [pg[n] for n in names]
        bars = bx.bar(xs - 0.2 if pw else xs, v, 0.4 if pw else 0.6, color="#2171b5", label="GHSL GHS-POP 2020")
        bx.bar_label(bars, labels=[f"{x:,.0f}" for x in v], fontsize=8)
    if pw:
        v = [pw[n] for n in names]
        bars = bx.bar(xs + 0.2, v, 0.4, color="#9ecae1", label="WorldPop 2020 (UZ part)")
        bx.bar_label(bars, labels=[f"{x:,.0f}" for x in v], fontsize=8)
    bx.set_xticks(xs, ["Conservative\n(high)", "Headline\n(likely+high)", "Liberal\n(+possible)"], fontsize=8)
    bx.set_ylabel("Persons (modelled)")
    bx.set_title("Population potentially exposed, by flood extent", fontsize=9)
    bx.spines[["top", "right"]].set_visible(False)
    bx.legend(fontsize=7, frameon=False, loc="upper left")
    fig.text(0.72, 0.08,
             "Potentially exposed, not affected or damaged.\n"
             "Radar under-detects water in settlements\n(double bounce), so counts are likely lower bounds.\n"
             "GHSL population is modelled at ~100 m: rough.\n"
             "Building footprints postdate 2020 and are\nincompletely mapped: indicative.\n\n"
             "GHSL (c) European Union (JRC), CC BY 4.0\n"
             "Buildings: (c) OpenStreetMap contributors, ODbL\n(Microsoft ML footprints: no coverage here)\n"
             "WorldPop CC BY 4.0", fontsize=8, va="bottom")
    fig.savefig(out, dpi=130)
    plt.close(fig)
    return out


if __name__ == "__main__":
    res = run()
    pd.set_option("display.width", 200)
    pd.set_option("display.max_colwidth", 70)
    print(res["summary"][["metric", "value", "unit"]].to_string(index=False))
    if len(res.get("settlements", [])):
        print(res["settlements"].to_string(index=False))
    print("runtime_s", res["runtime_s"], "| figure:", res.get("figure"))
