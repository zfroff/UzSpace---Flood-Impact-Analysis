"""Area-wide Sentinel-2 MNDWI cross-check of the SAR flood mask (REPORT ONLY).

The 36 validation points cannot measure area-wide agreement, so this module compares
outputs/flood_mask.tif with an independent optical "new water" map from Sentinel-2 L2A
over every pixel that is cloud-free on both S2 dates. Nothing here feeds back into the
flood mask or its thresholds (thresholds are tuned only on the 10 dev points).

Steps:
  1. Find the S2 L2A items on Microsoft Planetary Computer for the dates used to label the
     validation points: 2020-04-19 (pre) and 2020-05-04 (post), MGRS tile 42TVK, orbit R034.
     If that tile/date is missing, any item on the date that covers the AOI is used.
  2. Read B03 (10 m), B11 (20 m) and SCL (20 m) windowed to the AOI and reproject them onto
     the data pack grid (10 m, EPSG:32642): bilinear for reflectance, nearest for SCL.
     The reprojected arrays are cached in data/extra/s2/ so reruns work offline.
  3. Reflectance = (DN - offset) / 10000, offset = 1000 only for processing baseline >= 04.00
     (2020 data are baseline 02.xx, so no offset).
  4. Clear = SCL in {4 vegetation, 5 bare, 6 water, 7 unclassified} on BOTH dates, inside the
     AOI and inside the SAR mask's valid area. Excluded: 0 nodata, 1 saturated, 2 dark/shadow,
     3 cloud shadow, 8/9 cloud, 10 cirrus, 11 snow.
  5. MNDWI = (B03 - B11) / (B03 + B11). S2 new water = post > t AND pre <= t AND
     permanent_water_mask != 1, for t in {0.0 (headline), 0.1, 0.2}. Patches < 20 px are
     removed (8-connectivity) as in the SAR mask; raw and cleaned are both reported.
  6. Agreement statistics over common clear pixels, overall and split by cropland /
     non-cropland and by the main SAR flood body (largest connected patch) / the rest.
  7. outputs/s2_crosscheck.csv and notebooks/figures/05_s2_crosscheck.png.

Run:  python -m src.flood.s2_crosscheck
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
from rasterio.windows import from_bounds
from scipy import ndimage

from src.common import paths as P
from src.flood import io

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-2-l2a"
TILE = "42TVK"
DATES = {"pre": "2020-04-19", "post": "2020-05-04"}
AOI_BBOX_LL = (68.22, 40.35, 68.56, 40.62)  # lon/lat, used only for the STAC search
BANDS = ("B03", "B11", "SCL")
CLEAR_SCL = (4, 5, 6, 7)
THRESHOLDS = (0.0, 0.1, 0.2)
HEADLINE_T = 0.0
MIN_PATCH_PX = 20
MAIN_ZONE_BUFFER_M = 500.0  # main-body zone = within this distance of the largest SAR patch

S2_DIR = P.ROOT / "data" / "extra" / "s2"
OUT_CSV = P.OUTPUT_DIR / "s2_crosscheck.csv"
FIG_DIR = P.ROOT / "notebooks" / "figures"
FIG_PATH = FIG_DIR / "05_s2_crosscheck.png"
EIGHT = np.ones((3, 3), dtype=bool)

CAVEATS = [
    "Timing: S2 post image is 2020-05-04 ~11:16 local (06:16 UTC); the S1 post pass is "
    "2020-05-05 ~06:30 local, ~19 h later. Water can drain from or spread into fields in between.",
    "MNDWI misses water under crop/tree canopy (where SAR double-bounce may also hide it) and "
    "can flag very wet bare soil as water.",
    "B11 is 20 m, so MNDWI is effectively 20 m: narrow channels and flood edges are smoothed.",
    "Same optical source (S2 L2A, 42TVK, 19 Apr vs 4 May) that was used to label the 36 "
    "validation points, so this is a consistency check, not independent ground truth.",
    "Report only: these numbers were not used to tune any threshold (dev points only).",
]


def _log(msg: str) -> None:
    print(f"[s2] {msg}")


def _cache_path(date: str, band: str) -> Path:
    return S2_DIR / f"s2_{date.replace('-', '')}_{band.lower()}_grid10m.tif"


def _meta_path() -> Path:
    return S2_DIR / "s2_items.json"


# ----------------------------------------------------------------------------- download

def _find_items(date: str) -> list:
    """Items on `date` that intersect the AOI: tile 42TVK first, then the others."""
    import planetary_computer
    import pystac_client

    client = pystac_client.Client.open(STAC_URL, modifier=planetary_computer.sign_inplace)
    search = client.search(
        collections=[COLLECTION], bbox=list(AOI_BBOX_LL),
        datetime=f"{date}T00:00:00Z/{date}T23:59:59Z",
    )
    items = list(search.items())
    if not items:
        raise RuntimeError(f"no {COLLECTION} item intersects the AOI on {date}")
    items.sort(key=lambda it: (it.properties.get("s2:mgrs_tile") != TILE,
                               it.properties.get("eo:cloud_cover", 100)))
    if items[0].properties.get("s2:mgrs_tile") != TILE:
        _log(f"tile {TILE} not found on {date}; using {[i.id for i in items]}")
    return items


def _read_on_grid(href: str, band: str) -> np.ndarray:
    """Windowed read of one COG band, reprojected onto the data pack grid."""
    prof = io.grid_profile()
    h, w, dst_t = prof["height"], prof["width"], prof["transform"]
    grid_bounds = rasterio.transform.array_bounds(h, w, dst_t)  # (west, south, east, north)
    is_scl = band == "SCL"
    with rasterio.open(href) as src:
        b = transform_bounds(P.CRS, src.crs, *grid_bounds, densify_pts=21)
        pad = 200.0
        win = from_bounds(b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad, src.transform)
        win = win.round_offsets().round_lengths().intersection(
            rasterio.windows.Window(0, 0, src.width, src.height))
        data = src.read(1, window=win)
        src_t = src.window_transform(win)
        src_crs = src.crs
    dst = np.zeros((h, w), dtype="uint8" if is_scl else "float32")
    if not is_scl:
        dst[:] = np.nan
    reproject(
        source=data, destination=dst, src_transform=src_t, src_crs=src_crs,
        dst_transform=dst_t, dst_crs=P.CRS, src_nodata=0,
        dst_nodata=0 if is_scl else np.nan,
        resampling=Resampling.nearest if is_scl else Resampling.bilinear,
    )
    return dst


def _write_cache(path: Path, arr: np.ndarray, tags: dict) -> None:
    prof = io.grid_profile().copy()
    is_scl = arr.dtype == np.uint8
    prof.update(count=1, compress="deflate", dtype=arr.dtype.name,
                nodata=0 if is_scl else np.nan, predictor=1 if is_scl else 3)
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr, 1)
        dst.update_tags(**{k: str(v) for k, v in tags.items()})


def fetch(force: bool = False) -> dict | None:
    """Download (or load from cache) B03/B11 reflectance and SCL for both dates.

    Returns {"pre": {"B03":..., "B11":..., "SCL":...}, "post": {...}, "items": {...}}
    or None if the data cannot be obtained (offline, service down).
    """
    S2_DIR.mkdir(parents=True, exist_ok=True)
    meta = {}
    if _meta_path().exists():
        meta = json.loads(_meta_path().read_text(encoding="utf-8"))
    out: dict = {"items": {}}
    for key, date in DATES.items():
        cached = all(_cache_path(date, b).exists() for b in BANDS)
        if cached and not force:
            out[key] = {}
            for b in BANDS:
                if b == "SCL":
                    out[key][b] = io.read_uint8(_cache_path(date, b))[0]
                else:
                    with rasterio.open(_cache_path(date, b)) as r:
                        out[key][b] = r.read(1)
            out["items"][key] = meta.get(key, {"date": date, "items": "cached"})
            _log(f"{key} {date}: loaded from cache {S2_DIR}")
            continue
        try:
            items = _find_items(date)
            bands = {b: None for b in BANDS}
            used = []
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                              GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="2",
                              CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif"):
                for it in items:
                    baseline = str(it.properties.get("s2:processing_baseline", "02.00"))
                    offset = 1000.0 if float(baseline) >= 4.0 else 0.0
                    new = {"SCL": _read_on_grid(it.assets["SCL"].href, "SCL")}
                    if bands["SCL"] is not None:  # extra item: only worth it if it fills gaps
                        hole = (bands["SCL"] == 0) & (new["SCL"] > 0)
                        gained = int((hole & io.aoi_mask()).sum())
                        _log(f"{key}: {it.id} would add {gained} AOI px")
                        if gained == 0:
                            continue
                    for b in ("B03", "B11"):
                        a = _read_on_grid(it.assets[b].href, b)
                        new[b] = np.where(np.isfinite(a), (a - offset) / 10000.0, np.nan
                                          ).astype("float32")
                    if bands["SCL"] is None:
                        bands.update(new)
                    else:
                        for b in BANDS:
                            bands[b][hole] = new[b][hole]
                    used.append({"id": it.id, "tile": it.properties.get("s2:mgrs_tile"),
                                 "datetime": it.properties.get("datetime"),
                                 "relative_orbit": it.properties.get("sat:relative_orbit"),
                                 "processing_baseline": baseline, "boa_offset": offset,
                                 "eo_cloud_cover": it.properties.get("eo:cloud_cover")})
                    _log(f"{key} {date}: using {it.id} (baseline {baseline}, offset {offset:g})")
                    aoi_missing = int(((bands["SCL"] == 0) & io.aoi_mask()).sum())
                    if aoi_missing == 0:
                        break
                    _log(f"{key}: {aoi_missing} AOI px still without data, trying next item")
            for b in BANDS:
                _write_cache(_cache_path(date, b), bands[b],
                             {"date": date, "items": ",".join(u["id"] for u in used),
                              "units": "class" if b == "SCL" else "reflectance (DN-offset)/10000"})
            meta[key] = {"date": date, "items": used}
            out[key] = bands
            out["items"][key] = meta[key]
        except Exception as exc:  # offline, DNS, HTTP error, signing failure ...
            print(f"[s2] Could not get Sentinel-2 data for {date} ({type(exc).__name__}: {exc}). "
                  "S2 cross-check skipped (check the internet connection and rerun).")
            return None
    _meta_path().write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return out


# ----------------------------------------------------------------------------- analysis

def mndwi(green: np.ndarray, swir: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore", divide="ignore"):
        m = (green - swir) / (green + swir)
    m[~np.isfinite(m)] = np.nan
    return m.astype("float32")


def remove_small(mask: np.ndarray, min_px: int = MIN_PATCH_PX) -> np.ndarray:
    lab, n = ndimage.label(mask, structure=EIGHT)
    if n == 0:
        return mask.copy()
    sizes = np.bincount(lab.ravel())
    keep = sizes >= min_px
    keep[0] = False
    return keep[lab]


def _agreement(s2: np.ndarray, sar: np.ndarray, region: np.ndarray) -> dict:
    s, a = s2 & region, sar & region
    inter = int((s & a).sum())
    ns, na = int(s.sum()), int(a.sum())
    union = ns + na - inter
    ha = io.PIXEL_AREA_HA
    return {
        "s2_ha": ns * ha, "sar_ha": na * ha, "both_ha": inter * ha,
        "sar_only_ha": (na - inter) * ha, "s2_only_ha": (ns - inter) * ha,
        "iou": inter / union if union else np.nan,
        "s2_detected_by_sar": inter / ns if ns else np.nan,     # producer's-like
        "sar_confirmed_by_s2": inter / na if na else np.nan,    # user's-like
    }


def _plot(m_post, flood, agree, aoi, bars: pd.DataFrame, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    prof = io.grid_profile()
    t = prof["transform"]
    h, w = flood.shape
    ext = [t.c / 1000, (t.c + w * t.a) / 1000, (t.f + h * t.e) / 1000, t.f / 1000]

    fig, axes = plt.subplots(1, 3, figsize=(20, 7), gridspec_kw={"width_ratios": [1, 1, 1.05]})
    ax = axes[0]
    show = np.where(aoi, m_post, np.nan)
    im = ax.imshow(show, cmap="RdBu", vmin=-0.6, vmax=0.6, extent=ext, interpolation="nearest")
    ax.set_facecolor("#d9d9d9")
    ax.contour(np.flipud(flood.astype("float32")), levels=[0.5], colors="#39d353",
               linewidths=0.6, extent=ext, origin="lower")
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02)
    cb.set_label("MNDWI (S2 L2A, 4 May 2020)")
    ax.set_title("S2 post-event MNDWI (blue = water)\ngreen outline = SAR flood mask (5 May)",
                 fontsize=11)

    ax = axes[1]
    # 0 outside AOI, 1 clear no-water, 2 both, 3 SAR only, 4 S2 only, 5 cloud/no S2
    cmap = ListedColormap(["#ffffff", "#f2efe6", "#1f5fbf", "#ff8c1a", "#d62fd6", "#9e9e9e"])
    ax.imshow(agree, cmap=cmap, vmin=-0.5, vmax=5.5, extent=ext, interpolation="nearest")
    ax.legend(handles=[
        Patch(color="#1f5fbf", label="both (SAR & S2)"),
        Patch(color="#ff8c1a", label="SAR only"),
        Patch(color="#d62fd6", label="S2 only"),
        Patch(color="#9e9e9e", label="cloud / shadow / no S2 (excluded)"),
        Patch(facecolor="#f2efe6", edgecolor="#999", label="clear, no new water"),
    ], loc="lower left", fontsize=8.5, framealpha=0.9)
    ax.set_title(f"Agreement: SAR flood vs S2 new water\n(MNDWI > {HEADLINE_T:g}, "
                 f"patches >= {MIN_PATCH_PX} px)", fontsize=11)
    for a in axes[:2]:
        a.set_xlabel("Easting (km, EPSG:32642)")
        a.set_ylabel("Northing (km)")
        a.tick_params(labelsize=8)

    ax = axes[2]
    metrics = [("iou", "IoU"), ("s2_detected_by_sar", "S2 new water\nalso mapped by SAR"),
               ("sar_confirmed_by_s2", "SAR flood\nconfirmed by S2")]
    x = np.arange(len(bars))
    wdt = 0.26
    colors = ["#4c4c4c", "#1f5fbf", "#ff8c1a"]
    for i, (k, lab) in enumerate(metrics):
        vals = bars[k].to_numpy() * 100
        r = ax.bar(x + (i - 1) * wdt, vals, wdt, label=lab.replace("\n", " "), color=colors[i])
        ax.bar_label(r, fmt="%.0f", fontsize=8, padding=1)
    ax.set_xticks(x)
    ax.set_xticklabels(bars["label"], fontsize=9)
    ax.set_ylabel("%")
    ax.set_ylim(0, 122)
    ax.set_yticks(range(0, 101, 20))
    ax.legend(fontsize=8.5, loc="upper left", ncol=2)
    ax.grid(axis="y", alpha=0.3)
    ax.set_title("Agreement over pixels clear on both S2 dates\n(report only, not used for tuning)",
                 fontsize=11)
    fig.suptitle("Sardoba flood: area-wide Sentinel-2 MNDWI cross-check of the Sentinel-1 flood mask",
                 fontsize=13)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def run(params: dict | None = None, make_figure: bool = True) -> dict:
    t0 = time.time()
    s2 = fetch()
    if s2 is None:
        return {}

    aoi = io.aoi_mask()
    flood, valid = io.read_flood_mask()
    perm = io.read_uint8(P.PERMANENT_WATER)[0] == 1
    crop = io.read_uint8(P.CROPLAND)[0] == 1
    ha = io.PIXEL_AREA_HA

    pre, post = s2["pre"], s2["post"]
    m_pre, m_post = mndwi(pre["B03"], pre["B11"]), mndwi(post["B03"], post["B11"])
    clear_pre = np.isin(pre["SCL"], CLEAR_SCL) & np.isfinite(m_pre)
    clear_post = np.isin(post["SCL"], CLEAR_SCL) & np.isfinite(m_post)
    region = aoi & valid
    common = region & clear_pre & clear_post
    sar = flood & region

    # main flood body = largest connected SAR patch (on the full mask, not only clear pixels).
    # Its comparison zone is the patch plus a buffer, so S2 water along its edges counts there
    # (a zone equal to the SAR patch itself would make "S2 detected by SAR" 100 % by design).
    lab, n = ndimage.label(sar, structure=EIGHT)
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    main = lab == int(sizes.argmax()) if n else np.zeros_like(sar)
    t = io.grid_profile()["transform"]
    main_zone = ndimage.distance_transform_edt(~main) * abs(t.a) <= MAIN_ZONE_BUFFER_M
    rows_m, cols_m = np.nonzero(main)
    main_e = t.c + (cols_m.mean() + 0.5) * t.a if n else np.nan
    main_n = t.f + (rows_m.mean() + 0.5) * t.e if n else np.nan
    centre_e = t.c + (sar.shape[1] / 2) * t.a
    centre_n = t.f + (sar.shape[0] / 2) * t.e

    rows: list[dict] = []

    def add(metric, value, unit, note=""):
        if isinstance(value, (float, np.floating)):
            value = round(float(value), 4 if unit in ("ratio", "MNDWI") else 2)
        rows.append({"metric": metric, "value": value, "unit": unit, "notes": note})

    used = {k: s2["items"][k] for k in DATES}
    for k in DATES:
        it = used[k].get("items")
        ids = ";".join(i["id"] for i in it) if isinstance(it, list) else str(it)
        add(f"s2_{k}_item", ids, "id", f"{DATES[k]} Sentinel-2 L2A via Planetary Computer")

    aoi_px = int(region.sum())
    add("aoi_valid_ha", aoi_px * ha, "ha", "AOI pixels with a valid SAR mask value")
    add("s2_clear_pre_pct", 100 * (clear_pre & region).sum() / aoi_px, "%",
        f"SCL in {CLEAR_SCL} on {DATES['pre']}")
    add("s2_clear_post_pct", 100 * (clear_post & region).sum() / aoi_px, "%",
        f"SCL in {CLEAR_SCL} on {DATES['post']}")
    add("s2_clear_both_ha", common.sum() * ha, "ha", "comparison area (clear on both dates)")
    add("s2_clear_both_pct", 100 * common.sum() / aoi_px, "%", "")
    sar_total = int(sar.sum())
    sar_cloud = int((sar & ~common).sum())
    add("sar_flood_total_ha", sar_total * ha, "ha", "outputs/flood_mask.tif == 1 in AOI")
    add("sar_flood_on_s2_cloudy_ha", sar_cloud * ha, "ha",
        "SAR flood on pixels cloudy/shadowed/no-data on either S2 date (excluded)")
    add("sar_flood_on_s2_cloudy_pct", 100 * sar_cloud / sar_total if sar_total else np.nan, "%", "")
    add("main_body_zone_clear_ha", (main_zone & common).sum() * ha, "ha",
        f"main-body zone = largest SAR patch + {MAIN_ZONE_BUFFER_M:g} m buffer, clear on both dates")
    add("main_body_total_ha", main.sum() * ha, "ha",
        f"largest connected SAR patch; centroid E {main_e:.0f} N {main_n:.0f} "
        f"({'NE' if main_e > centre_e and main_n > centre_n else 'not NE'} of AOI grid centre)")

    s2_masks = {}
    results = {}
    for thr in THRESHOLDS:
        raw = (m_post > thr) & (m_pre <= thr) & ~perm & common
        clean = remove_small(raw)
        s2_masks[thr] = (raw, clean)
        for tag, m in (("raw", raw), ("clean", clean)):
            r = _agreement(m, sar, common)
            results[(thr, tag)] = r
            pre_ = f"t{thr:.1f}_{tag}"
            note = (f"S2 new water: post MNDWI > {thr:g}, pre <= {thr:g}, not permanent water"
                    + (f", patches >= {MIN_PATCH_PX} px (8-conn)" if tag == "clean" else ", no patch filter"))
            add(f"{pre_}_s2_new_water_ha", r["s2_ha"], "ha", note)
            add(f"{pre_}_sar_flood_ha", r["sar_ha"], "ha", "SAR flood on common clear pixels")
            add(f"{pre_}_both_ha", r["both_ha"], "ha", "")
            add(f"{pre_}_iou", r["iou"], "ratio", "")
            add(f"{pre_}_s2_detected_by_sar", r["s2_detected_by_sar"], "ratio",
                "share of S2 new water also mapped by SAR (producer's-accuracy-like)")
            add(f"{pre_}_sar_confirmed_by_s2", r["sar_confirmed_by_s2"], "ratio",
                "share of SAR flood that S2 also sees as new water (user's-accuracy-like)")

    # headline splits (t = 0.0, cleaned)
    s2_head = s2_masks[HEADLINE_T][1]
    splits = {
        "all": common,
        "cropland": common & crop,
        "noncropland": common & ~crop,
        "main_body": common & main_zone,
        "rest": common & ~main_zone,
    }
    split_res = {}
    for name, reg in splits.items():
        r = _agreement(s2_head, sar, reg)
        split_res[name] = r
        if name == "all":
            continue
        for k in ("s2_ha", "sar_ha", "both_ha", "iou", "s2_detected_by_sar", "sar_confirmed_by_s2"):
            add(f"headline_{name}_{k}", r[k], "ha" if k.endswith("_ha") else "ratio",
                f"t={HEADLINE_T:g}, cleaned; region = {name.replace('_', ' ')}"
                + (f" zone (+{MAIN_ZONE_BUFFER_M:g} m)" if name == "main_body" else "")
                + " & clear both dates")

    # SAR flood that S2 does not confirm: what does S2 see there?
    sar_only = sar & common & ~s2_head
    v_post = m_post[sar_only]
    v_pre = m_pre[sar_only]
    if v_post.size:
        add("sar_only_ha", sar_only.sum() * ha, "ha", "SAR flood, clear S2, not S2 new water")
        add("sar_only_post_mndwi_median", np.median(v_post), "MNDWI", "S2 4 May")
        add("sar_only_post_mndwi_p25", np.percentile(v_post, 25), "MNDWI", "")
        add("sar_only_post_mndwi_p75", np.percentile(v_post, 75), "MNDWI", "")
        add("sar_only_pre_mndwi_median", np.median(v_pre), "MNDWI", "S2 19 Apr")
        add("sar_only_mndwi_change_median", np.median(v_post - v_pre), "MNDWI",
            "post - pre; > 0 means the surface got wetter even if not above threshold")
        add("sar_only_post_gt0_pre_gt0_pct", 100 * np.mean((v_post > 0) & (v_pre > 0)), "%",
            "S2 water on both dates (already wet on 19 Apr, so not 'new' for S2)")
        add("sar_only_post_m0.2_to_0_pct", 100 * np.mean((v_post > -0.2) & (v_post <= 0)), "%",
            "near-water MNDWI: moist/saturated soil or mixed water-vegetation pixels")
        add("sar_only_post_le_m0.2_pct", 100 * np.mean(v_post <= -0.2), "%",
            "clearly dry/vegetated in S2: water under canopy, drained by 5 May? or SAR false alarm")
        add("sar_only_on_cropland_pct", 100 * crop[sar_only].mean(), "%", "")
        add("sar_only_removed_by_patch_filter_ha",
            (sar & common & s2_masks[HEADLINE_T][0] & ~s2_head).sum() * ha, "ha",
            "SAR-only pixels that are S2 new water before the S2 20-px patch filter")
    s2_only = s2_head & ~sar & common
    if s2_only.any():
        add("s2_only_ha", s2_only.sum() * ha, "ha", "S2 new water, clear, not in SAR mask")
        add("s2_only_on_cropland_pct", 100 * crop[s2_only].mean(), "%", "")
        dist = ndimage.distance_transform_edt(~sar) * 10.0
        add("s2_only_within_50m_of_sar_pct", 100 * np.mean(dist[s2_only] <= 50), "%",
            "S2-only pixels touching/near SAR flood edges (timing/resolution differences)")

    # SAR backscatter behaviour in each agreement class (diagnostic only)
    vv_pre, vv_post = io.read_float(P.PRE_VV), io.read_float(P.POST_VV)
    classes = {"both": sar & common & s2_head, "sar_only": sar_only, "s2_only": s2_only,
               "neither": common & ~sar & ~s2_head & ~perm}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for name, m in classes.items():
            if not m.any():
                continue
            add(f"{name}_post_vv_db_median", np.nanmedian(vv_post[m]), "dB", "S1 VV 5 May")
            add(f"{name}_delta_vv_db_median", np.nanmedian(vv_post[m] - vv_pre[m]), "dB",
                "S1 VV post - pre (unfiltered)")
            add(f"{name}_post_mndwi_median", np.nanmedian(m_post[m]), "MNDWI", "S2 4 May")

    for i, c in enumerate(CAVEATS, 1):
        add(f"caveat_{i}", "", "text", c)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows, columns=["metric", "value", "unit", "notes"])
    df.to_csv(OUT_CSV, index=False)

    fig = None
    if make_figure:
        agree = np.zeros(sar.shape, dtype="uint8")
        agree[aoi] = 5
        agree[common] = 1
        agree[common & sar & s2_head] = 2
        agree[common & sar & ~s2_head] = 3
        agree[common & ~sar & s2_head] = 4
        labels = {"all": "All clear", "cropland": "Cropland", "noncropland": "Non-cropland",
                  "main_body": f"Main body\n(+{MAIN_ZONE_BUFFER_M:g} m)", "rest": "Rest"}
        bars = pd.DataFrame([{"label": labels[k], **v} for k, v in split_res.items()])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            _plot(m_post, flood & region, agree, aoi, bars, FIG_PATH)
        fig = FIG_PATH

    head = results[(HEADLINE_T, "clean")]
    out = {
        "csv": OUT_CSV, "figure": fig, "seconds": round(time.time() - t0, 1),
        "items": used, "headline": head, "splits": split_res,
        "sensitivity": {f"{t:g}_{tag}": results[(t, tag)] for t in THRESHOLDS
                        for tag in ("raw", "clean")},
        "sar_flood_on_cloud_ha": sar_cloud * ha, "caveats": CAVEATS, "table": df,
    }
    return out


if __name__ == "__main__":
    res = run()
    if res:
        tbl = res.pop("table")
        with pd.option_context("display.max_colwidth", 70, "display.width", 200):
            print(tbl[tbl.unit != "text"].to_string(index=False))
        print(f"\nCSV: {res['csv']}\nFigure: {res['figure']}\nRun time: {res['seconds']} s")
