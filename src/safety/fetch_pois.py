"""Download candidate safe places (schools, hospitals, clinics, ...) from OpenStreetMap.

The data pack has no points of interest, so we fetch them once from the Overpass API
and commit the small result (app/assets/osm_pois.geojson, ODbL, OpenStreetMap contributors).
The bounding box is the pilot area plus about 5 km, because the nearest safe place can lie
just outside the pilot boundary.

Run from the repository root:  python -m src.safety.fetch_pois
"""
import json
import urllib.parse
import urllib.request

from src.common import paths

OUT = paths.ROOT / "app" / "assets" / "osm_pois.geojson"
BBOX = (40.30, 68.15, 40.67, 68.62)  # south, west, north, east (pilot bbox + ~5 km)
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

KINDS = {
    "hospital": "hospital",
    "clinic": "clinic",
    "doctors": "clinic",
    "school": "school",
    "kindergarten": "kindergarten",
    "college": "school",
    "university": "school",
    "community_centre": "community_centre",
    "townhall": "public_building",
    "police": "public_building",
    "fire_station": "public_building",
}


def build_query() -> str:
    s, w, n, e = BBOX
    amenity = "|".join(KINDS)
    return f"""
[out:json][timeout:60];
(
  nwr["amenity"~"^({amenity})$"]({s},{w},{n},{e});
  nwr["healthcare"]({s},{w},{n},{e});
);
out center tags;
"""


def fetch() -> dict:
    data = urllib.parse.urlencode({"data": build_query()}).encode()
    req = urllib.request.Request(OVERPASS_URL, data=data, headers={"User-Agent": "flood-impact-demo/0.1"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.load(resp)


def to_geojson(osm: dict) -> dict:
    features = []
    for el in osm.get("elements", []):
        lat = el.get("lat", el.get("center", {}).get("lat"))
        lon = el.get("lon", el.get("center", {}).get("lon"))
        if lat is None or lon is None:
            continue
        tags = el.get("tags", {})
        amenity = tags.get("amenity") or ""
        kind = KINDS.get(amenity) or ("clinic" if tags.get("healthcare") else "other")
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "osm_id": f"{el['type']}/{el['id']}",
                "kind": kind,
                "amenity": amenity or tags.get("healthcare", ""),
                "name": tags.get("name:en") or tags.get("name") or tags.get("name:uz") or "",
            },
        })
    return {"type": "FeatureCollection", "features": features}


if __name__ == "__main__":
    gj = to_geojson(fetch())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(gj, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds: dict[str, int] = {}
    for f in gj["features"]:
        kinds[f["properties"]["kind"]] = kinds.get(f["properties"]["kind"], 0) + 1
    print(f"{len(gj['features'])} places -> {OUT}: {kinds}")
