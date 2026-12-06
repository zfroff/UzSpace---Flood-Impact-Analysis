"""Sardoba flood impact: web demo.

Run from the repository root (so .streamlit/config.toml is picked up):
    streamlit run app/streamlit_app.py

Two modes, chosen at the top:
  * "I need help" (default): use my location / tap the map / type lat, lon, then a short card
    (in flood zone or not, nearest safe place, route by dry roads) and the route on the map.
  * "Responders": alert panel, map with routes and priority locations, swipe compare of the
    radar, roads by class, validation and a short method.

The app only reads files. Numbers come from outputs/ (written by the analysis core); the SAR
evidence comes straight from the data pack. It does not forecast floods: it maps likely new
flooding from a Sentinel-1 radar pass after the event.

Deep link: ?lat=40.56300&lon=68.49130 opens the app with that place checked (the Telegram bot
sends such links); add &mode=responders to open the responders view.

A click on a map reruns only the map views of the current mode (keyed fragments), not the
whole page, so a click is quick and the header never redraws.
"""
import math
import sys
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import geo_env  # noqa: E402,F401  (must be imported before rasterio/geopandas)

import folium  # noqa: E402
import geopandas as gpd  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
import yaml  # noqa: E402
from streamlit.errors import StreamlitAPIException  # noqa: E402
from streamlit_folium import st_folium  # noqa: E402

from app import compare, point_panel, safety_ui, theme  # noqa: E402
from app.theme import GEO, esc, num, sym  # noqa: E402
from src.common import paths  # noqa: E402
from src.safety import flood_source  # noqa: E402

st.set_page_config(page_title="Sardoba flood check", page_icon=":material/water:",
                   layout="wide", initial_sidebar_state="collapsed")
theme.inject_css()

REPO_URL = "https://github.com/zfroff/UzSpace---Flood-Impact-Analysis"
PEOPLE_CSV = paths.ROOT / "outputs" / "people_buildings_exposure.csv"
POST_PASS = "5 May 2020, 01:30 UTC"
HELP, RESP = "I need help", "Responders"
MODES = [HELP, RESP]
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
PLACE_GROUPS = [("flooded", "Inside the flood"), ("near_flood", "Near the flood"), ("safe", "Safe")]
PROVISIONAL_LABEL = "Provisional flood mask"
DEEP_LINK_ZOOM = 13
FIT_W, FIT_H = 560, 480   # map size used to fit a route into view (fits a phone, too)
# Map row: map about 62 %, side panel about 38 %, so the panel's content never gets squeezed.
MAP_COLS = [1.6, 1]
HELP_MAP_H, RESP_MAP_H, SWIPE_H = 580, 600, 620   # px on desktop; phones get about 60vh (theme.py)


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


# ---------- session state, deep link, clicks ----------

ss = st.session_state
ss.setdefault("query_point", None)      # (lat, lon) being checked
ss.setdefault("click_seen", {})         # map key -> last folium click already turned into a query
ss.setdefault("obj_click_seen", None)   # last folium priority-marker click already turned into a query
ss.setdefault("swipe_seen_t", None)     # last swipe-map click already turned into a query
ss.setdefault("locate_seen_t", None)    # last geolocation fix already turned into a query
ss.setdefault("map_center", None)       # set only when the view should jump
ss.setdefault("map_zoom", None)
ss.setdefault("view_token", 0)          # bumped when the swipe map should fly to map_center
ss.setdefault("deeplink_done", False)
ss.setdefault("alert_text", None)
if "mode" not in ss:
    ss["mode"] = RESP if str(st.query_params.get("mode", "")).lower() == "responders" else HELP

SWIPE_KEY = "swipe_main"


def view_keys() -> list[str]:
    return ["help_view"] if ss.get("mode") == HELP else ["cmp_view", "map_view"]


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
    """From a widget callback: rerun only the map views of the current mode."""
    try:
        st.rerun(view_keys())
    except StreamlitAPIException:  # not in a callback (or a test harness): the default rerun follows
        pass


def _clear_and_refresh() -> None:
    clear_point()
    _rerun_views()


def _on_mode() -> None:
    try:
        if ss["mode"] == RESP:
            st.query_params["mode"] = "responders"
        elif "mode" in st.query_params:
            del st.query_params["mode"]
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


def _priority_click(value) -> tuple[float, float] | None:
    """The location of a clicked priority marker (its tooltip starts with '#<rank>')."""
    if not isinstance(value, dict):
        return None
    obj, tip = value.get("last_object_clicked"), str(value.get("last_object_clicked_tooltip") or "")
    if not obj or obj.get("lat") is None or not tip.strip().startswith("#"):
        return None
    return round(float(obj["lat"]), 6), round(float(obj["lng"]), 6)


def _take_folium_click(map_key: str, value) -> bool:
    """Turn a new folium click (map or priority marker) into the checked place. True if it changed."""
    changed = False
    point = _click_to_point(value)
    if point and point != ss["click_seen"].get(map_key):
        ss["click_seen"][map_key] = point
        set_point(point)
        changed = True
    marker = _priority_click(value)
    if marker and marker != ss["obj_click_seen"]:
        ss["obj_click_seen"] = marker
        set_point(marker)
        changed = True
    return changed


def _on_folium_change(map_key: str) -> None:
    """Runs before the rerun triggered by a folium click: the route is drawn on the very next run."""
    if _take_folium_click(map_key, ss.get(map_key)):
        _rerun_views()


def _on_swipe_change() -> None:
    click = ss.get(SWIPE_KEY)
    if isinstance(click, dict) and click.get("t") != ss["swipe_seen_t"] and click.get("lat") is not None:
        ss["swipe_seen_t"] = click.get("t")
        set_point((click["lat"], click["lon"]))
        _rerun_views()


def _new_fix(value) -> tuple[float, float] | None:
    if isinstance(value, dict) and value.get("lat") is not None and value.get("t") != ss["locate_seen_t"]:
        ss["locate_seen_t"] = value.get("t")
        return value["lat"], value["lon"]
    return None


def _on_locate() -> None:
    fix = _new_fix(ss.get("locate"))
    if fix:
        set_point(fix, jump=True)
        _rerun_views()


def _swap_sides() -> None:
    ss["cmp_left"], ss["cmp_right"] = ss.get("cmp_right", "post_vv"), ss.get("cmp_left", "pre_vv")


def _pick(lat: float, lon: float) -> None:
    set_point((lat, lon), jump=True)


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


def fit_view(query) -> tuple[list | None, int | None]:
    """Centre and zoom that show the checked place and its whole route (else the last jump)."""
    if not query:
        return (list(ss["map_center"]) if ss["map_center"] else None), ss["map_zoom"]
    lat, lon, result, _ = query
    pts = [(lat, lon)]
    route = safety_ui.usable_route(result)
    if route:
        pts += [(p[0], p[1]) for p in route["line_latlon"]] + [(route["place"]["lat"], route["place"]["lon"])]
    if len(pts) == 1:
        return [lat, lon], 14
    lats, lons = [p[0] for p in pts], [p[1] for p in pts]

    def merc(v):
        return math.log(math.tan(math.pi / 4 + math.radians(v) / 2))
    dlon = max(max(lons) - min(lons), 1e-4)
    dy = max(abs(merc(max(lats)) - merc(min(lats))), 1e-6)
    zoom = min(math.log2(FIT_W * 360 / (256 * dlon)), math.log2(FIT_H * 2 * math.pi / (256 * dy)))
    return [(min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2], int(max(9, min(16, math.floor(zoom - 0.3))))


def route_arg(query) -> dict | None:
    """The route in the form the swipe map draws it."""
    route = safety_ui.usable_route(query[2]) if query else None
    if not route:
        return None
    place = route["place"]
    return {"line": [[p[0], p[1]] for p in route["line_latlon"]],
            "dest": {"lat": place["lat"], "lon": place["lon"], "name": place["name"]}}


def _point_arg(query):
    if not query:
        return None
    lat, lon, result, _ = query
    return {"lat": lat, "lon": lon, "flooded": bool(result and result.get("in_flood"))}


def render_card(query, where: str, mode: str) -> None:
    lat, lon, result, error = query
    point_panel.render(lat, lon, result, error, MASK_KEY, key=where, mode=mode, on_clear=_clear_and_refresh)


def render_details(query, where: str) -> None:
    """Radar details for responders, full width of the container it is called in."""
    point_panel.render_details(query[0], query[1], MASK_KEY, key=where)


def check_form(key: str, label: str) -> None:
    """lat, lon input + button; sets the checked place on submit."""
    with st.form(key, clear_on_submit=False, border=False):
        f1, f2 = st.columns([2.4, 1], vertical_alignment="bottom")
        text = f1.text_input(label, placeholder="40.563, 68.491")
        submitted = f2.form_submit_button("Check this place", type="primary", width="stretch")
    if submitted:
        parsed = safety_ui.parse_latlon(text)
        if parsed is None:
            st.error("Enter lat, lon in decimal degrees, e.g. 40.563, 68.491")
        else:
            set_point(parsed, jump=True)


# ---------- summary numbers ----------

summary_values = {}
if has(paths.OUT_SUMMARY):
    _df = read_csv(str(paths.OUT_SUMMARY), _mtime(paths.OUT_SUMMARY))
    summary_values = dict(zip(_df["metric"], pd.to_numeric(_df["value"], errors="coerce")))
people_values = {}
if has(PEOPLE_CSV):
    _df = read_csv(str(PEOPLE_CSV), _mtime(PEOPLE_CSV))
    people_values = dict(zip(_df["metric"], pd.to_numeric(_df["value"], errors="coerce")))


def _val(metric: str, fmt: str, values: dict | None = None):
    v = (summary_values if values is None else values).get(metric)
    return None if v is None or pd.isna(v) else format(float(v), fmt)


def people_range() -> str | None:
    """'512–1,715' people inside the flood (GHSL to WorldPop 2020), or None."""
    vals = [people_values.get(k) for k in ("population_exposed_headline_ghsl", "population_exposed_headline_worldpop")]
    vals = sorted(float(v) for v in vals if v is not None and not pd.isna(v))
    if not vals:
        return None
    return f"{vals[0]:,.0f}" if len(vals) == 1 or vals[0] == vals[-1] else f"{vals[0]:,.0f}–{vals[-1]:,.0f}"


# ---------- maps (folium) ----------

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

    radar = layers.get("radar", "None")
    if radar != "None":
        key = {"Before (23 Apr)": "pre_vv", "After (5 May)": "post_vv", "Change (after − before)": "change"}[radar]
        spec = compare.layer_spec(key)
        image_overlay(spec["url"], bounds=spec["bounds"], opacity=0.85,
                      name=f"Sentinel-1 VV: {radar}").add_to(m)
    if layers.get("perm"):
        spec = compare.layer_spec("perm")
        image_overlay(spec["url"], bounds=spec["bounds"], name="Permanent water (excluded)").add_to(m)
    if layers.get("flood"):
        spec = compare.layer_spec("flood")
        image_overlay(spec["url"], bounds=spec["bounds"], opacity=0.85,
                      name=PROVISIONAL_LABEL if PROVISIONAL else "Likely new flooding").add_to(m)
    if layers.get("aoi"):
        safety_ui.pilot_mask(aoi, m)
    if layers.get("roads") and has(paths.OUT_EXPOSED_ROADS):
        roads = vector_latlon(str(paths.OUT_EXPOSED_ROADS), _mtime(paths.OUT_EXPOSED_ROADS))
        fields = [c for c in ("highway", "exposed_km") if c in roads.columns]
        aliases = {"highway": "Road class", "exposed_km": "In flood (km)"}
        folium.GeoJson(
            roads, name="Exposed roads (indicative)",
            style_function=lambda f: (
                {"color": GEO["road_drivable"], "weight": 4} if f["properties"].get("is_drivable")
                else {"color": GEO["road_other"], "weight": 2.5, "dashArray": "5 5"}),
            tooltip=folium.GeoJsonTooltip(fields=fields, aliases=[aliases[c] for c in fields], sticky=True),
        ).add_to(m)
    if layers.get("priority") and has(paths.OUT_PRIORITY):
        pr = read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY))
        group = folium.FeatureGroup(name="Priority locations")
        for row in pr.itertuples():
            tip, body = safety_ui.priority_popup(row)
            folium.Marker(
                [row.lat, row.lon], tooltip=tip, popup=folium.Popup(body, max_width=320),
                icon=safety_ui.rank_icon(row.priority_rank, row.confidence),
            ).add_to(group)
        group.add_to(m)
    if layers.get("validation") and has(paths.OUT_VALIDATION):
        res = read_csv(str(paths.OUT_VALIDATION), _mtime(paths.OUT_VALIDATION))
        pts = read_csv(str(paths.VAL_POINTS_CSV), _mtime(paths.VAL_POINTS_CSV))[["point_id", "lon", "lat"]]
        res = res.merge(pts, on="point_id", how="left")
        group = folium.FeatureGroup(name="Validation points")
        for row in res.itertuples():
            color = CATEGORY_COLORS.get(row.category, GEO["outside"])
            tip = safety_ui.card(row.point_id, [
                ("Sentinel-2", esc(str(row.suggested_label).replace("_", "-"))),
                ("Map", esc(str(row.model_output).replace("_", "-"))),
            ], tag=(CATEGORY_LABELS.get(row.category, row.category), color))
            folium.CircleMarker(
                [row.lat, row.lon], radius=7, weight=1.5, color="#0A1018",
                fill=True, fill_opacity=0.95, fill_color=color, tooltip=folium.Tooltip(tip),
            ).add_to(group)
        group.add_to(m)
    if layers.get("places") and SAFETY is not None:
        safety_ui.places_layer(safety_places(MASK_KEY)).add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    return m


def folium_view(layers: dict, query, map_key: str, height: int) -> None:
    """The folium map with the checked place and its route; fits the route into view."""
    center, zoom = fit_view(query)
    out = st_folium(
        build_map(layers), key=map_key, height=height, use_container_width=True,
        returned_objects=["last_clicked", "last_object_clicked", "last_object_clicked_tooltip"],
        feature_group_to_add=safety_ui.query_layer(*query[:3]) if query else None,
        center=center, zoom=zoom, on_change=partial(_on_folium_change, map_key),
    )
    # Fallback if the callback did not see the click: handle it once, then rerun to draw the route.
    if _take_folium_click(map_key, out):
        st.rerun()


def map_key_html(lyr: dict) -> str:
    """A compact key for the layers that are switched on."""
    items = []
    if lyr.get("flood"):
        items.append((GEO["provisional"] if PROVISIONAL else GEO["flood"], "box", "Likely new flooding"))
    if lyr.get("perm"):
        items.append((GEO["perm"], "box", "Permanent water"))
    if lyr.get("roads") and has(paths.OUT_EXPOSED_ROADS):
        items += [(GEO["road_drivable"], "line", "Drivable road"), (GEO["road_other"], "dash", "Other road")]
    if lyr.get("priority") and has(paths.OUT_PRIORITY):
        items.append(("#F2F5F6", "box", "Priority (rank)"))
    if lyr.get("validation") and has(paths.OUT_VALIDATION):
        items += [(CATEGORY_COLORS[k], "dot", CATEGORY_LABELS[k]) for k in CATEGORY_LABELS]
    return "<div class='key'>" + "".join(f"<span>{sym(c, k)}{esc(t)}</span>" for c, k, t in items) + "</div>"


# ---------- header ----------

theme.topbar(breach="1 May 2020", pre="23 Apr 2020", post="5 May 2020")
st.segmented_control("Mode", MODES, key="mode", required=True, label_visibility="collapsed",
                     on_change=_on_mode, width="stretch")
mode = ss.get("mode") or HELP
if PROVISIONAL:
    theme.banner("<b>Provisional flood mask.</b> Final analysis pending; totals never use it.")


# ---------- mode 1: I need help ----------

@st.fragment(key="help_view")
def help_view() -> None:
    theme.md("<div class='hero'>Are you in the flood zone?</div>"
             "<div class='hero-sub'>Find the nearest safe place and a route by dry roads.</div>")
    c_loc, c_form = st.columns([1, 1.5], gap="medium", vertical_alignment="bottom")
    with c_loc:
        fix = _new_fix(point_panel.locate_button(key="locate", on_change=_on_locate))
        if fix:  # fallback if the callback did not see the fix
            set_point(fix, jump=True)
    with c_form:
        check_form("help_form", "Or type lat, lon")
    query = current_query()
    with st.container(key="help_row"):
        c_map, c_card = st.columns(MAP_COLS, gap="medium")
        with c_map:
            folium_view({"aoi": True, "perm": True, "flood": True, "places": True}, query, "help_map", HELP_MAP_H)
            if SAFETY is not None:
                safety_ui.render_legend()
        with c_card:
            if query:
                render_card(query, "help", "help")
            elif SAFETY is None:
                st.error(f"Safe places unavailable: {SAFETY_ERROR}")
            else:
                theme.md("<div class='empty-state'><b>Tap the map where you are</b></div>")


# ---------- mode 2: responders ----------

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
        left = c1.selectbox("Left", keys, format_func=options.get, key="cmp_left")
        c2.button("⇄", key="swap", on_click=_swap_sides, help="Swap sides")
        right = c3.selectbox("Right", keys, format_func=options.get, key="cmp_right")
        basemap = c4.selectbox("Basemap", list(compare.BASEMAPS), key="cmp_base")
        opacity = c5.slider("Opacity", 0.3, 1.0, 0.9, 0.05, key="cmp_opacity")

    click = compare.swipe_map(
        left, right, basemap=basemap, opacity=opacity,
        aoi_geojson=aoi_geojson(_mtime(paths.AOI_GPKG)), point=_point_arg(query), route=route_arg(query),
        center=list(ss["map_center"]) if ss["map_center"] else None, zoom=ss["map_zoom"],
        view_token=ss["view_token"], height=SWIPE_H, key=SWIPE_KEY, on_change=_on_swipe_change,
    )
    # Fallback if the callback did not see the click: handle it once with a full rerun.
    if isinstance(click, dict) and click.get("t") != ss["swipe_seen_t"] and click.get("lat") is not None:
        ss["swipe_seen_t"] = click.get("t")
        set_point((click["lat"], click["lon"]))
        st.rerun()
    if query:
        st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
        with st.container(key="cmp_detail_row"):
            c_card, c_det = st.columns([1, 1.5], gap="medium")
            with c_card:
                render_card(query, "cmp", "responders")
            with c_det:
                render_details(query, "cmp")


def priority_buttons(df: pd.DataFrame, limit: int, prefix: str) -> None:
    """Ranked priority locations as big tappable buttons; a tap checks the place and draws its route."""
    for r in df.sort_values("priority_rank").head(limit).itertuples():
        title, facts = safety_ui.priority_facts(r)
        fact = facts[0][1] if facts else ""
        label = f"#{int(r.priority_rank)}  {title}" + (f" · {fact}" if fact else "") + f" · {r.confidence}"
        st.button(label, key=f"{prefix}_{int(r.priority_rank)}", width="stretch",
                  on_click=_pick, args=(float(r.lat), float(r.lon)))


@st.fragment(key="map_view")
def safety_view() -> None:
    query = current_query()
    t1, t2 = st.columns([5, 1.1], vertical_alignment="center")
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
    with t1:
        theme.md(map_key_html(lyr))
    with st.container(key="map_row"):
        col_map, col_panel = st.columns(MAP_COLS, gap="medium")
        with col_map:
            folium_view(lyr, query, "main_map", RESP_MAP_H)
            if lyr["places"] and SAFETY is not None:
                safety_ui.render_legend()
        with col_panel:
            if query:
                render_card(query, "map", "responders")
            elif SAFETY is None:
                st.error(f"Safe places unavailable: {SAFETY_ERROR}")
            if has(paths.OUT_PRIORITY):
                theme.md("<div class='panel-title'>Priority locations</div>")
                with st.container(height=RESP_MAP_H - 70 if query is None else 300, border=False):
                    priority_buttons(read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY)), 50, "pri")
    if query:  # radar slider and readings: full width under the map, not in the side panel
        render_details(query, "map")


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


def tiles_html(items: list[tuple]) -> str:
    """items: (label, value, unit, sub, colour or None)."""
    out = []
    for label, value, unit, sub, color in items:
        mark = sym(color, "dot") if color else ""
        val = "—" if value is None else esc(value)
        out.append(f"<div class='tile'><div class='t'>{mark}<span>{esc(label)}</span></div>"
                   f"<div class='n'>{val}<small>{esc(unit)}</small></div>"
                   + (f"<div class='s'>{esc(sub)}</div>" if sub else "") + "</div>")
    return "<div class='tiles'>" + "".join(out) + "</div>"


def validation_html(res: pd.DataFrame) -> tuple[str, str]:
    """(count tiles and stacked bar, chips for all points)."""
    counts = res["category"].value_counts().reindex(CATEGORY_LABELS.keys(), fill_value=0)
    total = int(counts.sum())
    tiles = tiles_html([(CATEGORY_LABELS[k], str(int(counts[k])), f"of {total}", "", CATEGORY_COLORS[k])
                        for k in CATEGORY_LABELS])
    stack = "".join(
        f"<i style='flex:{int(counts[k])};background:{CATEGORY_COLORS[k]}' title='{esc(CATEGORY_LABELS[k])}: "
        f"{int(counts[k])}'></i>" for k in CATEGORY_LABELS if counts[k] > 0)
    chips = "".join(
        f"<span>{sym(CATEGORY_COLORS.get(r.category, '#71859A'), 'dot')}{esc(r.point_id)}"
        f"<small>{esc(str(r.suggested_label).replace('_', '-'))} → {esc(str(r.model_output).replace('_', '-'))}"
        f"</small></span>" for r in res.itertuples())
    return (tiles + f"<div class='stack' role='img' aria-label='{total} validation points by category'>{stack}</div>",
            f"<div class='pchips'>{chips}</div>")


OUT_S2_CHECK = paths.OUTPUT_DIR / "s2_crosscheck.csv"
OUT_GFM_CHECK = paths.OUTPUT_DIR / "benchmark_comparison.csv"
OUT_WILSON = paths.OUTPUT_DIR / "validation_wilson.csv"


def crosscheck_html() -> str:
    """Area-wide agreement of our flood map with Sentinel-2 water and the Copernicus GFM flood map.
    Report-only numbers written by s2_crosscheck.py and benchmark.py; they were never used to tune anything."""
    rows = []
    if has(OUT_S2_CHECK):
        s2 = read_csv(str(OUT_S2_CHECK), _mtime(OUT_S2_CHECK)).set_index("metric")["value"]
        def v(k):
            return float(s2[k])
        rows.append(("Sentinel-2 new water, 4 May", v("extent_headline_precision"),
                     v("extent_headline_recall"), v("extent_headline_f1"), v("extent_headline_iou"),
                     f"clear-sky {num(v('s2_clear_both_pct'), 0)} % of AOI"))
    if has(OUT_GFM_CHECK):
        g = read_csv(str(OUT_GFM_CHECK), _mtime(OUT_GFM_CHECK))
        h = g[(g["metric"] == "extent_vs_gfm") & (g["extent"] == "headline")]
        if len(h):
            r = h.iloc[0]
            rows.append(("Copernicus GFM flood, 5 May", float(r.precision), float(r.recall), float(r.f1),
                         float(r.iou), "same Sentinel-1 pass, other algorithms"))
    if not rows:
        return ""
    body = "".join(
        f"<tr><td>{esc(name)}<small>{esc(note)}</small></td><td>{p:.2f}</td><td>{rc:.2f}</td>"
        f"<td><b>{f1:.2f}</b></td><td>{iou:.2f}</td></tr>" for name, p, rc, f1, iou, note in rows)
    wil = ""
    if has(OUT_WILSON):
        w = read_csv(str(OUT_WILSON), _mtime(OUT_WILSON)).set_index("metric")
        def ci(k, label):
            r = w.loc[k]
            return (f"{label} {int(r.successes)}/{int(r.trials)} = {r.rate * 100:.0f} % "
                    f"(95 % CI {r.ci95_low * 100:.0f}–{r.ci95_high * 100:.0f} %)")
        wil = ("<div class='fine' style='margin:10px 0 0'>On the 28 non-uncertain check points: "
               + esc(ci("detection_rate", "flood found")) + "; " + esc(ci("false_alarm_rate", "false alarms"))
               + ". Wilson score interval.</div>")
    return (
        "<style>.xcheck{width:100%;border-collapse:collapse;font-size:14px;margin-top:4px}"
        ".xcheck th{color:var(--muted);font-weight:500;text-align:right;padding:6px 8px;border-bottom:1px solid var(--rule)}"
        ".xcheck th:first-child,.xcheck td:first-child{text-align:left}"
        ".xcheck td{padding:8px;text-align:right;border-bottom:1px solid var(--rule);color:var(--text)}"
        ".xcheck td small{display:block;color:var(--muted);font-size:12px}</style>"
        "<div class='panel-title' style='margin-top:22px'>Whole-map cross-check (report only)</div>"
        "<table class='xcheck'><tr><th>Reference</th><th title='share of our flood the reference also sees'>"
        "Precision</th><th title='share of the reference flood we also map'>Recall</th><th>F1</th><th>IoU</th></tr>"
        + body + "</table>" + wil
        + "<div class='fine' style='margin:8px 0 0'>Neither reference is ground truth. These numbers were not used "
        "to set any threshold (tuned on the 10 dev points only).</div>")


def method_params() -> dict:
    """Detection parameters from config/params.yaml (fallbacks = the frozen values)."""
    p = {"drop": -3.0, "water": -15.0, "vh": -1.0, "win": 5, "px": 20}
    try:
        cfg = yaml.safe_load(paths.CONFIG_PATH.read_text(encoding="utf-8"))
        cd = cfg["change_detection"]
        p.update(drop=float(cd["vv_diff_max_db"]), water=float(cd["post_vv_max_db"]),
                 vh=float(cd.get("vh_diff_max_db", p["vh"])) if cd.get("use_vh", True) else None,
                 win=int(cfg["speckle_filter"]["window"]), px=int(cfg["cleanup"]["min_patch_pixels"]))
    except Exception:  # noqa: BLE001
        pass
    return p


def method_html() -> str:
    p = method_params()
    vh = f", VH drop &lt; {num(p['vh'], 0)} dB" if p["vh"] is not None else ""
    return (
        "<ul class='method'>"
        "<li><b>Not a forecast.</b> Maps likely new flooding from each new Sentinel-1 radar pass after an event "
        "(every 12 days here with Sentinel-1A; sooner with more satellites).</li>"
        "<li><b>Data:</b> Sentinel-1A VV/VH, 10 m, same orbit: before 23 Apr, after 5 May 2020 "
        "(breach 1 May).</li>"
        f"<li><b>Rule:</b> Lee {p['win']}×{p['win']} filter; new flood where VV drop &lt; {num(p['drop'], 0)} dB, "
        f"VV after &lt; {num(p['water'], 0)} dB{vh}; patches &lt; {p['px']} px removed.</li>"
        "<li><b>Permanent water excluded</b> (JRC, WorldCover): reservoir drawdown never counts.</li>"
        "<li><b>Tuned on the 10 dev points only</b>; checked on 36 validation points (Sentinel-2, 4 May). "
        "Areas and lengths in EPSG:32642 inside the pilot boundary.</li>"
        "</ul>"
        f"<a href='{REPO_URL}#readme' target='_blank'>Full method and limitations →</a>"
    )


# ---------- alert for emergency services ----------

def place_counts() -> dict:
    if SAFETY is None:
        return {}
    return safety_places(MASK_KEY)["status"].value_counts().to_dict()


def alert_text() -> str:
    """A ready-to-send plain-text alert from the latest outputs."""
    lines = [
        "FLOOD ALERT: Sardoba Dam breach, Syrdarya region, Uzbekistan",
        "Event: dam breach, 1 May 2020",
        f"Satellite pass: Sentinel-1A radar, {POST_PASS} (reference 23 Apr 2020)",
        "",
        "Situation (pilot area, likely new flooding):",
        f"- Affected area: {_val('likely_newly_flooded_area', ',.0f') or 'n/a'} ha",
        f"- Cropland potentially exposed: {_val('potentially_exposed_cropland', ',.0f') or 'n/a'} ha",
        f"- Roads in flood (indicative): {_val('potentially_exposed_drivable_roads', ',.1f') or 'n/a'} km drivable, "
        f"{_val('potentially_exposed_all_roads', ',.1f') or 'n/a'} km all classes",
    ]
    if people_range():
        lines.append(f"- People inside the flood (indicative, GHSL/WorldPop 2020): {people_range()}")
    counts = place_counts()
    if counts:
        lines.append(f"- Safe places: {counts.get('safe', 0)} safe, {counts.get('near_flood', 0)} near the flood, "
                     f"{counts.get('flooded', 0)} inside the flood")
    if has(paths.OUT_PRIORITY):
        lines += ["", "Inspect first:"]
        pr = read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY)).sort_values("priority_rank").head(5)
        for r in pr.itertuples():
            title, facts = safety_ui.priority_facts(r)
            fact = f" ({facts[0][0].lower()} {facts[0][1]})" if facts else ""
            lines.append(f"{int(r.priority_rank)}. {title}{fact}: {r.lat:.5f}, {r.lon:.5f}")
    if SAFETY is not None:
        safe = safety_places(MASK_KEY)
        safe = safe[safe["status"] == "safe"].sort_values("dist_to_flood_m").head(5)
        if len(safe):
            lines += ["", "Safe places closest to the flood (outside it, 500 m+ from water):"]
            for r in safe.itertuples():
                lines.append(f"- {safety_ui._place_name(r.name, r.kind)} ({str(r.kind).replace('_', ' ')}): "
                             f"{r.geometry.y:.5f}, {r.geometry.x:.5f}")
    lines.append("")
    if point_panel.app_url():
        lines.append(f"Map: {point_panel.app_url()}?mode=responders")
    lines += ["Potentially exposed, not confirmed damage. Routes indicative (OSM roads postdate 2020).",
              f"Prepared {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC from the latest satellite pass."]
    return "\n".join(lines)


def _make_alert() -> None:
    ss["alert_text"] = alert_text()


def alert_tab() -> None:
    counts = place_counts()
    theme.md(tiles_html([
        ("Safe places inside the flood", str(counts.get("flooded", 0)) if counts else None, "", "", GEO["flooded"]),
        ("Near the flood (< 500 m)", str(counts.get("near_flood", 0)) if counts else None, "", "", GEO["near_flood"]),
        ("Safe", str(counts.get("safe", 0)) if counts else None, "", "", GEO["safe"]),
        ("People inside the flood", people_range(), "", "indicative, GHSL / WorldPop 2020", None),
        ("Buildings touching the flood", _val("buildings_exposed_headline", ",.0f", people_values), "",
         "OSM, indicative", None),
    ]))
    c_pri, c_places = st.columns([1.15, 1], gap="large")
    with c_pri:
        theme.md("<div class='panel-title'>Top 5 priority locations</div>")
        if has(paths.OUT_PRIORITY):
            priority_buttons(read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY)), 5, "top")
        else:
            theme.md("<div class='empty-state'>Priority list pending</div>")
    with c_places:
        theme.md("<div class='panel-title'>Safe places by status</div>")
        if SAFETY is None:
            st.error(f"Safe places unavailable: {SAFETY_ERROR}")
        else:
            places = safety_places(MASK_KEY)
            for status, label in PLACE_GROUPS:
                grp = places[places["status"] == status].sort_values("dist_to_flood_m")
                with st.expander(f"{label} ({len(grp)})", expanded=False):
                    theme.md("<div class='plist'>" + "".join(
                        f"<div>{sym(safety_ui.STATUS_COLORS[status], 'dot')}"
                        f"{esc(safety_ui._place_name(r.name, r.kind))}"
                        f"<small>{esc(str(r.kind).replace('_', ' '))} · "
                        f"{esc(safety_ui.fmt_distance(r.dist_to_flood_m))}</small></div>"
                        for r in grp.itertuples()) + "</div>")
    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)
    st.button("Generate alert for emergency services", key="make_alert", type="primary", on_click=_make_alert)
    if ss["alert_text"]:
        st.code(ss["alert_text"], language=None)
        st.download_button("Download .txt", ss["alert_text"], file_name="sardoba_flood_alert.txt",
                           mime="text/plain", key="dl_alert")
    theme.md("<div class='fine'>Alert prepared from the latest satellite pass; sending is manual in this "
             "prototype.</div>")


# ---------- page ----------

if mode == HELP:
    help_view()
else:
    col_title, col_kpis = st.columns([1, 1.3], gap="large", vertical_alignment="bottom")
    with col_title:
        theme.title("Sardoba Dam breach, 1 May 2020: where new water appeared",
                    f"Likely new flooding from the Sentinel-1 pass of {POST_PASS}.")
        check_form("manual_point", "Check a place (lat, lon)")
    with col_kpis:
        pending = "pending"
        theme.kpi_strip([
            {"label": "Likely new flooding", "value": _val("likely_newly_flooded_area", ",.0f"), "unit": "ha",
             "lead": True, "note": "permanent water excluded" if summary_values else pending,
             "color": GEO["flood"]},
            {"label": "Cropland potentially exposed", "value": _val("potentially_exposed_cropland", ",.0f"),
             "unit": "ha", "note": "WorldCover 2020" if summary_values else pending, "color": GEO["cropland"]},
            {"label": "Drivable roads in flood", "value": _val("potentially_exposed_drivable_roads", ",.1f"),
             "unit": "km", "note": "indicative" if summary_values else pending,
             "color": GEO["road_drivable"], "kind": "line"},
            {"label": "All roads in flood", "value": _val("potentially_exposed_all_roads", ",.1f"), "unit": "km",
             "note": "indicative" if summary_values else pending, "color": GEO["road_other"], "kind": "dash"},
        ])

    tab_alert, tab_map, tab_cmp, tab_rv, tab_method = st.tabs(
        ["Alert", "Map & routes", "Swipe compare", "Roads & validation", "Method"])
    with tab_alert:
        alert_tab()
    with tab_map:
        safety_view()
    with tab_cmp:
        compare_view()
    with tab_rv:
        c_roads, c_val = st.columns([1, 1.15], gap="large")
        with c_roads:
            theme.md(f"<div class='legend-row' style='margin:0 0 14px'><b>Roads in flood by class, indicative</b>"
                     f"<span>{sym(GEO['road_drivable'], 'line')}Drivable</span>"
                     f"<span>{sym(GEO['road_other'], 'dash')}Not drivable</span></div>")
            if has(paths.OUT_ROADS_BY_CLASS):
                theme.md(roads_bars(read_csv(str(paths.OUT_ROADS_BY_CLASS), _mtime(paths.OUT_ROADS_BY_CLASS))))
            else:
                theme.md("<div class='empty-state'>Road totals pending</div>")
        with c_val:
            theme.md("<div class='panel-title'>Validation: 36 points vs Sentinel-2 (4 May 2020)</div>")
            if has(paths.OUT_VALIDATION):
                head, chips = validation_html(read_csv(str(paths.OUT_VALIDATION), _mtime(paths.OUT_VALIDATION)))
                theme.md(head)
                theme.md("<div class='fine' style='margin:0 0 12px'>Sample check, not area-wide accuracy.</div>")
                with st.expander("All 36 points"):
                    theme.md(chips)
                xc = crosscheck_html()
                if xc:
                    theme.md(xc)
            else:
                theme.md("<div class='empty-state'>Validation pending</div>")
    with tab_method:
        theme.md(method_html())

theme.md(
    "<div class='footer'>Data: Copernicus Sentinel-1 (ESA), ESA WorldCover 2020, JRC Global Surface Water, "
    "© OpenStreetMap contributors; Esri basemap (present day). "
    f"<a href='{REPO_URL}' target='_blank'>Source on GitHub</a></div>"
)
