"""The checked place: one short card (status, nearest safe place, route) with actions.

Values come from src.safety.point_info.point_info (10 m rasters, read per pixel) and the safety
result from SafetyIndex.query. This module only formats them. Responders also get a collapsed
"Radar details" block (render_details, full width under the map) with the before/after slider
and the raw readings.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from urllib.parse import urlencode

import streamlit as st
import streamlit.components.v1 as components
import yaml

from app import compare, safety_ui
from app.theme import GEO, OUTSIDE_TEXT, esc, md
from src.common import paths

WATER_DB = -15.0   # fallback if config/params.yaml cannot be read
DROP_DB = -3.0
NEAR_M = 500.0     # same "near the flood" distance as the safe-place status
CROP_HALF_M = 1250.0  # mini swipe shows 2.5 km x 2.5 km
FOOTNOTE = "Potentially exposed, not confirmed damage. Routes indicative (OSM roads postdate 2020)."

_locate = components.declare_component(
    "locate", path=str(Path(__file__).resolve().parent / "components" / "locate"))


def locate_button(key: str, on_change=None) -> dict | None:
    """Big 'Use my location' button (browser geolocation). Returns {"lat", "lon", "acc", "t"} or None."""
    return _locate(key=key, default=None, on_change=on_change)


def _thresholds() -> tuple[float, float]:
    try:
        cd = yaml.safe_load(paths.CONFIG_PATH.read_text(encoding="utf-8"))["change_detection"]
        return float(cd["vv_diff_max_db"]), float(cd["post_vv_max_db"])
    except Exception:  # noqa: BLE001
        return DROP_DB, WATER_DB


@st.cache_data(show_spinner=False, max_entries=256)
def cached_point_info(lat: float, lon: float, mask_key: float) -> dict:
    from src.safety.point_info import point_info
    return point_info(lon, lat)


def _num(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def _minus(text: str) -> str:
    return re.sub(r"(?<![\w&#;])-(?=\d)", "−", text)


def _txt(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v).strip()


def radar_line(info: dict) -> str:
    """One short sentence about the radar change here."""
    drop_db, water_db = _thresholds()
    sar = info["sar"]
    change = sar.get("vv_change_db_median_5x5")
    after = sar["post_vv"].get("db_median_5x5")
    if not _num(change) or not _num(after):
        return "No radar data here."
    if (info.get("water") or {}).get("permanent_water"):
        return "Permanent water: never counted as new flooding."
    if change <= drop_db and after <= water_db:
        return f"Radar return dropped {abs(change):.1f} dB: typical of standing water."
    if change <= drop_db:
        return f"Radar dropped {abs(change):.1f} dB but stays bright: wet soil or vegetation."
    if change >= abs(drop_db):
        return f"Radar return rose {change:.1f} dB: not new water."
    if after <= water_db:
        return "Dark on both dates: water or smooth ground before the breach too."
    return f"Little radar change ({change:+.1f} dB): no sign of new water."


def status(result: dict | None, info: dict | None) -> tuple[str, str]:
    """(label, colour) of the checked place."""
    if result is not None:
        in_area, in_flood, dist = result.get("in_area"), result.get("in_flood"), result.get("distance_to_flood_m")
    else:
        flood = (info or {}).get("flood") or {}
        in_area = bool((info or {}).get("in_area")) and flood.get("likely_new_flood") is not None
        in_flood, dist = flood.get("likely_new_flood"), None
    if not in_area:
        return OUTSIDE_TEXT, GEO["outside"]
    if in_flood:
        return "In flood zone", GEO["flood"]
    if ((info or {}).get("water") or {}).get("permanent_water"):
        return "Permanent water", GEO["perm"]
    if _num(dist) and dist < NEAR_M:
        return "Near the flood", GEO["near_flood"]
    return "Outside the flood", GEO["safe"]


def gmaps_url(lat: float, lon: float, dest_lat: float, dest_lon: float) -> str:
    return "https://www.google.com/maps/dir/?" + urlencode({
        "api": 1, "origin": f"{lat:.6f},{lon:.6f}", "destination": f"{dest_lat:.6f},{dest_lon:.6f}",
        "travelmode": "driving"}, safe=",")


def app_url() -> str:
    """The app's address as the browser sees it (empty in a test harness)."""
    try:
        return (st.context.url or "").split("?")[0]
    except Exception:  # noqa: BLE001
        return ""


def deep_link(lat: float, lon: float, mode: str | None = None) -> str:
    """Shareable link to this place: the app URL with ?lat&lon (and the mode for responders)."""
    base = app_url()
    query = {"lat": f"{lat:.5f}", "lon": f"{lon:.5f}"}
    if mode:
        query["mode"] = mode
    return f"{base}?{urlencode(query)}"


_SHARE_HTML = """<!DOCTYPE html><html><head><style>
html,body{margin:0;background:transparent;font-family:"Public Sans",system-ui,sans-serif}
button{width:100%;height:44px;border-radius:8px;border:1px solid #38506A;background:#1D2B3A;color:#F2F5F6;
font:600 15px/1 "Public Sans",system-ui,sans-serif;cursor:pointer;transition:border-color .12s,transform .08s;
-webkit-tap-highlight-color:transparent}
button:hover{border-color:#B8C4CF}button:active{transform:scale(.98)}
button:focus-visible{outline:2px solid #1E9BFF;outline-offset:2px}
</style></head><body><button id="b" type="button">Share link</button><script>
var link=__LINK__,b=document.getElementById("b");
if(link.charAt(0)==="?"){try{var l=window.parent.location;link=l.origin+l.pathname+link;}catch(e){}}
function ok(t){b.textContent=t;setTimeout(function(){b.textContent="Share link";},1800);}
b.onclick=function(){
 if(navigator.share&&/Mobi|Android|iPhone|iPad/i.test(navigator.userAgent)){navigator.share({title:"Sardoba flood check",url:link}).catch(function(){});return;}
 if(navigator.clipboard){navigator.clipboard.writeText(link).then(function(){ok("Link copied");},function(){window.prompt("Copy this link",link);});}
 else{window.prompt("Copy this link",link);}
};
</script></body></html>"""


def share_button(link: str) -> None:
    page = _SHARE_HTML.replace("__LINK__", json.dumps(link))
    if hasattr(st, "iframe"):
        st.iframe(page, height=46)
    else:
        components.html(page, height=46)


def _route_lines(result: dict | None) -> tuple[list[str], dict | None]:
    """Short lines about the nearest safe place and the route, and the route itself."""
    route = safety_ui.usable_route(result)
    if not result:
        return ["Safe places unavailable."], None
    if route:
        place = route["place"]
        kind = place["kind"].replace("_", " ")
        return [f"Nearest safe place: <b>{esc(place['name'])}</b> <span class='muted'>({esc(kind)})</span>",
                f"Route: <b>{route['road_km']:.1f} km</b> by dry roads"], route
    if result.get("route"):
        return ["Too far from the mapped roads for a route."], None
    if result.get("in_area"):
        return ["No dry-road route to a safe place found."], None
    return [], None


def render(lat: float, lon: float, result: dict | None, error: str | None, mask_key: float,
           key: str, mode: str = "help", on_clear=None) -> None:
    """The card for one checked place. mode: "help" (public) or "responders" (adds a radar line).

    Responders also call render_details() for the radar slider and readings, outside the card.
    """
    if error:
        st.error(f"Could not check this place: {error}")
    try:
        info = cached_point_info(round(lat, 6), round(lon, 6), mask_key)
    except Exception as exc:  # noqa: BLE001
        info = None
        st.error(f"Could not read the data here: {type(exc).__name__}: {exc}")

    label, color = status(result, info)
    lines, route = _route_lines(result)
    if mode == "responders" and info is not None:
        lines = [esc(radar_line(info))] + lines
    elif route:
        lines.append(f"The safe place is {safety_ui.fmt_distance(route['place']['distance_to_flood_m'])} "
                     "from flood water")
    lines = lines[:3]
    prov = " · provisional mask" if result and result.get("provisional_mask") else ""

    with st.container(border=True, key=f"pcard_{key}"):
        md(f"<div class='pc-status' style='--c:{color}'><i></i><span>{esc(label)}</span></div>"
           f"<div class='pc-coords'>{lat:.5f}, {lon:.5f}{prov}</div>"
           + "".join(f"<div class='pc-line'>{_minus(t)}</div>" for t in lines))
        if route:
            place = route["place"]
            st.link_button("Open route in Google Maps", gmaps_url(lat, lon, place["lat"], place["lon"]),
                           type="primary", icon=":material/directions:", width="stretch")
        cols = st.columns(2, gap="small")
        with cols[0]:
            share_button(deep_link(lat, lon, "responders" if mode == "responders" else None))
        cols[1].button("Clear", key=f"clear_{key}", on_click=on_clear, disabled=on_clear is None,
                       width="stretch")
        md(f"<div class='fine'>{FOOTNOTE}</div>")


def render_details(lat: float, lon: float, mask_key: float, key: str) -> None:
    """Responders: the before/after radar slider and the raw readings for the checked place.

    Rendered full width under the map (not in the narrow side column): slider on the left,
    readings on the right; on a narrow screen the two stack.
    """
    try:
        info = cached_point_info(round(lat, 6), round(lon, 6), mask_key)
    except Exception:  # noqa: BLE001  (the card above already shows the error)
        return
    with st.container(key=f"radar_{key}"):
        with st.expander("Radar details", expanded=False):
            c1, c2 = st.columns([2, 3], gap="medium")
            with c1:
                if not compare.render_mini_swipe(lat, lon, CROP_HALF_M, height=300):
                    md("<div class='empty-state'>No radar image here</div>")
            with c2:
                md(_minus(_readings_table(info["sar"])) + _facts(info))


def _readings_table(sar: dict) -> str:
    def cell(d):
        med = d.get("db_median_5x5")
        return f"<td>{med:.1f}</td>" if _num(med) else "<td>n/a</td>"

    def change(a, b):
        if not (_num(a.get("db_median_5x5")) and _num(b.get("db_median_5x5"))):
            return "<td>n/a</td>"
        return f"<td><b>{b['db_median_5x5'] - a['db_median_5x5']:+.1f}</b></td>"

    rows = "".join(
        f"<tr><td>{pol}</td>{cell(sar[f'pre_{p}'])}{cell(sar[f'post_{p}'])}{change(sar[f'pre_{p}'], sar[f'post_{p}'])}</tr>"
        for pol, p in (("VV", "vv"), ("VH", "vh")))
    short = (compare.PRE.rsplit(" ", 1)[0], compare.POST.rsplit(" ", 1)[0])  # "23 Apr", "5 May"
    return ('<table class="readings"><tr><th>VV / VH</th>'
            f'<th>{esc(short[0])}</th><th>{esc(short[1])}</th><th title="Change, after minus before">Δ</th></tr>'
            f'{rows}</table><div class="readings-cap">Radar backscatter in dB, 50 m median around the point '
            f'(2020). Δ = after − before.</div>')


def _facts(info: dict) -> str:
    land, road = info.get("land") or {}, info.get("nearest_road") or {}
    rows = []
    if land.get("worldcover_class"):
        from app.previews import WORLDCOVER_COLORS
        rgb = WORLDCOVER_COLORS.get(land.get("worldcover_code"), (128, 128, 128))
        rows.append(("Land 2020", f'<span class="swatch" style="background:rgb{tuple(int(c) for c in rgb)}"></span>'
                                  f'{esc(land["worldcover_class"])}'))
    if road:
        name = _txt(road.get("name")) or (_txt(road.get("highway")).replace("_", " ") or "road")
        flooded = " · in flood" if road.get("nearest_point_flooded") else ""
        rows.append(("Nearest road", f"{esc(name)}, {safety_ui.fmt_distance(road.get('distance_m'))}{flooded}"))
    pr = info.get("nearest_priority")
    if pr:
        rows.append(("Priority site", f"#{esc(pr.get('priority_rank'))}, "
                                      f"{safety_ui.fmt_distance(pr.get('distance_m'))}"))
    return '<dl class="facts">' + "".join(
        f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows) + "</dl>"

