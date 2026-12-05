"""Sardoba flood impact: web demo.

Run from the repository root:
    streamlit run app/streamlit_app.py

The app only reads files. Numbers come from outputs/ (written by the analysis core);
the SAR evidence comes straight from the data pack. Layers that depend on core outputs
appear as soon as the matching file exists.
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
from streamlit_folium import st_folium  # noqa: E402

from app import previews  # noqa: E402
from src.common import paths  # noqa: E402

st.set_page_config(page_title="Sardoba flood impact", page_icon="🌊", layout="wide")

CATEGORY_COLORS = {
    "correctly_detected_flooding": "#1f77b4",
    "false_positives": "#d62728",
    "missed_flooding": "#ff7f0e",
    "correctly_non_flooded": "#2ca02c",
    "uncertain_cases": "#7f7f7f",
}
CATEGORY_LABELS = {
    "correctly_detected_flooding": "Correctly detected flooding",
    "false_positives": "False positives",
    "missed_flooding": "Missed flooding",
    "correctly_non_flooded": "Correctly non-flooded",
    "uncertain_cases": "Uncertain cases",
}
CONFIDENCE_COLORS = {"high": "red", "medium": "orange", "uncertain": "gray"}
FLOOD_RGB = (0, 160, 255)
PERMANENT_WATER_RGB = (10, 30, 120)


# ---------- cached loaders (keyed on file modification time) ----------

def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0


@st.cache_data(show_spinner="Preparing SAR preview…")
def overlay(kind: str, _mtime_key: tuple) -> tuple[str, list]:
    if kind == "pre":
        png, bounds = previews.sar_preview(paths.PRE_VV, "pre_vv")
    elif kind == "post":
        png, bounds = previews.sar_preview(paths.POST_VV, "post_vv")
    elif kind == "change":
        png, bounds = previews.change_preview(paths.PRE_VV, paths.POST_VV, "change_vv")
    elif kind == "permanent_water":
        png, bounds = previews.mask_preview(paths.PERMANENT_WATER, "permanent_water", PERMANENT_WATER_RGB)
    elif kind == "flood":
        png, bounds = previews.mask_preview(paths.OUT_FLOOD_MASK, "flood_mask", FLOOD_RGB)
    else:
        raise ValueError(kind)
    return previews.as_data_url(png), bounds


@st.cache_data
def vector_latlon(path: str, _mtime_key: float) -> gpd.GeoDataFrame:
    return gpd.read_file(path).to_crs(paths.CRS_LATLON)


@st.cache_data
def read_csv(path: str, _mtime_key: float) -> pd.DataFrame:
    return pd.read_csv(path)


@st.cache_data(show_spinner="Computing change histogram…")
def histogram(_mtime_key: tuple):
    return previews.change_histogram(paths.PRE_VV, paths.POST_VV)


def has(path: Path) -> bool:
    return path.exists()


# ---------- sidebar ----------

st.sidebar.title("Sardoba flood impact")
st.sidebar.markdown(
    f"""
**Dam breach:** {paths.BREACH_DATE}
**Before:** Sentinel-1A, {paths.PRE_DATE}
**After:** Sentinel-1A, {paths.POST_DATE} (4 days after the breach)
Same orbit (151, descending), VV, 10 m, EPSG:32642
"""
)

sar_choice = st.sidebar.radio(
    "Radar evidence",
    ["None", f"Before ({paths.PRE_DATE})", f"After ({paths.POST_DATE})", "Change (after − before)"],
    index=3,
)
st.sidebar.markdown("**Layers**")
show_aoi = st.sidebar.checkbox("Pilot boundary", value=True)
show_perm = st.sidebar.checkbox("Permanent water (excluded)", value=True)
show_flood = st.sidebar.checkbox("Likely new flooding", value=True, disabled=not has(paths.OUT_FLOOD_MASK))
show_roads = st.sidebar.checkbox("Exposed roads", value=True, disabled=not has(paths.OUT_EXPOSED_ROADS))
show_priority = st.sidebar.checkbox("Priority locations", value=True, disabled=not has(paths.OUT_PRIORITY))
show_validation = st.sidebar.checkbox("Validation points", value=False, disabled=not has(paths.OUT_VALIDATION))

with st.sidebar.expander("Core outputs status"):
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
        st.write(("✅ " if has(p) else "⏳ ") + label)


# ---------- map ----------

def build_map() -> folium.Map:
    aoi = vector_latlon(str(paths.AOI_GPKG), _mtime(paths.AOI_GPKG))
    minx, miny, maxx, maxy = aoi.total_bounds
    m = folium.Map(location=[(miny + maxy) / 2, (minx + maxx) / 2], zoom_start=11,
                   tiles="OpenStreetMap", control_scale=True)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery (current, not May 2020)", name="Satellite basemap (current)",
    ).add_to(m)

    sar_kind = {"Before": "pre", "After": "post", "Change": "change"}.get(sar_choice.split(" ")[0])
    if sar_kind:
        src = (paths.PRE_VV, paths.POST_VV)
        url, bounds = overlay(sar_kind, tuple(_mtime(p) for p in src))
        folium.raster_layers.ImageOverlay(url, bounds=bounds, opacity=0.85,
                                          name=f"Sentinel-1 VV: {sar_choice}").add_to(m)

    if show_perm:
        url, bounds = overlay("permanent_water", (_mtime(paths.PERMANENT_WATER),))
        folium.raster_layers.ImageOverlay(url, bounds=bounds, name="Permanent water (excluded)").add_to(m)

    if show_flood and has(paths.OUT_FLOOD_MASK):
        url, bounds = overlay("flood", (_mtime(paths.OUT_FLOOD_MASK),))
        folium.raster_layers.ImageOverlay(url, bounds=bounds, name="Likely new flooding").add_to(m)

    if show_aoi:
        folium.GeoJson(aoi, name="Pilot boundary",
                       style_function=lambda _: {"color": "#222", "weight": 2, "fill": False}).add_to(m)

    if show_roads and has(paths.OUT_EXPOSED_ROADS):
        roads = vector_latlon(str(paths.OUT_EXPOSED_ROADS), _mtime(paths.OUT_EXPOSED_ROADS))
        folium.GeoJson(
            roads, name="Exposed roads (indicative)",
            style_function=lambda f: {
                "color": "#d62728" if f["properties"].get("is_drivable") else "#ff9f40",
                "weight": 4 if f["properties"].get("is_drivable") else 2,
            },
            tooltip=folium.GeoJsonTooltip(fields=[c for c in ("highway", "exposed_km") if c in roads.columns]),
        ).add_to(m)

    if show_priority and has(paths.OUT_PRIORITY):
        pr = read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY))
        group = folium.FeatureGroup(name="Priority locations")
        for row in pr.itertuples():
            folium.Marker(
                [row.lat, row.lon],
                tooltip=f"#{row.priority_rank} {row.location_id} ({row.asset_type})",
                popup=folium.Popup(
                    f"<b>#{row.priority_rank} {row.location_id}</b><br>{row.asset_type}, "
                    f"confidence: {row.confidence}<br>{row.priority_reason}<br><i>{row.notes}</i>",
                    max_width=300,
                ),
                icon=folium.Icon(color=CONFIDENCE_COLORS.get(row.confidence, "blue"), icon="info-sign"),
            ).add_to(group)
        group.add_to(m)

    if show_validation and has(paths.OUT_VALIDATION):
        res = read_csv(str(paths.OUT_VALIDATION), _mtime(paths.OUT_VALIDATION))
        pts = read_csv(str(paths.VAL_POINTS_CSV), _mtime(paths.VAL_POINTS_CSV))[["point_id", "lon", "lat"]]
        res = res.merge(pts, on="point_id", how="left")
        group = folium.FeatureGroup(name="Validation points (sample check)")
        for row in res.itertuples():
            folium.CircleMarker(
                [row.lat, row.lon], radius=7, weight=1, color="#000",
                fill=True, fill_opacity=0.9, fill_color=CATEGORY_COLORS.get(row.category, "#999"),
                tooltip=f"{row.point_id}: reference {row.suggested_label}, map {row.model_output}",
            ).add_to(group)
        group.add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    return m


tab_map, tab_numbers, tab_validation, tab_method = st.tabs(
    ["Map", "Impact numbers", "Validation", "How the flood boundary was found"]
)

with tab_map:
    st_folium(build_map(), height=680, use_container_width=True, returned_objects=[])
    st.caption(
        "Change layer: red = radar backscatter dropped (smooth surface, possible new water), "
        "blue = increased (e.g. drained reservoir margins). Dark blue = permanent water, excluded from totals. "
        "Light blue = likely new flooding. Anything inside the flood footprint is potentially exposed, "
        "not confirmed damaged."
    )

with tab_numbers:
    if has(paths.OUT_SUMMARY):
        summary = read_csv(str(paths.OUT_SUMMARY), _mtime(paths.OUT_SUMMARY))
        values = dict(zip(summary["metric"], summary["value"]))
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Likely newly flooded", f"{values.get('likely_newly_flooded_area', 0):,.0f} ha")
        c2.metric("Exposed cropland", f"{values.get('potentially_exposed_cropland', 0):,.0f} ha")
        c3.metric("Exposed drivable roads*", f"{values.get('potentially_exposed_drivable_roads', 0):,.1f} km")
        c4.metric("Exposed roads, all classes*", f"{values.get('potentially_exposed_all_roads', 0):,.1f} km")
        st.caption("*Indicative: current OpenStreetMap geometry postdates May 2020.")
        st.dataframe(summary, hide_index=True, use_container_width=True)
    else:
        st.info("Waiting for outputs/summary_metrics.csv from the analysis core.")

    if has(paths.OUT_ROADS_BY_CLASS):
        st.subheader("Exposed road length by OSM class (indicative)")
        by_class = read_csv(str(paths.OUT_ROADS_BY_CLASS), _mtime(paths.OUT_ROADS_BY_CLASS))
        st.bar_chart(by_class.set_index("highway")["exposed_km"])
        st.dataframe(by_class, hide_index=True, use_container_width=True)

    if has(paths.OUT_PRIORITY):
        st.subheader("Where to inspect first")
        st.dataframe(read_csv(str(paths.OUT_PRIORITY), _mtime(paths.OUT_PRIORITY)),
                     hide_index=True, use_container_width=True)

with tab_validation:
    st.markdown(
        "Sample check on the 36 validation points (reference: Sentinel-2 L2A, 2020-04-19 vs 2020-05-04). "
        "Thresholds were tuned on the 10 development points only. These counts describe the checked "
        "sample, not area-wide accuracy."
    )
    if has(paths.OUT_VALIDATION):
        res = read_csv(str(paths.OUT_VALIDATION), _mtime(paths.OUT_VALIDATION))
        counts = res["category"].value_counts().reindex(CATEGORY_LABELS.keys(), fill_value=0)
        table = pd.DataFrame({"Category": [CATEGORY_LABELS[k] for k in counts.index], "Count": counts.values})
        st.dataframe(table, hide_index=True)
        st.write(f"Total: **{int(counts.sum())}** points")
        st.dataframe(res, hide_index=True, use_container_width=True)
    else:
        st.info("Waiting for outputs/validation_results.csv from the analysis core.")

with tab_method:
    st.markdown(
        """
1. **Two radar images, same orbit.** Sentinel-1A VV backscatter in dB, before (23 Apr) and after (5 May 2020).
2. **Speckle filter** to reduce radar noise.
3. **Directional change.** New open water is smooth and reflects the radar away, so backscatter *drops*.
   A pixel is a candidate when *after − before* is below a negative threshold and *after* is dark enough to be water.
   An absolute difference is not used: it would also catch the drained margins of the Sardoba reservoir,
   where backscatter *increased*.
4. **Remove permanent water** (JRC occurrence ≥ 80 % or WorldCover 2020 water).
5. **Drop tiny patches** below a minimum size.
6. **Clip to the pilot boundary**, then intersect with cropland and roads in EPSG:32642.
"""
    )
    counts, edges = histogram((_mtime(paths.PRE_VV), _mtime(paths.POST_VV)))
    centers = (edges[:-1] + edges[1:]) / 2
    st.markdown("**Distribution of backscatter change (after − before, dB) across the pilot area**")
    st.bar_chart(pd.DataFrame({"pixels": counts}, index=pd.Index(centers.round(2), name="dB change")))
    methods_md = paths.ROOT / "docs" / "METHODS.md"
    if methods_md.exists():
        st.markdown(methods_md.read_text(encoding="utf-8"))
