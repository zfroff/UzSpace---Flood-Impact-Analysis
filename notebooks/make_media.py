"""Video / slide assets for the Sardoba flood presentation.

Reads only finished outputs (outputs/) and the data pack, so it can be re-run after the
pipeline at any time. Rasters are block-averaged (in linear power) for speed and to tame speckle.

Run from the repo root:
    python notebooks/make_media.py

Writes to notebooks/media/:
    before_after.gif      3-frame loop with short cross-fades, 1280 px wide
    swipe_frames/         1920x1080 PNG image sequence, pre -> post swipe
    hero_map.png          1920x1080 final map
    key_numbers.png       1920x1080 headline numbers card
    method_diagram.png    1920x1080 pipeline flow diagram
    validation_map.png    1920x1080 map of the 36 validation points
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.flood import io  # noqa: E402  (imports geo_env before rasterio/geopandas)
from src.common import paths as P  # noqa: E402

import re  # noqa: E402

import geopandas as gpd  # noqa: E402
import imageio.v3 as iio  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import logging  # noqa: E402

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402
from PIL import Image  # noqa: E402

MEDIA = ROOT / "notebooks" / "media"
SWIPE_DIR = MEDIA / "swipe_frames"

DS = 2  # display downsample factor (10 m -> 20 m)
DB_LO, DB_HI = -22.0, -3.0  # common grey stretch for pre and post

# palette
BG = "#0e141b"
PANEL = "#16202b"
FG = "#f2f5f8"
MUTED = "#9aa7b4"
FLOOD = "#ff8a1f"
PERM = "#22d3ee"
ROAD = "#ff2d2d"

CAT_ORDER = [
    ("correctly_detected_flooding", "Correctly detected flooding", "#2ee06f"),
    ("false_positives", "False positives", "#ff3b5c"),
    ("missed_flooding", "Missed flooding", "#ffd60a"),
    ("correctly_non_flooded", "Correctly non-flooded", "#4f8dff"),
    ("uncertain_cases", "Uncertain cases", "#d9d9d9"),
]
CREDIT = ("Contains modified Copernicus Sentinel data 2020; ESA WorldCover; JRC GSW; "
          "© OpenStreetMap contributors")

plt.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"],
    "axes.unicode_minus": True,
    "savefig.facecolor": BG,
})

W, H = 1920, 1080
DPI = 100


# ----------------------------------------------------------------------------- data
def block_mean(a: np.ndarray, f: int) -> np.ndarray:
    h, w = (a.shape[0] // f) * f, (a.shape[1] // f) * f
    return np.nanmean(a[:h, :w].reshape(h // f, f, w // f, f), axis=(1, 3))


def sar_display(path: Path) -> np.ndarray:
    db = io.read_float(path)
    lin = 10 ** (db / 10.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        d = 10 * np.log10(block_mean(lin, DS))
    g = np.clip((d - DB_LO) / (DB_HI - DB_LO), 0, 1)
    return np.nan_to_num(g, nan=0.0) ** 0.9


def frac(mask: np.ndarray) -> np.ndarray:
    return block_mean(mask.astype("float32"), DS)


def load():
    flood, valid = io.read_flood_mask()
    perm, _ = io.read_uint8(P.PERMANENT_WATER)
    prof = io.grid_profile()
    t = prof["transform"]
    h, w = (prof["height"] // DS) * DS, (prof["width"] // DS) * DS
    extent = (t.c, t.c + w * t.a, t.f + h * t.e, t.f)  # left, right, bottom, top
    d = {
        "pre": sar_display(P.PRE_VV),
        "post": sar_display(P.POST_VV),
        "flood": frac(flood & valid),
        "perm": frac(perm == 1),
        "extent": extent,
        "aoi": io.aoi_gdf(),
        "summary": pd.read_csv(P.OUT_SUMMARY).set_index("metric")["value"],
        "range": pd.read_csv(ROOT / "outputs" / "flood_area_range.csv").set_index("metric")["value"],
        "s2": pd.to_numeric(pd.read_csv(ROOT / "outputs" / "s2_crosscheck.csv").set_index("metric")["value"],
                            errors="coerce"),
        "val": pd.read_csv(P.OUT_VALIDATION),
        "prio": pd.read_csv(P.OUT_PRIORITY),
        "roads": gpd.read_file(P.OUT_EXPOSED_ROADS),
    }
    vp = gpd.read_file(P.VAL_POINTS_GPKG).to_crs(P.CRS)
    d["valpts"] = vp[["point_id", "geometry"]].merge(d["val"], on="point_id")
    pr = gpd.GeoDataFrame(d["prio"], geometry=gpd.points_from_xy(d["prio"].lon, d["prio"].lat),
                          crs=P.CRS_LATLON).to_crs(P.CRS)
    d["prio_gdf"] = pr.sort_values("priority_rank")
    return d


def rgb_grey(g: np.ndarray, dim: float = 1.0) -> np.ndarray:
    return np.repeat((g * dim)[..., None], 3, axis=2)


def overlay(rgb: np.ndarray, f: np.ndarray, color: str, alpha: float = 0.9) -> np.ndarray:
    c = np.array(matplotlib.colors.to_rgb(color))
    a = (np.clip(f * 1.6, 0, 1) * alpha)[..., None]
    return rgb * (1 - a) + c * a


def flood_rgb(d, base="post", dim=0.85):
    rgb = rgb_grey(d[base], dim)
    rgb = overlay(rgb, d["perm"], PERM, 0.85)
    return overlay(rgb, d["flood"], FLOOD, 0.9)


# --------------------------------------------------------------------------- helpers
def new_fig(w=W, h=H, bg=BG):
    fig = plt.figure(figsize=(w / DPI, h / DPI), dpi=DPI)
    fig.patch.set_facecolor(bg)
    return fig


def map_axes(fig, left_px, bottom_px, size_h_px, extent):
    """Axes with the map's true aspect, placed in pixels."""
    l, r, b, t = extent
    wpx = size_h_px * (r - l) / (t - b)
    ax = fig.add_axes([left_px / fig.bbox.width, bottom_px / fig.bbox.height,
                       wpx / fig.bbox.width, size_h_px / fig.bbox.height])
    ax.set_xlim(l, r)
    ax.set_ylim(b, t)
    ax.set_axis_off()
    return ax, wpx


def save(fig, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, facecolor=fig.get_facecolor())
    plt.close(fig)
    print(f"  {path.relative_to(ROOT)}  {path.stat().st_size / 1e6:.2f} MB")


def fig_to_array(fig) -> np.ndarray:
    fig.canvas.draw()
    a = np.asarray(fig.canvas.buffer_rgba())[..., :3].copy()
    plt.close(fig)
    return a


def scale_bar(ax, km=5, x0f=0.04, y0f=0.04, color="white"):
    l, r, b, t = *ax.get_xlim(), *ax.get_ylim()
    x0, y0 = l + (r - l) * x0f, b + (t - b) * y0f
    seg = km * 1000 / 5
    ax.add_patch(Rectangle((x0 - (r - l) * 0.02, y0 - (t - b) * 0.015), km * 1000 + (r - l) * 0.06,
                           (t - b) * 0.06, facecolor="black", alpha=0.55, edgecolor="none", zorder=19))
    for i in range(5):
        ax.add_patch(Rectangle((x0 + i * seg, y0), seg, (t - b) * 0.008,
                               facecolor=color if i % 2 == 0 else "#222", edgecolor=color, lw=1, zorder=20))
    for v in (0, km):
        ax.text(x0 + v * 1000, y0 + (t - b) * 0.018, f"{v}" if v == 0 else f"{v} km", color=color,
                ha="center", va="bottom", fontsize=13, zorder=20, fontweight="semibold")


def north_arrow(ax, xf=0.94, yf=0.90, color="white"):
    ax.add_patch(Rectangle((xf - 0.03, yf - 0.06), 0.06, 0.135, transform=ax.transAxes, facecolor="black",
                           alpha=0.55, edgecolor="none", zorder=19))
    ax.annotate("", xy=(xf, yf + 0.06), xytext=(xf, yf - 0.005), xycoords="axes fraction",
                arrowprops=dict(facecolor=color, edgecolor=color, width=5, headwidth=18, headlength=18),
                zorder=20)
    ax.text(xf, yf - 0.02, "N", transform=ax.transAxes, ha="center", va="top", color=color,
            fontsize=20, fontweight="bold", zorder=20)


def aoi_outline(ax, d, color="white", lw=1.2):
    d["aoi"].boundary.plot(ax=ax, color=color, lw=lw, zorder=5)


def fmt(x, nd=0):
    return f"{x:,.{nd}f}"


# ----------------------------------------------------------------------- 1. GIF
def make_gif(d):
    gw, gh = 1280, 720
    pre = rgb_grey(d["pre"])
    post = rgb_grey(d["post"])
    post_fl = flood_rgb(d)
    states = [
        (pre, "23 April 2020", "BEFORE", "Sentinel-1A radar (VV), 8 days before the breach", False),
        (post, "5 May 2020", "AFTER", "Sentinel-1A radar (VV), 4 days after the 1 May breach", False),
        (post_fl, "5 May 2020", "LIKELY NEW FLOOD",
         f"{fmt(d['summary']['likely_newly_flooded_area'])} ha mapped from the radar change", True),
    ]

    def frame(img, date, tag, sub, legend):
        fig = new_fig(gw, gh)
        ax, wpx = map_axes(fig, 14, 14, gh - 28, d["extent"])
        ax.imshow(img, extent=d["extent"], interpolation="antialiased")
        aoi_outline(ax, d, lw=0.8)
        x0 = (14 + wpx + 40) / gw
        fig.text(x0, 0.86, tag, color=FLOOD if legend else MUTED, fontsize=24, fontweight="bold")
        fig.text(x0, 0.70, date, color=FG, fontsize=50, fontweight="bold")
        fig.text(x0, 0.62, sub, color=MUTED, fontsize=15, wrap=True)
        if legend:
            for i, (c, lab) in enumerate([(FLOOD, "Likely new flooding"), (PERM, "Permanent water")]):
                y = 0.46 - i * 0.075
                fig.patches.append(Rectangle((x0, y), 0.025, 0.045, color=c, transform=fig.transFigure))
                fig.text(x0 + 0.035, y + 0.022, lab, color=FG, fontsize=20, va="center")
        fig.text(x0, 0.12, "Sardoba Dam breach, Syrdarya, Uzbekistan", color=FG, fontsize=17,
                 fontweight="semibold")
        fig.text(x0, 0.06, "Contains modified Copernicus Sentinel data 2020", color=MUTED, fontsize=11)
        return fig_to_array(fig)

    keys = [frame(*s) for s in states]
    frames, durs = [], []
    n_fade = 3
    for i, k in enumerate(keys):
        frames.append(k)
        durs.append(1500)
        nxt = keys[(i + 1) % len(keys)]
        for j in range(1, n_fade + 1):
            a = j / (n_fade + 1)
            frames.append((k * (1 - a) + nxt * a).astype("uint8"))
            durs.append(90)
    # one shared palette keeps colours stable and the file small
    pal_src = Image.fromarray(np.concatenate(keys, axis=0)).quantize(colors=128, method=Image.MEDIANCUT)
    pil = [Image.fromarray(f).quantize(palette=pal_src, dither=Image.Dither.NONE) for f in frames]
    out = MEDIA / "before_after.gif"
    pil[0].save(out, save_all=True, append_images=pil[1:], duration=durs, loop=0, optimize=True,
                disposal=1)
    print(f"  {out.relative_to(ROOT)}  {out.stat().st_size / 1e6:.2f} MB  ({len(frames)} frames)")


# ------------------------------------------------------------------- 2. swipe frames
def make_swipe(d, n=21):
    SWIPE_DIR.mkdir(parents=True, exist_ok=True)
    for old in SWIPE_DIR.glob("swipe_*.*"):
        old.unlink()
    from PIL import ImageDraw

    l, r, b, t = d["extent"]
    map_h = H - 40
    wpx = map_h * (r - l) / (t - b)
    left_px = (W - wpx) / 2

    def base(img):
        """Full 1920x1080 frame with one date's map; side panels are identical in both."""
        fig = new_fig()
        ax, _ = map_axes(fig, left_px, 20, map_h, d["extent"])
        ax.imshow(img, extent=d["extent"], interpolation="antialiased", cmap="gray", vmin=0, vmax=1)
        aoi_outline(ax, d, lw=0.8)
        for side, (tag, date, col) in enumerate([("BEFORE", "23 Apr 2020", MUTED),
                                                 ("AFTER", "5 May 2020", FLOOD)]):
            xc = (left_px / 2) if side == 0 else (W - left_px / 2)
            fig.text(xc / W, 0.60, tag, color=col, fontsize=30, fontweight="bold", ha="center")
            fig.text(xc / W, 0.53, date.replace(" 2020", "\n2020"), color=FG, fontsize=34,
                     fontweight="bold", ha="center", va="top", linespacing=1.1)
            fig.text(xc / W, 0.36, "Sentinel-1A VV", color=MUTED, fontsize=16, ha="center")
            fig.text(xc / W, 0.31, "left of the line" if side == 0 else "right of the line", color=MUTED,
                     fontsize=14, ha="center")
        fig.text(left_px / 2 / W, 0.03, "Contains modified Copernicus\nSentinel data 2020", color=MUTED,
                 fontsize=11, ha="center")
        return fig_to_array(fig)

    fr_pre, fr_post = base(d["pre"]), base(d["post"])
    cols = np.arange(W)[None, :, None]
    cy = H // 2
    for k in range(n):
        # divider sweeps right -> left (eased): left of it = before, right of it = after
        u = k / (n - 1)
        fpos = 1 - (3 * u * u - 2 * u * u * u)
        xpx = int(round(left_px + fpos * wpx))
        frame = np.where(cols < xpx, fr_pre, fr_post).astype("uint8")
        im = Image.fromarray(frame)
        if 0 < k < n - 1:
            dr = ImageDraw.Draw(im)
            dr.rectangle([xpx - 2, 20, xpx + 1, H - 20], fill="white")
            dr.ellipse([xpx - 22, cy - 22, xpx + 22, cy + 22], fill="white", outline="#333333", width=2)
            dr.polygon([(xpx - 15, cy), (xpx - 5, cy - 9), (xpx - 5, cy + 9)], fill="#222222")
            dr.polygon([(xpx + 15, cy), (xpx + 5, cy - 9), (xpx + 5, cy + 9)], fill="#222222")
        im.convert("RGB").save(SWIPE_DIR / f"swipe_{k:03d}.jpg", quality=90)
    tot = sum(p.stat().st_size for p in SWIPE_DIR.glob("*.jpg"))
    print(f"  {SWIPE_DIR.relative_to(ROOT)}/  {n} frames, {tot / 1e6:.1f} MB total")


def save_quiet(fig, path):
    fig.savefig(path, dpi=DPI, facecolor=fig.get_facecolor())
    plt.close(fig)


# ---------------------------------------------------------------------- 3. hero map
def short_label(row) -> str:
    s = row.priority_reason
    m = re.match(r"Flooded ([\d.]+) km of (.+?) \(drivable\)", s)
    if m:
        name = re.sub(r"\s*\((OSM way \d+|[^)]*road)\)", "", m.group(2)).replace("unnamed ", "")
        name = name[0].upper() + name[1:]
        return f"{name}: {float(m.group(1)):.1f} km under water"
    m = re.match(r"Settlement at the flood margin: ([\d.]+) ha", s)
    if m:
        return f"Settlement edge: {float(m.group(1)):.0f} ha built-up nearby"
    m = re.match(r"Large contiguous flooded cropland block of ([\d.]+) ha", s)
    if m:
        return f"Flooded cropland block: {float(m.group(1)):.0f} ha"
    if s.startswith("High-impact uncertain"):
        m = re.search(r"beside (.+?);", s)
        return f"Uncertain zone beside {m.group(1) if m else 'road'}: field check"
    return row.asset_type


def spread_labels(xy: np.ndarray, min_d: float, iters=200) -> np.ndarray:
    """Push label anchors apart (in map units) so numbered markers do not overlap."""
    pos = xy.astype(float).copy()
    for _ in range(iters):
        moved = False
        for i in range(len(pos)):
            for j in range(i + 1, len(pos)):
                v = pos[j] - pos[i]
                dist = np.hypot(*v)
                if dist < min_d:
                    v = v / dist if dist > 1e-6 else np.array([1.0, 0.0])
                    push = (min_d - dist) / 2 + 1
                    pos[i] -= v * push
                    pos[j] += v * push
                    moved = True
        if not moved:
            break
    return pos


def make_hero(d):
    fig = new_fig()
    l, r, b, t = d["extent"]
    ax, wpx = map_axes(fig, 30, 30, H - 60, d["extent"])
    ax.imshow(flood_rgb(d, dim=0.8), extent=d["extent"], interpolation="antialiased")
    aoi_outline(ax, d, lw=1)
    rd = d["roads"][d["roads"].is_drivable.astype(bool)]
    rd.plot(ax=ax, color="black", lw=5.0, zorder=6)
    rd.plot(ax=ax, color=ROAD, lw=3.0, zorder=7)

    pr = d["prio_gdf"]
    xy = np.c_[pr.geometry.x, pr.geometry.y]
    m_per_px = (t - b) / (H - 60)
    lab = spread_labels(xy, 30 * m_per_px)
    for (x, y), (lx, ly), rank in zip(xy, lab, pr.priority_rank):
        if np.hypot(lx - x, ly - y) > 2 * m_per_px:
            ax.plot([x, lx], [y, ly], color="white", lw=1.4, zorder=8)
            ax.plot(x, y, "o", ms=5, mfc="white", mec="black", zorder=9)
        ax.plot(lx, ly, "o", ms=24, mfc="#111827", mec="white", mew=2, zorder=10, clip_on=False)
        ax.text(lx, ly, str(rank), color="white", fontsize=12, fontweight="bold", ha="center",
                va="center", zorder=11, clip_on=False)
    scale_bar(ax, km=5)
    north_arrow(ax, xf=0.06, yf=0.86)

    # right panel
    x0 = (30 + wpx + 50) / W
    fig.text(x0, 0.95, "Sardoba Dam breach —\nlikely new flooding, 5 May 2020", color=FG,
             fontsize=30, fontweight="bold", va="top", linespacing=1.15)
    s = d["summary"]
    fig.text(x0, 0.825,
             f"Sentinel-1A radar, 23 Apr vs 5 May 2020 (breach 1 May). "
             f"{fmt(s['likely_newly_flooded_area'])} ha likely newly flooded,\n"
             f"{fmt(s['potentially_exposed_cropland'])} ha cropland and "
             f"{s['potentially_exposed_drivable_roads']:.1f} km drivable roads potentially exposed.",
             color=MUTED, fontsize=14, va="top", linespacing=1.4)

    # legend
    ly0 = 0.70
    items = [("patch", FLOOD, "Likely new flooding"), ("patch", PERM, "Permanent water (excluded)"),
             ("line", ROAD, "Exposed drivable roads (indicative, OSM)"), ("marker", None,
                                                                         "Priority location (rank)")]
    for i, (kind, c, txt) in enumerate(items):
        y = ly0 - i * 0.04
        if kind == "patch":
            fig.patches.append(Rectangle((x0, y - 0.012), 0.022, 0.026, color=c, transform=fig.transFigure))
        elif kind == "line":
            fig.lines.append(plt.Line2D([x0, x0 + 0.022], [y + 0.001] * 2, color=ROAD, lw=4,
                                        transform=fig.transFigure))
        else:
            fig.lines.append(plt.Line2D([x0 + 0.011], [y + 0.001], marker="o", ms=17, mfc="#111827",
                                        mec="white", mew=2, transform=fig.transFigure))
            fig.text(x0 + 0.011, y + 0.001, "1", color="white", fontsize=9, ha="center", va="center",
                     fontweight="bold")
        fig.text(x0 + 0.032, y + 0.001, txt, color=FG, fontsize=15, va="center")

    # priority list
    py0 = 0.47
    fig.text(x0, py0 + 0.035, "Priority locations", color=FG, fontsize=17, fontweight="bold")
    rows = list(pr.itertuples())
    for i, row in enumerate(rows):
        y = py0 - i * 0.0272
        fig.text(x0 + 0.012, y, f"{row.priority_rank}", color=FLOOD, fontsize=12.5, fontweight="bold",
                 ha="right", va="center")
        conf = "" if row.confidence == "medium" else f"  [{row.confidence}]"
        fig.text(x0 + 0.02, y, short_label(row) + conf, color=FG, fontsize=12.5, va="center")

    fig.text(x0, 0.045, "Inside the footprint = potentially exposed, not confirmed damaged. "
             "Road totals indicative (OSM postdates 2020).", color=MUTED, fontsize=11.5)
    fig.text(x0, 0.018, CREDIT, color=MUTED, fontsize=11.5)
    save(fig, MEDIA / "hero_map.png")


# ------------------------------------------------------------------ 4. key numbers
def make_key_numbers(d):
    s, rg, s2 = d["summary"], d["range"], d["s2"]
    fig = new_fig()
    fig.text(0.05, 0.92, "Sardoba Dam breach — what the radar shows", color=FG, fontsize=36,
             fontweight="bold", va="top")
    fig.text(0.05, 0.845, "Sentinel-1A, 23 Apr vs 5 May 2020 (breach 1 May)  ·  "
             "inside the pilot area  ·  potentially exposed, not confirmed damage",
             color=MUTED, fontsize=17, va="top")
    tiles = [
        (fmt(s["likely_newly_flooded_area"]), "ha", "likely newly flooded",
         f"range {fmt(rg['conservative_estimate_ha'])}–{fmt(rg['liberal_estimate_ha'])} ha by confidence",
         FLOOD),
        (fmt(s["potentially_exposed_cropland"]), "ha", "cropland potentially exposed",
         f"{s['potentially_exposed_cropland'] / s['likely_newly_flooded_area'] * 100:.0f}% of the flooded area",
         "#7bd88f"),
        (f"{s['potentially_exposed_drivable_roads']:.1f}", "km", "drivable roads under water",
         "indicative: OSM data postdates 2020", ROAD),
        (f"{s['potentially_exposed_all_roads']:.1f}", "km", "all roads incl. tracks",
         "indicative: OSM data postdates 2020", "#c9a7ff"),
    ]
    tw, gap, x = 0.2075, 0.0175, 0.05
    for i, (val, unit, lab, sub, col) in enumerate(tiles):
        xi = x + i * (tw + gap)
        fig.patches.append(FancyBboxPatch((xi, 0.43), tw, 0.33, boxstyle="round,pad=0,rounding_size=0.012",
                                          facecolor=PANEL, edgecolor="none", transform=fig.transFigure))
        fig.patches.append(Rectangle((xi, 0.43), 0.006, 0.33, color=col, transform=fig.transFigure))
        t = fig.text(xi + 0.025, 0.66, val, color=FG, fontsize=60, fontweight="bold", va="center")
        fig.canvas.draw()
        bb = t.get_window_extent().transformed(fig.transFigure.inverted())
        fig.text(bb.x1 + 0.006, 0.635, unit, color=col, fontsize=30, fontweight="bold", va="center")
        fig.text(xi + 0.025, 0.545, lab, color=FG, fontsize=17.5, va="center", fontweight="semibold")
        fig.text(xi + 0.025, 0.48, sub, color=MUTED, fontsize=13.5, va="center")

    # validation bar
    counts = d["val"]["category"].value_counts()
    n = int(counts.sum())
    fig.text(0.05, 0.335, f"Validation sample: {n} points (Sentinel-2 reference)", color=FG, fontsize=20,
             fontweight="bold")
    bx, bw, by, bh = 0.05, 0.54, 0.235, 0.06
    xc = bx
    for key, label, col in CAT_ORDER:
        c = int(counts.get(key, 0))
        wseg = bw * c / n
        if c:
            fig.patches.append(Rectangle((xc, by), wseg - 0.002, bh, color=col, transform=fig.transFigure))
            fig.text(xc + wseg / 2, by + bh / 2, str(c), color="#0e141b", fontsize=20, fontweight="bold",
                     ha="center", va="center")
        xc += wseg
    # legend under the bar, 3 + 2 per row
    for i, (key, label, col) in enumerate(CAT_ORDER):
        c = int(counts.get(key, 0))
        lx = bx + (i % 3) * 0.185
        ly = 0.175 - (i // 3) * 0.045
        fig.patches.append(Rectangle((lx, ly - 0.011), 0.012, 0.022, color=col, transform=fig.transFigure))
        fig.text(lx + 0.018, ly, f"{label} ({c})", color=FG, fontsize=14, va="center")
    fig.text(0.05, 0.06, "A sample check, not area-wide accuracy. Thresholds were tuned only on 10 "
             "separate development points.", color=MUTED, fontsize=13)

    # S2 stat
    conf = s2["t0.0_clean_sar_confirmed_by_s2"] * 100
    iou, iou_main = s2["t0.0_clean_iou"], s2["headline_main_body_iou"]
    fig.patches.append(FancyBboxPatch((0.64, 0.06), 0.31, 0.31, boxstyle="round,pad=0,rounding_size=0.012",
                                      facecolor=PANEL, edgecolor="none", transform=fig.transFigure))
    fig.text(0.665, 0.255, f"{conf:.0f}%", color=PERM, fontsize=72, fontweight="bold", va="center")
    fig.text(0.81, 0.275, "of the radar flood\nconfirmed by\nSentinel-2", color=FG, fontsize=19,
             va="center", linespacing=1.25, fontweight="semibold")
    fig.text(0.665, 0.115, f"Area-wide optical check (4 May): IoU {iou:.2f},\n{iou_main:.2f} in the "
             f"main flood body", color=MUTED, fontsize=14, va="center", linespacing=1.35)
    save(fig, MEDIA / "key_numbers.png")


# --------------------------------------------------------------- 5. method diagram
def neg(v: float) -> str:
    return f"{v:.0f}".replace("-", "−")


def make_method(d):
    prm = io.load_params()
    cd, cl = prm["change_detection"], prm["cleanup"]
    sp = prm["speckle_filter"]
    s = d["summary"]
    fig = new_fig()
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.set_axis_off()
    ax.text(70, 1025, "Method: radar change detection", color=FG, fontsize=34, fontweight="bold", va="top")
    ax.text(70, 965, "Sentinel-1 only. Thresholds set from radar physics and image histograms, checked on "
            "10 dev points (never on the 36 validation points).", color=MUTED, fontsize=16, va="top")

    def box(x, y, w, h, title, body="", col="#2b3a4a", tcol=FG, edge=None, fs=21, bfs=17):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=14",
                                    facecolor=col, edgecolor=edge or col, lw=2.5))
        if body:
            ax.text(x + w / 2, y + h - 22, title, color=tcol, fontsize=fs, fontweight="bold",
                    ha="center", va="top")
            ax.text(x + w / 2, y + h - 62, body, color=tcol if col != "#2b3a4a" else "#c9d3dd",
                    fontsize=bfs, ha="center", va="top", linespacing=1.35)
        else:
            ax.text(x + w / 2, y + h / 2, title, color=tcol, fontsize=fs, fontweight="bold",
                    ha="center", va="center", linespacing=1.3)
        return (x, y, w, h)

    def arrow(p, q, rad=0.0):
        ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=28, lw=3, color="#8fa3b6",
                                     connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))

    # row 1
    y1, h1 = 660, 200
    a = box(70, y1 + 107, 300, 93, "Sentinel-1A pre\n23 Apr 2020 (VV, VH)", col="#1f3b57", fs=17)
    b = box(70, y1, 300, 93, "Sentinel-1A post\n5 May 2020 (VV, VH)", col="#1f3b57", fs=17)
    c = box(450, y1, 300, h1, f"Speckle filter", f"Lee {sp['window']}×{sp['window']}\n"
            f"in linear power\nkeeps field edges")
    dd = box(830, y1, 560, h1, "Backscatter DECREASE rule",
             f"ΔVV < {neg(cd['vv_diff_max_db'])} dB  (power halved)\n"
             f"post VV < {neg(cd['post_vv_max_db'])} dB  (looks like open water)\n"
             f"ΔVH < {neg(cd['vh_diff_max_db'])} dB  (both polarisations agree)", col="#3a2c1a",
             edge=FLOOD, bfs=18)
    e = box(1470, y1, 380, h1, "Minus permanent water",
            "JRC GSW / WorldCover mask\nreservoir drawdown can\nnever count as flood", col="#163c45",
            edge=PERM)
    arrow((370, y1 + 153), (450, y1 + 125))
    arrow((370, y1 + 46), (450, y1 + 75))
    arrow((750, y1 + h1 / 2), (830, y1 + h1 / 2))
    arrow((1390, y1 + h1 / 2), (1470, y1 + h1 / 2))

    # row 2
    y2, h2 = 400, 180
    f = box(1470, y2, 380, h2, f"Min patch {cl['min_patch_pixels'] * io.PIXEL_AREA_HA:.1f} ha",
            f"drop patches < {cl['min_patch_pixels']} px\n(8-connected) to remove\nleftover speckle")
    g = box(830, y2, 560, h2, "Flood mask (10 m, EPSG:32642)",
            f"{fmt(s['likely_newly_flooded_area'])} ha likely new flooding\n"
            f"(range {fmt(d['range']['conservative_estimate_ha'])}–"
            f"{fmt(d['range']['liberal_estimate_ha'])} ha by confidence)",
            col=FLOOD, tcol="#1a1206", fs=23, bfs=18)
    arrow((1660, y1), (1660, y2 + h2))
    arrow((1470, y2 + h2 / 2), (1390, y2 + h2 / 2))

    # row 3: outputs
    y3, h3, w3 = 90, 190, 520
    xs = [130, 700, 1270]
    o1 = box(xs[0], y3, w3, h3, "Exposure",
             f"cropland {fmt(s['potentially_exposed_cropland'])} ha\n"
             f"drivable roads {s['potentially_exposed_drivable_roads']:.1f} km\n"
             f"all roads {s['potentially_exposed_all_roads']:.1f} km (indicative)")
    vc = d["val"]["category"].value_counts()
    o2 = box(xs[1], y3, w3, h3, "Validation (report only)",
             f"36 points: {vc.get('correctly_detected_flooding', 0)} detected · "
             f"{vc.get('false_positives', 0)} false pos. · {vc.get('missed_flooding', 0)} missed\n"
             f"{vc.get('correctly_non_flooded', 0)} correct non-flood · "
             f"{vc.get('uncertain_cases', 0)} uncertain\n"
             f"Sentinel-2 area-wide: "
             f"{d['s2']['t0.0_clean_sar_confirmed_by_s2'] * 100:.0f}% confirmed")
    o3 = box(xs[2], y3, w3, h3, "Priority list",
             f"{len(d['prio'])} ranked locations\nroads · settlement edges · "
             f"cropland\n+ 1 uncertain zone for a field check")
    gx, gy = 830 + 280, y2
    for x in xs:
        arrow((gx, gy), (x + w3 / 2, y3 + h3), rad=0.0)
    save(fig, MEDIA / "method_diagram.png")


# --------------------------------------------------------------- 6. validation map
def make_validation_map(d):
    fig = new_fig()
    ax, wpx = map_axes(fig, 30, 30, H - 60, d["extent"])
    rgb = rgb_grey(d["post"], 0.6)
    rgb = overlay(rgb, d["perm"], PERM, 0.55)
    rgb = overlay(rgb, d["flood"], FLOOD, 0.55)
    ax.imshow(rgb, extent=d["extent"], interpolation="antialiased")
    aoi_outline(ax, d, lw=1)
    vp = d["valpts"]
    cols = {k: c for k, _, c in CAT_ORDER}
    for key, _, col in CAT_ORDER:
        sub = vp[vp.category == key]
        if len(sub):
            ax.scatter(sub.geometry.x, sub.geometry.y, s=260, c=col, edgecolors="black", linewidths=2,
                       zorder=10)
    for _, row in vp.iterrows():
        ax.annotate(row.point_id.replace("VAL-", ""), (row.geometry.x, row.geometry.y), xytext=(10, 8),
                    textcoords="offset points", color="white", fontsize=11, fontweight="bold", zorder=11,
                    path_effects=[matplotlib.patheffects.withStroke(linewidth=3, foreground="black")])
    scale_bar(ax, km=5, x0f=0.17, y0f=0.935)
    north_arrow(ax, xf=0.05, yf=0.84)

    x0 = (30 + wpx + 60) / W
    fig.text(x0, 0.93, "Validation: 36 reference points", color=FG, fontsize=30, fontweight="bold", va="top")
    fig.text(x0, 0.865, "Reference labels from Sentinel-2 (19 Apr vs 4 May 2020).\n"
             "Compared with the radar flood mask of 5 May. Report only, never used for tuning.",
             color=MUTED, fontsize=15, va="top", linespacing=1.4)
    counts = vp.category.value_counts()
    for i, (key, label, col) in enumerate(CAT_ORDER):
        y = 0.70 - i * 0.075
        fig.lines.append(plt.Line2D([x0 + 0.012], [y], marker="o", ms=22, mfc=col, mec="black", mew=2,
                                    transform=fig.transFigure))
        fig.text(x0 + 0.03, y, label, color=FG, fontsize=20, va="center")
        fig.text(x0 + 0.33, y, str(int(counts.get(key, 0))), color=FG, fontsize=26, fontweight="bold",
                 va="center", ha="right")
    yt = 0.70 - 5 * 0.075
    fig.lines.append(plt.Line2D([x0, x0 + 0.33], [yt + 0.035] * 2, color=MUTED, lw=1,
                                transform=fig.transFigure))
    fig.text(x0 + 0.03, yt, "Total", color=FG, fontsize=20, va="center", fontweight="semibold")
    fig.text(x0 + 0.33, yt, str(len(vp)), color=FG, fontsize=26, fontweight="bold", va="center", ha="right")
    s2 = d["s2"]
    fig.text(x0, 0.24,
             "36 points are a sample check, not area-wide accuracy.\n"
             f"Area-wide, {s2['t0.0_clean_sar_confirmed_by_s2'] * 100:.0f}% of the radar flood is also new "
             f"water in Sentinel-2\n(IoU {s2['t0.0_clean_iou']:.2f}; {s2['headline_main_body_iou']:.2f} in the "
             "main flood body).\nMissed points: shallow water among crops or water gone by 5 May.",
             color=MUTED, fontsize=14.5, va="top", linespacing=1.45)
    for i, (c, lab) in enumerate([(FLOOD, "Likely new flooding"), (PERM, "Permanent water")]):
        xx = x0 + i * 0.16
        fig.patches.append(Rectangle((xx, 0.035), 0.018, 0.024, color=c, alpha=0.8, transform=fig.transFigure))
        fig.text(xx + 0.025, 0.047, lab, color=FG, fontsize=14, va="center")
    save(fig, MEDIA / "validation_map.png")


def main():
    import matplotlib.patheffects  # noqa: F401
    MEDIA.mkdir(parents=True, exist_ok=True)
    print("Loading rasters ...")
    d = load()
    print("Writing media:")
    make_hero(d)
    make_key_numbers(d)
    make_method(d)
    make_validation_map(d)
    make_gif(d)
    make_swipe(d)


if __name__ == "__main__":
    only = sys.argv[1:]
    if only:
        import matplotlib.patheffects  # noqa: F401
        MEDIA.mkdir(parents=True, exist_ok=True)
        d = load()
        for name in only:
            globals()[f"make_{name}"](d)
    else:
        main()
