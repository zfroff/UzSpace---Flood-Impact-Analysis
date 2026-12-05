"""Small PNG map for a bot reply: flood mask around the point, dry roads, route, markers.

render_map(index, result) is a pure function (no Telegram), returns PNG bytes.
Everything is plotted in EPSG:32642 metres; route lat/lon from query() is projected back.
Uses the matplotlib object API (no pyplot), so it is safe to call from worker threads.
"""
import io
import math

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
from matplotlib import patheffects  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.colors import ListedColormap  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from pyproj import Transformer  # noqa: E402

COLOR_DRY = "#f3f0e8"
COLOR_FLOOD = "#2b7bd6"
COLOR_OUTSIDE = "#cfcfcf"
COLOR_ROAD = "#9c9c9c"
COLOR_ROUTE = "#e8590c"
COLOR_USER = "#d6336c"
COLOR_PLACE = "#2f9e44"

MIN_HALF_M = 4000.0  # at least +-4 km around the user point
PAD_M = 700.0
MAX_RASTER_PX = 700  # downsample the mask window to about this many pixels per side
SIZE_IN = 6.4  # map width and height
LEGEND_IN = 0.85  # legend strip under the map, so it never hides the route or markers
DPI = 100

_CMAP = ListedColormap([COLOR_DRY, COLOR_FLOOD, COLOR_OUTSIDE])
_TO_UTM = {}


def _to_utm(crs: str) -> Transformer:
    if crs not in _TO_UTM:
        _TO_UTM[crs] = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    return _TO_UTM[crs]


def _grid_bounds(mask):
    h, w = mask.data.shape
    t = mask.transform
    x0, y0 = t * (0, 0)
    x1, y1 = t * (w, h)
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _window(px, py, extra_x, extra_y, in_area, grid):
    """Square view window (xmin, ymin, xmax, ymax) in metres."""
    if in_area:
        xs = [px - MIN_HALF_M, px + MIN_HALF_M] + [x - PAD_M for x in extra_x] + [x + PAD_M for x in extra_x]
        ys = [py - MIN_HALF_M, py + MIN_HALF_M] + [y - PAD_M for y in extra_y] + [y + PAD_M for y in extra_y]
    else:  # overview: the whole analysed area plus the point, so the user sees where it is
        gx0, gy0, gx1, gy1 = grid
        xs = [gx0 - 1500, gx1 + 1500, px - 2000, px + 2000]
        ys = [gy0 - 1500, gy1 + 1500, py - 2000, py + 2000]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    half = max(x1 - x0, y1 - y0) / 2
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if in_area:
        # slide the window back inside the analysed grid (less empty grey), but keep the
        # point, the route and the safe place in view
        need_x = [px] + list(extra_x)
        need_y = [py] + list(extra_y)
        cx = _slide(cx, half, grid[0], grid[2], min(need_x), max(need_x))
        cy = _slide(cy, half, grid[1], grid[3], min(need_y), max(need_y))
    return cx - half, cy - half, cx + half, cy + half


def _slide(c, half, g0, g1, n0, n1):
    """Shift centre c so [c-half, c+half] stays inside [g0, g1] while covering [n0, n1]."""
    if c - half < g0:
        c = g0 + half
    if c + half > g1:
        c = g1 - half
    # never lose a required point (padding of 300 m)
    c = min(c, n0 - 300 + half)
    c = max(c, n1 + 300 - half)
    return c


def _mask_crop(mask, win):
    """Mask pixels inside the window (clipped to the grid), downsampled; plus their extent."""
    inv = ~mask.transform
    h, w = mask.data.shape
    c0, r0 = inv * (win[0], win[3])
    c1, r1 = inv * (win[2], win[1])
    c0, c1 = max(0, int(math.floor(min(c0, c1)))), min(w, int(math.ceil(max(c0, c1))))
    r0, r1 = max(0, int(math.floor(min(r0, r1)))), min(h, int(math.ceil(max(r0, r1))))
    if c1 <= c0 or r1 <= r0:
        return None, None
    step = max(1, int(math.ceil(max(r1 - r0, c1 - c0) / MAX_RASTER_PX)))
    crop = mask.data[r0:r1:step, c0:c1:step]
    codes = np.full(crop.shape, 2, dtype=np.uint8)  # 0 dry, 1 flood, 2 outside / NoData
    codes[crop == 0] = 0
    codes[crop == 1] = 1
    x0, y0 = mask.transform * (c0, r1)
    x1, y1 = mask.transform * (c1, r0)
    return codes, (min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1))


def _road_segments(graph, win):
    edges = np.array([(a, b) for a, b in graph.edges()], dtype=float)  # (n, 2, 2), nodes are (x, y)
    if edges.size == 0:
        return edges
    xs, ys = edges[:, :, 0], edges[:, :, 1]
    keep = ((xs.max(1) >= win[0]) & (xs.min(1) <= win[2]) & (ys.max(1) >= win[1]) & (ys.min(1) <= win[3]))
    return edges[keep]


def _scale_bar(ax, win):
    width = win[2] - win[0]
    target = width / 5
    nice = [250, 500, 1000, 2000, 5000, 10000]
    length = min(nice, key=lambda n: abs(n - target))
    x0 = win[2] - width * 0.05 - length
    y0 = win[1] + width * 0.05
    halo = [patheffects.withStroke(linewidth=4, foreground="white")]
    ax.plot([x0, x0 + length], [y0, y0], color="black", lw=2.5, solid_capstyle="butt",
            path_effects=halo, zorder=6)
    label = f"{length // 1000} km" if length >= 1000 else f"{length} m"
    ax.text(x0 + length / 2, y0 + width * 0.012, label, ha="center", va="bottom", fontsize=8,
            path_effects=halo, zorder=6)


def render_map(index, result: dict) -> bytes:
    """PNG bytes for one SafetyIndex.query() result."""
    mask = index.mask
    to_utm = _to_utm(mask.crs)
    px, py = to_utm.transform(result["lon"], result["lat"])
    in_area = bool(result.get("in_area"))
    route = result.get("route") if in_area else None  # no route for points outside the area

    rx = ry = []
    place_xy = None
    if route:
        lats, lons = zip(*route["line_latlon"]) if route["line_latlon"] else ((), ())
        rx, ry = to_utm.transform(list(lons), list(lats))
        rx, ry = list(rx), list(ry)
        place = route["place"]
        place_xy = to_utm.transform(place["lon"], place["lat"])

    extra_x = list(rx) + ([place_xy[0]] if place_xy else [])
    extra_y = list(ry) + ([place_xy[1]] if place_xy else [])
    grid = _grid_bounds(mask)
    win = _window(px, py, extra_x, extra_y, in_area, grid)

    fig_h = SIZE_IN + LEGEND_IN
    fig = Figure(figsize=(SIZE_IN, fig_h), dpi=DPI, facecolor="white")
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0, LEGEND_IN / fig_h, 1, SIZE_IN / fig_h])
    ax.set_facecolor(COLOR_OUTSIDE)

    codes, extent = _mask_crop(mask, win)
    if codes is not None:
        ax.imshow(codes, extent=extent, cmap=_CMAP, vmin=0, vmax=2, interpolation="nearest",
                  origin="upper", zorder=1)

    segs = _road_segments(index.graph, win)
    if len(segs):
        ax.add_collection(LineCollection(segs, colors=COLOR_ROAD, linewidths=0.6, zorder=2))

    halo = [patheffects.withStroke(linewidth=5, foreground="white")]
    if route and rx:
        ax.plot([px, rx[0]], [py, ry[0]], color=COLOR_ROUTE, lw=1.6, ls=(0, (2, 2)), zorder=3)
        ax.plot(rx, ry, color=COLOR_ROUTE, lw=2.6, path_effects=halo, zorder=4,
                solid_capstyle="round", solid_joinstyle="round")
    if place_xy:
        ax.plot(*place_xy, marker="*", ms=17, color=COLOR_PLACE, mec="white", mew=1.2, zorder=5)
    ax.plot(px, py, marker="o", ms=10, color=COLOR_USER, mec="white", mew=2, zorder=5)

    if not in_area:  # outline of the analysed area in the overview
        gx0, gy0, gx1, gy1 = grid
        ax.plot([gx0, gx1, gx1, gx0, gx0], [gy0, gy0, gy1, gy1, gy0], color="#444", lw=1.2,
                ls="--", zorder=3)

    ax.set_xlim(win[0], win[2])
    ax.set_ylim(win[1], win[3])
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    _scale_bar(ax, win)

    title = "Sardoba flood, Sentinel-1 5 May 2020"
    if mask.provisional:
        title += " (provisional mask)"
    ax.text(0.02, 0.98, title, transform=ax.transAxes, ha="left", va="top", fontsize=9,
            fontweight="bold", path_effects=[patheffects.withStroke(linewidth=3, foreground="white")],
            zorder=7)

    handles = [
        Patch(facecolor=COLOR_FLOOD, label="Mapped flood water"),
        Patch(facecolor=COLOR_DRY, edgecolor="#bbb", label="Dry (analysed area)"),
        Patch(facecolor=COLOR_OUTSIDE, label="Outside analysed area"),
        Line2D([], [], color=COLOR_ROAD, lw=1, label="Dry road (OSM, indicative)"),
        Line2D([], [], marker="o", ls="", color=COLOR_USER, mec="white", ms=8, label="Your point"),
    ]
    if route:
        handles.insert(4, Line2D([], [], color=COLOR_ROUTE, lw=2.5, label="Route to safe place"))
        handles.append(Line2D([], [], marker="*", ls="", color=COLOR_PLACE, mec="white", ms=12,
                              label="Safe place"))
    fig.legend(handles=handles, loc="center", bbox_to_anchor=(0.5, LEGEND_IN / fig_h / 2), ncol=3,
               fontsize=7.5, frameon=False, handlelength=1.8, columnspacing=1.2)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=DPI)
    return buf.getvalue()


# ---------- before / after radar ----------

BA_HALF_M = 1500.0  # crop of 3 km x 3 km around the point
BA_RANGE_DB = (-25.0, 0.0)  # same stretch as the web app; open water is below about -18 dB in VV


def _sar_crop(path, x: float, y: float, half_m: float):
    """VV window around (x, y) in dB (NaN = NoData) and its extent; None if it misses the raster."""
    import rasterio
    from rasterio.windows import Window

    with rasterio.open(path) as src:
        res = abs(src.transform.a)
        n = int(round(2 * half_m / res))
        col, row = ~src.transform * (x, y)
        c0, r0 = int(math.floor(col - n / 2)), int(math.floor(row - n / 2))
        if c0 + n <= 0 or r0 + n <= 0 or c0 >= src.width or r0 >= src.height:
            return None, None
        data = src.read(1, window=Window(c0, r0, n, n), boundless=True,
                        fill_value=src.nodata if src.nodata is not None else np.nan).astype("float32")
        if src.nodata is not None:
            data[data == src.nodata] = np.nan
        x0, y1 = src.transform * (c0, r0)
        x1, y0 = src.transform * (c0 + n, r0 + n)
    if not np.isfinite(data).any():
        return None, None
    return data, (min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1))


def render_before_after(lon: float, lat: float, pre_path, post_path, crs: str,
                        pre_label: str = "Before: 23 Apr 2020",
                        post_label: str = "After: 5 May 2020") -> bytes | None:
    """Two-panel PNG: VV backscatter around the point before and after, same colour scale.

    Returns None when there is no radar data around the point (outside the pilot area).
    """
    px, py = _to_utm(crs).transform(lon, lat)
    pre, extent = _sar_crop(pre_path, px, py, BA_HALF_M)
    post, extent_post = _sar_crop(post_path, px, py, BA_HALF_M)
    if pre is None or post is None:
        return None

    w_in, h_in = 8.6, 5.6
    fig = Figure(figsize=(w_in, h_in), dpi=DPI, facecolor="white")
    FigureCanvasAgg(fig)
    fig.text(0.5, 0.965, f"Sentinel-1 radar (VV) around {lat:.5f} N, {lon:.5f} E",
             ha="center", va="top", fontsize=11, fontweight="bold")
    side = 0.455  # axes width as a share of the figure; height chosen to keep pixels square
    ax_h = side * w_in / h_in
    bottom = 0.165
    halo = [patheffects.withStroke(linewidth=3, foreground="white")]
    im = None
    for i, (data, ext, title) in enumerate(((pre, extent, pre_label), (post, extent_post, post_label))):
        ax = fig.add_axes([0.03 + i * (side + 0.03), bottom, side, ax_h])
        ax.set_facecolor(COLOR_OUTSIDE)
        im = ax.imshow(data, extent=ext, cmap="gray", vmin=BA_RANGE_DB[0], vmax=BA_RANGE_DB[1],
                       interpolation="nearest", origin="upper")
        ax.plot(px, py, marker="o", ms=17, mfc="none", mec="white", mew=4.5, zorder=4)
        ax.plot(px, py, marker="o", ms=17, mfc="none", mec=COLOR_USER, mew=2.2, zorder=5)
        ax.set_xlim(ext[0], ext[1])
        ax.set_ylim(ext[2], ext[3])
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(title, fontsize=10.5, fontweight="bold", pad=5)
        if i == 1:
            win = (ext[0], ext[2], ext[1], ext[3])
            _scale_bar(ax, win)
        if i == 0:
            ax.text(0.02, 0.98, "N ↑", transform=ax.transAxes, ha="left", va="top", fontsize=9,
                    fontweight="bold", path_effects=halo)

    cax = fig.add_axes([0.25, 0.095, 0.5, 0.03])
    cb = fig.colorbar(im, cax=cax, orientation="horizontal", extend="both")
    cb.ax.tick_params(labelsize=8)
    cb.set_label("VV backscatter, dB   (dark = smooth surface such as open water;  "
                 "bright = rough ground, vegetation, buildings)", fontsize=8)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=DPI)
    return buf.getvalue()
