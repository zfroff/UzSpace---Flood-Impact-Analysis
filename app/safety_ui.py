"""Safe places and route: map layers and the result panel for the web demo.

All geometry and decisions come from src.safety.safety (SafetyIndex). This module only
draws them with folium and Streamlit, so the bot and the web app share one logic.
"""
from __future__ import annotations

import html
import math
import re

import folium
import geopandas as gpd
import streamlit as st

STATUS_COLORS = {
    "safe": "#34d399",
    "near_flood": "#fb923c",
    "flooded": "#f87171",
    "outside_area": "#94a3b8",
}
STATUS_LABELS = {
    "safe": "Safe (outside flood, 500 m+ from water)",
    "near_flood": "Near flood (< 500 m from water)",
    "flooded": "Inside mapped flood",
    "outside_area": "Outside pilot area (not assessed)",
}
ROUTE_COLOR = "#fde047"  # bright yellow: stands out on imagery and on the cyan / violet flood layers
ROUTE_CASING = "#0a1628"
# Beyond this straight-line distance to the road network a route is not meaningful
# (typically a point far outside the pilot area, where roads were not loaded).
MAX_TO_ROAD_M = 5000

ROUTE_NOTE = (
    "Routes are indicative: OpenStreetMap roads postdate 2020 and are clipped to the pilot area, "
    "and road pieces crossing the mapped flood are removed. A route is a suggestion for responders, "
    "not a confirmed passable road. Places and roads inside the flood footprint are potentially "
    "exposed, not confirmed damaged."
)

_LATLON_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*$")


# ---------- helpers ----------

def parse_latlon(text: str) -> tuple[float, float] | None:
    """'40.58, 68.50' -> (40.58, 68.5). Returns None when the text is not a valid lat, lon pair."""
    m = _LATLON_RE.match(text or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def fmt_distance(meters: float | None) -> str:
    if meters is None or (isinstance(meters, float) and math.isnan(meters)):
        return "n/a"
    if meters >= 1000:
        return f"{meters / 1000:,.1f} km"
    return f"{meters:,.0f} m"


def usable_route(result: dict | None) -> dict | None:
    """The route, unless the point is outside the pilot area and far from the loaded roads.

    Inside the area a long walk to the first dry road is real information (the flood cut the
    roads around the point), so the route is always kept there.
    """
    route = (result or {}).get("route")
    if route and (result.get("in_area") or route["to_road_m"] <= MAX_TO_ROAD_M):
        return route
    return None


def _place_name(name, kind: str) -> str:
    if isinstance(name, str) and name.strip():
        return name.strip()
    return str(kind or "place").replace("_", " ").title()


# ---------- map layers ----------

def places_layer(places: gpd.GeoDataFrame) -> folium.FeatureGroup:
    """Candidate safe places (EPSG:4326) as circle markers coloured by status."""
    group = folium.FeatureGroup(name="Safe places (by status)")
    for row in places.itertuples():
        status = getattr(row, "status", "outside_area")
        name = html.escape(_place_name(getattr(row, "name", None), row.kind))
        kind = html.escape(str(row.kind).replace("_", " "))
        tip = (
            f"<b>{name}</b><br>{kind}<br>Status: {STATUS_LABELS.get(status, status)}"
            f"<br>Distance to mapped flood: {fmt_distance(row.dist_to_flood_m)}"
        )
        folium.CircleMarker(
            [row.geometry.y, row.geometry.x], radius=6, weight=1, color="#222",
            fill=True, fill_opacity=0.9, fill_color=STATUS_COLORS.get(status, "#8c8c8c"),
            tooltip=folium.Tooltip(tip),
        ).add_to(group)
    return group


def query_layer(lat: float, lon: float, result: dict | None) -> folium.FeatureGroup:
    """The user's point, the route (bold) and the destination place."""
    group = folium.FeatureGroup(name="Your point and route")
    route = usable_route(result)
    if route:
        line = [list(p) for p in route["line_latlon"]]
        place = route["place"]
        dest = [place["lat"], place["lon"]]
        # dashed connectors: point -> nearest dry road, end of road -> place
        if line:
            folium.PolyLine([[lat, lon], line[0]], color=ROUTE_COLOR, weight=3,
                            dash_array="6 8", opacity=0.9,
                            tooltip=f"To nearest dry road: {fmt_distance(route['to_road_m'])}").add_to(group)
            folium.PolyLine([line[-1], dest], color=ROUTE_COLOR, weight=3,
                            dash_array="6 8", opacity=0.9).add_to(group)
        if len(line) >= 2:
            folium.PolyLine(line, color=ROUTE_CASING, weight=10, opacity=0.85).add_to(group)
            folium.PolyLine(line, color=ROUTE_COLOR, weight=6, opacity=1.0,
                            tooltip=f"Route by road: {route['road_km']:.2f} km (indicative)").add_to(group)
        name = html.escape(place["name"])
        folium.Marker(
            dest,
            tooltip=f"Nearest safe place: {name}",
            popup=folium.Popup(
                f"<b>{name}</b><br>{html.escape(place['kind'].replace('_', ' '))}<br>"
                f"Distance to mapped flood: {fmt_distance(place['distance_to_flood_m'])}<br>"
                f"Route by road: {route['road_km']:.2f} km (indicative)",
                max_width=260,
            ),
            icon=folium.Icon(color="green", icon="flag"),
        ).add_to(group)
    in_flood = bool((result or {}).get("in_flood"))
    folium.Marker(
        [lat, lon],
        tooltip=f"Your point: {lat:.5f}, {lon:.5f}",
        icon=folium.Icon(color="red" if in_flood else "blue", icon="user"),
    ).add_to(group)
    return group


# ---------- result panel ----------

def render_legend() -> None:
    chips = "".join(
        f"<span><i style='background:{c}'></i>{STATUS_LABELS[s]}</span>"
        for s, c in STATUS_COLORS.items()
    )
    route = (f"<span><i style='background:{ROUTE_COLOR};border-radius:2px;width:16px;height:4px;"
             f"vertical-align:2px'></i>Indicative route</span>")
    st.markdown(f"<div class='legend-row'><b style='color:#fff'>Safe places</b>{chips}{route}</div>",
                unsafe_allow_html=True)


def render_result_card(lat: float, lon: float, result: dict | None, error: str | None = None) -> None:
    """Safety result (status, nearest safe place, route) as one styled card."""
    if error:
        st.error(f"Could not check this point: {error}")
        return
    if result is None:
        st.info("The safe-place index is not available, so no route can be suggested.")
        return
    if not result["in_area"]:
        status = '<span class="chip out">Outside pilot area · flooding not assessed</span>'
    elif result["in_flood"]:
        status = '<span class="chip flood">● Inside mapped flood</span>'
    else:
        status = '<span class="chip dry">Outside mapped flood</span>'
    cells = []
    if result["in_area"]:
        dist = 0.0 if result["in_flood"] else result["distance_to_flood_m"]
        cells.append(("Distance to mapped flood water", fmt_distance(dist),
                      "straight line to the nearest flood patch of 1 ha or more"))
    route = usable_route(result)
    raw_route = result.get("route")
    body = ""
    if raw_route and not route:
        body = (f"<div class='muted small'>This point is {fmt_distance(raw_route['to_road_m'])} from the road "
                "network used for routing (roads are loaded for the pilot area only), so no route is "
                "suggested.</div>")
    elif route:
        place = route["place"]
        name = html.escape(place["name"])
        kind = html.escape(place["kind"].replace("_", " ").title())
        cells.append(("Route by road", f"{route['road_km']:.1f} km", "indicative, avoids roads in the mapped flood"))
        cells.append(("To the nearest dry road", fmt_distance(route["to_road_m"]), "straight line"))
        body = (f"<div style='margin-bottom:.7rem'><span class='muted small'>Nearest safe place</span><br>"
                f"<span class='headline'>{name}</span> <span class='muted small'>· {kind}, "
                f"{fmt_distance(place['distance_to_flood_m'])} from mapped flood water</span></div>")
    elif result["in_area"]:
        body = "<div class='muted small'>No dry-road route to a safe place was found from this point.</div>"
    grid = "".join(
        f"<div><div class='muted small'>{html.escape(k)}</div><div class='big'>{html.escape(v)}</div>"
        f"<div class='muted' style='font-size:.72rem'>{html.escape(n)}</div></div>"
        for k, v, n in cells
    )
    prov = ("<div class='muted small' style='margin-top:.6rem'>Based on the provisional flood mask; "
            "final analysis pending.</div>" if result.get("provisional_mask") else "")
    st.markdown(
        "<div class='card'><h4>Nearest safe place</h4>"
        f"<div style='margin-bottom:.8rem'>{status}</div>{body}"
        f"<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:.8rem'>{grid}</div>"
        f"{prov}<div class='muted' style='font-size:.74rem;margin-top:.7rem'>{html.escape(ROUTE_NOTE)}</div></div>",
        unsafe_allow_html=True,
    )


def render_result(lat: float, lon: float, result: dict | None, error: str | None = None) -> None:
    st.markdown(f"**Checked point:** {lat:.5f}, {lon:.5f}")
    if error:
        st.error(f"Could not check this point: {error}")
        return
    if result is None:
        st.info("Safe-place index is not available.")
        return

    if not result["in_area"]:
        st.warning("Outside the pilot area: flooding was not assessed here.")
    elif result["in_flood"]:
        st.error("Inside the mapped flood (likely newly flooded on 5 May 2020).")
    else:
        st.success("Outside the mapped flood.")

    if result["in_area"]:
        dist = 0.0 if result["in_flood"] else result["distance_to_flood_m"]
        st.metric("Distance to mapped flood water", fmt_distance(dist),
                  help="Straight-line distance to the nearest flood patch of at least 1 ha.")

    route = usable_route(result)
    raw_route = result.get("route")
    if raw_route and not route:
        st.info(
            f"This point is {fmt_distance(raw_route['to_road_m'])} from the road network used for routing "
            "(roads are loaded for the pilot area only), so no route is suggested."
        )
    elif route:
        place = route["place"]
        st.markdown(
            f"**Nearest safe place:** {place['name']}  \n"
            f"{place['kind'].replace('_', ' ').title()}, "
            f"{fmt_distance(place['distance_to_flood_m'])} from mapped flood water"
        )
        c1, c2 = st.columns(2)
        c1.metric("Route by road", f"{route['road_km']:.1f} km")
        c2.metric("To nearest dry road", fmt_distance(route["to_road_m"]),
                  help="Straight line to the nearest dry road that connects to a safe place.")
    else:
        st.info("No dry-road route to a safe place was found from this point.")

    if result.get("provisional_mask"):
        st.caption("Based on the provisional flood mask; final analysis pending.")
    st.caption(ROUTE_NOTE)
