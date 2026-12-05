"""Sardoba flood impact: web demo.

Run from the repository root (so .streamlit/config.toml is picked up):
    streamlit run app/streamlit_app.py

The app only reads files. Numbers come from outputs/ (written by the analysis core);
the SAR evidence comes straight from the data pack. Layers that depend on core outputs
appear as soon as the matching file exists.

Deep link: ?lat=40.56300&lon=68.49130 opens the app with that place checked
(the Telegram bot sends such links).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import geo_env  # noqa: E402,F401  (must be imported before rasterio/geopandas)

import folium  # noqa: E402
import geopandas as gpd  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from streamlit_folium import st_folium  # noqa: E402

from app import compare, point_panel, previews, safety_ui, theme  # noqa: E402
from src.common import paths  # noqa: E402
from src.safety import flood_source  # noqa: E402

st.set_page_config(page_title="Sardoba flood impact · Sentinel-1 before/after", page_icon="🌊",
                   layout="wide", initial_sidebar_state="collapsed")
theme.inject_css()

CATEGORY_COLORS = {
    "correctly_detected_flooding": "#38bdf8",
    "false_positives": "#f87171",
    "missed_flooding": "#fb923c",
    "correctly_non_flooded": "#34d399",
    "uncertain_cases": "#94a3b8",
}
CATEGORY_LABELS = {
    "correctly_detected_flooding": "Correctly detected flooding",
    "false_positives": "False positives",
    "missed_flooding": "Missed flooding",
    "correctly_non_flooded": "Correctly non-flooded",
    "uncertain_cases": "Uncertain cases",
}
CONFIDENCE_COLORS = {"high": "red", "medium": "orange", "uncertain": "gray"}
PROVISIONAL_LABEL = "Provisional flood mask (crude rule, final analysis pending)"
DEEP_LINK_ZOOM = 13


# ---------- cached loaders (keyed on file modification time) ----------
# Streamlit does not hash arguments whose name starts with "_", so the mtime keys are plain
# names; that way a rewritten output file invalidates the cache.

def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


@st.cache_data
def vector_latlon(path: str, mtime_key: float) -> gpd.GeoDataFrame:
    return gpd.read_file(path).to_crs(paths.CRS_LATLON)


@st.cache_data
def aoi_geojson(mtime_key: float) -> dict:
    import json
    return json.loads(vector_latlon(str(paths.AOI_GPKG), mtime_key).to_json())


@st.cache_data
def read_csv(path: str, mtime_key: float) -> pd.DataFrame:
    return pd.read_csv(path)


@st.cache_data(show_spinner="Computing change histogram…")
def histogram(mtime_key: tuple):
    return previews.change_histogram(paths.PRE_VV, paths.POST_VV)


@st.cache_resource(show_spinner="Building safe-place and road index…", max_entries=1)
def safety_index(mask_key: float):
    """SafetyIndex on the current flood mask; rebuilt when outputs/flood_mask.tif appears or changes."""
    from src.safety.safety import build_index
    return build_index()


@st.cache_data(show_spinner=False, max_entries=4)
def safety_places(mask_key: float) -> gpd.GeoDataFrame:
    return safety_index(mask_key).places_latlon()[["name", "kind", "status", "dist_to_flood_m", "geometry"]]


@st.cache_data(show_spinner=False, max_entries=256)
def safety_query(lat: float, lon: float, mask_key: float) -> dict:
    return safety_index(mask_key).query(lon, lat)


def has(path: Path) -> bool:
    return path.exists()


def get_safety(mask_key: float):
    """(index, error message). The rest of the app keeps working if the index cannot be built."""
    try:
        return safety_index(mask_key), None
    except Exception as exc:  # noqa: BLE001  (show the reason in the UI instead of crashing the demo)
        return None, f"{type(exc).__name__}: {exc}"


MASK_KEY = flood_source.mask_mtime()
SAFETY, SAFETY_ERROR = get_safety(MASK_KEY)
PROVISIONAL = SAFETY.mask.provisional if SAFETY is not None else not has(paths.OUT_FLOOD_MASK)


# ---------- the checked point: session state, deep link, clicks ----------

ss = st.session_state
ss.setdefault("query_point", None)      # (lat, lon) being checked
ss.setdefault("last_click_seen", None)  # last folium click already turned into a query
ss.setdefault("swipe_seen_t", None)     # last swipe-map click already turned into a query
ss.setdefault("map_center", None)       # set only when the view should jump
ss.setdefault("map_zoom", None)
ss.setdefault("view_token", 0)          # bumped when the swipe map should fly to map_center
ss.setdefault("deeplink_done", False)

MAP_KEY = "main_map"


def set_point(point: tuple[float, float], jump: bool = False) -> None:
    lat, lon = round(float(point[0]), 6), round(float(point[1]), 6)
    ss["query_point"] = (lat, lon)
    if jump:
        ss["map_center"] = (lat, lon)
        ss["map_zoom"] = DEEP_LINK_ZOOM
        ss["view_token"] += 1
    try:  # keep the address bar shareable: ?lat=..&lon=..
        st.query_params["lat"] = f"{lat:.5f}"
        st.query_params["lon"] = f"{lon:.5f}"
    except Exception:  # noqa: BLE001
        pass


def clear_point() -> None:
    ss["query_point"] = None
    for k in ("lat", "lon"):
        try:
            if k in st.query_params:
                del st.query_params[k]
        except Exception:  # noqa: BLE001
            pass


def _apply_deep_link() -> None:
    """?lat=..&lon=.. preselects a point once per browser session."""
    if ss["deeplink_done"]:
        return
    ss["deeplink_done"] = True
    try:
        lat, lon = float(st.query_params.get("lat", "")), float(st.query_params.get("lon", ""))
    except (TypeError, ValueError):
        return
    if -90 <= lat <= 90 and -180 <= lon <= 180:
        set_point((lat, lon), jump=True)


def _click_to_point(value) -> tuple[float, float] | None:
    clicked = (value or {}).get("last_clicked") if isinstance(value, dict) else None
    if not clicked or clicked.get("lat") is None:
        return None
    return round(float(clicked["lat"]), 6), round(float(clicked["lng"]), 6)


def _on_map_change() -> None:
    """Runs before the rerun triggered by a folium click: the route is drawn on the very next run."""
    point = _click_to_point(ss.get(MAP_KEY))
    if point and point != ss["last_click_seen"]:
        ss["last_click_seen"] = point
        set_point(point)


def _swap_sides() -> None:
    ss["cmp_left"], ss["cmp_right"] = ss.get("cmp_right", "post_vv"), ss.get("cmp_left", "pre_vv")


_apply_deep_link()


def current_query():
    """(lat, lon, result, error) for the point in session_state, or None."""
    point = ss["query_point"]
    if point is None:
        return None
    lat, lon = point
    if SAFETY is None:
        return lat, lon, None, SAFETY_ERROR
    try:
        return lat, lon, safety_query(lat, lon, MASK_KEY), None
    except Exception as exc:  # noqa: BLE001
        return lat, lon, None, f"{type(exc).__name__}: {exc}"


# ---------- sidebar: about, data, status ----------

with st.sidebar:
    theme.sidebar_title("About this demo")
    st.markdown(
        f"""
**Event:** Sardoba Dam breach, {paths.BREACH_DATE}
**Before:** Sentinel-1A, {paths.PRE_DATE}
**After:** Sentinel-1A, {paths.POST_DATE} (4 days after the breach)
Same orbit (151, descending), VV and VH, 10 m, EPSG:32642.

All areas and lengths are computed in EPSG:32642 inside the pilot boundary. Anything inside the
flood footprint is *potentially exposed*, not confirmed damaged.
"""
    )
    theme.sidebar_title("Core outputs")
    for label, p in [
        ("Flood mask", paths.OUT_FLOOD_MASK),
        ("Flood extent", paths.OUT_FLOOD_EXTENT),
        ("Exposed roads", paths.OUT_EXPOSED_ROADS),
        ("Exposed cropland", paths.OUT_EXPOSED_CROPLAND),
        ("Summary metrics", paths.OUT_SUMMARY),
        ("Roads by class", paths.OUT_ROADS_BY_CLASS),
        ("Validation", paths.OUT_VALIDATION),
        ("Priority list", paths.OUT_PRIORITY),
    ]:
        st.markdown(("✅ " if has(p) else "⏳ ") + label)
    if SAFETY_ERROR:
        st.error(f"Safe places unavailable: {SAFETY_ERROR}")
    theme.sidebar_title("Data")
    st.caption(
        "Copernicus Sentinel-1 (ESA), JRC Global Surface Water, ESA WorldCover 2020, "
        "© OpenStreetMap contributors. Satellite basemap: Esri World Imagery (present day, not 2020)."
    )


# ---------- header ----------

theme.hero(breach="1 May 2020", pre="23 Apr 2020", post="5 May 2020")

summary_values = {}
if has(paths.OUT_SUMMARY):
    summary_df = read_csv(str(paths.OUT_SUMMARY), _mtime(paths.OUT_SUMMARY))
    summary_values = dict(zip(summary_df["metric"], pd.to_numeric(summary_df["value"], errors="coerce")))


def _val(metric: str, fmt: str):
    v = summary_values.get(metric)
    return None if v is None or pd.isna(v) else format(float(v), fmt)


pending_note = "awaiting the analysis core"
theme.kpi_cards([
    {"label": "Likely newly flooded", "value": _val("likely_newly_flooded_area", ",.0f"), "unit": "ha",
     "note": "permanent water excluded" if summary_values else pending_note, "color": compare._hex(compare.FLOOD_RGB)},
    {"label": "Potentially exposed cropland", "value": _val("potentially_exposed_cropland", ",.0f"), "unit": "ha",
     "note": "cropland mask 2020 inside the flood" if summary_values else pending_note,
     "color": compare._hex(compare.CROPLAND_RGB)},
    {"label": "Drivable roads in the flood", "value": _val("potentially_exposed_drivable_roads", ",.1f"), "unit": "km",
     "note": "indicative: OSM postdates 2020" if summary_values else pending_note, "color": "#f87171"},
    {"label": "All roads in the flood", "value": _val("potentially_exposed_all_roads", ",.1f"), "unit": "km",
     "note": "indicative: OSM postdates 2020" if summary_values else pending_note, "color": "#fb923c"},
])

if PROVISIONAL:
    theme.banner(
        "<b>Provisional flood mask.</b> The final mask from the analysis core is not available yet. The "
        "violet flood layer, the safe-place status and the routes use a crude threshold rule (no speckle "
        "filter, no patch cleanup). Treat them as a preview; the impact numbers never use it."
    )

# check a place by coordinates (map clicks do the same)
with st.form("manual_point", clear_on_submit=False, border=False):
    f1, f2, f3 = st.columns([3, 1, 4], vertical_alignment="bottom")
    point_text = f1.text_input("Check a place (lat, lon)", placeholder="40.56300, 68.49130",
                               help="Decimal degrees. You can also click on either map.")
    submitted = f2.form_submit_button("Check this place", type="primary")
    f3.markdown(
        "<div class='muted small' style='padding-bottom:.55rem'>Or click anywhere on a map. "
        "Links like <code>?lat=40.563&amp;lon=68.4913</code> open a place directly.</div>",
        unsafe_allow_html=True,
    )
if submitted:
    parsed = safety_ui.parse_latlon(point_text)
    if parsed is None:
        st.error("Enter latitude and longitude in decimal degrees, e.g. 40.563, 68.4913")
    else:
        set_point(parsed, jump=True)

query = current_query()


def _point_arg():
    if not query:
        return None
    lat, lon, result, _ = query
    return {"lat": lat, "lon": lon, "flooded": bool(result and result.get("in_flood"))}


def render_report(where: str, show_safety: bool = True) -> None:
    if query:
        lat, lon, result, error = query
        st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)
        point_panel.render(lat, lon, result, error, MASK_KEY, key=where, show_safety=show_safety,
                           on_clear=clear_point)
    else:
        theme.md(
            "<div class='empty-state' style='margin-top:.9rem'><b>Click anywhere on the map</b> to see "
            "everything the data says about that place: radar before and after, the change, the flood "
            "decision, land cover, the nearest road and the nearest safe place. "
            "Example: <code>40.56300, 68.49130</code> (flooded cropland east of the reservoir).</div>"
        )


# ---------- tabs ----------

tab_cmp, tab_map, tab_numbers, tab_validation, tab_method = st.tabs(
    ["Swipe compare", "Safe places & routes", "Impact numbers", "Validation", "How the flood boundary was found"]
)

with tab_cmp:
    options = compare.layer_options()
    keys = list(options)
    ss.setdefault("cmp_left", "pre_vv")
    ss.setdefault("cmp_right", "post_vv")
    for side in ("cmp_left", "cmp_right"):
        if ss[side] not in keys:
            ss[side] = "pre_vv" if side == "cmp_left" else "post_vv"
    c1, c2, c3, c4, c5 = st.columns([2.3, 0.45, 2.3, 1.5, 1.2], vertical_alignment="bottom")
    left = c1.selectbox("Left of the divider", keys, format_func=options.get, key="cmp_left")
    c2.button("⇄", key="swap", on_click=_swap_sides, help="Swap left and right")
    right = c3.selectbox("Right of the divider", keys, format_func=options.get, key="cmp_right")
    basemap = c4.selectbox("Basemap", list(compare.BASEMAPS), key="cmp_base")
    opacity = c5.slider("Layer opacity", 0.3, 1.0, 0.9, 0.05, key="cmp_opacity")

    click = compare.swipe_map(
        left, right, basemap=basemap, opacity=opacity,
        aoi_geojson=aoi_geojson(_mtime(paths.AOI_GPKG)), point=_point_arg(),
        center=list(ss["map_center"]) if ss["map_center"] else None, zoom=ss["map_zoom"],
        view_token=ss["view_token"], height=640, key="swipe_main",
    )
    if isinstance(click, dict) and click.get("t") != ss["swipe_seen_t"] and click.get("lat") is not None:
        ss["swipe_seen_t"] = click.get("t")
        set_point((click["lat"], click["lon"]))
        st.rerun()
    theme.md(
        "<div class='legend-row'>"
        "<span>Radar: dark = smooth surface such as open water; new water shows as areas that turn dark "
        "after the breach.</span>"
        "<span>Satellite and street basemaps are present-day, not May 2020.</span></div>"
    )
    render_report("cmp")


# ---------- safe places map (folium) ----------

def image_overlay(url: str, bounds: list, **kwargs) -> folium.raster_layers.ImageOverlay:
    """ImageOverlay that accepts a site-relative URL (/app/static/...): folium would read it as a file path."""
    layer = folium.raster_layers.ImageOverlay("data:,", bounds=bounds, **kwargs)
    layer.url = url
    return layer


def build_map(layers: dict) -> folium.Map:
    aoi = vector_latlon(str(paths.AOI_GPKG), _mtime(paths.AOI_GPKG))
    minx, miny, maxx, maxy = aoi.total_bounds
    m = folium.Map(location=[(miny + maxy) / 2, (minx + maxx) / 2], zoom_start=11,
                   tiles=None, control_scale=True)
    folium.TileLayer(compare.ESRI_IMAGERY, attr=compare.ESRI_IMAGERY_ATTR,
                     name="Satellite (Esri, present day)", max_zoom=19).add_to(m)
    folium.TileLayer(compare.ESRI_DARK, attr=compare.ESRI_DARK_ATTR, name="Dark (Esri)",
                     max_native_zoom=16, max_zoom=19, show=False).add_to(m)
    folium.TileLayer("OpenStreetMap", name="Street map (OSM, present day)", show=False).add_to(m)

    radar = layers["radar"]
    if radar != "None":
        key = {"Before (23 Apr)": "pre_vv", "After (5 May)": "post_vv", "Change (after − before)": "change"}[radar]
        spec = compare.layer_spec(key)
        image_overlay(spec["url"], bounds=spec["bounds"], opacity=0.85,
                                          name=f"Sentinel-1 VV: {radar}").add_to(m)
    if layers["perm"]:
        spec = compare.layer_spec("perm")
        image_overlay(spec["url"], bounds=spec["bounds"],
                                          name="Permanent water (excluded)").add_to(m)
    if layers["flood"]:
        spec = compare.layer_spec("flood")
        image_overlay(
            spec["url"], bounds=spec["bounds"], opacity=0.85,
            name=PROVISIONAL_LABEL if PROVISIONAL else "Likely new flooding").add_to(m)
    if layers["aoi"]:
        folium.GeoJson(aoi, name="Pilot boundary",
                       style_function=lambda _: {"color": "#7dd3fc", "weight": 2, "fill": False,
                                                 "dashArray": "7 5"}).add_to(m)
    if layers["roads"] and has(paths.OUT_EXPOSED_ROADS):
        roads = vector_latlon(str(paths.OUT_EXPOSED_ROADS), _mtime(paths.OUT_EXPOSED_ROADS))
        folium.GeoJson(
            roads, name="Exposed roads (indicative)",
            style_function=lambda f: {
                "color": "#f87171" if f["properties"].get("is_drivable") else "#fb923c",
                "weight": 4 if f["properties"].get("is_drivable") else 2,
            },
            tooltip=folium.GeoJsonTooltip(fields=[c for c in ("highway", "exposed_km") if c in roads.columns]),
        ).add_to(m)
    if layers["priority"] and has(paths.OUT_PRIORITY):
        pr = read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY))
        group = folium.FeatureGroup(name="Priority locations")
        for row in pr.itertuples():
            folium.Marker(
                [row.lat, row.lon],
                tooltip=f"#{row.priority_rank} {row.location_id} ({row.asset_type})",
                popup=folium.Popup(
                    f"<b>#{row.priority_rank} {row.location_id}</b><br>{row.asset_type}, "
                    f"confidence: {row.confidence}<br>{row.priority_reason}<br><i>{row.notes}</i>",
                    max_width=300,
                ),
                icon=folium.Icon(color=CONFIDENCE_COLORS.get(row.confidence, "blue"), icon="info-sign"),
            ).add_to(group)
        group.add_to(m)
    if layers["validation"] and has(paths.OUT_VALIDATION):
        res = read_csv(str(paths.OUT_VALIDATION), _mtime(paths.OUT_VALIDATION))
        pts = read_csv(str(paths.VAL_POINTS_CSV), _mtime(paths.VAL_POINTS_CSV))[["point_id", "lon", "lat"]]
        res = res.merge(pts, on="point_id", how="left")
        group = folium.FeatureGroup(name="Validation points (sample check)")
        for row in res.itertuples():
            folium.CircleMarker(
                [row.lat, row.lon], radius=7, weight=1, color="#0a1628",
                fill=True, fill_opacity=0.95, fill_color=CATEGORY_COLORS.get(row.category, "#999"),
                tooltip=f"{row.point_id}: reference {row.suggested_label}, map {row.model_output}",
            ).add_to(group)
        group.add_to(m)
    if layers["places"] and SAFETY is not None:
        safety_ui.places_layer(safety_places(MASK_KEY)).add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    return m


with tab_map:
    t1, t2 = st.columns([5, 1.2], vertical_alignment="center")
    t1.markdown(
        "<div class='muted small'>Flood status of candidate safe places (schools, hospitals, "
        "mosques, public buildings) and an indicative route by dry road from the checked place.</div>",
        unsafe_allow_html=True,
    )
    with t2.popover("Map layers"):
        radar_choice = st.radio("Radar layer", ["None", "Before (23 Apr)", "After (5 May)", "Change (after − before)"],
                                index=0, key="lyr_radar")
        lyr = {
            "radar": radar_choice,
            "aoi": st.checkbox("Pilot boundary", value=True, key="lyr_aoi"),
            "perm": st.checkbox("Permanent water (excluded)", value=True, key="lyr_perm"),
            "flood": st.checkbox("Likely new flooding" + (" (provisional)" if PROVISIONAL else ""), value=True,
                                 key="lyr_flood"),
            "places": st.checkbox("Safe places", value=True, disabled=SAFETY is None, key="lyr_places"),
            "roads": st.checkbox("Exposed roads (indicative)", value=True,
                                 disabled=not has(paths.OUT_EXPOSED_ROADS), key="lyr_roads"),
            "priority": st.checkbox("Priority locations", value=True, disabled=not has(paths.OUT_PRIORITY),
                                    key="lyr_priority"),
            "validation": st.checkbox("Validation points", value=False, disabled=not has(paths.OUT_VALIDATION),
                                      key="lyr_validation"),
        }
    col_map, col_panel = st.columns([3, 1.25], gap="medium")
    with col_map:
        dynamic = safety_ui.query_layer(*query[:3]) if query else None
        # The base map script only changes when layers change, so the component stays mounted
        # (pan/zoom kept) across clicks; the point and route are added as a dynamic layer.
        out = st_folium(
            build_map(lyr), key=MAP_KEY, height=640, use_container_width=True,
            returned_objects=["last_clicked"], feature_group_to_add=dynamic,
            center=ss["map_center"], zoom=ss["map_zoom"],
            on_change=_on_map_change,
        )
        # Fallback if the callback did not see the click: handle it once, then rerun to draw the route.
        clicked = _click_to_point(out)
        if clicked and clicked != ss["last_click_seen"]:
            ss["last_click_seen"] = clicked
            set_point(clicked)
            st.rerun()
        if lyr["places"] and SAFETY is not None:
            safety_ui.render_legend()
    with col_panel:
        if query:
            safety_ui.render_result_card(*query)
        elif SAFETY is None:
            st.info("The safe-place index could not be built; see the sidebar.")
        else:
            theme.md(
                "<div class='empty-state'><b>Click on the map</b> to check whether a place is inside the "
                "mapped flood and get an indicative route by dry road to the nearest safe place.</div>"
            )
            st.caption(safety_ui.ROUTE_NOTE)
    render_report("map", show_safety=False)

with tab_numbers:
    if has(paths.OUT_SUMMARY):
        st.markdown("#### Summary metrics")
        st.caption("Road totals are indicative: current OpenStreetMap geometry postdates May 2020. "
                   "Everything inside the flood footprint is potentially exposed, not confirmed damaged.")
        st.dataframe(summary_df, hide_index=True)
    else:
        theme.md("<div class='empty-state'>Waiting for <code>outputs/summary_metrics.csv</code> "
                 "from the analysis core.</div>")

    if has(paths.OUT_ROADS_BY_CLASS):
        st.markdown("#### Exposed road length by OSM class (indicative)")
        by_class = read_csv(str(paths.OUT_ROADS_BY_CLASS), _mtime(paths.OUT_ROADS_BY_CLASS))
        st.bar_chart(by_class.set_index("highway")["exposed_km"], color="#38bdf8")
        st.dataframe(by_class, hide_index=True)

    if has(paths.OUT_PRIORITY):
        st.markdown("#### Where to inspect first")
        st.dataframe(read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY)), hide_index=True)

with tab_validation:
    st.markdown(
        "Sample check on the 36 validation points (reference: Sentinel-2 L2A, 2020-04-19 vs 2020-05-04). "
        "Thresholds were tuned on the 10 development points only. These counts describe the checked "
        "sample, not area-wide accuracy."
    )
    if has(paths.OUT_VALIDATION):
        res = read_csv(str(paths.OUT_VALIDATION), _mtime(paths.OUT_VALIDATION))
        counts = res["category"].value_counts().reindex(CATEGORY_LABELS.keys(), fill_value=0)
        theme.kpi_cards([
            {"label": CATEGORY_LABELS[k], "value": str(int(counts[k])), "unit": "pts", "note": "",
             "color": CATEGORY_COLORS[k]} for k in CATEGORY_LABELS
        ])
        st.write(f"Total: **{int(counts.sum())}** points")
        st.dataframe(res, hide_index=True)
    else:
        theme.md("<div class='empty-state'>Waiting for <code>outputs/validation_results.csv</code> "
                 "from the analysis core.</div>")

with tab_method:
    st.markdown(
        """
1. **Two radar images, same orbit.** Sentinel-1A VV backscatter in dB, before (23 Apr) and after (5 May 2020).
2. **Speckle filter** to reduce radar noise.
3. **Directional change.** New open water is smooth and reflects the radar away, so backscatter *drops*.
   A pixel is a candidate when *after − before* is below a negative threshold and *after* is dark enough to be water.
   An absolute difference is not used: it would also catch the drained margins of the Sardoba reservoir,
   where backscatter *increased*.
4. **Remove permanent water** (JRC occurrence ≥ 80 % or WorldCover 2020 water).
5. **Drop tiny patches** below a minimum size.
6. **Clip to the pilot boundary**, then intersect with cropland and roads in EPSG:32642.
"""
    )
    counts, edges = histogram((_mtime(paths.PRE_VV), _mtime(paths.POST_VV)))
    centers = (edges[:-1] + edges[1:]) / 2
    st.markdown("**Distribution of backscatter change (after − before, dB) across the pilot area**")
    st.bar_chart(pd.DataFrame({"pixels": counts}, index=pd.Index(centers.round(2), name="dB change")),
                 color="#38bdf8")
    methods_md = paths.ROOT / "docs" / "METHODS.md"
    if methods_md.exists():
        st.markdown(methods_md.read_text(encoding="utf-8"))
