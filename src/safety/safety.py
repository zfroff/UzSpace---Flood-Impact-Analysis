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
from shapely import STRtree
from shapely.geometry import LineString, MultiLineString, Point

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
    safe_node_to_place: dict = field(repr=False)
    # shortest road distance (m) and path from the nearest safe place to every routable node
    dist_to_safe: dict = field(repr=False, default_factory=dict)
    path_to_safe: dict = field(repr=False, default_factory=dict)
    # road segments whose both ends are routable, for snapping a query point onto a road
    edge_lines: list = field(repr=False, default_factory=list)
    edge_nodes: list = field(repr=False, default_factory=list)
    edge_tree: STRtree | None = field(repr=False, default=None)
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
        if rc is None or self.mask.data[rc] == 255 or not np.isfinite(self.dist_to_flood_m[rc]):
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
        if value != 255:  # no flood assessment outside the pilot area, so no route either
            result["route"] = self.route_from(x, y)
        return result

    def route_from(self, x: float, y: float) -> dict | None:
        """Snap (x, y) onto the nearest dry road segment that leads to a safe place, then follow
        the precomputed shortest path from that segment's better end to the nearest safe place."""
        if not self.safe_node_to_place or self.edge_tree is None:
            return None
        pt = Point(x, y)
        i = int(self.edge_tree.nearest(pt))
        seg, (u, v) = self.edge_lines[i], self.edge_nodes[i]
        on_road = seg.interpolate(seg.project(pt))
        to_road = pt.distance(on_road)
        via = min((u, v), key=lambda n: on_road.distance(Point(n)) + self.dist_to_safe[n])
        length = on_road.distance(Point(via)) + self.dist_to_safe[via]
        # paths are stored from the safe place to each node; reverse to go from the user
        path = [(on_road.x, on_road.y)] + self.path_to_safe[via][::-1]
        place = self.places.loc[self.safe_node_to_place[path[-1]]]
        lons, lats = TO_LATLON.transform([n[0] for n in path], [n[1] for n in path])  # nodes are (x, y)
        plon, plat = TO_LATLON.transform(place.geometry.x, place.geometry.y)
        return {
            "to_road_m": round(float(to_road)),
            "road_km": round(length / 1000, 2),
            "line_latlon": list(zip(lats, lons)),
            "place": {
                "name": place["name"] or place["kind"].replace("_", " ").title(),
                "kind": place["kind"],
                "lat": plat, "lon": plon,
                "distance_to_flood_m": None if not np.isfinite(place["dist_to_flood_m"]) else round(place["dist_to_flood_m"]),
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
    if solid.any():
        dist = distance_transform_edt(~solid) * abs(mask.transform.a)
    else:  # no flood patch large enough: distance to flood is undefined, every place counts as safe
        dist = np.full(mask.data.shape, np.inf)
    safety_mask = np.where(mask.data == 255, 255, solid.astype("uint8"))

    def pixel_of(x, y):
        col, row = ~mask.transform * (x, y)
        return int(np.floor(row)), int(np.floor(col))

    def flood_at(x, y):
        row, col = pixel_of(x, y)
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
        if value == 255:
            statuses.append("outside_area")
            dists.append(np.nan)
        else:
            d = float(dist[pixel_of(geom.x, geom.y)])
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

    # one Dijkstra from all safe places at once gives every node its nearest safe place by road;
    # nodes it reaches are the routable ones, and their edges are where a query may snap to
    dist_to_safe, path_to_safe, edge_lines, edge_nodes = {}, {}, [], []
    if safe_node_to_place:
        dist_to_safe, path_to_safe = nx.multi_source_dijkstra(graph, set(safe_node_to_place), weight="length")
        for u, v in graph.edges:
            if u in dist_to_safe and v in dist_to_safe:
                edge_lines.append(LineString([u, v]))
                edge_nodes.append((u, v))
    return SafetyIndex(
        mask=mask, dist_to_flood_m=dist, places=places, graph=graph,
        safe_node_to_place=safe_node_to_place,
        dist_to_safe=dist_to_safe, path_to_safe=path_to_safe,
        edge_lines=edge_lines, edge_nodes=edge_nodes,
        edge_tree=STRtree(edge_lines) if edge_lines else None,
        removed_edges=removed,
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
