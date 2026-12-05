"""Safe places and evacuation routes on top of the flood mask.

- A place is *safe* when it is outside the mapped flood and at least SAFE_BUFFER_M from it.
- Roads are turned into a graph (osm_roads.gpkg, EPSG:32642); road pieces running through
  the flood mask are removed, so routes only use roads that look dry on 5 May 2020.
- query(lon, lat) answers: am I in the flood? how far is the water? where is the nearest
  safe place and how do I get there?

Limitations: roads are clipped to the pilot boundary and OSM geometry postdates 2020, so routes
are indicative. A route is a suggestion for responders, not a confirmed passable road.
"""
import geo_env  # noqa: F401  (must be imported before rasterio/geopandas)

import json
from dataclasses import dataclass, field

import geopandas as gpd
import networkx as nx
import numpy as np
from pyproj import Transformer
from scipy.ndimage import distance_transform_edt, label
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiLineString

from src.common import paths
from src.safety.flood_source import FloodMask, load_flood_mask

POIS_PATH = paths.ROOT / "app" / "assets" / "osm_pois.geojson"
SAFE_BUFFER_M = 500.0  # a safe place must be at least this far from mapped flood water
FLOODED_EDGE_SHARE = 0.2  # drop a road piece if more than 20 % of its samples are flooded
SAMPLE_STEP_M = 10.0
MAX_SNAP_M = 2000.0  # farthest a place may be from the road network to be routable
EXCLUDED_HIGHWAYS = {"construction"}
# For safety and routing only, ignore flood patches smaller than this (100 px = 1 ha):
# single noisy pixels must not block a road or make a school "unsafe".
SAFETY_MIN_PATCH_PX = 100

TO_UTM = Transformer.from_crs(paths.CRS_LATLON, paths.CRS, always_xy=True)
TO_LATLON = Transformer.from_crs(paths.CRS, paths.CRS_LATLON, always_xy=True)


@dataclass
class SafetyIndex:
    mask: FloodMask
    dist_to_flood_m: np.ndarray
    places: gpd.GeoDataFrame  # EPSG:32642, with status columns
    graph: nx.Graph
    node_xy: np.ndarray = field(repr=False)
    node_ids: list = field(repr=False)
    routable_tree: cKDTree = field(repr=False)
    routable_nodes: list = field(repr=False)
    safe_node_to_place: dict = field(repr=False)
    removed_edges: int = 0

    # ---------- raster lookups ----------

    def _pixel(self, x: float, y: float):
        col, row = ~self.mask.transform * (x, y)
        row, col = int(np.floor(row)), int(np.floor(col))
        h, w = self.mask.data.shape
        if 0 <= row < h and 0 <= col < w:
            return row, col
        return None

    def flood_value(self, x: float, y: float) -> int:
        rc = self._pixel(x, y)
        return 255 if rc is None else int(self.mask.data[rc])

    def distance_to_flood(self, x: float, y: float) -> float | None:
        rc = self._pixel(x, y)
        if rc is None or self.mask.data[rc] == 255:
            return None
        return float(self.dist_to_flood_m[rc])

    # ---------- public query ----------

    def query(self, lon: float, lat: float) -> dict:
        x, y = TO_UTM.transform(lon, lat)
        value = self.flood_value(x, y)
        result = {
            "lon": lon, "lat": lat,
            "in_area": value != 255,
            "in_flood": value == 1,
            "distance_to_flood_m": self.distance_to_flood(x, y),
            "provisional_mask": self.mask.provisional,
            "route": None,
        }
        route = self.route_from(x, y)
        if route:
            result["route"] = route
        return result

    def route_from(self, x: float, y: float) -> dict | None:
        if not self.safe_node_to_place:
            return None
        dist, idx = self.routable_tree.query([x, y])
        start = self.routable_nodes[idx]
        try:
            length, path = nx.multi_source_dijkstra(
                self.graph, set(self.safe_node_to_place), target=start, weight="length"
            )
        except nx.NetworkXNoPath:
            return None
        path = path[::-1]  # from the user to the safe place
        place = self.places.loc[self.safe_node_to_place[path[-1]]]
        lons, lats = TO_LATLON.transform([n[0] for n in path], [n[1] for n in path])  # nodes are (x, y)
        plon, plat = TO_LATLON.transform(place.geometry.x, place.geometry.y)
        return {
            "to_road_m": round(float(dist)),
            "road_km": round(length / 1000, 2),
            "line_latlon": list(zip(lats, lons)),
            "place": {
                "name": place["name"] or place["kind"].replace("_", " ").title(),
                "kind": place["kind"],
                "lat": plat, "lon": plon,
                "distance_to_flood_m": None if np.isnan(place["dist_to_flood_m"]) else round(place["dist_to_flood_m"]),
            },
        }

    def places_latlon(self) -> gpd.GeoDataFrame:
        return self.places.to_crs(paths.CRS_LATLON)


# ---------- building the index ----------

def _solid_flood(data: np.ndarray) -> np.ndarray:
    """Flood pixels that belong to patches of at least SAFETY_MIN_PATCH_PX."""
    labels, _ = label(data == 1, structure=np.ones((3, 3)))
    sizes = np.bincount(labels.ravel())
    keep = sizes >= SAFETY_MIN_PATCH_PX
    keep[0] = False
    return keep[labels]


def _road_graph(dist_lookup) -> tuple[nx.Graph, int]:
    roads = gpd.read_file(paths.ROADS)
    roads = roads[~roads["highway"].isin(EXCLUDED_HIGHWAYS)]
    graph = nx.Graph()
    removed = 0
    for geom, highway in zip(roads.geometry, roads["highway"]):
        lines = geom.geoms if isinstance(geom, MultiLineString) else [geom]
        for line in lines:
            coords = [(round(x, 1), round(y, 1)) for x, y in line.coords]
            for a, b in zip(coords[:-1], coords[1:]):
                if a == b:
                    continue
                seg = LineString([a, b])
                n = max(2, int(seg.length // SAMPLE_STEP_M) + 1)
                samples = [seg.interpolate(t, normalized=True) for t in np.linspace(0, 1, n)]
                flooded = sum(dist_lookup(p.x, p.y) == 1 for p in samples) / n
                if flooded > FLOODED_EDGE_SHARE:
                    removed += 1
                    continue
                graph.add_edge(a, b, length=seg.length, highway=highway)
    return graph, removed


def build_index() -> SafetyIndex:
    mask = load_flood_mask()
    solid = _solid_flood(mask.data)
    # distance (m) from every pixel to the nearest solid flood patch; 10 m pixels
    dist = distance_transform_edt(~solid) * abs(mask.transform.a)
    safety_mask = np.where(mask.data == 255, 255, solid.astype("uint8"))

    def flood_at(x, y):
        col, row = ~mask.transform * (x, y)
        row, col = int(row), int(col)
        h, w = safety_mask.shape
        return int(safety_mask[row, col]) if 0 <= row < h and 0 <= col < w else 255

    graph, removed = _road_graph(flood_at)

    places = gpd.GeoDataFrame.from_features(
        json.loads(POIS_PATH.read_text(encoding="utf-8"))["features"], crs=paths.CRS_LATLON
    ).to_crs(paths.CRS)

    node_ids = list(graph.nodes)
    node_xy = np.array(node_ids)
    tree_all = cKDTree(node_xy)

    statuses, dists, snap = [], [], []
    for geom in places.geometry:
        value = flood_at(geom.x, geom.y)
        col, row = ~mask.transform * (geom.x, geom.y)
        if value == 255:
            statuses.append("outside_area")
            dists.append(np.nan)
        else:
            d = float(dist[int(row), int(col)])
            dists.append(d)
            statuses.append("flooded" if value == 1 else ("near_flood" if d < SAFE_BUFFER_M else "safe"))
        snap.append(tree_all.query([geom.x, geom.y]))
    places["status"] = statuses
    places["dist_to_flood_m"] = dists
    places["snap_m"] = [s[0] for s in snap]
    places["node"] = [node_ids[s[1]] for s in snap]

    # safe places that can be reached by road; keep one place per graph node.
    # Fallback when none qualify: places just outside the pilot area (flood not assessed there).
    reachable = places["snap_m"] <= MAX_SNAP_M
    safe = places[(places["status"] == "safe") & reachable]
    if safe.empty:
        safe = places[(places["status"] == "outside_area") & reachable]
    safe_node_to_place = {}
    for idx, node in zip(safe.index, safe["node"]):
        safe_node_to_place.setdefault(node, idx)

    # start points: nodes in a component that contains at least one safe place
    routable = set()
    for comp in nx.connected_components(graph):
        if any(n in safe_node_to_place for n in comp):
            routable |= comp
    routable_nodes = list(routable) or node_ids
    return SafetyIndex(
        mask=mask, dist_to_flood_m=dist, places=places, graph=graph,
        node_xy=node_xy, node_ids=node_ids,
        routable_tree=cKDTree(np.array(routable_nodes)), routable_nodes=routable_nodes,
        safe_node_to_place=safe_node_to_place, removed_edges=removed,
    )


if __name__ == "__main__":
    import time

    t = time.time()
    index = build_index()
    print(f"built in {time.time() - t:.1f}s; provisional mask: {index.mask.provisional}")
    print("places by status:", index.places["status"].value_counts().to_dict())
    print(f"graph: {index.graph.number_of_nodes()} nodes, {index.graph.number_of_edges()} edges, "
          f"{index.removed_edges} flooded pieces removed; routable safe nodes: {len(index.safe_node_to_place)}")
    r = index.query(68.50, 40.58)
    print({k: v for k, v in r.items() if k != "route"})
    if r["route"]:
        print({k: v for k, v in r["route"].items() if k != "line_latlon"})
