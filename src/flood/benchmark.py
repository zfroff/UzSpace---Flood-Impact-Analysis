"""Benchmark against an official, published flood map: Copernicus EMS Global Flood Monitoring.

REPORT ONLY. Nothing here feeds back into the flood mask or its thresholds (thresholds are
tuned only on the 10 dev points).

Which external map, and why (search done Dec 2026, see docs/METHODS.md):
  * No UNOSAT / UNITAR product, Copernicus EMS Rapid Mapping activation (EMSR436 = 22 Apr 2020,
    EMSR437 = 10 May 2020, neither in Central Asia), Sentinel Asia or International Charter
    activation, HDX or ReliefWeb vector exists for the Sardoba breach.
  * CSSTEAP (UN-affiliated) published only a non-georeferenced PDF (MODIS / Landsat-8 8 May
    water-spread picture), which cannot be compared pixel by pixel.
  * The Copernicus Emergency Management Service Global Flood Monitoring (GFM) product
    reprocessed the whole Sentinel-1 archive (2015-) and publishes per-scene flood extents as
    open COGs through the EODC STAC (collection "GFM"). Its 2020-05-05T01:29:56Z item is the
    SAME Sentinel-1A pass as our post-event image, so this is an independent ALGORITHM
    benchmark (ensemble of the DLR, LIST and TU Wien algorithms, with its own time-series
    reference and its own masks), not independent imagery. No time gap between the two maps.

Layers (Equi7Grid AS 20 m, EPSG:27703, tile E021N042T3; uint8, 255 = no data):
  ensemble_flood_extent  1 flood, 0 no flood (reference water already removed by GFM)
  exclusion_mask         1 = GFM does not map floods here (no sensitivity: urban/dense
                         vegetation, water look-alikes, topography, radar shadow)
  reference_water_mask   0 no water, 1 permanent, 2 seasonal water (GFM's own, from S1 2017-2021)
  ensemble_likelihood    0-100
  dlr/tuw/list_flood_extent  the three member algorithms (interim outputs)

Steps:
  1. STAC search (stac.eodc.eu) for GFM items on 2020-05-05 that intersect the AOI; read each
     layer windowed to the AOI (+500 m) and save the native-CRS clips + item JSON in
     data/extra/benchmark/raw/ (git-ignored). Slices are mosaicked by filling no-data.
  2. Reproject onto the data pack grid (10 m, EPSG:32642) with nearest neighbour (each 20 m GFM
     cell becomes 2 x 2 of our cells; no new values are invented). Cached in data/extra/benchmark/.
  3. Clip to the AOI and to pixels valid in both maps. Report GFM flood on our
     permanent_water_mask == 1, then remove it (same rule as ours).
  4. Agreement: areas, intersection, IoU, % of GFM flood mapped by us, % of ours inside GFM;
     over the whole AOI, over the area where GFM can map floods (outside its exclusion mask and
     its reference water), the main north-east flood body (largest patch of our mask + 500 m)
     vs the rest, cropland vs not, per GFM member algorithm, and per class of
     outputs/flood_confidence.tif. A 20 m (one GFM cell) tolerance version is also given.
  5. Context: GFM flood on the pre-event pass 2020-04-23T01:29:55Z (same orbit/frame as our
     pre image) shows its background false-alarm / irrigation level before the breach.
  6. Extent scores: IoU, precision, recall and F1 against GFM for our three extents from
     outputs/flood_confidence.tif (conservative = class 3, headline = flood_mask == 1,
     liberal = classes 1-3). One row per extent (metric extent_vs_gfm, column extent).
  7. outputs/benchmark_comparison.csv and notebooks/figures/09_benchmark.png.

CSV layout: long format metric,extent,value,unit,notes,iou,precision,recall,f1. The extent
column and the four score columns are filled only on the extent_vs_gfm rows; every other
row is one metric as before.

Licence / attribution: GFM data are free and open (CEMS terms of service,
https://global-flood.emergency.copernicus.eu/terms-of-service/); the source must be acknowledged,
e.g. "Generated using Copernicus Emergency Management Service information 2020 (Global Flood
Monitoring, GFM)". Contains modified Copernicus Sentinel data 2020.

Run:  python -m src.flood.benchmark
"""
from __future__ import annotations

import geo_env  # noqa: F401  (must run before rasterio/geopandas/pyproj)

import json
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window, from_bounds
from scipy import ndimage

from src.common import paths as P
from src.flood import io

STAC_URL = "https://stac.eodc.eu/api/v1"
COLLECTION = "GFM"
AOI_BBOX_LL = (68.22, 40.35, 68.56, 40.62)  # lon/lat, only for the STAC search
POST_DATE = "2020-05-05"  # same S1A pass as our post image (01:29:56 UTC)
PRE_DATE = "2020-04-23"   # same S1A pass as our pre image (context only)
PASS_HOUR_UTC = 1         # descending morning pass; the ascending 13:xx UTC passes miss the AOI
LAYERS = ("ensemble_flood_extent", "exclusion_mask", "reference_water_mask",
          "ensemble_likelihood", "dlr_flood_extent", "tuw_flood_extent", "list_flood_extent")
PRE_LAYERS = ("ensemble_flood_extent",)
NODATA = 255
PAD_M = 500.0
TOL_M = 20.0               # one GFM cell
MAIN_ZONE_BUFFER_M = 500.0
EIGHT = np.ones((3, 3), dtype=bool)

BENCH_DIR = P.ROOT / "data" / "extra" / "benchmark"
RAW_DIR = BENCH_DIR / "raw"
OUT_CSV = P.OUTPUT_DIR / "benchmark_comparison.csv"
CONF_TIF = P.OUTPUT_DIR / "flood_confidence.tif"
FIG_PATH = P.ROOT / "notebooks" / "figures" / "09_benchmark.png"

SOURCE = "Copernicus Emergency Management Service - Global Flood Monitoring (GFM), ensemble flood extent"
LICENCE = ("Free and open, CEMS terms of service (https://global-flood.emergency.copernicus.eu/"
           "terms-of-service/); acknowledge: 'Generated using Copernicus Emergency Management "
           "Service information 2020 (GFM)'; contains modified Copernicus Sentinel data 2020")
CAVEATS = [
    "Same Sentinel-1A acquisition as our post image (2020-05-05 01:29:56 UTC): this benchmarks the "
    "algorithm, not the imagery. Both maps share S1 limits (water under canopy, double bounce, "
    "4 days after the breach).",
    "GFM is 20 m (Equi7Grid) and was reprojected to our 10 m grid with nearest neighbour; edges "
    "differ by up to one GFM cell, hence the 20 m tolerance metrics.",
    "GFM removes its own reference water (permanent + seasonal, from S1 2017-2021) and does not "
    "map floods inside its exclusion mask (urban, dense vegetation, water look-alikes, shadow); "
    "our map uses permanent_water_mask.tif only.",
    "GFM is an automated global product, not a validated local map: it is a second opinion, not "
    "ground truth.",
    "Report only: these numbers were not used to choose or adjust any threshold (dev points only).",
]


def _log(msg: str) -> None:
    print(f"[benchmark] {msg}")


def _grid_cache(date: str, layer: str) -> Path:
    return BENCH_DIR / f"gfm_{date.replace('-', '')}_{layer}_grid10m.tif"


def _meta_path() -> Path:
    return BENCH_DIR / "gfm_items.json"


# ----------------------------------------------------------------------------- download

def _find_items(date: str) -> list:
    import pystac_client

    client = pystac_client.Client.open(STAC_URL)
    items = list(client.search(collections=[COLLECTION], bbox=list(AOI_BBOX_LL),
                               datetime=f"{date}T00:00:00Z/{date}T23:59:59Z").items())
    items = [it for it in items if it.datetime.hour == PASS_HOUR_UTC]
    if not items:
        raise RuntimeError(f"no {COLLECTION} item for the {PASS_HOUR_UTC:02d}h UTC pass on {date}")
    return sorted(items, key=lambda it: it.datetime)


def _read_native(href: str) -> tuple[np.ndarray, dict]:
    """Windowed read of a COG around the AOI grid (+PAD_M), in its own CRS."""
    prof = io.grid_profile()
    gb = rasterio.transform.array_bounds(prof["height"], prof["width"], prof["transform"])
    with rasterio.open(href) as src:
        b = transform_bounds(P.CRS, src.crs, *gb, densify_pts=21)
        win = from_bounds(b[0] - PAD_M, b[1] - PAD_M, b[2] + PAD_M, b[3] + PAD_M, src.transform)
        win = win.round_offsets().round_lengths().intersection(Window(0, 0, src.width, src.height))
        data = src.read(1, window=win)
        meta = src.profile.copy()
        meta.update(height=data.shape[0], width=data.shape[1], transform=src.window_transform(win),
                    driver="GTiff", compress="deflate", tiled=False, count=1)
        for k in ("blockxsize", "blockysize", "interleave", "photometric"):
            meta.pop(k, None)
    return data, meta


def _to_grid(data: np.ndarray, meta: dict) -> np.ndarray:
    prof = io.grid_profile()
    dst = np.full((prof["height"], prof["width"]), NODATA, dtype="uint8")
    reproject(source=data, destination=dst, src_transform=meta["transform"], src_crs=meta["crs"],
              dst_transform=prof["transform"], dst_crs=P.CRS, src_nodata=NODATA,
              dst_nodata=NODATA, resampling=Resampling.nearest)
    return dst


def _write_grid(path: Path, arr: np.ndarray, tags: dict) -> None:
    prof = io.grid_profile()
    prof.update(count=1, dtype="uint8", nodata=NODATA, compress="lzw", predictor=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr, 1)
        dst.update_tags(**{k: str(v) for k, v in tags.items()})


def fetch(force: bool = False) -> dict | None:
    """GFM layers on our grid: {"post": {layer: arr}, "pre": {...}, "items": {...}} or None."""
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    meta = json.loads(_meta_path().read_text(encoding="utf-8")) if _meta_path().exists() else {}
    out: dict = {"items": {}}
    for key, date, layers in (("post", POST_DATE, LAYERS), ("pre", PRE_DATE, PRE_LAYERS)):
        if not force and all(_grid_cache(date, lay).exists() for lay in layers):
            out[key] = {lay: io.read_uint8(_grid_cache(date, lay))[0] for lay in layers}
            out["items"][key] = meta.get(key, {"date": date, "items": "cached"})
            _log(f"{key} {date}: loaded from cache {BENCH_DIR}")
            continue
        try:
            items = _find_items(date)
            RAW_DIR.mkdir(parents=True, exist_ok=True)
            grids: dict[str, np.ndarray] = {}
            used = []
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3",
                              GDAL_HTTP_RETRY_DELAY="2", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif"):
                for it in items:
                    first = it.assets[layers[0]].href
                    data, m = _read_native(first)
                    g = _to_grid(data, m)
                    aoi = io.aoi_mask()
                    if not (g[aoi] != NODATA).any():
                        _log(f"{key}: {it.id} has no data over the AOI, skipped")
                        continue
                    if layers[0] in grids:
                        hole = grids[layers[0]] == NODATA
                        if not (hole & (g != NODATA) & aoi).any():
                            continue
                    _log(f"{key} {date}: using {it.id}")
                    (RAW_DIR / f"{it.id}.json").write_text(json.dumps(it.to_dict(), indent=1),
                                                           encoding="utf-8")
                    for lay in layers:
                        data, m = (data, m) if lay == layers[0] else _read_native(it.assets[lay].href)
                        with rasterio.open(RAW_DIR / f"{it.id}__{lay}.tif", "w", **m) as dst:
                            dst.write(data, 1)
                        g = _to_grid(data, m)
                        if lay not in grids:
                            grids[lay] = g
                        else:
                            fill = grids[lay] == NODATA
                            grids[lay][fill] = g[fill]
                    used.append({"id": it.id, "datetime": str(it.datetime),
                                 "version": it.properties.get("processing:version"),
                                 "equi7_tile": it.properties.get("Equi7Tile"),
                                 "hrefs": {lay: it.assets[lay].href for lay in layers}})
            if not used:
                raise RuntimeError(f"no GFM item covers the AOI on {date}")
            for lay in layers:
                _write_grid(_grid_cache(date, lay), grids[lay],
                            {"source": SOURCE, "date": date,
                             "items": ",".join(u["id"] for u in used), "layer": lay,
                             "resampling": "nearest from Equi7 AS 20 m"})
            meta[key] = {"date": date, "items": used}
            out[key] = grids
            out["items"][key] = meta[key]
        except Exception as exc:  # offline, DNS, HTTP error ...
            print(f"[benchmark] Could not get GFM data for {date} ({type(exc).__name__}: {exc}). "
                  "Benchmark skipped (check the internet connection and rerun).")
            return None
    _meta_path().write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return out


# ----------------------------------------------------------------------------- analysis

def _agreement(ext: np.ndarray, ours: np.ndarray, region: np.ndarray) -> dict:
    e, o = ext & region, ours & region
    inter = int((e & o).sum())
    ne, no = int(e.sum()), int(o.sum())
    union = ne + no - inter
    ha = io.PIXEL_AREA_HA
    return {
        "ext_ha": ne * ha, "ours_ha": no * ha, "both_ha": inter * ha,
        "ours_only_ha": (no - inter) * ha, "ext_only_ha": (ne - inter) * ha,
        "iou": inter / union if union else np.nan,
        "ext_mapped_by_us": inter / ne if ne else np.nan,   # producer's-like
        "ours_inside_ext": inter / no if no else np.nan,    # user's-like
    }


EXTENT_COLS = ["metric", "extent", "value", "unit", "notes", "iou", "precision", "recall", "f1"]
EXTENT_NOTES = {
    "conservative": "flood_confidence.tif == 3 (high confidence only)",
    "headline": "flood_mask.tif == 1 (= flood_confidence.tif in 2, 3); the reported map",
    "liberal": "flood_confidence.tif in 1, 2, 3 (headline + possible)",
}


def extent_masks(conf: np.ndarray, flood: np.ndarray) -> dict:
    """Our three extents as boolean masks. Class coding from src/flood/confidence.py:
    0 not flooded, 1 possible, 2 likely, 3 high confidence, 255 outside AOI."""
    return {
        "conservative": conf == 3,
        "headline": flood.astype(bool),
        "liberal": np.isin(conf, (1, 2, 3)),
    }


def compare_extents(ext: np.ndarray, extents: dict, region: np.ndarray) -> list[dict]:
    """IoU, precision, recall, F1 of each of our extents against a reference flood mask `ext`
    (here GFM, permanent water removed), inside `region`. Precision = share of ours that the
    reference also maps; recall = share of the reference that we map. Report only."""
    ha = io.PIXEL_AREA_HA
    e = ext & region
    ne = int(e.sum())
    out = []
    for name, m in extents.items():
        o = m & region
        no, tp = int(o.sum()), int((o & e).sum())
        union = ne + no - tp
        prec = tp / no if no else np.nan
        rec = tp / ne if ne else np.nan
        out.append({
            "extent": name, "ours_ha": no * ha, "ext_ha": ne * ha, "both_ha": tp * ha,
            "iou": tp / union if union else np.nan, "precision": prec, "recall": rec,
            "f1": 2 * tp / (no + ne) if (no + ne) else np.nan,
        })
    return out


def _plot(agree: np.ndarray, bars: pd.DataFrame, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    t = io.grid_profile()["transform"]
    h, w = agree.shape
    ext = [t.c / 1000, (t.c + w * t.a) / 1000, (t.f + h * t.e) / 1000, t.f / 1000]

    fig, axes = plt.subplots(1, 2, figsize=(18, 7.6), gridspec_kw={"width_ratios": [1, 1.15]})
    ax = axes[0]
    # 0 outside, 1 neither, 2 both, 3 ours only, 4 GFM only, 5 GFM exclusion/ref water (no flood
    # in either), 6 permanent water (ours), 7 no GFM data
    cmap = ListedColormap(["#ffffff", "#f2efe6", "#1f5fbf", "#ff8c1a", "#d62fd6", "#cfcfcf",
                           "#4d4d4d", "#9e9e9e"])
    ax.imshow(agree, cmap=cmap, vmin=-0.5, vmax=7.5, extent=ext, interpolation="nearest")
    ax.legend(handles=[
        Patch(color="#1f5fbf", label="both (ours & GFM)"),
        Patch(color="#ff8c1a", label="ours only"),
        Patch(color="#d62fd6", label="GFM only"),
        Patch(color="#cfcfcf", label="GFM exclusion mask / GFM reference water"),
        Patch(color="#4d4d4d", label="permanent water (excluded from both)"),
        Patch(facecolor="#f2efe6", edgecolor="#999", label="no new flood in either"),
    ], loc="lower left", fontsize=8.5, framealpha=0.9)
    ax.set_title("Agreement: our S1 flood mask vs Copernicus EMS GFM\n"
                 "same Sentinel-1A pass, 5 May 2020 01:29 UTC", fontsize=11)
    ax.set_xlabel("Easting (km, EPSG:32642)")
    ax.set_ylabel("Northing (km)")
    ax.tick_params(labelsize=8)

    ax = axes[1]
    metrics = [("iou", "IoU"), ("ext_mapped_by_us", "GFM flood also mapped by us"),
               ("ours_inside_ext", "our flood inside GFM flood")]
    x = np.arange(len(bars))
    wdt = 0.26
    colors = ["#4c4c4c", "#d62fd6", "#ff8c1a"]
    for i, (k, lab) in enumerate(metrics):
        vals = bars[k].to_numpy() * 100
        r = ax.bar(x + (i - 1) * wdt, vals, wdt, label=lab, color=colors[i])
        ax.bar_label(r, fmt="%.0f", fontsize=8, padding=1)
    ax.set_xticks(x)
    ax.set_xticklabels(bars["label"], fontsize=8.5)
    ax.set_ylabel("%")
    ax.set_ylim(0, 122)
    ax.set_yticks(range(0, 101, 20))
    ax.legend(fontsize=8.5, loc="upper left", ncol=3)
    ax.grid(axis="y", alpha=0.3)
    ax.set_title("Agreement by region and GFM member algorithm\n"
                 "(report only, not used for tuning)", fontsize=11)
    fig.suptitle("Sardoba flood: benchmark against the Copernicus EMS Global Flood Monitoring "
                 "product (GFM v3.1, 20 m)", fontsize=13)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def run(params: dict | None = None, make_figure: bool = True) -> dict:
    t0 = time.time()
    data = fetch()
    if data is None:
        return {}
    post, pre = data["post"], data["pre"]
    ha = io.PIXEL_AREA_HA

    aoi = io.aoi_mask()
    flood, valid = io.read_flood_mask()
    perm = io.read_uint8(P.PERMANENT_WATER)[0] == 1
    crop = io.read_uint8(P.CROPLAND)[0] == 1

    ens = post["ensemble_flood_extent"]
    gvalid = ens != NODATA
    region = aoi & valid & gvalid
    ours = flood & region
    gfm_raw = (ens == 1) & region
    gfm = gfm_raw & ~perm
    excl = (post["exclusion_mask"] == 1) & region
    refw = np.isin(post["reference_water_mask"], (1, 2)) & region
    mappable = region & ~excl & ~refw & ~perm   # where GFM could call a new flood

    # main north-east flood body = largest connected patch of OUR mask (+ buffer), as in s2_crosscheck
    lab, n = ndimage.label(flood & aoi & valid, structure=EIGHT)
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    main = lab == int(sizes.argmax()) if n else np.zeros_like(flood)
    t = io.grid_profile()["transform"]
    px = abs(t.a)
    main_zone = ndimage.distance_transform_edt(~main) * px <= MAIN_ZONE_BUFFER_M
    rows_m, cols_m = np.nonzero(main)
    main_e = t.c + (cols_m.mean() + 0.5) * t.a if n else np.nan
    main_n = t.f + (rows_m.mean() + 0.5) * t.e if n else np.nan

    rows: list[dict] = []

    def add(metric, value, unit, note="", extent="", **scores):
        if isinstance(value, (float, np.floating)):
            value = round(float(value), 4 if unit in ("ratio",) else 2)
        row = {"metric": metric, "extent": extent, "value": value, "unit": unit, "notes": note}
        row.update({k: round(float(v), 4) for k, v in scores.items()})
        rows.append(row)

    # --- source description
    add("external_source", SOURCE, "text", "https://global-flood.emergency.copernicus.eu/ ; "
        "data via EODC STAC https://stac.eodc.eu/api/v1 collection GFM")
    for k, date in (("post", POST_DATE), ("pre", PRE_DATE)):
        it = data["items"][k].get("items")
        ids = ";".join(i["id"] for i in it) if isinstance(it, list) else str(it)
        ver = ";".join(sorted({str(i.get("version")) for i in it})) if isinstance(it, list) else ""
        add(f"external_{k}_items", ids, "id", f"GFM items used for {date} (processing version {ver})")
    add("external_sensor", "Sentinel-1A IW GRDH VV, 20 m Equi7Grid AS020M (EPSG:27703)", "text",
        "ensemble of DLR, LIST and TU Wien algorithms")
    add("external_image_datetime_utc", "2020-05-05T01:29:56Z", "datetime",
        "same S1A pass as our post image (S1A_IW_GRDH_1SDV_20200505T012956): date difference 0 days")
    add("ours_image_datetime_utc", "2020-05-05T01:29:56Z", "datetime",
        "our pre image 2020-04-23T01:29:55Z; breach 2020-05-01 (4 days before both maps)")
    add("external_licence", LICENCE, "text", "")
    add("external_resampling", "nearest, 20 m -> 10 m pack grid (EPSG:32642)", "text",
        "raw native-CRS clips in data/extra/benchmark/raw/")

    # --- coverage and masks
    aoi_px = int((aoi & valid).sum())
    add("aoi_valid_ha", aoi_px * ha, "ha", "AOI pixels with a valid value in outputs/flood_mask.tif")
    add("external_coverage_pct", 100 * region.sum() / aoi_px if aoi_px else np.nan, "%",
        "share of the AOI with GFM data on 5 May")
    add("ours_flood_total_ha", int((flood & aoi & valid).sum()) * ha, "ha",
        "outputs/flood_mask.tif == 1 in AOI")
    add("external_flood_raw_ha", gfm_raw.sum() * ha, "ha", "GFM ensemble flood == 1 in AOI")
    add("external_flood_on_permanent_water_ha", (gfm_raw & perm).sum() * ha, "ha",
        "GFM flood on permanent_water_mask == 1 (removed before comparison)")
    add("external_flood_on_permanent_water_pct",
        100 * (gfm_raw & perm).sum() / gfm_raw.sum() if gfm_raw.any() else np.nan, "%", "")
    add("external_flood_ha", gfm.sum() * ha, "ha", "GFM flood, permanent water removed (compared)")
    add("external_exclusion_mask_ha", excl.sum() * ha, "ha",
        "AOI area where GFM does not map floods (urban, dense vegetation, look-alikes, shadow)")
    add("external_reference_water_ha", refw.sum() * ha, "ha",
        "GFM reference water (permanent + seasonal) in AOI; GFM never calls it flood")
    add("ours_on_external_exclusion_ha", (ours & excl).sum() * ha, "ha",
        "our flood where GFM cannot map floods")
    add("ours_on_external_reference_water_ha", (ours & refw).sum() * ha, "ha",
        "our flood on GFM permanent/seasonal water (not on our permanent_water_mask)")

    # --- our three extents vs GFM (whole AOI, valid in both maps)
    extent_res = []
    if CONF_TIF.exists():
        conf_e, _ = io.read_uint8(CONF_TIF)
        extent_res = compare_extents(gfm, extent_masks(conf_e, flood), region)
        for r in extent_res:
            add("extent_vs_gfm", r["ours_ha"], "ha",
                f"{EXTENT_NOTES[r['extent']]}; value = our extent area; scores vs GFM "
                f"({r['ext_ha']:.2f} ha), precision = share of ours in GFM, recall = share of GFM in ours",
                extent=r["extent"], iou=r["iou"], precision=r["precision"], recall=r["recall"], f1=r["f1"])
        del conf_e
    else:
        _log("outputs/flood_confidence.tif missing: extent scores skipped")

    # --- agreement
    regions = {
        "all": region,
        "gfm_mappable": mappable,
        "main_body": region & main_zone,
        "rest": region & ~main_zone,
        "cropland": region & crop,
        "noncropland": region & ~crop,
    }
    notes = {
        "all": "AOI, valid in both maps",
        "gfm_mappable": "outside GFM exclusion mask, GFM reference water and permanent water",
        "main_body": f"largest patch of our mask + {MAIN_ZONE_BUFFER_M:g} m; centroid "
                     f"E {main_e:.0f} N {main_n:.0f} (north-east flood body)",
        "rest": "AOI outside the main-body zone",
        "cropland": "cropland_mask_2020 == 1",
        "noncropland": "cropland_mask_2020 != 1",
    }
    res = {}
    for name, reg in regions.items():
        r = _agreement(gfm, ours, reg)
        res[name] = r
        for k in ("ext_ha", "ours_ha", "both_ha", "ours_only_ha", "ext_only_ha"):
            add(f"{name}_{k}", r[k], "ha", notes[name] if k == "ext_ha" else "")
        add(f"{name}_iou", r["iou"], "ratio", "intersection / union")
        add(f"{name}_pct_external_mapped_by_us", 100 * r["ext_mapped_by_us"], "%",
            "share of GFM flood also in our mask")
        add(f"{name}_pct_ours_inside_external", 100 * r["ours_inside_ext"], "%",
            "share of our flood also in GFM flood")

    # 20 m tolerance (one GFM cell)
    d_ours = ndimage.distance_transform_edt(~ours) * px
    d_gfm = ndimage.distance_transform_edt(~gfm) * px
    if gfm.any():
        add("tol20m_pct_external_within_20m_of_ours", 100 * np.mean(d_ours[gfm] <= TOL_M), "%",
            "GFM flood pixels within 20 m of our flood")
    if ours.any():
        add("tol20m_pct_ours_within_20m_of_external", 100 * np.mean(d_gfm[ours] <= TOL_M), "%",
            "our flood pixels within 20 m of GFM flood")

    # GFM likelihood in each agreement class
    like = post["ensemble_likelihood"].astype("float32")
    like[post["ensemble_likelihood"] == NODATA] = np.nan
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for name, m in (("both", ours & gfm), ("ours_only", ours & ~gfm), ("external_only", gfm & ~ours)):
            if m.any():
                add(f"{name}_gfm_likelihood_median", np.nanmedian(like[m]), "0-100",
                    "GFM ensemble likelihood (flood probability)")

    # per GFM member algorithm
    alg_res = {}
    for alg in ("dlr", "tuw", "list"):
        a = post[f"{alg}_flood_extent"]
        m = (a == 1) & region & ~perm & (a != NODATA)
        r = _agreement(m, ours, region & (a != NODATA))
        alg_res[alg] = r
        add(f"member_{alg}_flood_ha", r["ext_ha"], "ha", f"GFM {alg.upper()} algorithm, permanent water removed")
        add(f"member_{alg}_iou", r["iou"], "ratio", "")
        add(f"member_{alg}_pct_mapped_by_us", 100 * r["ext_mapped_by_us"], "%", "")
        add(f"member_{alg}_pct_ours_inside", 100 * r["ours_inside_ext"], "%", "")

    # our confidence classes
    if CONF_TIF.exists():
        conf, _ = io.read_uint8(CONF_TIF)
        names = {1: "possible", 2: "likely", 3: "high_confidence"}
        for c, nm in names.items():
            m = (conf == c) & region
            if m.any():
                add(f"conf_{nm}_ha", m.sum() * ha, "ha", f"flood_confidence.tif == {c}")
                add(f"conf_{nm}_pct_inside_external", 100 * (m & gfm).sum() / m.sum(), "%",
                    "share of this class that GFM also maps as flood")
        if gfm.any():
            for lo, nm in ((3, "high"), (2, "likely_or_high"), (1, "possible_or_more")):
                add(f"conf_pct_external_captured_by_{nm}",
                    100 * (gfm & (conf >= lo) & (conf != NODATA)).sum() / gfm.sum(), "%",
                    f"share of GFM flood with our confidence class >= {lo}")

    # pre-event GFM (background level before the breach)
    pre_ens = pre["ensemble_flood_extent"]
    pre_flood = (pre_ens == 1) & aoi & (pre_ens != NODATA) & ~perm
    add("external_pre_event_flood_ha", pre_flood.sum() * ha, "ha",
        "GFM flood on 2020-04-23T01:29:55Z (before the breach): irrigation / false-alarm level")
    add("external_pre_and_post_flood_ha", (pre_flood & gfm).sum() * ha, "ha",
        "GFM flood on both dates (not new after the breach)")
    add("ours_on_external_pre_event_flood_ha", (pre_flood & ours).sum() * ha, "ha",
        "our new flood where GFM already saw flood on 23 Apr")

    for i, c in enumerate(CAVEATS, 1):
        add(f"caveat_{i}", "", "text", c)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows, columns=EXTENT_COLS)
    df.to_csv(OUT_CSV, index=False)

    fig = None
    if make_figure:
        agree = np.zeros(ours.shape, dtype="uint8")
        agree[aoi] = 7
        agree[aoi & valid & gvalid] = 1
        agree[(excl | refw) & ~ours] = 5
        agree[perm & region] = 6
        agree[ours & gfm] = 2
        agree[ours & ~gfm] = 3
        agree[gfm & ~ours] = 4
        labels = {"all": "Whole AOI", "gfm_mappable": "GFM-mappable\narea",
                  "main_body": f"Main NE body\n(+{MAIN_ZONE_BUFFER_M:g} m)", "rest": "Rest of AOI",
                  "cropland": "Cropland"}
        bar_rows = [{"label": labels[k], **res[k]} for k in labels]
        bar_rows += [{"label": f"GFM member\n{a.upper()}", **alg_res[a]} for a in ("dlr", "tuw", "list")]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            _plot(agree, pd.DataFrame(bar_rows), FIG_PATH)
        fig = FIG_PATH

    return {"csv": OUT_CSV, "figure": fig, "seconds": round(time.time() - t0, 1),
            "items": data["items"], "agreement": res, "members": alg_res, "extents": extent_res,
            "table": df}


if __name__ == "__main__":
    out = run()
    if out:
        tbl = out.pop("table")
        with pd.option_context("display.max_colwidth", 70, "display.width", 220):
            print(tbl[tbl.unit != "text"].drop(columns=["iou", "precision", "recall", "f1"])
                  .to_string(index=False))
            ext = pd.DataFrame(out["extents"])
            if not ext.empty:
                print("\nExtents vs GFM:")
                print(ext.round(4).to_string(index=False))
        print(f"\nCSV: {out['csv']}\nFigure: {out['figure']}\nRun time: {out['seconds']} s")
