"""Turn OpenStreetMap roads and features into per-hex road-difficulty features.

Run from the project root:  python -m src.clean.osm
(needs data/raw/osm/ from  python -m src.download.osm)
"""

from pathlib import Path
import re

import geopandas as gpd
import h3
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd

from src.download.osm import FEATURES_PATH, GRAPH_PATH

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GRID_PATH = PROJECT_ROOT / "data" / "processed" / "hex_grid.geojson"
OUTPUT_PATH = PROJECT_ROOT / "data" / "processed" / "hex_roads.csv"

H3_RESOLUTION = 8  # must match src/grid.py
METRIC_CRS = "EPSG:32614"  # UTM 14N, meters (same as src/clean/acs.py)
METERS_PER_KM = 1000
KM_PER_MILE = 1.609344

# street_count = how many road segments meet at a node. 3+ means a real
# intersection (a decision point); 1 is a dead end and 2 is just a bend.
MIN_STREET_COUNT = 3

# Most OSM ways have NO maxspeed tag, so these typical US defaults by road type
# fill most of the table. mean_speed_mph is therefore mostly a road-type proxy.
DEFAULT_SPEED_MPH = {
    "motorway": 65,
    "trunk": 55,
    "primary": 45,
    "secondary": 40,
    "tertiary": 35,
    "residential": 30,
}
OTHER_SPEED_MPH = 25  # service roads, living streets, anything else

# Freeway-type roads (and their on/off ramps, tagged "_link").
HIGHWAY_TYPES = {"motorway", "trunk", "motorway_link", "trunk_link"}


def first_value(value):
    """OSM sometimes gives a list (a way with two tags); keep the first item."""
    if isinstance(value, list):
        return value[0] if value else None
    return value


def parse_maxspeed(value):
    """Turn an OSM maxspeed tag into mph, or NaN if missing/unparseable.

    Tags look like "35 mph", "35" or "50 km/h". A bare number in Texas means mph.
    Values like "none" or "signals" have no number, so they stay NaN.
    """
    value = first_value(value)
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan
    match = re.search(r"\d+(\.\d+)?", str(value))
    if not match:
        return np.nan
    number = float(match.group())
    if "km" in str(value).lower():
        number = number / KM_PER_MILE
    return number


def fill_speeds(highway, maxspeed):
    """Return (speed_mph, is_real) per edge: real maxspeed if present, else the road-type default."""
    real = maxspeed.map(parse_maxspeed)
    kind = highway.map(first_value).str.replace("_link", "", regex=False)
    default = kind.map(DEFAULT_SPEED_MPH).fillna(OTHER_SPEED_MPH)
    return real.fillna(default), real.notna()


def points_to_hex(points):
    """H3 cell id for each point of a lat/lng GeoSeries."""
    return pd.Series(
        [h3.latlng_to_cell(p.y, p.x, H3_RESOLUTION) for p in points], index=points.index
    )


def edge_midpoints(edges):
    """Midpoint of each edge line (halfway along its length), as lat/lng points.

    Simplification: a road that crosses several hexes is credited ENTIRELY to the
    hex holding its midpoint, instead of being cut at hex borders. Edges between
    intersections are short (typically 50-300 m, hex width ~1 km), so errors are
    small and cancel out on average, and the code stays easy to follow.
    """
    # Measure along the line in meters (projected), then convert back to lat/lng.
    return edges.geometry.to_crs(METRIC_CRS).interpolate(0.5, normalized=True).to_crs(4326)


def count_per_hex(hex_ids, name):
    """Number of rows per hex, as a Series called name."""
    return hex_ids.value_counts().rename(name)


def sum_per_hex(hex_ids, values, name):
    """Sum of values per hex, as a Series called name."""
    return values.groupby(hex_ids).sum().rename(name)


def unsignalized_share(signals, intersections):
    """1 - signals/intersections, clipped to 0-1; NaN where there are no intersections.

    Unsignalized crossings (stop signs, yield, unprotected turns) are harder for an
    AV than signal-controlled ones. Clipping is needed because OSM signals can sit
    on mid-block crossings or on nodes not counted as intersections, so signals can
    exceed intersections in a hex.
    """
    ratio = signals / intersections.where(intersections > 0)  # 0 intersections -> NaN
    return (1 - ratio).clip(0, 1)


def build_node_counts(nodes, signals, schools_centroids):
    """Per-hex intersections, signals, schools. Inputs are lat/lng GeoDataFrames."""
    big = nodes[nodes["street_count"] >= MIN_STREET_COUNT]
    return {
        "intersections": count_per_hex(points_to_hex(big.geometry), "intersections"),
        "signals": count_per_hex(points_to_hex(signals.geometry), "signals"),
        "schools": count_per_hex(points_to_hex(schools_centroids), "schools"),
    }


def build_road_stats(edges):
    """Per-hex road_km, highway_km_share and mean_speed_mph from the edges table."""
    edges = edges.copy()
    edges["km"] = edges["length"] / METERS_PER_KM
    edges["hex"] = points_to_hex(edge_midpoints(edges))
    edges["speed"], edges["real_speed"] = fill_speeds(edges["highway"], edges["maxspeed"])
    edges["is_highway"] = edges["highway"].map(first_value).isin(HIGHWAY_TYPES)

    by_hex = edges.groupby("hex")
    road_km = by_hex["km"].sum()
    highway_km = edges[edges["is_highway"]].groupby("hex")["km"].sum().reindex(road_km.index, fill_value=0)
    # Length-weighted: a long road counts more than a short one.
    mean_speed = (edges["speed"] * edges["km"]).groupby(edges["hex"]).sum() / road_km
    return pd.DataFrame(
        {"road_km": road_km, "highway_km_share": highway_km / road_km, "mean_speed_mph": mean_speed}
    )


def line_km_per_hex(lines):
    """Length in km per hex for a lat/lng GeoDataFrame of lines (hex = midpoint's hex)."""
    lines = lines[lines.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    if lines.empty:
        return pd.Series(dtype=float, name="construction_km")
    km = lines.to_crs(METRIC_CRS).geometry.length / METERS_PER_KM
    midpoints = edge_midpoints(lines)
    return sum_per_hex(points_to_hex(midpoints), km, "construction_km")


def combine(all_hex_ids, counts, road_stats, construction_km):
    """Join everything onto the full grid: 0 for counts/km with no data, NaN for shares/speed."""
    table = pd.DataFrame(index=pd.Index(all_hex_ids, name="h3_id"))
    for series in counts.values():
        table = table.join(series)
    table = table.join(road_stats).join(construction_km)
    zero_fill = ["intersections", "signals", "schools", "road_km", "construction_km"]
    table[zero_fill] = table[zero_fill].fillna(0)
    table["unsignalized_share"] = unsignalized_share(table["signals"], table["intersections"])
    columns = ["intersections", "signals", "unsignalized_share", "road_km",
               "highway_km_share", "mean_speed_mph", "schools", "construction_km"]
    return table[columns].reset_index()


def load_osm_data():
    """Read the cached graph and feature layers into GeoDataFrames."""
    graph = ox.load_graphml(GRAPH_PATH)
    # Graphs built from a local OSM file (ox.graph_from_xml) have no street_count, so
    # count the road segments meeting at each node ourselves.
    if not any("street_count" in data for _, data in graph.nodes(data=True)):
        counts = ox.stats.count_streets_per_node(graph)
        nx.set_node_attributes(graph, counts, name="street_count")
    nodes, edges = ox.graph_to_gdfs(graph)
    nodes["street_count"] = nodes["street_count"].astype(int)  # graphml stores text
    edges["length"] = edges["length"].astype(float)
    if "maxspeed" not in edges.columns:
        edges["maxspeed"] = None
    signals = gpd.read_file(FEATURES_PATH, layer="signals")
    schools = gpd.read_file(FEATURES_PATH, layer="schools")
    construction = gpd.read_file(FEATURES_PATH, layer="construction")
    return nodes, edges, signals, schools, construction


def school_points(schools):
    """Schools can be points or building polygons; use one point each (the centroid)."""
    # Centroids are computed in meters (accurate) and converted back to lat/lng.
    return schools.to_crs(METRIC_CRS).geometry.centroid.to_crs(4326)


def main():
    nodes, edges, signals, schools, construction = load_osm_data()
    hexes = gpd.read_file(GRID_PATH)

    counts = build_node_counts(nodes, signals, school_points(schools))
    road_stats = build_road_stats(edges)
    table = combine(hexes["h3_id"], counts, road_stats, line_km_per_hex(construction))

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    table.round(4).to_csv(OUTPUT_PATH, index=False)

    # Edges and nodes outside our hex grid (graph edge effects) are dropped by the join.
    real_speed = fill_speeds(edges["highway"], edges["maxspeed"])[1]
    print(f"Graph: {len(nodes):,} nodes, {len(edges):,} edges")
    print(f"Edges with real maxspeed: {real_speed.mean():.1%} "
          f"(by length: {(edges['length'] * real_speed).sum() / edges['length'].sum():.1%})")
    print(f"Totals: intersections={table['intersections'].sum():,.0f}, signals={table['signals'].sum():,.0f}, "
          f"schools={table['schools'].sum():,.0f}")
    print(f"Road km (directed edges, all hexes): {table['road_km'].sum():,.0f}; "
          f"edge km in graph: {edges['length'].sum() / METERS_PER_KM:,.0f}; "
          f"construction km: {table['construction_km'].sum():,.1f}")
    points = hexes.to_crs(METRIC_CRS).geometry.centroid.to_crs(4326)
    centers = pd.DataFrame({"h3_id": hexes["h3_id"], "lat": points.y.values, "lng": points.x.values})
    top = table.nlargest(5, "intersections").merge(centers, on="h3_id")
    print("Top 5 hexes by intersections:")
    print(top[["h3_id", "intersections", "signals", "road_km", "lat", "lng"]].round(3).to_string(index=False))
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
