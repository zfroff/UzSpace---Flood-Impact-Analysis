"""Sardoba flood impact: web demo.

Run from the repository root (so .streamlit/config.toml is picked up):
    streamlit run app/streamlit_app.py

The app only reads files. Numbers come from outputs/ (written by the analysis core);
the SAR evidence comes straight from the data pack. Layers that depend on core outputs
appear as soon as the matching file exists.

Deep link: ?lat=40.56300&lon=68.49130 opens the app with that place checked
(the Telegram bot sends such links).

A click on either map reruns only the two map views (keyed fragments "cmp_view" and
"map_view"), not the whole page, so a click is quick and the header never redraws.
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
from streamlit.errors import StreamlitAPIException  # noqa: E402
from streamlit_folium import st_folium  # noqa: E402

from app import compare, point_panel, previews, safety_ui, theme  # noqa: E402
from app.theme import GEO, esc, num, sym  # noqa: E402
from src.common import paths  # noqa: E402
from src.safety import flood_source  # noqa: E402

st.set_page_config(page_title="Sardoba flood impact: Sentinel-1 before and after", page_icon=":material/water:",
                   layout="wide", initial_sidebar_state="collapsed")
theme.inject_css()

CATEGORY_COLORS = {
    "correctly_detected_flooding": GEO["val_detected"],
    "false_positives": GEO["val_false_pos"],
    "missed_flooding": GEO["val_missed"],
    "correctly_non_flooded": GEO["val_correct_dry"],
    "uncertain_cases": GEO["val_uncertain"],
}
CATEGORY_LABELS = {
    "correctly_detected_flooding": "Correctly detected flooding",
    "false_positives": "False positives",
    "missed_flooding": "Missed flooding",
    "correctly_non_flooded": "Correctly non-flooded",
    "uncertain_cases": "Uncertain cases",
}
METRIC_LABELS = {
    "likely_newly_flooded_area": "Likely newly flooded area",
    "potentially_exposed_cropland": "Potentially exposed cropland",
    "potentially_exposed_drivable_roads": "Potentially exposed drivable roads (indicative)",
    "potentially_exposed_all_roads": "Potentially exposed roads, all classes (indicative)",
    "diag_correctly_detected_flooding": "Validation: correctly detected flooding",
    "diag_false_positives": "Validation: false positives",
    "diag_missed_flooding": "Validation: missed flooding",
    "diag_correctly_non_flooded": "Validation: correctly non-flooded",
    "diag_uncertain_cases": "Validation: uncertain cases",
}
KIND_NAMES = {"school": ("school", "schools"), "public_building": ("public building", "public buildings"),
              "kindergarten": ("kindergarten", "kindergartens"), "clinic": ("clinic", "clinics"),
              "hospital": ("hospital", "hospitals"), "community_centre": ("community centre", "community centres")}
PROVISIONAL_LABEL = "Provisional flood mask (crude rule, final analysis pending)"
DEEP_LINK_ZOOM = 13
VIEW_KEYS = ["cmp_view", "map_view"]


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
ss.setdefault("obj_click_seen", None)   # last folium priority-marker click already turned into a query
ss.setdefault("swipe_seen_t", None)     # last swipe-map click already turned into a query
ss.setdefault("map_center", None)       # set only when the view should jump
ss.setdefault("map_zoom", None)
ss.setdefault("view_token", 0)          # bumped when the swipe map should fly to map_center
ss.setdefault("deeplink_done", False)

MAP_KEY = "main_map"
SWIPE_KEY = "swipe_main"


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


def _rerun_views() -> None:
    """From a widget callback: rerun only the two map views (both show the checked place)."""
    try:
        st.rerun(VIEW_KEYS)
    except StreamlitAPIException:  # not in a callback (or a test harness): the default rerun follows
        pass


def _clear_and_refresh() -> None:
    clear_point()
    _rerun_views()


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


def _priority_click(value) -> tuple[float, float] | None:
    """The location of a clicked priority marker (its tooltip starts with '#<rank>')."""
    if not isinstance(value, dict):
        return None
    obj, tip = value.get("last_object_clicked"), str(value.get("last_object_clicked_tooltip") or "")
    if not obj or obj.get("lat") is None or not tip.strip().startswith("#"):
        return None
    return round(float(obj["lat"]), 6), round(float(obj["lng"]), 6)


def _on_map_change() -> None:
    """Runs before the rerun triggered by a folium click: the route is drawn on the very next run."""
    value = ss.get(MAP_KEY)
    changed = False
    point = _click_to_point(value)
    if point and point != ss["last_click_seen"]:
        ss["last_click_seen"] = point
        set_point(point)
        changed = True
    marker = _priority_click(value)
    if marker and marker != ss["obj_click_seen"]:
        ss["obj_click_seen"] = marker
        set_point(marker)
        changed = True
    if changed:
        _rerun_views()


def _on_swipe_change() -> None:
    click = ss.get(SWIPE_KEY)
    if isinstance(click, dict) and click.get("t") != ss["swipe_seen_t"] and click.get("lat") is not None:
        ss["swipe_seen_t"] = click.get("t")
        set_point((click["lat"], click["lon"]))
        _rerun_views()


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


def places_sentence() -> str:
    """'110 candidate safe places: 90 schools, 8 public buildings, ...' from the loaded places."""
    try:
        counts = safety_places(MASK_KEY)["kind"].value_counts()
    except Exception:  # noqa: BLE001
        return "candidate safe places (schools, kindergartens, clinics, hospitals, public buildings)"
    parts = []
    for kind, n in counts.items():
        one, many = KIND_NAMES.get(kind, (str(kind).replace("_", " "),) * 2)
        parts.append(f"{n} {one if n == 1 else many}")
    return f"{int(counts.sum())} candidate safe places ({', '.join(parts)})"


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
    rows = []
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
        rows.append(f"<span>{label}</span><span class='{'ok' if has(p) else 'wait'}'>"
                    f"{'Ready' if has(p) else 'Waiting'}</span>")
    st.markdown("<div class='sb-status'>" + "".join(rows) + "</div>", unsafe_allow_html=True)
    if SAFETY_ERROR:
        st.error(f"Safe places unavailable: {SAFETY_ERROR}")
    theme.sidebar_title("Data")
    st.caption(
        "Copernicus Sentinel-1 (ESA), JRC Global Surface Water, ESA WorldCover 2020, "
        "© OpenStreetMap contributors. Satellite basemap: Esri World Imagery (present day, not 2020)."
    )


# ---------- header: product, dates, title with the finding, the four totals ----------

theme.topbar(breach="1 May 2020", pre="23 Apr 2020", post="5 May 2020")

summary_df = None
summary_values = {}
if has(paths.OUT_SUMMARY):
    summary_df = read_csv(str(paths.OUT_SUMMARY), _mtime(paths.OUT_SUMMARY))
    summary_values = dict(zip(summary_df["metric"], pd.to_numeric(summary_df["value"], errors="coerce")))


def _val(metric: str, fmt: str):
    v = summary_values.get(metric)
    return None if v is None or pd.isna(v) else format(float(v), fmt)


flood_ha, crop_ha = _val("likely_newly_flooded_area", ",.0f"), _val("potentially_exposed_cropland", ",.0f")
if flood_ha and crop_ha:
    finding = (f"Sentinel-1 radar four days after the breach shows <b>{flood_ha} ha</b> of likely new "
               f"flooding in the pilot area; <b>{crop_ha} ha</b> of it is cropland.")
else:
    finding = ("Sentinel-1 radar from before and after the breach shows where water newly spread; "
               "the totals appear when the analysis core has run.")

col_title, col_kpis = st.columns([1, 1.3], gap="large", vertical_alignment="bottom")
with col_title:
    theme.title("Sardoba Dam breach, 1 May 2020", finding)
    # check a place by coordinates (map clicks do the same)
    with st.form("manual_point", clear_on_submit=False, border=False):
        f1, f2 = st.columns([2.4, 1], vertical_alignment="bottom")
        point_text = f1.text_input("Check a place (lat, lon)", placeholder="40.56300, 68.49130",
                                   help="Decimal degrees. You can also click on either map, or open a link "
                                        "such as ?lat=40.563&lon=68.4913.")
        submitted = f2.form_submit_button("Check this place", type="primary", width="stretch")
pending_note = "awaiting the analysis core"
with col_kpis:
    theme.kpi_strip([
        {"label": "Likely new flooding", "value": flood_ha, "unit": "ha", "lead": True,
         "note": "permanent water excluded" if summary_values else pending_note, "color": GEO["flood"]},
        {"label": "Cropland potentially exposed", "value": crop_ha, "unit": "ha",
         "note": "WorldCover 2020 cropland in the flood" if summary_values else pending_note,
         "color": GEO["cropland"]},
        {"label": "Drivable roads in the flood", "value": _val("potentially_exposed_drivable_roads", ",.1f"),
         "unit": "km", "note": "indicative: OSM postdates 2020" if summary_values else pending_note,
         "color": GEO["road_drivable"], "kind": "line"},
        {"label": "All roads in the flood", "value": _val("potentially_exposed_all_roads", ",.1f"), "unit": "km",
         "note": "indicative, incl. tracks and paths" if summary_values else pending_note,
         "color": GEO["road_other"], "kind": "dash"},
    ])

if submitted:
    parsed = safety_ui.parse_latlon(point_text)
    if parsed is None:
        st.error("Enter latitude and longitude in decimal degrees, for example 40.563, 68.4913")
    else:
        set_point(parsed, jump=True)

if PROVISIONAL:
    theme.banner(
        "<b>Provisional flood mask.</b> The final mask from the analysis core is not available yet. The "
        "flood layer, the safe-place status and the routes use a crude threshold rule (no speckle "
        "filter, no patch cleanup). Treat them as a preview; the impact numbers never use it."
    )


def _point_arg(query):
    if not query:
        return None
    lat, lon, result, _ = query
    return {"lat": lat, "lon": lon, "flooded": bool(result and result.get("in_flood"))}


def render_report(query, where: str, show_safety: bool = True, compact: bool = False) -> None:
    if query:
        lat, lon, result, error = query
        if not compact:
            st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
        point_panel.render(lat, lon, result, error, MASK_KEY, key=where, show_safety=show_safety,
                           on_clear=_clear_and_refresh, compact=compact)
    else:
        theme.md(
            f"<div class='empty-state' style='margin-top:{0 if compact else 16}px'><b>Click anywhere on the map</b> to see "
            "everything the data says about that place: radar before and after, the change, the flood "
            "decision, land cover, the nearest road and the nearest safe place. "
            "Try <b>40.56300, 68.49130</b>, flooded cropland east of the reservoir.</div>"
        )


# ---------- swipe compare (fragment: a click reruns only the map views) ----------

CMP_HEIGHT = 560  # px, swipe map and the side panel next to it

@st.fragment(key="cmp_view")
def compare_view() -> None:
    query = current_query()
    options = compare.layer_options()
    keys = list(options)
    ss.setdefault("cmp_left", "pre_vv")
    ss.setdefault("cmp_right", "post_vv")
    for side in ("cmp_left", "cmp_right"):
        if ss[side] not in keys:
            ss[side] = "pre_vv" if side == "cmp_left" else "post_vv"
    with st.container(key="cmp_controls"):
        c1, c2, c3, c4, c5 = st.columns([2.3, 0.42, 2.3, 1.6, 1.25], vertical_alignment="bottom")
        left = c1.selectbox("Left of the divider", keys, format_func=options.get, key="cmp_left")
        c2.button("⇄", key="swap", on_click=_swap_sides, help="Swap left and right")
        right = c3.selectbox("Right of the divider", keys, format_func=options.get, key="cmp_right")
        basemap = c4.selectbox("Basemap", list(compare.BASEMAPS), key="cmp_base")
        opacity = c5.slider("Layer opacity", 0.3, 1.0, 0.9, 0.05, key="cmp_opacity")

    theme.md(f"<div class='mapnote'><span>{esc(theme.PILOT_NOTE)}</span>"
             "<span>Satellite and street basemaps are present day, not May 2020.</span></div>")
    # Map and the place report side by side, same height, so the whole flow fits on one screen
    # (no page scroll in the demo video). The report scrolls inside its own panel if it is long.
    col_map, col_panel = st.columns([1.5, 1], gap="medium")
    with col_map:
        click = compare.swipe_map(
            left, right, basemap=basemap, opacity=opacity,
            aoi_geojson=aoi_geojson(_mtime(paths.AOI_GPKG)), point=_point_arg(query),
            center=list(ss["map_center"]) if ss["map_center"] else None, zoom=ss["map_zoom"],
            view_token=ss["view_token"], height=CMP_HEIGHT, key=SWIPE_KEY, on_change=_on_swipe_change,
        )
        # Fallback if the callback did not see the click: handle it once with a full rerun.
        if isinstance(click, dict) and click.get("t") != ss["swipe_seen_t"] and click.get("lat") is not None:
            ss["swipe_seen_t"] = click.get("t")
            set_point((click["lat"], click["lon"]))
            st.rerun()
        theme.md("<div class='below-map'>Radar: dark means a smooth surface such as open water; new water shows as "
                 "areas that turn dark after the breach.</div>")
    with col_panel:
        with st.container(height=CMP_HEIGHT, border=False, key="cmp_panel"):
            render_report(query, "cmp", compact=True)


# ---------- safe places map (folium, fragment) ----------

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
    safety_ui.style_map(m)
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
        image_overlay(spec["url"], bounds=spec["bounds"], name="Permanent water (excluded)").add_to(m)
    if layers["flood"]:
        spec = compare.layer_spec("flood")
        image_overlay(spec["url"], bounds=spec["bounds"], opacity=0.85,
                      name=PROVISIONAL_LABEL if PROVISIONAL else "Likely new flooding").add_to(m)
    if layers["aoi"]:
        safety_ui.pilot_mask(aoi, m)
    if layers["roads"] and has(paths.OUT_EXPOSED_ROADS):
        roads = vector_latlon(str(paths.OUT_EXPOSED_ROADS), _mtime(paths.OUT_EXPOSED_ROADS))
        fields = [c for c in ("highway", "exposed_km") if c in roads.columns]
        aliases = {"highway": "Road class", "exposed_km": "Exposed length (km)"}
        folium.GeoJson(
            roads, name="Exposed roads (indicative)",
            style_function=lambda f: (
                {"color": GEO["road_drivable"], "weight": 4} if f["properties"].get("is_drivable")
                else {"color": GEO["road_other"], "weight": 2.5, "dashArray": "5 5"}),
            tooltip=folium.GeoJsonTooltip(fields=fields, aliases=[aliases[c] for c in fields], sticky=True),
        ).add_to(m)
    if layers["priority"] and has(paths.OUT_PRIORITY):
        pr = read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY))
        group = folium.FeatureGroup(name="Priority locations")
        for row in pr.itertuples():
            tip, body = safety_ui.priority_popup(row)
            folium.Marker(
                [row.lat, row.lon], tooltip=tip, popup=folium.Popup(body, max_width=320),
                icon=safety_ui.rank_icon(row.priority_rank, row.confidence),
            ).add_to(group)
        group.add_to(m)
    if layers["validation"] and has(paths.OUT_VALIDATION):
        res = read_csv(str(paths.OUT_VALIDATION), _mtime(paths.OUT_VALIDATION))
        pts = read_csv(str(paths.VAL_POINTS_CSV), _mtime(paths.VAL_POINTS_CSV))[["point_id", "lon", "lat"]]
        res = res.merge(pts, on="point_id", how="left")
        group = folium.FeatureGroup(name="Validation points (sample check)")
        for row in res.itertuples():
            color = CATEGORY_COLORS.get(row.category, GEO["outside"])
            tip = safety_ui.card(row.point_id, [
                ("Reference (Sentinel-2)", esc(str(row.suggested_label).replace("_", "-"))),
                ("Map", esc(str(row.model_output).replace("_", "-"))),
            ], tag=(CATEGORY_LABELS.get(row.category, row.category), color))
            folium.CircleMarker(
                [row.lat, row.lon], radius=7, weight=1.5, color="#0A1018",
                fill=True, fill_opacity=0.95, fill_color=color, tooltip=folium.Tooltip(tip),
            ).add_to(group)
        group.add_to(m)
    if layers["places"] and SAFETY is not None:
        safety_ui.places_layer(safety_places(MASK_KEY)).add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    return m


def map_key_html(lyr: dict) -> str:
    """A compact key for the layers that are switched on."""
    items = []
    if lyr["flood"]:
        items.append((GEO["provisional"] if PROVISIONAL else GEO["flood"], "box", "Likely new flooding"))
    if lyr["perm"]:
        items.append((GEO["perm"], "box", "Permanent water, excluded"))
    if lyr["roads"] and has(paths.OUT_EXPOSED_ROADS):
        items += [(GEO["road_drivable"], "line", "Exposed drivable road"), (GEO["road_other"], "dash", "Other road")]
    if lyr["priority"] and has(paths.OUT_PRIORITY):
        items.append(("#F2F5F6", "box", "Priority location (rank)"))
    if lyr["validation"] and has(paths.OUT_VALIDATION):
        items += [(CATEGORY_COLORS[k], "dot", CATEGORY_LABELS[k]) for k in CATEGORY_LABELS]
    return "<div class='key'>" + "".join(f"<span>{sym(c, k)}{esc(t)}</span>" for c, k, t in items) + "</div>"


@st.fragment(key="map_view")
def safety_view() -> None:
    query = current_query()
    t1, t2 = st.columns([5, 1.1], vertical_alignment="center")
    t1.markdown(
        f"<div class='lede' style='margin:0'>Flood status of {esc(places_sentence())}, and an indicative "
        "route by dry road from the checked place. Click a numbered priority marker to open its report.</div>",
        unsafe_allow_html=True,
    )
    with t2.popover("Map layers", width="stretch"):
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
    theme.md(f"<div class='mapnote'>{map_key_html(lyr)}<span>{esc(theme.PILOT_NOTE)}</span></div>")
    col_map, col_panel = st.columns([3, 1.25], gap="medium")
    with col_map:
        dynamic = safety_ui.query_layer(*query[:3]) if query else None
        # The base map script only changes when layers change, so the component stays mounted
        # (pan/zoom kept) across clicks; the point and route are added as a dynamic layer.
        out = st_folium(
            build_map(lyr), key=MAP_KEY, height=640, use_container_width=True,
            returned_objects=["last_clicked", "last_object_clicked", "last_object_clicked_tooltip"],
            feature_group_to_add=dynamic, center=ss["map_center"], zoom=ss["map_zoom"],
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
            theme.md(f"<div class='fine'>{esc(safety_ui.ROUTE_NOTE)}</div>")
    render_report(query, "map", show_safety=False)


# ---------- impact numbers, validation, method ----------

def summary_table(df: pd.DataFrame) -> str:
    rows = []
    for r in df.itertuples():
        v = pd.to_numeric(r.value, errors="coerce")
        unit = str(r.unit)
        dec = 0 if unit == "count" else (1 if unit == "km" else 0)
        val = "—" if pd.isna(v) else num(float(v), dec if unit != "ha" else 0)
        unit_txt = "points" if unit == "count" else unit
        note = str(r.notes).split(". ")[0] if isinstance(r.notes, str) else ""
        rows.append(f"<tr><td class='id'>{esc(METRIC_LABELS.get(r.metric, r.metric))}</td>"
                    f"<td class='v'>{val} <small>{esc(unit_txt)}</small></td><td><small>{esc(note)}</small></td></tr>")
    return ("<div class='scroll-x'><table class='dt'><tr><th>Metric</th><th class='r'>Value</th><th>How it was "
            "computed</th></tr>" + "".join(rows) + "</table></div>")


def roads_bars(df: pd.DataFrame) -> str:
    df = df.sort_values("exposed_km", ascending=False)
    top = float(df["exposed_km"].max() or 1.0)
    out = []
    for r in df.itertuples():
        drivable = str(r.is_drivable).lower() == "true"
        w = max(0.0, float(r.exposed_km)) / top * 88
        bar = (f"<i class='b' style='width:{w:.2f}%;background:{GEO['road_drivable']}'></i>" if drivable
               else f"<i class='b dash' style='width:{w:.2f}%'></i>")
        km = float(r.exposed_km)
        val = "0" if km == 0 else ("&lt;0.01" if km < 0.005 else (f"{km:,.2f}" if km < 1 else f"{km:,.1f}"))
        out.append(f"<div class='nm'>{esc(str(r.highway).replace('_', ' '))}"
                   f"<small>{'drivable' if drivable else 'not drivable'}</small></div>"
                   f"<div class='tr'>{bar}<span class='vl'>{val} <small>km</small></span></div>")
    return "<div class='bars'>" + "".join(out) + "</div>"


def priority_table(df: pd.DataFrame) -> str:
    rows = []
    for r in df.sort_values("priority_rank").itertuples():
        title, facts = safety_ui.priority_facts(r)
        fact_txt = "; ".join(f"{k.lower()} {v}" for k, v in facts[:3]).replace("<br>", ", ")
        fact_txt = fact_txt.replace("<small>", "(").replace("</small>", ")")
        conf = str(r.confidence)
        rows.append(f"<tr><td class='v' style='text-align:left'>{int(r.priority_rank)}</td>"
                    f"<td class='id'>{esc(title)}<br><small>{esc(r.location_id)}</small></td>"
                    f"<td>{fact_txt or esc(r.priority_reason)}</td>"
                    f"<td><span class='tagc'>{sym(safety_ui.CONFIDENCE_COLORS.get(conf, '#71859A'), 'dot')}"
                    f"{esc(conf)}</span></td>"
                    f"<td class='r'>{r.lat:.5f}, {r.lon:.5f}</td></tr>")
    return ("<div class='scroll-x'><table class='dt'><tr><th>Rank</th><th>Location</th><th>Key facts</th>"
            "<th>Confidence</th><th class='r'>Lat, lon</th></tr>" + "".join(rows) + "</table></div>")


def validation_block(res: pd.DataFrame) -> str:
    counts = res["category"].value_counts().reindex(CATEGORY_LABELS.keys(), fill_value=0)
    total = int(counts.sum())
    cells = "".join(
        f"<div><div class='lbl'>{sym(CATEGORY_COLORS[k], 'dot')}<span>{esc(CATEGORY_LABELS[k])}</span></div>"
        f"<div class='val'>{int(counts[k])}<small>of {total}</small></div></div>" for k in CATEGORY_LABELS)
    stack = "".join(
        f"<i style='flex:{int(counts[k])};background:{CATEGORY_COLORS[k]}' title='{esc(CATEGORY_LABELS[k])}: "
        f"{int(counts[k])}'></i>" for k in CATEGORY_LABELS if counts[k] > 0)
    rows = "".join(
        f"<tr><td class='id'>{esc(r.point_id)}</td><td>{esc(str(r.suggested_label).replace('_', '-'))}</td>"
        f"<td>{esc(str(r.model_output).replace('_', '-'))}</td>"
        f"<td><span class='tagc'>{sym(CATEGORY_COLORS.get(r.category, '#71859A'), 'dot')}"
        f"{esc(CATEGORY_LABELS.get(r.category, r.category))}</span></td></tr>" for r in res.itertuples())
    return (f"<div class='vcounts'>{cells}</div><div class='stack' role='img' aria-label='{total} validation points "
            f"by category'>{stack}</div>"
            "<div class='sec'><b>All 36 points</b></div>"
            "<div class='scroll-x'><table class='dt narrow'><tr><th>Point</th><th>Reference (Sentinel-2)</th>"
            f"<th>Map</th><th>Category</th></tr>{rows}</table></div>")


tab_cmp, tab_map, tab_numbers, tab_validation, tab_method = st.tabs(
    ["Swipe compare", "Safe places & routes", "Impact numbers", "Validation", "How the flood boundary was found"]
)

with tab_cmp:
    compare_view()

with tab_map:
    safety_view()

with tab_numbers:
    if summary_df is not None:
        theme.section("<b>Summary metrics</b>")
        theme.md("<p class='lede'>All areas and lengths are computed in EPSG:32642 inside the pilot boundary. "
                 "Road totals are <b>indicative</b>: current OpenStreetMap geometry postdates May 2020. Everything "
                 "inside the flood footprint is <b>potentially exposed</b>, not confirmed damaged.</p>")
        theme.md(summary_table(summary_df))
    else:
        theme.md("<div class='empty-state'>Waiting for <code>outputs/summary_metrics.csv</code> "
                 "from the analysis core.</div>")

    if has(paths.OUT_ROADS_BY_CLASS):
        by_class = read_csv(str(paths.OUT_ROADS_BY_CLASS), _mtime(paths.OUT_ROADS_BY_CLASS))
        theme.section("<b>Exposed road length by OpenStreetMap class</b>, indicative")
        c_bars, c_note = st.columns([1.6, 1], gap="large")
        with c_bars:
            theme.md(roads_bars(by_class))
        with c_note:
            drv = by_class.loc[by_class["is_drivable"].astype(str).str.lower() == "true", "exposed_km"].sum()
            theme.md(f"<div class='card'><h4>How to read it</h4><div class='legend-row' style='margin:0 0 10px'>"
                     f"<span>{sym(GEO['road_drivable'], 'line')}Drivable class</span>"
                     f"<span>{sym(GEO['road_other'], 'dash')}Not drivable</span></div>"
                     f"<div class='muted small' style='line-height:1.5'>Length of each road class clipped to the "
                     f"likely new flood. Drivable classes add up to <b style='color:#F2F5F6'>{drv:,.1f} km</b>; "
                     "most of the rest is field tracks. The same colours mark the roads on the safe-places map.</div></div>")

    if has(paths.OUT_PRIORITY):
        theme.section("<b>Where to inspect first</b>")
        theme.md(priority_table(read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY))))

with tab_validation:
    theme.md(
        "<p class='lede'>Sample check on the <b>36 validation points</b> against Sentinel-2 L2A (19 April and "
        "4 May 2020). Thresholds were tuned on the 10 development points only. These counts describe the "
        "checked sample, not area-wide accuracy.</p>"
    )
    if has(paths.OUT_VALIDATION):
        res = read_csv(str(paths.OUT_VALIDATION), _mtime(paths.OUT_VALIDATION))
        theme.md(validation_block(res))
    else:
        theme.md("<div class='empty-state'>Waiting for <code>outputs/validation_results.csv</code> "
                 "from the analysis core.</div>")

with tab_method:
    drop_db, water_db = point_panel._thresholds()
    c_steps, c_hist = st.columns([1, 1.15], gap="large")
    with c_steps:
        theme.section("<b>Six steps from radar to flood boundary</b>")
        theme.md(
        "<ol class='steps'>"
        "<li><b>Two radar images, same orbit.</b> Sentinel-1A VV backscatter in dB, before (23 Apr) and after "
        "(5 May 2020).</li>"
        "<li><b>Speckle filter</b> to reduce radar noise.</li>"
        "<li><b>Directional change.</b> New open water is smooth and reflects the radar away, so backscatter "
        f"<i>drops</i>. A pixel is a candidate when after minus before is below {num(drop_db, 1)} dB and the "
        f"after image is darker than {num(water_db, 0)} dB, as open water is. An absolute difference is not "
        "used: it would also catch the drained margins of the Sardoba reservoir, where backscatter "
        "<i>increased</i>.</li>"
        "<li><b>Remove permanent water</b> (JRC occurrence 80 % or more, or WorldCover 2020 water).</li>"
        "<li><b>Drop tiny patches</b> below a minimum size.</li>"
        "<li><b>Clip to the pilot boundary</b>, then intersect with cropland and roads in EPSG:32642.</li>"
        "</ol>"
        )
    with c_hist:
        counts, edges = histogram((_mtime(paths.PRE_VV), _mtime(paths.POST_VV)))
        theme.section("<b>Backscatter change across the pilot area</b>, after minus before, pixels per 0.25 dB")
        theme.md(theme.histogram_html(counts, edges, drop_db, "Histogram of the VV backscatter change"))
        theme.md(f"<div class='legend-row'><span>{sym(theme.ACCENT)}Below the change threshold: candidate new "
                 "water, before the darkness test, permanent-water removal and patch cleanup</span>"
                 f"<span>{sym(theme.RAISED)}Other pixels</span></div>")
    methods_md = paths.ROOT / "docs" / "METHODS.md"
    if methods_md.exists():
        st.markdown("<div style='height:24px'></div>", unsafe_allow_html=True)
        st.markdown(methods_md.read_text(encoding="utf-8"))
