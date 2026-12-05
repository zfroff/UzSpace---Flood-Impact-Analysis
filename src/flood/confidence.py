"""Confidence layer for the new-flood map: possible / likely / high confidence.

The final flood mask (detect.py, config/params.yaml) is one yes/no answer. This module
adds how strongly the radar supports each answer, so the map and the area figures show
a range instead of one number that looks more exact than it is.

Classes in outputs/flood_confidence.tif (uint8, pack grid, EPSG:32642, 255 outside AOI):

  0  not flooded
  1  possible: fails the final rule but meets a RELAXED rule
       dVV < -2 dB AND post VV < -14 dB AND dVH < 0 dB, not permanent water,
       patch >= 20 px on the relaxed mask, and not already in the final mask.
  2  likely: in the final mask (outputs/flood_mask.tif == 1) but not high confidence.
  3  high confidence: in the final mask AND dVV < -5 dB AND post VV < -17 dB AND dVH < -3 dB.

Why these cut-offs (fixed from physics and the sensitivity table, NOT tuned on any points):
  * High, post VV < -17 dB: about the median post-event VV over permanent water
    (permanent_water_mask == 1) after the Lee filter, i.e. a pixel at least as dark as
    typical open reservoir water. The value is printed at run time as a check only.
  * High, dVV < -5 dB: backscattered power fell to about 1/3 (10^-0.5 = 0.32) of its
    pre-event value; land that turns into open water drops this much, whereas moisture
    changes in wet irrigated soil usually move VV by only 1-3 dB.
  * High, dVH < -3 dB: VH power halved; open water darkens in both polarisations, so a
    strong cross-pol drop rules out most double-bounce and crop-structure changes.
  * Relaxed ("possible"): one step looser on each threshold of the final rule
    (-3 -> -2 dB, -15 -> -14 dB, -1 -> 0 dB). The sensitivity table showed that a 1 dB
    change of the post-VV threshold moves the area by +7.4% / -12%, so this band is
    exactly the area that a defensible alternative threshold would add. It includes
    marginal water, wet soil and flood edges, so it is shown as "possible", not counted
    in the headline.

Validation points: outputs/validation_by_confidence.csv gives the confidence class at
each of the 36 validation points next to suggested_label. It is a REPORT-ONLY diagnostic
computed after all thresholds (final, high and relaxed) were frozen; nothing here was
chosen or adjusted from it. The 10 dev points are printed to stdout the same way.

Outputs:
  outputs/flood_confidence.tif
  outputs/flood_area_range.csv        metric,value,unit,notes
  outputs/validation_by_confidence.csv point_id,suggested_label,confidence_class,confidence_name
  notebooks/figures/06_confidence_map.png

Run:  python -m src.flood.confidence
"""
from __future__ import annotations

import time

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from matplotlib.colors import ListedColormap

from src.common import paths as P
from src.flood import io  # imports geo_env first
from src.flood import detect

OUT_CONFIDENCE = P.OUTPUT_DIR / "flood_confidence.tif"
OUT_AREA_RANGE = P.OUTPUT_DIR / "flood_area_range.csv"
OUT_VAL_BY_CONF = P.OUTPUT_DIR / "validation_by_confidence.csv"
FIG_PATH = P.ROOT / "notebooks" / "figures" / "06_confidence_map.png"

# Fixed cut-offs (see module docstring). Not read from params.yaml on purpose: they are
# derived from the final rule and physics, and must not drift if the final rule is re-tuned.
HIGH = {"vv_diff_max_db": -5.0, "post_vv_max_db": -17.0, "vh_diff_max_db": -3.0}
RELAXED = {"vv_diff_max_db": -2.0, "post_vv_max_db": -14.0, "vh_diff_max_db": 0.0}

CLASS_NAMES = {0: "not_flooded", 1: "possible", 2: "likely", 3: "high_confidence", 255: "outside_aoi"}


def classify(params: dict, sar: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    d_vv = sar["post_vv"] - sar["pre_vv"]
    d_vh = sar["post_vh"] - sar["pre_vh"]
    valid_sar = io.aoi_mask() & ~np.isnan(d_vv)

    final, valid = io.read_flood_mask()  # the frozen hand-off mask
    perm, _ = io.read_uint8(P.PERMANENT_WATER)
    not_perm = perm != 1

    with np.errstate(invalid="ignore"):
        high = final & (d_vv < HIGH["vv_diff_max_db"]) & (sar["post_vv"] < HIGH["post_vv_max_db"]) \
            & (d_vh < HIGH["vh_diff_max_db"])
        relaxed = valid_sar & not_perm & (d_vv < RELAXED["vv_diff_max_db"]) \
            & (sar["post_vv"] < RELAXED["post_vv_max_db"]) & (d_vh < RELAXED["vh_diff_max_db"])
    cl = params["cleanup"]
    relaxed = detect.remove_small_patches(relaxed, cl["min_patch_pixels"], cl.get("connectivity", 8))
    possible = relaxed & ~final & valid

    conf = np.zeros(final.shape, dtype="uint8")
    conf[possible] = 1
    conf[final] = 2
    conf[high] = 3
    conf[~valid] = io.MASK_NODATA
    return {"conf": conf, "final": final, "valid": valid, "perm": perm == 1}


def write_confidence(conf: np.ndarray) -> None:
    prof = io.grid_profile()
    prof.update(dtype="uint8", nodata=io.MASK_NODATA, count=1, compress="lzw", predictor=1)
    OUT_CONFIDENCE.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(OUT_CONFIDENCE, "w", **prof) as dst:
        dst.write(conf, 1)
        dst.update_tags(1, **{f"class_{k}": v for k, v in CLASS_NAMES.items()})


def area_table(conf: np.ndarray) -> pd.DataFrame:
    crop, _ = io.read_uint8(P.CROPLAND)
    crop = crop == 1
    ha = io.PIXEL_AREA_HA
    high = conf == 3
    final = (conf == 2) | high
    possible = conf == 1
    liberal = final | possible

    def a(m):
        return round(float(m.sum() * ha), 1)

    rows = [
        ("area_high_confidence_ha", a(high),
         "final mask AND dVV < -5 dB AND post VV < -17 dB AND dVH < -3 dB (class 3)"),
        ("area_likely_ha", a(final),
         "final flood mask total (classes 2+3) = flood_mask.tif == 1"),
        ("area_possible_extra_ha", a(possible),
         "outside the final mask but meets relaxed rule dVV < -2, post VV < -14, dVH < 0 dB, patch >= 20 px (class 1)"),
        ("conservative_estimate_ha", a(high), "high-confidence pixels only (lower bound)"),
        ("headline_estimate_ha", a(final), "final flood mask; the number reported in summary_metrics.csv"),
        ("liberal_estimate_ha", a(liberal), "final mask + possible band (upper bound)"),
        ("cropland_conservative_ha", a(high & crop), "cropland_mask_2020 == 1 inside the conservative extent"),
        ("cropland_headline_ha", a(final & crop), "cropland_mask_2020 == 1 inside the headline (final) extent"),
        ("cropland_liberal_ha", a(liberal & crop), "cropland_mask_2020 == 1 inside the liberal extent"),
    ]
    return pd.DataFrame([(m, v, "ha", n) for m, v, n in rows], columns=["metric", "value", "unit", "notes"])


def sample_points(conf: np.ndarray, gpkg, label_col: str) -> pd.DataFrame:
    pts = gpd.read_file(gpkg).to_crs(P.CRS)
    tr = io.grid_profile()["transform"]
    rows, cols = rasterio.transform.rowcol(tr, pts.geometry.x.values, pts.geometry.y.values)
    rows, cols = np.asarray(rows), np.asarray(cols)
    inside = (rows >= 0) & (rows < conf.shape[0]) & (cols >= 0) & (cols < conf.shape[1])
    cls = np.full(len(pts), io.MASK_NODATA, dtype=int)
    cls[inside] = conf[rows[inside], cols[inside]]
    return pd.DataFrame({
        "point_id": pts["point_id"].values,
        label_col: pts[label_col].values,
        "confidence_class": cls,
        "confidence_name": [CLASS_NAMES[c] for c in cls],
    })


def make_figure(conf: np.ndarray, perm: np.ndarray, post_vv: np.ndarray, areas: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    s = 3
    c = conf[::s, ::s]
    bg = np.where(c == io.MASK_NODATA, np.nan, post_vv[::s, ::s])
    pw = perm[::s, ::s] & (c != io.MASK_NODATA)
    prof = io.grid_profile()
    t = prof["transform"]
    ext = [t.c / 1000, (t.c + t.a * prof["width"]) / 1000, (t.f + t.e * prof["height"]) / 1000, t.f / 1000]

    fig, ax = plt.subplots(figsize=(9, 9.4))
    ax.set_facecolor("white")
    ax.imshow(bg, cmap="gray", vmin=-25, vmax=0, extent=ext, interpolation="nearest")
    ax.imshow(np.ma.masked_where(~pw, np.ones_like(bg)), cmap=ListedColormap(["#22d3ee"]),
              alpha=0.85, extent=ext, interpolation="nearest")
    colours = ["#fff59d", "#fb8c00", "#8b0000"]
    lay = np.ma.masked_where(~np.isin(c, (1, 2, 3)), c)
    ax.imshow(lay, cmap=ListedColormap(colours), vmin=0.5, vmax=3.5, extent=ext, interpolation="nearest")
    for geom in io.aoi_gdf().geometry:
        for poly in getattr(geom, "geoms", [geom]):
            x, y = poly.exterior.xy
            ax.plot(np.asarray(x) / 1000, np.asarray(y) / 1000, color="black", lw=0.8)
    handles = [
        Patch(color="#8b0000", label=f"High confidence ({areas['area_high_confidence_ha']:,.0f} ha)"),
        Patch(color="#fb8c00", label=f"Likely: rest of final mask (final total {areas['area_likely_ha']:,.0f} ha)"),
        Patch(color="#fff59d", label=f"Possible: relaxed rule only (+{areas['area_possible_extra_ha']:,.0f} ha)"),
        Patch(color="#22d3ee", label="Permanent water (excluded)"),
    ]
    ax.legend(handles=handles, loc="lower left", fontsize=8.5, framealpha=0.92)
    ax.set_xlabel("Easting, km (EPSG:32642)")
    ax.set_ylabel("Northing, km")
    ax.set_title(
        "Sardoba breach: new-flood confidence (S1 2020-04-23 vs 2020-05-05)\n"
        f"conservative {areas['conservative_estimate_ha']:,.0f} ha | headline {areas['headline_estimate_ha']:,.0f} ha"
        f" | liberal {areas['liberal_estimate_ha']:,.0f} ha", fontsize=10.5)
    fig.tight_layout()
    FIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_PATH, dpi=130)
    plt.close(fig)


def run(params: dict | None = None, sar: dict[str, np.ndarray] | None = None) -> dict:
    t0 = time.time()
    params = params or io.load_params()
    sar = sar if sar is not None else detect.load_sar(params)
    res = classify(params, sar)
    conf = res["conf"]

    n23 = int(np.isin(conf, (2, 3)).sum())
    n_final = int(res["final"].sum())
    assert n23 == n_final, f"class 2+3 ({n23}) != flood_mask==1 ({n_final})"

    write_confidence(conf)
    tbl = area_table(conf)
    tbl.to_csv(OUT_AREA_RANGE, index=False)
    areas = dict(zip(tbl["metric"], tbl["value"]))

    perm_post = sar["post_vv"][res["perm"] & res["valid"]]
    print(f"check: median filtered post VV over permanent water = {np.nanmedian(perm_post):.1f} dB "
          f"(high cut-off fixed at {HIGH['post_vv_max_db']} dB)")
    print(f"check: class 2+3 pixels = {n23:,} = flood_mask==1 pixels = {n_final:,}")
    print(tbl.to_string(index=False))

    # Report-only diagnostics (thresholds already frozen).
    val = sample_points(conf, P.VAL_POINTS_GPKG, "suggested_label")
    val.to_csv(OUT_VAL_BY_CONF, index=False)
    print("\nValidation points (report only) - suggested_label x confidence:")
    print(pd.crosstab(val["suggested_label"], val["confidence_name"], margins=True).to_string())
    dev = sample_points(conf, P.DEV_POINTS, "label")
    print("\nDev points - label x confidence:")
    print(dev.to_string(index=False))
    print(pd.crosstab(dev["label"], dev["confidence_name"], margins=True).to_string())

    make_figure(conf, res["perm"], sar["post_vv"], areas)
    print(f"\nwritten: {OUT_CONFIDENCE.name}, {OUT_AREA_RANGE.name}, {OUT_VAL_BY_CONF.name}, {FIG_PATH.name}"
          f" ({time.time() - t0:.1f} s)")
    return {**areas, "validation_by_confidence": val, "dev_by_confidence": dev}


if __name__ == "__main__":
    run()
