"""Safe places and route: map layers, map popups and the result panel for the web demo.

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

from app.theme import FONT_CSS, GEO, OUTSIDE_TEXT, sym

STATUS_COLORS = {
    "safe": GEO["safe"],
    "near_flood": GEO["near_flood"],
    "flooded": GEO["flooded"],
    "outside_area": GEO["outside"],
}
STATUS_LABELS = {
    "safe": "Safe: outside the flood, 500 m or more from water",
    "near_flood": "Near the flood: under 500 m from water",
    "flooded": "Inside the mapped flood",
    "outside_area": "Outside the pilot area, not analysed",
}
STATUS_SHORT = {"safe": "Safe", "near_flood": "Near the flood", "flooded": "Inside the flood",
                "outside_area": "Outside the pilot area"}
ROUTE_COLOR = GEO["route"]          # Okabe-Ito yellow: stands out on radar, imagery and the flood layer
ROUTE_CASING = GEO["route_casing"]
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

# Popups and tooltips on the folium maps: compact dark cards in the app's palette.
MAP_CSS = f"""
<style>
@import url('{FONT_CSS}');
.leaflet-container {{ font-family: "Public Sans", system-ui, sans-serif; background: #0A1018; }}
.leaflet-popup-content-wrapper {{ background: #0A1018; color: #F2F5F6; border-radius: 6px;
  box-shadow: 0 0 0 1px #38506A, 0 10px 28px rgba(0,0,0,.45); }}
.leaflet-popup-tip {{ background: #0A1018; box-shadow: 0 0 0 1px #38506A; }}
.leaflet-popup-content {{ margin: 12px 14px 12px; width: auto !important; min-width: 220px; max-width: 300px;
  font: 13px/1.45 "Public Sans", system-ui, sans-serif; font-variant-numeric: tabular-nums; }}
.leaflet-container a.leaflet-popup-close-button {{ color: #B8C4CF; top: 6px; right: 6px; font-size: 18px; }}
.leaflet-tooltip {{ background: #0A1018; color: #F2F5F6; border: 1px solid #38506A; border-radius: 6px;
  box-shadow: 0 6px 18px rgba(0,0,0,.4); padding: 8px 10px; font: 12.5px/1.4 "Public Sans", system-ui, sans-serif;
  font-variant-numeric: tabular-nums; width: max-content; max-width: 300px; white-space: normal; }}
.leaflet-tooltip-top:before {{ border-top-color: #38506A; }}
.leaflet-tooltip-bottom:before {{ border-bottom-color: #38506A; }}
.leaflet-tooltip-left:before {{ border-left-color: #38506A; }}
.leaflet-tooltip-right:before {{ border-right-color: #38506A; }}
.leaflet-tooltip table {{ border-collapse: collapse; }}
.leaflet-tooltip th {{ color: #B8C4CF; font-weight: 400; text-align: left; padding: 1px 10px 1px 0; }}
.leaflet-tooltip td {{ color: #F2F5F6; text-align: right; padding: 1px 0; }}
.pc {{ min-width: 210px; }}
.pc-head {{ display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin: 0 18px 4px 0; }}
.pc-title {{ font-size: 14.5px; font-weight: 700; color: #F2F5F6; line-height: 1.3; }}
.pc-tag {{ font-size: 12px; font-weight: 500; color: #F2F5F6; background: #1D2B3A; border-radius: 999px;
  padding: 2px 8px 2px 7px; white-space: nowrap; display: inline-flex; align-items: center; gap: 6px; }}
.pc-tag i {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; }}
.pc-sub {{ font-size: 12.5px; color: #B8C4CF; margin-bottom: 8px; }}
.pc-rows {{ display: grid; grid-template-columns: minmax(0, 150px) 1fr; gap: 4px 14px; margin: 0; }}
.pc-rows dt {{ color: #B8C4CF; font-size: 12.5px; }}
.pc-rows dd {{ margin: 0; color: #F2F5F6; font-size: 13px; font-weight: 600; text-align: right;
  white-space: normal; overflow-wrap: anywhere; }}
.pc-rows dd small {{ font-weight: 400; color: #B8C4CF; }}
.pc details {{ margin-top: 9px; font-size: 12px; color: #B8C4CF; }}
.pc summary {{ cursor: pointer; color: #F2F5F6; font-weight: 500; font-size: 12.5px; }}
.pc details p {{ margin: 6px 0 0; line-height: 1.45; }}
.pc-act {{ margin-top: 9px; font-size: 12px; color: #B8C4CF; }}
.aoi-label {{ white-space: nowrap; font-size: 12.5px; font-weight: 600; color: #F2F5F6; background: rgba(10,16,24,.92);
  padding: 5px 8px; border-radius: 4px; display: inline-block; transform: translate(0, -100%); margin-top: -6px; }}
.aoi-label span {{ font-weight: 400; color: #B8C4CF; }}
.rank-pin {{ width: 24px; height: 24px; border-radius: 4px; background: #F2F5F6; color: #0A1018; font-size: 12px;
  font-weight: 700; display: flex; align-items: center; justify-content: center; box-shadow: 0 0 0 2px #0A1018;
  font-family: "Public Sans", system-ui, sans-serif; }}
.rank-pin.medium {{ background: #B8C4CF; }}
.rank-pin.uncertain {{ background: #71859A; color: #F2F5F6; }}
.you-pin {{ width: 22px; height: 22px; position: relative; }}
.you-pin span {{ position: absolute; inset: 2px; border-radius: 50%; border: 3px solid #F2F5F6; box-sizing: border-box;
  background: var(--c, #B8C4CF); box-shadow: 0 0 0 2px rgba(10,16,24,.8); }}
.leaflet-control-layers {{ background: #0A1018; color: #F2F5F6; border: 1px solid #38506A !important; border-radius: 6px;
  box-shadow: none !important; }}
.leaflet-control-layers-expanded {{ padding: 8px 12px; font-size: 13px; }}
.leaflet-control-layers-separator {{ border-top-color: #1D2B3A; }}
.leaflet-bar {{ border: 0 !important; box-shadow: none !important; }}
.leaflet-bar a {{ background: rgba(10,16,24,.92); color: #F2F5F6; border-bottom: 1px solid #1D2B3A; }}
.leaflet-bar a:hover {{ background: #1D2B3A; color: #F2F5F6; }}
.leaflet-control-attribution {{ background: rgba(10,16,24,.8) !important; color: #B8C4CF; font-size: 10.5px; }}
.leaflet-control-attribution a {{ color: #F2F5F6; }}
.leaflet-control-scale-line {{ background: rgba(10,16,24,.8); color: #F2F5F6; border-color: #F2F5F6; }}
</style>
"""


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


def _e(v) -> str:
    return html.escape("" if v is None else str(v))


def card(title: str, rows: list[tuple[str, str]], tag: tuple[str, str] | None = None, sub: str = "",
         details: str = "", action: str = "") -> str:
    """A compact popup / tooltip card. Values in `rows` are trusted HTML; everything else is escaped."""
    tag_html = (f'<span class="pc-tag"><i style="background:{tag[1]}"></i>{_e(tag[0])}</span>' if tag else "")
    rows_html = "".join(f"<dt>{_e(k)}</dt><dd>{v}</dd>" for k, v in rows)
    return (f'<div class="pc"><div class="pc-head"><span class="pc-title">{_e(title)}</span>{tag_html}</div>'
            + (f'<div class="pc-sub">{_e(sub)}</div>' if sub else "")
            + (f'<dl class="pc-rows">{rows_html}</dl>' if rows else "")
            + (f"<details><summary>Details</summary><p>{_e(details)}</p></details>" if details else "")
            + (f'<div class="pc-act">{_e(action)}</div>' if action else "")
            + "</div>")


# ---------- priority locations: readable facts parsed from the analysis text ----------

_NUM = r"([−\-]?\d[\d,]*(?:\.\d+)?)"
CONFIDENCE_COLORS = {"high": "#F2F5F6", "medium": "#B8C4CF", "uncertain": "#71859A"}


def _f(text: str) -> float | None:
    try:
        return float(text.replace("−", "-").replace(",", ""))
    except (AttributeError, ValueError):
        return None


def _road_name(text: str) -> str:
    """'unnamed unclassified road (OSM way 201668279)' -> 'unnamed unclassified road'."""
    return re.sub(r"\s*\(OSM way \d+\)", "", text or "").strip()


def priority_facts(row) -> tuple[str, list[tuple[str, str]]]:
    """(title, rows) for one priority location. Falls back to no rows when the text has another form."""
    reason = str(getattr(row, "priority_reason", "") or "")
    notes = str(getattr(row, "notes", "") or "")
    rows: list[tuple[str, str]] = []
    title = str(getattr(row, "asset_type", "location") or "location").replace("_", " ").capitalize()

    if m := re.search(rf"Flooded {_NUM} km of (.+?) \((?:not )?drivable\)", reason):
        title = "Flooded road"
        rows.append(("Flooded road length", f"{_f(m.group(1)):,.2f} km"))
        rows.append(("Road", _e(_road_name(m.group(2)))))
        if s := re.search(rf"longest continuous flooded stretch {_NUM} km", reason):
            rows.append(("Longest flooded stretch", f"{_f(s.group(1)):,.2f} km"))
    elif m := re.search(rf"Settlement at the flood margin: {_NUM} ha of built-up area.*?, {_NUM} ha of it inside", reason):
        title = "Settlement edge"
        rows.append(("Built-up within 100 m of flood", f"{_f(m.group(1)):,.1f} ha"))
        rows.append(("Built-up inside the flood", f"{_f(m.group(2)):,.1f} ha"))
    elif m := re.search(rf"flooded cropland block of {_NUM} ha", reason):
        title = "Cropland block"
        rows.append(("Flooded cropland", f"{_f(m.group(1)):,.1f} ha"))
        if r := re.search(rf"nearest drivable road: .*? at {_NUM} m", reason):
            rows.append(("Nearest drivable road", f"{_f(r.group(1)):,.0f} m"))
    elif m := re.search(rf"uncertain zone: {_NUM} ha of marginal backscatter drop", reason):
        title = "Uncertain zone by a road"
        rows.append(("Marginal radar drop", f"{_f(m.group(1)):,.1f} ha"))

    d = re.search(rf"dVV {_NUM} dB", notes)
    p = re.search(rf"post VV {_NUM} dB", notes)
    if not any(k == "Nearest drivable road" for k, _ in rows):
        if r := re.search(rf"nearest drivable road .*? \({_NUM} m\)", notes):
            rows.append(("Nearest drivable road", f"{_f(r.group(1)):,.0f} m"))
    if d:
        rows.append(("Radar change", f"{_f(d.group(1)):+.1f} dB".replace("-", "−")))
    if p:
        rows.append(("Radar after", f"{_f(p.group(1)):.1f} dB".replace("-", "−")))
    crop = re.search(rf"within 300 m:.*?{_NUM} ha flooded cropland", notes)
    road = re.search(rf"within 300 m:.*?{_NUM} km flooded drivable road", notes)
    if crop:
        rows.append(("Cropland flooded within 300 m", f"{_f(crop.group(1)):,.1f} ha"))
    if road and (_f(road.group(1)) or 0) > 0:
        rows.append(("Drivable road flooded within 300 m", f"{_f(road.group(1)):,.2f} km"))
    return title, rows[:5]


def priority_popup(row) -> tuple[str, str]:
    """(tooltip text, popup html) for one priority location marker."""
    title, rows = priority_facts(row)
    conf = str(getattr(row, "confidence", "") or "")
    rank = getattr(row, "priority_rank", "")
    tip = f"#{rank} {getattr(row, 'location_id', '')}, {title.lower()}"
    raw = f"{getattr(row, 'priority_reason', '')}. {getattr(row, 'notes', '')}".strip(". ")
    body = card(f"#{rank} · {title}", rows, tag=(conf or "n/a", CONFIDENCE_COLORS.get(conf, "#71859A")),
                sub=f"{getattr(row, 'location_id', '')}, {float(row.lat):.5f}, {float(row.lon):.5f}",
                details=raw if rows else "", action="The full report for this place opens below the map.")
    if not rows:  # unexpected text: show it as it is
        body = card(f"#{rank} · {title}", [], tag=(conf or "n/a", CONFIDENCE_COLORS.get(conf, "#71859A")),
                    sub=raw[:400])
    return tip, body


def rank_icon(rank, confidence: str) -> folium.DivIcon:
    cls = confidence if confidence in ("medium", "uncertain") else ""
    return folium.DivIcon(html=f'<div class="rank-pin {cls}">{_e(rank)}</div>', icon_size=(24, 24),
                          icon_anchor=(12, 12))


def you_icon(in_flood: bool) -> folium.DivIcon:
    color = GEO["flood"] if in_flood else "#B8C4CF"
    return folium.DivIcon(html=f'<div class="you-pin" style="--c:{color}"><span></span></div>',
                          icon_size=(22, 22), icon_anchor=(11, 11))


# ---------- map layers ----------

def style_map(m: folium.Map) -> None:
    """Dark popups, tooltips and controls in the app's palette."""
    m.get_root().header.add_child(folium.Element(MAP_CSS))


def pilot_mask(aoi_latlon: gpd.GeoDataFrame, m: folium.Map) -> None:
    """Dim everything outside the pilot area and label its boundary (it is the challenge's analysis area)."""
    from shapely.geometry import box, mapping

    area = aoi_latlon.geometry.union_all() if hasattr(aoi_latlon.geometry, "union_all") else aoi_latlon.unary_union
    outside = box(-180, -85, 180, 85).difference(area)
    folium.GeoJson(mapping(outside), name="Outside the pilot area (dimmed)", control=False,
                   style_function=lambda _: {"stroke": False, "fillColor": "#0A1018", "fillOpacity": 0.55},
                   interactive=False).add_to(m)
    folium.GeoJson(mapping(area), name="Pilot boundary casing", control=False, interactive=False,
                   style_function=lambda _: {"color": "#0A1018", "weight": 5, "opacity": 0.8, "fill": False}).add_to(m)
    folium.GeoJson(mapping(area), name="Pilot boundary", control=False, interactive=False,
                   style_function=lambda _: {"color": GEO["boundary"], "weight": 2, "fill": False}).add_to(m)
    minx, miny, maxx, maxy = area.bounds
    folium.Marker([maxy, minx], interactive=False, icon=folium.DivIcon(
        html='<div class="aoi-label">Pilot area <span>analysis boundary set by the challenge</span></div>',
        icon_size=(0, 0), icon_anchor=(0, 0))).add_to(m)


def places_layer(places: gpd.GeoDataFrame) -> folium.FeatureGroup:
    """Candidate safe places (EPSG:4326) as circle markers coloured by status."""
    group = folium.FeatureGroup(name="Safe places (by status)")
    for row in places.itertuples():
        status = getattr(row, "status", "outside_area")
        color = STATUS_COLORS.get(status, GEO["outside"])
        tip = card(_place_name(getattr(row, "name", None), row.kind),
                   [("Kind", _e(str(row.kind).replace("_", " "))),
                    ("Distance to mapped flood", _e(fmt_distance(row.dist_to_flood_m)))],
                   tag=(STATUS_SHORT.get(status, status), color))
        folium.CircleMarker(
            [row.geometry.y, row.geometry.x], radius=6, weight=1.5, color="#0A1018",
            fill=True, fill_opacity=0.95, fill_color=color, tooltip=folium.Tooltip(tip),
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
                            dash_array="6 8", opacity=0.95,
                            tooltip=f"To nearest dry road: {fmt_distance(route['to_road_m'])}").add_to(group)
            folium.PolyLine([line[-1], dest], color=ROUTE_COLOR, weight=3,
                            dash_array="6 8", opacity=0.95).add_to(group)
        if len(line) >= 2:
            folium.PolyLine(line, color=ROUTE_CASING, weight=10, opacity=0.85).add_to(group)
            folium.PolyLine(line, color=ROUTE_COLOR, weight=5, opacity=1.0,
                            tooltip=f"Route by road: {route['road_km']:.2f} km (indicative)").add_to(group)
        name = place["name"]
        folium.CircleMarker(
            dest, radius=10, weight=3, color="#F2F5F6", fill=True, fill_color=GEO["safe"], fill_opacity=1,
            tooltip=folium.Tooltip(card(name, [
                ("Kind", _e(place["kind"].replace("_", " "))),
                ("Distance to mapped flood", _e(fmt_distance(place["distance_to_flood_m"]))),
                ("Route by road", f"{route['road_km']:.2f} km <small>indicative</small>"),
            ], tag=("Nearest safe place", GEO["safe"]))),
        ).add_to(group)
    in_flood = bool((result or {}).get("in_flood"))
    folium.Marker([lat, lon], tooltip=f"Checked place: {lat:.5f}, {lon:.5f}", icon=you_icon(in_flood)).add_to(group)
    return group


# ---------- result panel ----------

def render_legend() -> None:
    chips = "".join(
        f"<span>{sym(c, 'dot')}{STATUS_SHORT[s]}</span>" for s, c in STATUS_COLORS.items()
    )
    route = f"<span>{sym(ROUTE_COLOR, 'line')}Indicative route</span>"
    st.markdown(f"<div class='legend-row'><b>Safe places</b>{chips}{route}</div>", unsafe_allow_html=True)


def render_result_card(lat: float, lon: float, result: dict | None, error: str | None = None) -> None:
    """Safety result (status, nearest safe place, route) as one styled card."""
    if error:
        st.error(f"Could not check this point: {error}")
        return
    if result is None:
        st.info("The safe-place index is not available, so no route can be suggested.")
        return
    if not result["in_area"]:
        status = f'<span class="chip out">{OUTSIDE_TEXT}</span>'
    elif result["in_flood"]:
        status = '<span class="chip flood">Inside the mapped flood</span>'
    else:
        status = '<span class="chip dry">Outside the mapped flood</span>'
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
        kind = html.escape(place["kind"].replace("_", " ").capitalize())
        cells.append(("Route by road", f"{route['road_km']:.1f} km", "indicative, avoids roads in the mapped flood"))
        cells.append(("To the nearest dry road", fmt_distance(route["to_road_m"]), "straight line"))
        body = (f"<div style='margin:12px 0 14px'><div class='muted small'>Nearest safe place</div>"
                f"<div class='headline' style='margin-top:2px'>{sym(GEO['safe'], 'dot')} {name}</div>"
                f"<div class='muted small' style='margin-top:2px'>{kind}, "
                f"{fmt_distance(place['distance_to_flood_m'])} from mapped flood water</div></div>")
    elif result["in_area"]:
        body = "<div class='muted small' style='margin:12px 0'>No dry-road route to a safe place was found from this point.</div>"
    grid = "".join(
        f"<div><div class='lab'>{html.escape(k)}</div><div class='big'>{html.escape(v)}</div>"
        f"<div class='sub'>{html.escape(n)}</div></div>"
        for k, v, n in cells
    )
    prov = ("<div class='fine'>Based on the provisional flood mask; final analysis pending.</div>"
            if result.get("provisional_mask") else "")
    st.markdown(
        "<div class='card'><h4>Nearest safe place</h4>"
        f"<div>{status}</div>{body}"
        f"<div class='safe-grid'>{grid}</div>"
        f"{prov}<div class='fine'>{html.escape(ROUTE_NOTE)}</div></div>",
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
        st.warning("Outside the pilot area: the challenge's analysis area, so flooding was not analysed here.")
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
