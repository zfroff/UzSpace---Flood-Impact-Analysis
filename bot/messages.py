"""Bot texts: pure functions, no Telegram and no geodata imports, so they are easy to test.

format_reply() turns the dict from SafetyIndex.query() into an HTML message
(Telegram parse_mode=HTML). format_point_info() does the same for src.safety.point_info.
parse_coords() reads "lat, lon" typed by a user. make_cb() / parse_cb() pack a point into
inline-button callback data (Telegram allows at most 64 bytes).
"""
import html
import math
import re

PRE_DATE = "2020-04-23"
POST_DATE = "2020-05-05"
WEB_MAP_URL = "https://uzspace.raxel.uz"

# Rough box around the pilot area, only used to fix "lon, lat" typed in the wrong order.
_REGION_LAT = (35.0, 45.0)
_REGION_LON = (60.0, 80.0)

_NUM = r"[-+]?\d+(?:[.,]\d+)?"
_COORDS_RE = re.compile(rf"^\s*({_NUM})\s*[,;\s]\s*({_NUM})\s*$")

# Demo points so people outside Uzbekistan can try the bot (lat, lon).
DEMO_POINTS = {
    "flood": (40.5630, 68.4913),
    "dry": (40.45, 68.25),
}

WELCOME_TEXT = (
    "<b>Sardoba flood lookup</b>\n"
    "\n"
    "On 1 May 2020 the Sardoba dam (Syrdarya region, Uzbekistan) breached. This bot checks a point "
    "against the flood we mapped from Sentinel-1 radar, comparing "
    f"<b>23 Apr 2020</b> (before) with <b>5 May 2020</b> (after).\n"
    "\n"
    "For any point you get: is it in the likely new flooding, how far the water is, the nearest "
    "safe place and an indicative route, plus the radar images and all data we have there.\n"
    "\n"
    "<i>Post-event lookup for the 2020 flood, not a live warning.</i>\n"
    "\n"
    "<b>Alerts:</b> subscribe and get a message when a new radar pass shows new flooding. "
    "<b>Demo alert</b> shows what it looks like.\n"
    "\n"
    "Choose an option below, or simply send a location or type coordinates like "
    "<code>40.58, 68.50</code>."
)

# ---------- alerts menu ----------

ALERTS_INTRO = (
    "<b>Flood alerts</b>\n"
    "\n"
    "After a dam breach or a big flood, the latest Sentinel-1 radar pass is processed into a new "
    "flood map. When that happens, this bot sends an alert to its subscribers:\n"
    "- <b>Residents</b>: a short notice and a route to the nearest safe place from your location.\n"
    "- <b>Emergency services</b>: flooded area, exposed cropland, roads and people, priority locations.\n"
    "- <b>Safe places</b> (school/clinic staff): your area may receive evacuees, which places are open.\n"
    "\n"
    "<i>Sentinel-1 passes here every 12 days, so alerts are not real-time and nothing is predicted. "
    "This prototype sends only to subscribers of this bot.</i>"
)

DEMO_PICK_TEXT = (
    "<b>Demo alert</b>\n"
    "\n"
    "Which alert do you want to see? It is sent only to you, using the 2020 Sardoba results."
)


def format_alerts_status(role_label: str | None) -> str:
    if role_label:
        status = f"You are subscribed as <b>{_esc(role_label)}</b>. Choose another role to switch."
    else:
        status = "You are not subscribed. Choose who you are:"
    return f"{ALERTS_INTRO}\n\n{status}"


def format_subscribed(role_label: str) -> str:
    return (
        f"✅ <b>Subscribed as {_esc(role_label)}.</b>\n"
        "\n"
        "When a new radar pass shows new flooding in the Sardoba area, you get an alert here. "
        "Tap <b>Demo alert</b> to see what it looks like."
    )


UNSUBSCRIBED_TEXT = "You are unsubscribed and will get no more alerts. You can subscribe again any time."

UNKNOWN_TEXT = "I did not understand that message. Choose an option below:"

LOCATION_HELP_TEXT = (
    "<b>Check my location</b>\n"
    "\n"
    "On a phone, tap <b>Send my location</b> on the keyboard below.\n"
    "\n"
    "Or send any point yourself: tap the paperclip (attachment) button, choose <i>Location</i> and "
    "pick a spot on the map.\n"
    "\n"
    "Or type coordinates as <code>lat, lon</code>, for example <code>40.58, 68.50</code>.\n"
    "\n"
    "The analysed area is about 40.35-40.62 N and 68.22-68.56 E, around the Sardoba breach. "
    "Your location is only used to answer this one question."
)

FOOTER = (
    f"<i>Post-event lookup, Sentinel-1 {PRE_DATE} vs {POST_DATE}. Not a live warning. "
    "Routes are indicative (OSM roads postdate 2020).</i>"
)

PROVISIONAL_LINE = "<b>Provisional flood mask, final analysis pending.</b>"

BEFORE_AFTER_CAPTION = (
    "<b>Radar before and after</b>, Sentinel-1 VV, about 3 km across\n"
    "\n"
    "Both images use the same colour scale. <b>Dark</b> means a smooth surface that reflects the "
    "radar away from the satellite, such as open water. <b>Bright</b> means rough ground, "
    "vegetation or buildings. Ground that turns dark between the two dates suggests new water.\n"
    "\n"
    "Pink ring: the point. The after image was taken 4 days after the breach."
)


def fmt_distance(m: float | None) -> str:
    if m is None:
        return "unknown"
    if m < 1000:
        return f"{int(round(m / 10.0) * 10)} m"
    return f"{m / 1000:.1f} km"


def _kind(kind: str | None) -> str:
    return (kind or "place").replace("_", " ")


def _esc(value) -> str:
    return html.escape(str(value), quote=False)


def format_reply(result: dict) -> str:
    """HTML reply for one SafetyIndex.query() result."""
    lat, lon = result["lat"], result["lon"]
    lines = [f"<b>Point</b> <code>{lat:.5f}, {lon:.5f}</code>"]

    if not result.get("in_area"):
        lines.append(
            "<b>Status:</b> outside the analysed pilot area. "
            "We have no flood assessment for this point."
        )
        lines.append(
            "The pilot area is a box around the Sardoba breach zone, about "
            "40.35-40.62 N and 68.22-68.56 E. Try a point there or one of the demo buttons."
        )
    else:
        dist = result.get("distance_to_flood_m")
        if result.get("in_flood"):
            if dist:  # flooded pixel, but only a small isolated patch
                lines.append(
                    "<b>Status:</b> inside a small patch of likely new flooding (potentially exposed). "
                    f"The nearest large flood area is {fmt_distance(dist)} away."
                )
            else:
                lines.append("<b>Status:</b> inside the likely new flooding (potentially exposed).")
        else:
            near = " (close to the flood edge)" if dist is not None and dist < 500 else ""
            lines.append(f"<b>Status:</b> {fmt_distance(dist)} from mapped flood water{near}.")

        route = result.get("route")
        if route:
            place = route["place"]
            name = _esc(place.get("name") or _kind(place.get("kind")).title())
            pdist = place.get("distance_to_flood_m")
            water = (f"{fmt_distance(pdist)} from flood water" if pdist is not None
                     else "just outside the analysed area, flood not assessed there")
            lines.append(f"<b>Nearest safe place:</b> {name} ({_esc(_kind(place.get('kind')))}), {water}.")
            lines.append(f"<b>Route:</b> {route['road_km']:.1f} km by road (indicative).")
            lines.append(
                f"<b>Nearest dry road</b> on that route: {fmt_distance(route['to_road_m'])} from you."
            )
        else:
            lines.append("No route on dry roads to a safe place was found from here.")

    if result.get("provisional_mask"):
        lines.append(PROVISIONAL_LINE)
    lines.append("")
    lines.append(FOOTER)
    return "\n".join(lines)


# ---------- "All data for this point" ----------

def _num(v):
    """None for missing values, including pandas NaN."""
    if v is None:
        return None
    try:
        if isinstance(v, float) and math.isnan(v):
            return None
    except TypeError:
        pass
    return v


def _db(v) -> str:
    return "no data" if v is None else f"{v:.1f} dB"


def _yes_no(v, yes="yes", no="no") -> str:
    return "no data" if v is None else (yes if v else no)


def _change_words(change: float | None) -> str:
    if change is None:
        return ""
    if change <= -3:
        return "clear drop"
    if change >= 3:
        return "clear rise"
    return "little change"


def format_point_info(info: dict) -> str:
    """HTML text for src.safety.point_info.point_info(lon, lat)."""
    lat, lon = info["lat"], info["lon"]
    lines = ["<b>All data for this point</b>", f"<code>{lat:.5f}, {lon:.5f}</code>", ""]
    sar = info.get("sar") or {}
    flood = info.get("flood") or {}

    if not info.get("in_area"):
        lines.append("This point is outside the analysed pilot area: there is no radar data "
                     "and no flood assessment here.")
        road = info.get("nearest_road")
        if road:
            lines.append(f"The analysed road network starts {fmt_distance(road.get('distance_m'))} away.")
        lines += ["", FOOTER]
        return "\n".join(lines)

    def med(key):
        return _num((sar.get(key) or {}).get("db_median_5x5"))

    def change(a, b):
        return None if a is None or b is None else round(b - a, 2)

    pre_vv, post_vv = med("pre_vv"), med("post_vv")
    pre_vh, post_vh = med("pre_vh"), med("post_vh")
    vv_ch, vh_ch = change(pre_vv, post_vv), change(pre_vh, post_vh)

    lines.append("<b>Radar backscatter</b> (median of 5x5 pixels, 50 m)")
    for pol, a, b, ch in (("VV", pre_vv, post_vv, vv_ch), ("VH", pre_vh, post_vh, vh_ch)):
        ch_txt = "no data" if ch is None else f"{ch:+.1f} dB, {_change_words(ch)}"
        lines.append(f"{pol}: {_db(a)} on 23 Apr, {_db(b)} on 5 May ({ch_txt})")
    lines.append("<i>Open water looks very dark to radar (VV below about -15 dB). New water "
                 "usually shows as a clear drop to a dark value; wet soil can drop too, "
                 "but usually stays brighter.</i>")
    lines.append("")

    decision = flood.get("likely_new_flood")
    if decision is None:
        lines.append("<b>Flood decision:</b> no data at this pixel.")
    elif decision:
        lines.append("<b>Flood decision:</b> likely new flooding (potentially exposed, not confirmed damage).")
    else:
        lines.append("<b>Flood decision:</b> not mapped as new flooding.")
    if flood.get("provisional_mask"):
        lines.append(PROVISIONAL_LINE)

    water = info.get("water") or {}
    occ = _num(water.get("jrc_occurrence_pct"))
    lines.append(f"<b>Permanent water:</b> {_yes_no(water.get('permanent_water'))}"
                 + ("" if occ is None else f"; water seen here {occ} % of the time in 1984-2020 (JRC)")
                 + ".")
    land = info.get("land") or {}
    lines.append(f"<b>Land cover 2020:</b> {_esc(land.get('worldcover_class') or 'no data')}"
                 f"; cropland: {_yes_no(land.get('cropland'))}.")
    lines.append("")

    road = info.get("nearest_road")
    if road:
        name = road.get("name")
        label = _esc(str(road.get("highway") or "road").replace("_", " "))
        if name:
            label += f" <i>{_esc(name)}</i>"
        flooded = road.get("nearest_point_flooded")
        fl = ("no data" if flooded is None else
              "in the likely new flooding" if flooded else "not in the mapped flood")
        lines.append(f"<b>Nearest road</b> (OSM, indicative): {label}, "
                     f"{'drivable' if road.get('is_drivable') else 'not drivable'}, "
                     f"{fmt_distance(road.get('distance_m'))} away; at its closest point it is {fl}.")

    val = info.get("nearest_validation")
    if val:
        txt = (f"<b>Nearest validation point:</b> {_esc(val.get('point_id'))}, "
               f"{fmt_distance(val.get('distance_m'))} away, reference label "
               f"<i>{_esc(str(val.get('suggested_label')).replace('_', ' '))}</i>")
        model, cat = _num(val.get("model_output")), _num(val.get("category"))
        if model is not None:
            txt += f", our map says <i>{_esc(str(model).replace('_', ' '))}</i>"
        if cat is not None:
            txt += f" ({_esc(str(cat).replace('_', ' '))})"
        lines.append(txt + ".")

    pri = info.get("nearest_priority")
    if pri:
        rank = _num(pri.get("priority_rank"))
        bits = [f"#{rank}" if rank is not None else None,
                _esc(pri.get("asset_type")) if _num(pri.get("asset_type")) is not None else None]
        head = " ".join(b for b in bits if b) or _esc(pri.get("location_id", ""))
        txt = f"<b>Nearest priority location:</b> {head}, {fmt_distance(pri.get('distance_m'))} away"
        reason = _num(pri.get("priority_reason"))
        if reason is not None:
            txt += f": {_esc(reason)}"
        lines.append(txt + ".")

    lines += ["", f"<i>Values on the 10 m grid, Sentinel-1 {PRE_DATE} vs {POST_DATE}. "
                  "Anything in the flood is potentially exposed, not confirmed damaged.</i>"]
    return "\n".join(lines)


# ---------- overall impact and about ----------

_IMPACT_ROWS = [  # metric, label, unit shown
    ("likely_newly_flooded_area", "Likely newly flooded area", "ha"),
    ("potentially_exposed_cropland", "Potentially exposed cropland", "ha"),
    ("potentially_exposed_drivable_roads", "Potentially exposed drivable roads", "km, indicative"),
    ("potentially_exposed_all_roads", "Potentially exposed roads, all classes", "km, indicative"),
]
_DIAG_ROWS = [
    ("diag_correctly_detected_flooding", "flooding correctly detected"),
    ("diag_false_positives", "false alarms"),
    ("diag_missed_flooding", "flooding missed"),
    ("diag_correctly_non_flooded", "dry correctly kept dry"),
    ("diag_uncertain_cases", "uncertain reference"),
]


def _fmt_value(raw) -> str | None:
    raw = (raw or "").strip() if isinstance(raw, str) else raw
    if raw in (None, ""):
        return None
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return _esc(raw)
    if abs(v) >= 100 or v == int(v):
        return f"{v:,.0f}"
    return f"{v:,.1f}"


def format_impact(summary: list[dict] | None, roads_by_class: list[dict] | None = None) -> str:
    """HTML text from outputs/summary_metrics.csv rows (dicts with metric, value, unit)."""
    values = {r.get("metric", "").strip(): _fmt_value(r.get("value")) for r in (summary or [])}
    head = [n for n, _, _ in _IMPACT_ROWS if values.get(n)]
    if not head:
        return (
            "<b>Overall impact</b>\n"
            "\n"
            "The final numbers are pending: the analysis has not published its totals yet. "
            "Until then the map and the point checks use a provisional flood mask.\n"
            "\n"
            "The totals will cover the likely newly flooded area, potentially exposed cropland and "
            "potentially exposed roads in the pilot area."
        )
    lines = ["<b>Overall impact</b>, pilot area, Sentinel-1 5 May 2020", ""]
    for name, label, unit in _IMPACT_ROWS:
        if values.get(name):
            lines.append(f"{label}: <b>{values[name]}</b> {unit}")

    top = []
    for r in roads_by_class or []:
        try:
            top.append((float(r.get("exposed_km") or 0), str(r.get("highway") or "?"),
                        str(r.get("is_drivable", "")).strip().lower() == "true"))
        except ValueError:
            continue
    top = [t for t in sorted(top, reverse=True) if t[0] > 0][:5]
    if top:
        lines += ["", "<b>Roads by class</b> (km, indicative):"]
        lines += [f"- {_esc(h.replace('_', ' '))}: {km:,.1f}" + ("" if d else " (not drivable)")
                  for km, h, d in top]

    diag = [(label, values.get(n)) for n, label in _DIAG_ROWS if values.get(n)]
    if diag:
        lines += ["", "<b>Check against 36 independent validation points</b>:"]
        lines += [f"- {label}: {v}" for label, v in diag]

    lines += ["", "<i>Inside the flood footprint means potentially exposed, not confirmed damaged. "
                  "Road totals are indicative: OSM roads postdate 2020.</i>"]
    return "\n".join(lines)


def format_about(params: dict | None = None, provisional: bool = False) -> str:
    """Data and method. params: change_detection block of config/params.yaml, if available."""
    rule = ("New flooding = radar backscatter that <b>dropped</b> between the two dates (after minus "
            "before below a negative threshold) and looks like open water on 5 May. Only decreases "
            "count, so the Sardoba reservoir drawing down is never counted as new flooding, and "
            "permanent water is excluded.")
    if params and provisional:
        try:
            rule += (" The provisional mask uses untuned starting values: VV change below "
                     f"{float(params['vv_diff_max_db']):g} dB and VV after below "
                     f"{float(params['post_vv_max_db']):g} dB.")
        except (KeyError, TypeError, ValueError):
            pass
    lines = [
        "<b>About the data and method</b>",
        "",
        "<b>Radar:</b> Sentinel-1A, terrain-corrected backscatter (gamma0, dB), 10 m pixels. "
        f"Before: {PRE_DATE}. After: {POST_DATE}, 4 days after the breach on 1 May 2020, "
        "so water may have spread or drained in between.",
        "",
        f"<b>Rule:</b> {rule} Thresholds are tuned only on 10 development points; 36 separate "
        "validation points are kept for the final check.",
        "",
        "<b>Exposure:</b> cropland from the 2020 cropland mask (ESA WorldCover 2020), roads from "
        "OpenStreetMap. Everything inside the flood is <i>potentially exposed</i>, not confirmed damaged.",
        "",
        "<b>Safe places and routes:</b> schools, clinics and public buildings from OpenStreetMap at "
        "least 500 m from mapped flood water; routes use roads that look dry on 5 May. OSM roads "
        "postdate 2020, so routes are indicative only.",
        "",
        "<b>Known limits:</b> wet irrigated soil can look like water; buildings and trees near water "
        "can hide it (double bounce); smooth asphalt can look like water. The validation reference "
        "is Sentinel-2 optical imagery of 4 May, one day before the radar pass.",
    ]
    if provisional:
        lines += ["", PROVISIONAL_LINE]
    lines += [
        "",
        "<i>Data: contains modified Copernicus Sentinel data [2020]; ESA WorldCover 2020; "
        "JRC Global Surface Water (EC JRC / Google); "
        "OpenStreetMap contributors (ODbL). Post-event lookup; alerts follow the latest radar "
    "pass, not real-time.</i>",
    ]
    return "\n".join(lines)


# ---------- input parsing, callback data, links ----------

def parse_coords(text: str) -> tuple[float, float, bool] | None:
    """Parse "lat, lon" (also "lat lon" / "lat;lon"). Returns (lat, lon, swapped) or None.

    swapped=True when the user typed "lon, lat" for this region and we turned it around.
    """
    if not text:
        return None
    m = _COORDS_RE.match(text)
    if not m:
        return None
    try:
        a, b = (float(g.replace(",", ".")) for g in m.groups())
    except ValueError:
        return None
    swapped = False
    if (_REGION_LON[0] <= a <= _REGION_LON[1]) and (_REGION_LAT[0] <= b <= _REGION_LAT[1]):
        a, b, swapped = b, a, True
    if not (-90 <= a <= 90 and -180 <= b <= 180):
        return None
    return a, b, swapped


def make_cb(action: str, lat: float, lon: float) -> str:
    """Callback data like "ba:40.56300:68.49130" (well under Telegram's 64-byte limit)."""
    data = f"{action}:{lat:.5f}:{lon:.5f}"
    assert len(data.encode()) <= 64, data
    return data


def parse_cb(data: str | None) -> tuple[str, float, float] | None:
    """Inverse of make_cb(); None for anything malformed."""
    parts = (data or "").split(":")
    if len(parts) != 3:
        return None
    try:
        lat, lon = float(parts[1]), float(parts[2])
    except ValueError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return parts[0], lat, lon


def web_map_url(lat: float | None = None, lon: float | None = None) -> str:
    if lat is None or lon is None:
        return WEB_MAP_URL
    return f"{WEB_MAP_URL}/?lat={lat:.5f}&lon={lon:.5f}"
