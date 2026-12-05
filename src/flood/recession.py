"""Flood recession: how long did the 5 May flood stay? (Sentinel-1 time series, REPORT ONLY)

The headline map is one snapshot (5 May 2020, 4 days after the breach). This module applies the
EXACT frozen detection rule (config/params.yaml, detect.detect: Lee 5x5, dVV < -3 dB, post VV
< -15 dB, dVH < -1 dB, not permanent water, patches >= 20 px) to every later Sentinel-1 pass of
the same geometry, always against the pack's 23 April baseline. Nothing here changes the
thresholds or outputs/flood_mask.tif.

Steps:
  1. STAC search on Microsoft Planetary Computer, collection `sentinel-1-rtc` (gamma0 RTC, the
     same product as the pack), AOI bbox, 2020-04-01..2020-06-05, any platform. Only relative
     orbit 151 descending is kept, so incidence angle and look direction match the pack.
     Over this AOI only Sentinel-1A acquired in 2020 (no S1B in the catalogue), so the
     revisit is 12 days: 11 Apr, 23 Apr | breach 1 May | 5 May, 17 May, 29 May.
  2. VV/VH assets (linear gamma0 power, float32, NoData -32768) are read windowed, reprojected
     onto the pack grid (bilinear, in linear power), converted to dB (10*log10) and rounded to
     0.01 dB like the pack. Cached as on-grid GeoTIFFs in data/extra/s1/ (git-ignored).
  3. Sanity check: the downloaded 23 Apr and 5 May images are compared with the pack's 02_sar
     files (median |diff|, correlation) and the rule is rerun on the downloaded pair.
  4. Control: 11 Apr -> 23 Apr (both before the breach, same 12-day gap) through the same rule.
     Any "flood" there is the irrigation / wet-soil / crop-change false-alarm floor.
  5. Each post-breach date vs the 23 Apr baseline -> area, cropland area, share of the 5 May
     mask still flagged. Duration raster = number of consecutive post-breach passes (from 5 May)
     each 5 May flood pixel stayed flagged.

Outputs: outputs/flood_recession.csv, outputs/flood_duration.tif,
notebooks/figures/07_recession.png, notebooks/figures/07_recession.gif.

Run:  python -m src.flood.recession
"""
from __future__ import annotations

from src.flood import io  # noqa: I001  (imports geo_env before rasterio/geopandas/pyproj)

import json
import time
import warnings
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import Window, from_bounds

from src.common import paths as P
from src.flood import detect

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-1-rtc"
AOI_BBOX_LL = (68.22, 40.35, 68.56, 40.62)
DATETIME = "2020-04-01/2020-06-05"  # 11 Apr, 23 Apr | 5, 17, 29 May (10 Jun left out: scope)
REL_ORBIT = 151
ORBIT_STATE = "descending"
POLS = ("vv", "vh")
BREACH = date.fromisoformat(P.BREACH_DATE)
PRE = P.PRE_DATE      # pack baseline, 2020-04-23
POST = P.POST_DATE    # pack post, 2020-05-05

S1_DIR = P.ROOT / "data" / "extra" / "s1"
OUT_CSV = P.OUTPUT_DIR / "flood_recession.csv"
OUT_DURATION = P.OUTPUT_DIR / "flood_duration.tif"
FIG_DIR = P.ROOT / "notebooks" / "figures"
FIG_PNG = FIG_DIR / "07_recession.png"
FIG_GIF = FIG_DIR / "07_recession.gif"
GIF_STEP = 3

C_TOTAL, C_CROP, C_CTRL = "#257de0", "#f47230", "#6b6b6b"
FLOOD_RGB = (255, 128, 0)


def _log(msg: str) -> None:
    print(f"[s1] {msg}")


def _cache_path(d: str, pol: str) -> Path:
    return S1_DIR / f"s1_{d.replace('-', '')}_{pol}_db_grid10m.tif"


def _meta_path() -> Path:
    return S1_DIR / "s1_items.json"


# ----------------------------------------------------------------------------- download

def search() -> list[dict]:
    """All sentinel-1-rtc items over the AOI; returns the kept (orbit 151 desc) ones."""
    import planetary_computer
    import pystac_client

    client = pystac_client.Client.open(STAC_URL, modifier=planetary_computer.sign_inplace)
    items = list(client.search(collections=[COLLECTION], bbox=list(AOI_BBOX_LL),
                               datetime=DATETIME).items())
    items.sort(key=lambda i: i.datetime)
    _log(f"{len(items)} {COLLECTION} items intersect the AOI bbox, {DATETIME}:")
    kept = []
    for it in items:
        p = it.properties
        ok = p.get("sat:relative_orbit") == REL_ORBIT and p.get("sat:orbit_state") == ORBIT_STATE
        _log(f"  {'KEEP' if ok else 'skip'} {it.datetime:%Y-%m-%d %H:%M} {p.get('platform')} "
             f"orbit {p.get('sat:relative_orbit')} {p.get('sat:orbit_state')}  {it.id}")
        if ok:
            kept.append({"date": it.datetime.strftime("%Y-%m-%d"), "datetime": p.get("datetime"),
                         "platform": p.get("platform"), "id": it.id, "item": it})
    platforms = sorted({k["platform"] for k in kept})
    _log(f"kept {len(kept)} orbit-{REL_ORBIT} {ORBIT_STATE} passes, platforms {platforms}")
    return kept


def _read_on_grid(href: str) -> np.ndarray:
    """Windowed read of one RTC COG (linear gamma0), reprojected onto the pack grid, in dB."""
    prof = io.grid_profile()
    h, w, dst_t = prof["height"], prof["width"], prof["transform"]
    gb = rasterio.transform.array_bounds(h, w, dst_t)
    with rasterio.open(href) as src:
        b = transform_bounds(P.CRS, src.crs, *gb, densify_pts=21)
        pad = 100.0
        win = from_bounds(b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad, src.transform)
        win = win.round_offsets().round_lengths().intersection(Window(0, 0, src.width, src.height))
        data = src.read(1, window=win).astype("float32")
        nod = src.nodata
        src_t, src_crs = src.window_transform(win), src.crs
    bad = ~np.isfinite(data) | (data <= 0)
    if nod is not None:
        bad |= data == nod
    data[bad] = np.nan
    lin = np.full((h, w), np.nan, dtype="float32")
    reproject(source=data, destination=lin, src_transform=src_t, src_crs=src_crs,
              dst_transform=dst_t, dst_crs=P.CRS, src_nodata=np.nan, dst_nodata=np.nan,
              resampling=Resampling.bilinear)
    with np.errstate(invalid="ignore", divide="ignore"):
        db = 10.0 * np.log10(lin)
    db[~np.isfinite(db)] = np.nan
    return np.round(db, 2).astype("float32")  # pack is rounded to 0.01 dB


def _read_retry(href: str, tries: int = 3) -> np.ndarray:
    """_read_on_grid with a few retries: long COG reads over HTTP fail now and then."""
    for k in range(1, tries + 1):
        try:
            return _read_on_grid(href)
        except Exception as exc:  # noqa: BLE001
            if k == tries:
                raise
            _log(f"read failed ({type(exc).__name__}), retry {k}/{tries - 1} in {5 * k} s")
            time.sleep(5 * k)
    raise RuntimeError("unreachable")


def _write_cache(path: Path, arr: np.ndarray, tags: dict) -> None:
    prof = io.grid_profile()
    prof.update(count=1, dtype="float32", nodata=np.nan, compress="deflate", predictor=3)
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr, 1)
        dst.update_tags(**{k: str(v) for k, v in tags.items()})


def fetch(force: bool = False) -> tuple[list[dict], dict[str, dict[str, np.ndarray]]] | None:
    """Return (passes, {date: {"vv": dB, "vh": dB}}) or None if the data cannot be obtained."""
    S1_DIR.mkdir(parents=True, exist_ok=True)

    def cached():
        if not _meta_path().exists():
            return None
        meta = json.loads(_meta_path().read_text(encoding="utf-8"))
        if not all(_cache_path(p["date"], pol).exists() for p in meta for pol in POLS):
            return None
        return meta, {p["date"]: {pol: io.read_float(_cache_path(p["date"], pol)) for pol in POLS}
                      for p in meta}

    if not force and (hit := cached()) is not None:  # no network needed once cached
        _log(f"using the cache in {S1_DIR} ({len(hit[1])} dates)")
        return hit
    try:
        passes = search()
    except Exception as exc:  # offline, DNS, service down
        print(f"[s1] Could not search Planetary Computer ({type(exc).__name__}: {exc}). "
              "Recession analysis skipped (check the internet connection and rerun).")
        return None

    by_date: dict[str, list[dict]] = {}
    for p in passes:
        by_date.setdefault(p["date"], []).append(p)
    imgs: dict[str, dict[str, np.ndarray]] = {}
    try:
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3",
                          GDAL_HTTP_RETRY_DELAY="2", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.tiff"):
            for d, group in by_date.items():
                imgs[d] = {}
                for pol in POLS:
                    cp = _cache_path(d, pol)
                    if cp.exists() and not force:
                        imgs[d][pol] = io.read_float(cp)
                        continue
                    arr = None
                    for p in group:  # several slices on one date: fill gaps in order
                        a = _read_retry(p["item"].assets[pol].href)
                        arr = a if arr is None else np.where(np.isnan(arr), a, arr)
                    _write_cache(cp, arr, {"date": d, "items": ",".join(p["id"] for p in group),
                                           "units": "gamma0 RTC dB = 10*log10(linear), 0.01 dB",
                                           "source": f"Planetary Computer {COLLECTION}"})
                    imgs[d][pol] = arr
                    _log(f"{d} {pol.upper()}: downloaded and cached -> {cp.name}")
                _log(f"{d}: ready ({', '.join(p['id'] for p in group)})")
    except Exception as exc:
        print(f"[s1] Could not download Sentinel-1 data ({type(exc).__name__}: {exc}). "
              "Recession analysis skipped (check the internet connection and rerun).")
        return None
    meta = [{k: v for k, v in p.items() if k != "item"} for p in passes]
    _meta_path().write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta, imgs


# ----------------------------------------------------------------------------- analysis

def _compare(a: np.ndarray, b: np.ndarray, region: np.ndarray) -> dict:
    m = region & np.isfinite(a) & np.isfinite(b)
    d = a[m] - b[m]
    return {"n_px": int(m.sum()), "coverage_pct": 100.0 * m.sum() / region.sum(),
            "median_abs_diff_db": float(np.median(np.abs(d))),
            "p99_abs_diff_db": float(np.percentile(np.abs(d), 99)),
            "mean_diff_db": float(d.mean()), "pearson_r": float(np.corrcoef(a[m], b[m])[0, 1]),
            "share_within_0.01db": float(np.mean(np.abs(d) <= 0.0101))}


def _rule(params: dict, pre: dict, post: dict) -> dict:
    """Frozen rule via detect.detect on already speckle-filtered dB images."""
    sar = {"pre_vv": pre["vv"], "pre_vh": pre["vh"], "post_vv": post["vv"], "post_vh": post["vh"]}
    return detect.detect(params, sar)


def duration_counts(first: np.ndarray, later: list[np.ndarray]) -> np.ndarray:
    """Consecutive-pass count per pixel of the first (5 May) mask.

    1 = flagged on 5 May only, 2 = also on the next pass, ... ; 0 = not in the first mask.
    A pixel that drops out and is flagged again later does not count the later passes.
    """
    dur = np.zeros(first.shape, dtype="uint8")
    alive = first.astype(bool).copy()
    dur[alive] = 1
    for m in later:
        alive &= m.astype(bool)
        dur[alive] += 1
    return dur


def _plot_png(df: pd.DataFrame, masks: dict, aoi: np.ndarray, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    post = df[df.role == "post-breach"]
    ctrl = df[df.role == "control"]
    order = list(ctrl.date) + list(post.date)
    n = len(order)
    fig = plt.figure(figsize=(3.4 * n, 9.6))
    gs = fig.add_gridspec(2, n, height_ratios=[1.0, 1.15], hspace=0.28, wspace=0.05)
    ax = fig.add_subplot(gs[0, :])
    x = pd.to_datetime(post.date)
    ax.plot(x, post.flooded_ha, "-o", color=C_TOTAL, lw=2, ms=8, label="Flood (frozen rule), all land")
    ax.plot(x, post.flooded_cropland_ha, "-o", color=C_CROP, lw=2, ms=8, label="of which cropland")
    ax.plot(x, post.still_flooded_share_of_5may * post.flooded_ha.iloc[0], ":", color=C_TOTAL,
            lw=1.5, label="still inside the 5 May footprint")
    if len(ctrl):
        xc = pd.to_datetime(ctrl.date)
        ax.plot(xc, ctrl.flooded_ha, "D", color=C_CTRL, ms=9, mfc="white", mew=2,
                label="CONTROL 11 Apr -> 23 Apr (no flood): false-alarm floor")
        ax.axhline(ctrl.flooded_ha.iloc[0], color=C_CTRL, ls=":", lw=1.2, zorder=0)
        ax.annotate(f"control\n{ctrl.flooded_ha.iloc[0]:,.0f} ha", (xc.iloc[0], ctrl.flooded_ha.iloc[0]),
                    textcoords="offset points", xytext=(0, 14), ha="center", fontsize=9, color="#333")
    ax.axvline(pd.Timestamp(BREACH), color="#b00020", lw=1.2, ls="--")
    ax.text(pd.Timestamp(BREACH), ax.get_ylim()[1] * 0.97, " breach 1 May", color="#b00020",
            va="top", fontsize=9)
    for xi, y, yc in zip(x, post.flooded_ha, post.flooded_cropland_ha):
        ax.annotate(f"{y:,.0f} ha", (xi, y), textcoords="offset points", xytext=(0, 9),
                    ha="center", fontsize=9, color="#222")
        ax.annotate(f"{yc:,.0f}", (xi, yc), textcoords="offset points", xytext=(0, -16),
                    ha="center", fontsize=8.5, color="#444")
    ax.set_ylabel("hectares")
    ax.set_ylim(0, max(df.flooded_ha.max() * 1.18, 1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.grid(axis="y", alpha=0.25)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.legend(fontsize=9, loc="upper right", frameon=False)
    ax.set_title("Sentinel-1 orbit 151, same frozen rule vs the 23 Apr baseline (12-day revisit)",
                 fontsize=11, loc="left")

    rows, cols = np.nonzero(aoi)
    r0, r1, c0, c1 = rows.min(), rows.max() + 1, cols.min(), cols.max() + 1
    for i, d in enumerate(order):
        a = fig.add_subplot(gs[1, i])
        img = np.full(aoi.shape, 0.0)
        img[aoi] = 1.0
        img[masks[d] & aoi] = 2.0
        from matplotlib.colors import ListedColormap
        a.imshow(img[r0:r1:2, c0:c1:2], cmap=ListedColormap(["white", "#ececec", "#ff8000"]),
                 vmin=-0.5, vmax=2.5, interpolation="nearest")
        rr = df[df.date == d].iloc[0]
        tag = "CONTROL 11->23 Apr" if rr.role == "control" else f"{pd.Timestamp(d):%d %b} (+{rr.days_after_breach} d)"
        a.set_title(f"{tag}\n{rr.flooded_ha:,.0f} ha", fontsize=10)
        a.set_xticks([]), a.set_yticks([])
        for s in a.spines.values():
            s.set_visible(False)
    fig.suptitle("Sardoba flood recession: how long the water stayed (likely new flood, orange)",
                 fontsize=13, x=0.01, ha="left")
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)


def _font(size: int):
    from PIL import ImageFont
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _plot_gif(frames_spec: list[dict], aoi: np.ndarray, path: Path) -> int:
    """frames_spec: [{"vv": filtered dB, "flood": bool, "title": str, "sub": str}]."""
    import imageio.v2 as imageio
    from PIL import Image, ImageDraw

    rows, cols = np.nonzero(aoi)
    sl = (slice(rows.min(), rows.max() + 1, GIF_STEP), slice(cols.min(), cols.max() + 1, GIF_STEP))
    a = aoi[sl]
    big, small = _font(30), _font(20)
    frames = []
    for f in frames_spec:
        vv = f["vv"][sl]
        g = np.clip((vv + 25.0) / 25.0, 0, 1)  # -25..0 dB -> black..white
        g = (np.round(g * 31) * (255 / 31)).astype("uint8")  # 32 grey levels: small GIF
        g = np.where(np.isfinite(vv), g, 0)
        rgb = np.repeat(g[..., None], 3, axis=2)
        fl = f["flood"][sl] & a
        rgb[fl] = FLOOD_RGB
        rgb[~a] = (255, 255, 255)
        im = Image.fromarray(rgb)
        dr = ImageDraw.Draw(im)
        dr.rectangle([0, 0, im.width, 78], fill=(255, 255, 255))
        dr.text((12, 6), f["title"], fill=(20, 20, 20), font=big)
        dr.text((12, 44), f["sub"], fill=(60, 60, 60), font=small)
        frames.append(np.asarray(im.convert("P", palette=Image.ADAPTIVE, colors=48).convert("RGB")))
    path.parent.mkdir(parents=True, exist_ok=True)
    imageio.mimsave(path, frames, duration=1000, loop=0)  # ms per frame (pillow plugin)
    return path.stat().st_size


def run(params: dict | None = None, make_figures: bool = True) -> dict:
    t0 = time.time()
    params = params or io.load_params()
    got = fetch()
    if got is None:
        return {}
    passes, raw = got
    plat = {p["date"]: p["platform"] for p in passes}
    ids = {p["date"]: p["id"] for p in passes}

    aoi = io.aoi_mask()
    crop = io.read_uint8(P.CROPLAND)[0] == 1
    flood_0505, valid_0505 = io.read_flood_mask()
    ha = io.PIXEL_AREA_HA
    spk = params["speckle_filter"]
    filt = lambda d: {pol: detect.speckle(d[pol], spk) for pol in POLS}  # noqa: E731

    # --- 1. sanity check: downloaded vs pack -------------------------------------------
    pack = {PRE: {"vv": io.read_float(P.PRE_VV), "vh": io.read_float(P.PRE_VH)},
            POST: {"vv": io.read_float(P.POST_VV), "vh": io.read_float(P.POST_VH)}}
    sanity = {}
    for d in (PRE, POST):
        if d not in raw:
            _log(f"WARNING: {d} not found in the STAC results; sanity check incomplete")
            continue
        for pol in POLS:
            s = _compare(raw[d][pol], pack[d][pol], aoi)
            sanity[f"{d}_{pol}"] = s
            _log(f"sanity {d} {pol.upper()}: median|diff| {s['median_abs_diff_db']:.4f} dB, "
                 f"p99 {s['p99_abs_diff_db']:.3f} dB, r = {s['pearson_r']:.5f}, "
                 f"{100 * s['share_within_0.01db']:.1f}% within 0.01 dB, AOI coverage {s['coverage_pct']:.2f}%")
    match = bool(sanity) and all(s["median_abs_diff_db"] < 0.05 and s["pearson_r"] > 0.99
                                 for s in sanity.values())
    if not match:
        _log("WARNING: downloaded images do NOT match the pack closely; treat results with care")

    pre_f = filt(pack[PRE])
    if PRE in raw and POST in raw:  # full rule on the downloaded pair
        r = _rule(params, filt(raw[PRE]), filt(raw[POST]))["flood"]
        inter = int((r & flood_0505).sum())
        union = int((r | flood_0505).sum())
        sanity["rule_on_downloaded_pair"] = {
            "flooded_ha": float(r.sum() * ha), "pack_flooded_ha": float(flood_0505.sum() * ha),
            "iou_vs_flood_mask": inter / union if union else np.nan}
        _log(f"sanity rule on downloaded 23 Apr/5 May: {r.sum() * ha:,.1f} ha vs flood_mask.tif "
             f"{flood_0505.sum() * ha:,.1f} ha, IoU {inter / union:.4f}")

    # --- 2. per-date detection ---------------------------------------------------------
    rows, masks, posts_f = [], {}, {}
    dates = sorted(raw)
    pre_dates = [d for d in dates if d < PRE]
    control = pre_dates[-1] if pre_dates else None  # latest pass before the baseline
    # 5 May always comes from the pack, so it is first even if the STAC search missed it
    post_dates = sorted({d for d in dates if date.fromisoformat(d) > BREACH} | {POST})
    n05 = int(flood_0505.sum())

    def add_row(d, role, baseline, m, valid, note):
        cov = 100.0 * (valid & aoi).sum() / aoi.sum()
        rows.append({
            "date": d, "days_after_breach": (date.fromisoformat(d) - BREACH).days,
            "flooded_ha": round(m.sum() * ha, 2),
            "flooded_cropland_ha": round((m & crop).sum() * ha, 2),
            "still_flooded_share_of_5may": round((m & flood_0505).sum() / n05, 4) if n05 else np.nan,
            "notes": note + (f"; AOI coverage {cov:.1f}%" if cov < 99.9 else ""),
            "role": role, "baseline_date": baseline, "platform": plat.get(d, "SENTINEL-1A"),
            "outside_5may_footprint_ha": round((m & ~flood_0505).sum() * ha, 2),
            "aoi_valid_pct": round(cov, 2), "item_id": ids.get(d, ""),
        })

    if control:
        c_pre = filt(raw[control])
        c_post = pre_f  # pack 23 Apr as the "after" image: both images before the breach
        res = _rule(params, c_pre, c_post)
        masks["control"] = res["flood"]
        add_row(PRE, "control", control, res["flood"], res["valid"],
                f"CONTROL: same rule, {control} -> {PRE}, both BEFORE the breach (12-day gap): "
                "false-alarm floor from irrigation / wet soil / crop change")
        posts_f["control"] = c_post["vv"]
    for d in post_dates:
        if d == POST:  # use the pack files so 5 May reproduces outputs/flood_mask.tif exactly
            post_f = filt(pack[POST])
            note = "pack 02_sar post image (= outputs/flood_mask.tif)"
        else:
            post_f = filt(raw[d])
            note = f"downloaded {COLLECTION}, vs pack baseline {PRE} ({(date.fromisoformat(d) - date.fromisoformat(PRE)).days}-day gap)"
        res = _rule(params, pre_f, post_f)
        masks[d] = res["flood"]
        posts_f[d] = post_f["vv"]
        if d == POST:
            same = bool(np.array_equal(res["flood"], flood_0505 & valid_0505))
            note += "; identical to flood_mask.tif" if same else "; WARNING differs from flood_mask.tif"
        add_row(d, "post-breach", PRE, res["flood"], res["valid"], note)
        _log(f"{d} (+{rows[-1]['days_after_breach']} d): {rows[-1]['flooded_ha']:,.1f} ha, cropland "
             f"{rows[-1]['flooded_cropland_ha']:,.1f} ha, {100 * rows[-1]['still_flooded_share_of_5may']:.1f}% "
             "of 5 May still flagged")
    df = pd.DataFrame(rows)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_CSV, index=False)

    # --- 3. duration -------------------------------------------------------------------
    dur = duration_counts(flood_0505, [masks[d] for d in post_dates if d != POST])
    out = np.where(aoi & valid_0505, dur, io.MASK_NODATA).astype("uint8")
    prof = io.grid_profile()
    prof.update(dtype="uint8", nodata=io.MASK_NODATA, count=1, compress="lzw", predictor=1)
    with rasterio.open(OUT_DURATION, "w", **prof) as dst:
        dst.write(out, 1)
        dst.update_tags(
            meaning="number of consecutive Sentinel-1 orbit-151 passes, starting 5 May 2020, on which a "
                    "5 May flood pixel stayed flagged by the frozen rule; 0 = not in the 5 May mask",
            passes=",".join(post_dates))
    gap = [(date.fromisoformat(d) - date.fromisoformat(POST)).days for d in post_dates]
    duration = []
    for k in range(1, len(post_dates) + 1):
        m = dur >= k
        last = post_dates[k - 1]
        duration.append({
            "class": f"still flagged on {last}" if k > 1 else "flagged on 5 May (all)",
            "min_days_after_5may": gap[k - 1], "min_days_after_breach": gap[k - 1] + (date.fromisoformat(POST) - BREACH).days,
            "flood_ha": round(m.sum() * ha, 2), "cropland_ha": round((m & crop).sum() * ha, 2),
            "exactly_this_many_passes_cropland_ha": round(((dur == k) & crop).sum() * ha, 2)})
    for row in duration:
        _log(f"duration >= {row['min_days_after_5may']:>2} d after 5 May (>= {row['min_days_after_breach']} d after "
             f"breach): {row['flood_ha']:,.1f} ha, cropland {row['cropland_ha']:,.1f} ha")

    # --- 4. figures --------------------------------------------------------------------
    figs = {}
    if make_figures:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            dfp = df.copy()
            dfp["date"] = np.where(dfp.role == "control", PRE, dfp.date)
            mk = {r.date: masks["control" if r.role == "control" else r.date] for r in dfp.itertuples()}
            _plot_png(dfp, mk, aoi, FIG_PNG)
            spec = []
            if control:
                c = df[df.role == "control"].iloc[0]
                spec.append({"vv": posts_f["control"], "flood": masks["control"],
                             "title": f"CONTROL {pd.Timestamp(control):%d %b} -> {pd.Timestamp(PRE):%d %b} 2020",
                             "sub": f"before the breach: {c.flooded_ha:,.0f} ha false alarms (same rule)"})
            for d in post_dates:
                rr = df[(df.role == "post-breach") & (df.date == d)].iloc[0]
                spec.append({"vv": posts_f[d], "flood": masks[d],
                             "title": f"{pd.Timestamp(d):%d %b %Y}  (+{rr.days_after_breach} days)",
                             "sub": f"likely new flood {rr.flooded_ha:,.0f} ha, cropland {rr.flooded_cropland_ha:,.0f} ha"})
            size = _plot_gif(spec, aoi, FIG_GIF)
            _log(f"GIF {FIG_GIF.name}: {len(spec)} frames, {size / 1e6:.2f} MB")
        figs = {"png": FIG_PNG, "gif": FIG_GIF}

    res = {
        "passes": [{k: p[k] for k in ("date", "platform", "id")} for p in passes],
        "sanity": sanity, "sanity_match": match,
        "control": df[df.role == "control"].to_dict("records"),
        "per_date": df[df.role == "post-breach"][["date", "days_after_breach", "flooded_ha",
                                                    "flooded_cropland_ha", "still_flooded_share_of_5may",
                                                    "outside_5may_footprint_ha"]].to_dict("records"),
        "duration": duration, "csv": OUT_CSV, "duration_tif": OUT_DURATION, "figures": figs,
        "seconds": round(time.time() - t0, 1),
    }
    return res


if __name__ == "__main__":
    r = run()
    if r:
        with pd.option_context("display.width", 220, "display.max_colwidth", 60):
            print(pd.read_csv(OUT_CSV).drop(columns=["item_id"]).to_string(index=False))
            print(pd.DataFrame(r["duration"]).to_string(index=False))
        print(f"\nCSV: {r['csv']}\nDuration: {r['duration_tif']}\nFigures: {r['figures']}\n"
              f"Run time: {r['seconds']} s")
