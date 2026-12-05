"""Bot texts: pure functions, no Telegram and no geodata imports, so they are easy to test.

format_reply() turns the dict from SafetyIndex.query() into an HTML message
(Telegram parse_mode=HTML). parse_coords() reads "lat, lon" typed by a user.
"""
import html
import re

PRE_DATE = "2020-04-23"
POST_DATE = "2020-05-05"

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

HELP_TEXT = (
    "<b>Sardoba flood lookup</b>\n"
    "\n"
    "On 1 May 2020 the Sardoba dam (Syrdarya region, Uzbekistan) breached. This bot looks up a point "
    "against the flood extent we mapped from Sentinel-1 radar: an image from "
    f"<b>{PRE_DATE}</b> (before) compared with one from <b>{POST_DATE}</b> (after).\n"
    "\n"
    "<b>How to use</b>\n"
    "- Tap <i>Send my location</i>, or attach a location from the map, or\n"
    "- type coordinates as <code>lat, lon</code>, for example <code>40.58, 68.50</code>, or\n"
    "- try /demo for a sample point inside the flood.\n"
    "\n"
    "You get: whether the point is inside the mapped flood, how far the nearest flood water is, "
    "the nearest safe place (school, clinic, public building at least 500 m from water) "
    "and the length of a route to it on roads that look dry on 5 May.\n"
    "\n"
    "<b>Please note</b>\n"
    "- This is a post-event lookup for the flood of 1-5 May 2020, <b>not a live warning system</b>.\n"
    "- Places inside the flood are <i>potentially exposed</i>, not confirmed damaged.\n"
    "- Routes are indicative: OSM roads postdate 2020 and are clipped to the pilot area.\n"
    "- Radar sees the situation 4 days after the breach; water may have spread or drained before that."
)

FOOTER = (
    f"<i>Post-event lookup, Sentinel-1 {PRE_DATE} vs {POST_DATE}. Not a live warning. "
    "Routes are indicative (OSM roads postdate 2020).</i>"
)

PROVISIONAL_LINE = "<b>Provisional flood mask — final analysis pending.</b>"


def fmt_distance(m: float | None) -> str:
    if m is None:
        return "unknown"
    if m < 1000:
        return f"{int(round(m / 10.0) * 10)} m"
    return f"{m / 1000:.1f} km"


def _kind(kind: str | None) -> str:
    return (kind or "place").replace("_", " ")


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
            "40.35-40.62 N and 68.22-68.56 E. Try a point there or /demo."
        )
    else:
        dist = result.get("distance_to_flood_m")
        if result.get("in_flood"):
            if dist:  # flooded pixel, but only a small isolated patch
                lines.append(
                    "<b>Status:</b> inside a small mapped flood patch (potentially exposed). "
                    f"The nearest large flood area is {fmt_distance(dist)} away."
                )
            else:
                lines.append("<b>Status:</b> inside the mapped flood water (potentially exposed).")
        else:
            near = " (close to the flood edge)" if dist is not None and dist < 500 else ""
            lines.append(f"<b>Status:</b> {fmt_distance(dist)} from mapped flood water{near}.")

        route = result.get("route")
        if route:
            place = route["place"]
            name = html.escape(str(place.get("name") or _kind(place.get("kind")).title()))
            pdist = place.get("distance_to_flood_m")
            water = (f"{fmt_distance(pdist)} from flood water" if pdist is not None
                     else "just outside the analysed area, flood not assessed there")
            lines.append(f"<b>Nearest safe place:</b> {name} ({_kind(place.get('kind'))}), {water}.")
            lines.append(f"<b>Route:</b> {route['road_km']:.1f} km by road.")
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
