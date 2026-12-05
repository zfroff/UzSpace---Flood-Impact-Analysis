"""A3/A4 tuning study: speckle filter, change thresholds, VH condition, min patch size.

Uses ONLY the 10 dev points (05_validation/dev_examples.gpkg, column `label`) plus unlabelled
image statistics. The 36 validation points are never read here.

Run from the repo root:  python notebooks/tuning_study.py
Writes figures to notebooks/figures/ and prints every number quoted in docs/METHODS.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import geo_env  # noqa: F401,E402

import geopandas as gpd  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from pyproj import Transformer  # noqa: E402
from scipy import ndimage  # noqa: E402

from src.common import paths as P  # noqa: E402
from src.flood import io  # noqa: E402
from src.flood.detect import lee_filter_db, median_filter_db, remove_small_patches  # noqa: E402

FIG = Path(__file__).resolve().parent / "figures"
FIG.mkdir(exist_ok=True)
RNG = np.random.default_rng(0)
HA = io.PIXEL_AREA_HA

# Starting / recommended rule
VV_DIFF, POST_VV, MIN_PATCH = -3.0, -15.0, 20


# ---------------------------------------------------------------- helpers
def otsu(x: np.ndarray, bins: int = 256) -> float:
    h, e = np.histogram(x, bins=bins)
    c = (e[:-1] + e[1:]) / 2
    w0 = np.cumsum(h)
    w1 = w0[-1] - w0
    m0 = np.cumsum(h * c) / np.maximum(w0, 1)
    m1 = (np.sum(h * c) - np.cumsum(h * c)) / np.maximum(w1, 1)
    return float(c[np.argmax(w0 * w1 * (m0 - m1) ** 2)])


def kittler(x: np.ndarray, bins: int = 256) -> float:
    """Kittler-Illingworth minimum-error threshold."""
    h, e = np.histogram(x, bins=bins)
    p = h / h.sum()
    c = (e[:-1] + e[1:]) / 2
    best, thr = np.inf, c[0]
    for i in range(5, bins - 5):
        p0, p1 = p[: i + 1].sum(), p[i + 1:].sum()
        if p0 < 1e-4 or p1 < 1e-4:
            continue
        m0 = (p[: i + 1] * c[: i + 1]).sum() / p0
        m1 = (p[i + 1:] * c[i + 1:]).sum() / p1
        v0 = (p[: i + 1] * (c[: i + 1] - m0) ** 2).sum() / p0
        v1 = (p[i + 1:] * (c[i + 1:] - m1) ** 2).sum() / p1
        if v0 <= 0 or v1 <= 0:
            continue
        j = 1 + 2 * (p0 * np.log(np.sqrt(v0)) + p1 * np.log(np.sqrt(v1))) - 2 * (p0 * np.log(p0) + p1 * np.log(p1))
        if j < best:
            best, thr = j, c[i]
    return float(thr)


def gmm2(x: np.ndarray, iters: int = 200) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """1-D two-component Gaussian mixture (EM). Returns weights, means, sds, decision boundary."""
    mu = np.percentile(x, [5, 60]).astype(float)
    sd = np.array([x.std(), x.std()]) / 2
    w = np.array([0.2, 0.8])
    for _ in range(iters):
        pdf = w / (sd * np.sqrt(2 * np.pi)) * np.exp(-0.5 * ((x[:, None] - mu) / sd) ** 2)
        r = pdf / np.maximum(pdf.sum(1, keepdims=True), 1e-300)
        nk = r.sum(0)
        w, mu = nk / len(x), (r * x[:, None]).sum(0) / nk
        sd = np.sqrt((r * (x[:, None] - mu) ** 2).sum(0) / nk)
    grid = np.linspace(mu.min(), mu.max(), 2000)
    pg = w / (sd * np.sqrt(2 * np.pi)) * np.exp(-0.5 * ((grid[:, None] - mu) / sd) ** 2)
    lo = int(np.argmin(mu))
    boundary = grid[np.argmin(np.abs(pg[:, lo] - pg[:, 1 - lo]))]
    return w, mu, sd, float(boundary)


def rule(sar, land, perm, vv_diff=VV_DIFF, post_vv=POST_VV, vh_diff=None, min_patch=MIN_PATCH, post_vh=None):
    d = sar["post_vv"] - sar["pre_vv"]
    m = land & (d < vv_diff) & (sar["post_vv"] < post_vv)
    if vh_diff is not None:
        m &= (sar["post_vh"] - sar["pre_vh"]) < vh_diff
    if post_vh is not None:
        m &= sar["post_vh"] < post_vh
    m &= perm != 1
    return remove_small_patches(m, min_patch)


def n_patches(m):
    return ndimage.label(m, structure=np.ones((3, 3)))[1]


# ---------------------------------------------------------------- data
print("Loading rasters ...")
raw = {k: io.read_float(f) for k, f in
       {"pre_vv": P.PRE_VV, "post_vv": P.POST_VV, "pre_vh": P.PRE_VH, "post_vh": P.POST_VH}.items()}
perm, _ = io.read_uint8(P.PERMANENT_WATER)
crop, _ = io.read_uint8(P.CROPLAND)
aoi = io.aoi_mask()
valid = aoi & ~np.isnan(raw["pre_vv"]) & ~np.isnan(raw["post_vv"])
land = valid & (perm != 1)
permw = valid & (perm == 1)
print(f"AOI valid px {valid.sum():,}  land {land.sum():,}  permanent water {permw.sum():,} ({permw.sum()*HA:,.0f} ha)")

variants = {
    "none": raw,
    "lee5": {k: lee_filter_db(v, 5) for k, v in raw.items()},
    "lee7": {k: lee_filter_db(v, 7) for k, v in raw.items()},
    "median5": {k: median_filter_db(v, 5) for k, v in raw.items()},
}
S = variants["lee5"]

prof = io.grid_profile()
T = prof["transform"]
dev = gpd.read_file(P.DEV_POINTS).to_crs(P.CRS)
dr, dc = rasterio.transform.rowcol(T, dev.geometry.x.values, dev.geometry.y.values)
dr, dc = np.asarray(dr), np.asarray(dc)
labels = dev["label"].tolist()
ids = dev["point_id"].tolist() if "point_id" in dev else [f"DEV-{i+1:02d}" for i in range(len(dev))]


def dev_outcome(mask):
    out = {"TP": 0, "FN": 0, "TN": 0, "FP": 0, "unc_flooded": 0}
    for lab, r, c in zip(labels, dr, dc):
        f = bool(mask[r, c])
        if lab == "flooded":
            out["TP" if f else "FN"] += 1
        elif lab == "non_flooded":
            out["FP" if f else "TN"] += 1
        else:
            out["unc_flooded"] += int(f)
    return out


def fmt(o):
    return f"TP {o['TP']}/5 FN {o['FN']} TN {o['TN']}/4 FP {o['FP']} (uncertain mapped flooded: {o['unc_flooded']})"


# ---------------------------------------------------------------- 1. dev point table
print("\n=== 1. Dev points (Lee 5x5 filtered), margins to the rule ===")
print(f"{'id':7}{'label':12}{'preVV':>7}{'postVV':>7}{'dVV':>6}{'preVH':>7}{'postVH':>7}{'dVH':>6}"
      f"{'m_dVV':>7}{'m_post':>7}  wc crop")
wc, _ = io.read_uint8(P.WORLDCOVER)
dev_rows = []
for i, (lab, r, c) in enumerate(zip(labels, dr, dc)):
    v = {k: float(S[k][r, c]) for k in S}
    dvv, dvh = v["post_vv"] - v["pre_vv"], v["post_vh"] - v["pre_vh"]
    dev_rows.append((ids[i], lab, v, dvv, dvh))
    print(f"{ids[i]:7}{lab:12}{v['pre_vv']:7.1f}{v['post_vv']:7.1f}{dvv:6.1f}{v['pre_vh']:7.1f}{v['post_vh']:7.1f}"
          f"{dvh:6.1f}{VV_DIFF - dvv:7.1f}{POST_VV - v['post_vv']:7.1f}  {wc[r, c]:3d} {crop[r, c]}")
print("(m_dVV, m_post > 0 means the point passes that condition, value = margin in dB)")

# ---------------------------------------------------------------- 2. histograms / automatic thresholds
print("\n=== 2. Unlabelled image statistics (Lee 5x5, AOI land, permanent water excluded) ===")
idx = np.flatnonzero(land)
samp = RNG.choice(idx, size=min(400_000, idx.size), replace=False)
post_s = S["post_vv"].ravel()[samp]
d_s = (S["post_vv"] - S["pre_vv"]).ravel()[samp]
dvh_s = (S["post_vh"] - S["pre_vh"]).ravel()[samp]
post_s, d_s = post_s[np.isfinite(post_s)], d_s[np.isfinite(d_s)]
print(f"post VV: median {np.median(post_s):.2f}, p5 {np.percentile(post_s,5):.2f}, p1 {np.percentile(post_s,1):.2f}")
print(f"dVV    : median {np.median(d_s):+.2f}, share increase {np.mean(d_s > 0):.1%}, share < -3 dB {np.mean(d_s < -3):.1%}")
post_clip = post_s[(post_s > -30) & (post_s < 5)]
d_clip = d_s[(d_s > -15) & (d_s < 10)]
th = {
    "otsu_post": otsu(post_clip), "ki_post": kittler(post_clip),
    "otsu_d": otsu(d_clip), "ki_d": kittler(d_clip),
}
gw, gm, gs, gb = gmm2(RNG.choice(post_clip, 60_000, replace=False))
th["gmm_post"] = gb
print(f"post VV  Otsu {th['otsu_post']:.2f}  Kittler-Illingworth {th['ki_post']:.2f}  "
      f"GMM boundary {gb:.2f} (water comp mean {gm.min():.2f} sd {gs[np.argmin(gm)]:.2f} weight {gw[np.argmin(gm)]:.3f})")
print(f"dVV      Otsu {th['otsu_d']:.2f}  Kittler-Illingworth {th['ki_d']:.2f}")
# Otsu on the pixels that already look like water: a sharper split of the change
low = (S["post_vv"] < POST_VV) & land
d_low = (S["post_vv"] - S["pre_vv"])[low]
d_low = d_low[np.isfinite(d_low) & (d_low > -15) & (d_low < 10)]
th["otsu_d_lowpost"] = otsu(d_low)
th["ki_d_lowpost"] = kittler(d_low)
print(f"dVV among post VV < {POST_VV}: n={d_low.size:,}, Otsu {th['otsu_d_lowpost']:.2f}, KI {th['ki_d_lowpost']:.2f}, "
      f"share already dark before (dVV > -1): {np.mean(d_low > -1):.1%}")

# reference open water
pw_post = S["post_vv"][permw]
pw_pre = S["pre_vv"][permw]
pw_post_vh = S["post_vh"][permw]
print(f"\nPermanent water (n={permw.sum():,}): post VV median {np.nanmedian(pw_post):.2f}, p90 {np.nanpercentile(pw_post,90):.2f}, "
      f"p95 {np.nanpercentile(pw_post,95):.2f}; share < -15 dB {np.nanmean(pw_post < -15):.1%}; "
      f"post VH median {np.nanmedian(pw_post_vh):.2f}, p95 {np.nanpercentile(pw_post_vh,95):.2f}")
print(f"Permanent water pre VV median {np.nanmedian(pw_pre):.2f}")

# ---------------------------------------------------------------- 3. speckle comparison
print("\n=== 3. Speckle filter comparison (rule dVV<-3 & postVV<-15, perm excluded) ===")
spk = {}
for name, sar in variants.items():
    m1 = rule(sar, land, perm, min_patch=1)
    m20 = remove_small_patches(m1, MIN_PATCH)
    spk[name] = (m1.sum() * HA, n_patches(m1), m20.sum() * HA, n_patches(m20), dev_outcome(m20))
    print(f"{name:8} no-min: {m1.sum()*HA:9.1f} ha {n_patches(m1):6d} patches | min20: {m20.sum()*HA:9.1f} ha "
          f"{n_patches(m20):5d} patches | dev {fmt(spk[name][4])}")

# ---------------------------------------------------------------- 4. VH condition
print("\n=== 4. VH condition (Lee 5x5) ===")
base = rule(S, land, perm)
d_vh = S["post_vh"] - S["pre_vh"]
print(f"dVH among VV-flagged px: median {np.nanmedian(d_vh[base]):+.2f}, p25 {np.nanpercentile(d_vh[base],25):+.2f}, "
      f"p75 {np.nanpercentile(d_vh[base],75):+.2f}; share dVH > 0: {np.nanmean(d_vh[base] > 0):.1%}")
print(f"post VH among VV-flagged px: median {np.nanmedian(S['post_vh'][base]):.2f}")
vh_res = [("VV only", base.sum() * HA, n_patches(base), dev_outcome(base))]
for t in (0.0, -1.0, -2.0, -3.0, -4.0):
    m = rule(S, land, perm, vh_diff=t)
    vh_res.append((f"dVH < {t:+.0f}", m.sum() * HA, n_patches(m), dev_outcome(m)))
for t in (-20.0, -22.0, -24.0):
    m = rule(S, land, perm, post_vh=t)
    vh_res.append((f"postVH < {t:.0f}", m.sum() * HA, n_patches(m), dev_outcome(m)))
for name, ha, npch, o in vh_res:
    print(f"{name:14} {ha:9.1f} ha {npch:5d} patches | dev {fmt(o)}  ({ha / vh_res[0][1]:.0%} of VV-only)")
# cropland vs non-cropland split of the flagged area (wet-soil risk sits on cropland)
for name, m in [("VV only", base), ("dVH<-1", rule(S, land, perm, vh_diff=-1.0))]:
    print(f"  {name}: on cropland {(m & (crop == 1)).sum()*HA:,.0f} ha, elsewhere {(m & (crop != 1)).sum()*HA:,.0f} ha")
# Isolated small detections are where wet soil usually shows up: dVH distribution by patch size
lab, n = ndimage.label(base, structure=np.ones((3, 3)))
sizes = np.bincount(lab.ravel())
big = sizes[lab] >= 1000  # >= 10 ha patches
print(f"  dVH median in patches >=10 ha: {np.nanmedian(d_vh[base & big]):+.2f} | in patches <10 ha: "
      f"{np.nanmedian(d_vh[base & ~big]):+.2f}; area in patches >=10 ha {(base & big).sum()*HA:,.0f} ha")

# ---------------------------------------------------------------- 5. min patch
print("\n=== 5. Minimum patch size (Lee 5x5) ===")
m1 = rule(S, land, perm, min_patch=1)
mp_res = []
for mp in (1, 5, 10, 20, 50, 100, 200):
    m = remove_small_patches(m1, mp)
    mp_res.append((mp, m.sum() * HA, n_patches(m), dev_outcome(m)))
    print(f"min {mp:4d} px ({mp*HA:5.2f} ha): {m.sum()*HA:9.1f} ha {n_patches(m):5d} patches | dev {fmt(mp_res[-1][3])}")

# ---------------------------------------------------------------- 6. sensitivity grid
print("\n=== 6. Sensitivity (Lee 5x5, min 20 px): area ha ===")
dvs = [-2.0, -2.5, -3.0, -3.5, -4.0]
pvs = [-14.0, -15.0, -16.0]
grid = np.zeros((len(pvs), len(dvs)))
grid_dev = {}
for i, pv in enumerate(pvs):
    for j, dv in enumerate(dvs):
        m = rule(S, land, perm, vv_diff=dv, post_vv=pv)
        grid[i, j] = m.sum() * HA
        grid_dev[(pv, dv)] = dev_outcome(m)
print("post\\dVV " + "".join(f"{d:>9.1f}" for d in dvs))
for i, pv in enumerate(pvs):
    print(f"{pv:8.1f} " + "".join(f"{grid[i, j]:9.0f}" for j in range(len(dvs))))
print("dev outcomes:")
for k, o in grid_dev.items():
    print(f"  post<{k[0]} dVV<{k[1]}: {fmt(o)}")

# ---------------------------------------------------------------- 7. reservoir / drawdown + main body
print("\n=== 7. Reservoir drawdown check and main flood body ===")
plab, pn = ndimage.label(perm == 1, structure=np.ones((3, 3)))
psz = np.bincount(plab.ravel())
psz[0] = 0
res_id = int(np.argmax(psz))
reservoir = plab == res_id
print(f"Largest permanent-water body: {psz[res_id]*HA:,.0f} ha (whole grid), inside AOI {(reservoir & aoi).sum()*HA:,.0f} ha")
d_full = S["post_vv"] - S["pre_vv"]
inside_inc = reservoir & aoi & (d_full > 3)
inside_dec = reservoir & aoi & (d_full < VV_DIFF)
print(f"  inside it: dVV > +3 dB {inside_inc.sum()*HA:,.0f} ha (drawdown margins), dVV < -3 dB {inside_dec.sum()*HA:,.0f} ha "
      f"— both excluded by permanent_water_mask")
ring = ndimage.binary_dilation(reservoir, iterations=30) & ~reservoir & aoi  # 300 m ring
print(f"  300 m ring around it (in AOI): {ring.sum()*HA:,.0f} ha; dVV > +3 dB {(ring & (d_full > 3)).sum()*HA:,.0f} ha; "
      f"mapped as new flood {(ring & base).sum()*HA:,.0f} ha")
print(f"  any mapped flood on permanent water: {(base & (perm == 1)).sum()} px")
fl, fn = ndimage.label(base, structure=np.ones((3, 3)))
fsz = np.bincount(fl.ravel())
fsz[0] = 0
order = np.argsort(fsz)[::-1][:5]
tr = Transformer.from_crs(P.CRS, "EPSG:4326", always_xy=True)
print(f"Total {base.sum()*HA:,.1f} ha in {fn} patches; 5 largest:")
for k in order:
    rr, cc = np.nonzero(fl == k)
    x, y = rasterio.transform.xy(T, rr.mean(), cc.mean())
    lon, lat = tr.transform(x, y)
    print(f"  patch {k}: {fsz[k]*HA:8.1f} ha ({fsz[k]/base.sum():.0%}), centroid {lat:.4f}N {lon:.4f}E")

# ---------------------------------------------------------------- figures
# Fig 1: histograms
fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
ax[0].hist(post_clip, bins=200, density=True, color="#8a8a8a", alpha=0.8, label="AOI land, post 2020-05-05")
pw = pw_post[np.isfinite(pw_post)]
ax[0].hist(pw[(pw > -30) & (pw < 5)], bins=120, density=True, histtype="step", color="#1f5fbf", lw=1.5,
           label="permanent water (reference)")
for k, c, ls in [("otsu_post", "k", "--"), ("ki_post", "purple", ":"), ("gmm_post", "orange", "-.")]:
    ax[0].axvline(th[k], color=c, ls=ls, lw=1, label=f"{k} {th[k]:.1f} dB")
ax[0].axvline(POST_VV, color="red", lw=2, label=f"chosen {POST_VV} dB")
ax[0].set(xlabel="post VV (dB, Lee 5x5)", ylabel="density", title="Post-event VV backscatter")
ax[0].legend(fontsize=8)
ax[1].hist(d_clip, bins=200, density=True, color="#8a8a8a", alpha=0.8, label="all AOI land")
ax[1].hist(d_low, bins=150, density=True, histtype="step", color="#1f5fbf", lw=1.5, label=f"pixels with post VV < {POST_VV}")
for k, c, ls in [("otsu_d_lowpost", "k", "--"), ("ki_d", "purple", ":")]:
    ax[1].axvline(th[k], color=c, ls=ls, lw=1, label=f"{k} {th[k]:.1f} dB")
ax[1].axvline(VV_DIFF, color="red", lw=2, label=f"chosen {VV_DIFF} dB")
ax[1].axvline(0, color="k", lw=0.5)
ax[1].set(xlabel="post − pre VV (dB, Lee 5x5)", title="Change 2020-04-23 → 2020-05-05 (decrease = new water)")
ax[1].legend(fontsize=8)
fig.tight_layout()
fig.savefig(FIG / "01_histograms_thresholds.png", dpi=130)

# Fig 2: sensitivity + min patch
fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
im = ax[0].imshow(grid, cmap="Blues", aspect="auto")
ax[0].set_xticks(range(len(dvs)), [f"{d}" for d in dvs])
ax[0].set_yticks(range(len(pvs)), [f"{p}" for p in pvs])
for i in range(len(pvs)):
    for j in range(len(dvs)):
        o = grid_dev[(pvs[i], dvs[j])]
        ax[0].text(j, i, f"{grid[i, j]:,.0f} ha\nTP{o['TP']} FP{o['FP']}", ha="center", va="center", fontsize=8,
                   color="white" if grid[i, j] > grid.mean() else "black")
ax[0].set(xlabel="ΔVV threshold (dB)", ylabel="post VV threshold (dB)", title="Flooded area sensitivity (dev TP/FP)")
mps = [r[0] for r in mp_res]
ax[1].plot(mps, [r[1] for r in mp_res], "o-", color="#1f5fbf")
ax[1].set(xscale="log", xlabel="min patch (pixels, 1 px = 0.01 ha)", ylabel="flooded area (ha)",
          title="Minimum patch size")
ax2 = ax[1].twinx()
ax2.plot(mps, [r[2] for r in mp_res], "s--", color="#c0392b")
ax2.set_ylabel("number of patches", color="#c0392b")
ax[1].axvline(MIN_PATCH, color="k", ls=":", lw=1)
fig.tight_layout()
fig.savefig(FIG / "02_sensitivity_minpatch.png", dpi=130)

# Fig 3: overview map of the FINAL mask written by the pipeline (falls back to the VV-only base rule)
final = io.read_flood_mask()[0] if P.OUT_FLOOD_MASK.exists() else base
step = 3
fig, ax = plt.subplots(figsize=(8, 8.3))
bg = np.where(valid, S["post_vv"], np.nan)[::step, ::step]
ext = (prof["transform"].c, prof["transform"].c + prof["width"] * 10,
       prof["transform"].f - prof["height"] * 10, prof["transform"].f)
ax.imshow(bg, cmap="gray", vmin=-22, vmax=0, extent=ext)
ax.imshow(np.ma.masked_where(~(perm == 1)[::step, ::step], np.ones_like(bg)), cmap="cool", alpha=0.6, extent=ext)
ax.imshow(np.ma.masked_where(~final[::step, ::step], np.ones_like(bg)), cmap="autumn", alpha=0.75, extent=ext)
io.aoi_gdf().boundary.plot(ax=ax, color="yellow", lw=1)
for (pid, lab, *_), geom in zip(dev_rows, dev.geometry):
    col = {"flooded": "red", "non_flooded": "lime"}.get(lab, "white")
    ax.plot(geom.x, geom.y, "o", ms=8, mfc=col, mec="k")
    ax.annotate(pid, (geom.x, geom.y), xytext=(4, 4), textcoords="offset points", color="w", fontsize=7)
ax.set_title(f"Likely new flood, final mask (orange, {final.sum()*HA:,.0f} ha) vs permanent water (cyan)\n"
             "Background: S1A VV 2020-05-05, Lee 5x5. Dev points: red flooded / green non-flooded / white uncertain",
             fontsize=9)
ax.set_xlabel("Easting (m, EPSG:32642)")
ax.set_ylabel("Northing (m)")
fig.tight_layout()
fig.savefig(FIG / "03_overview_map.png", dpi=130)

# Fig 4: dev points scatter
fig, ax = plt.subplots(figsize=(6, 5))
dd = d_s[: 40_000]
pp = S["post_vv"].ravel()[samp][: 40_000]
ok = np.isfinite(dd) & np.isfinite(pp)
ax.scatter(dd[ok], pp[ok], s=1, c="#bbbbbb", label="AOI land sample")
for pid, lab, v, dvv, dvh in dev_rows:
    col = {"flooded": "red", "non_flooded": "green"}.get(lab, "black")
    ax.scatter(dvv, v["post_vv"], s=60, c=col, edgecolor="k", zorder=3)
    ax.annotate(pid[-2:], (dvv, v["post_vv"]), xytext=(4, 2), textcoords="offset points", fontsize=8)
ax.axvline(VV_DIFF, color="red")
ax.axhline(POST_VV, color="red")
ax.fill_between([-15, VV_DIFF], -30, POST_VV, color="red", alpha=0.07, label="mapped as new flood")
ax.set(xlim=(-15, 12), ylim=(-28, 2), xlabel="ΔVV post − pre (dB)", ylabel="post VV (dB)",
       title="Decision space with the 10 dev points (Lee 5x5)")
ax.legend(fontsize=8, loc="lower right")
fig.tight_layout()
fig.savefig(FIG / "04_dev_decision_space.png", dpi=130)
print(f"\nFigures written to {FIG}")

# ---------------------------------------------------------------- 8. recommended config, +-1 dB
print("\n=== 8. Recommended config (Lee 5x5, dVV<-3, postVV<-15, dVH<-1, min 20 px) +-1 dB ===")
rec = rule(S, land, perm, vh_diff=-1.0)
print(f"recommended: {rec.sum()*HA:,.1f} ha, {n_patches(rec)} patches, dev {fmt(dev_outcome(rec))}")
for name, kw in [("dVV -2", dict(vv_diff=-2.0)), ("dVV -4", dict(vv_diff=-4.0)),
                 ("postVV -14", dict(post_vv=-14.0)), ("postVV -16", dict(post_vv=-16.0)),
                 ("dVH 0", dict(vh_diff=0.0)), ("dVH -2", dict(vh_diff=-2.0)),
                 ("min 10 px", dict(min_patch=10)), ("min 50 px", dict(min_patch=50))]:
    kw = {"vh_diff": -1.0, **kw}
    m = rule(S, land, perm, **kw)
    print(f"  {name:11}: {m.sum()*HA:9.1f} ha ({m.sum()/rec.sum()-1:+.1%}) dev {fmt(dev_outcome(m))}")
print(f"  removed by the VH check: {(base & ~rec).sum()*HA:,.0f} ha; of it on cropland "
      f"{(base & ~rec & (crop == 1)).sum()*HA:,.0f} ha; in patches <10 ha {(base & ~rec & ~big).sum()*HA:,.0f} ha")
