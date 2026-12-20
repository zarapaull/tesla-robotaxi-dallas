"""Tests for OSM -> H3 road features. No internet: all tables are made in the test."""

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
from shapely.geometry import LineString, Point

from src.clean.osm import (
    build_node_counts,
    build_road_stats,
    combine,
    edge_midpoints,
    fill_speeds,
    parse_maxspeed,
    points_to_hex,
    unsignalized_share,
)

A = (32.7767, -96.7970)  # downtown Dallas (lat, lng)
B = (33.0198, -96.6989)  # Plano, far from A


def point(latlng):
    return Point(latlng[1], latlng[0])  # shapely wants (lng, lat)


def hex_of(latlng):
    return h3.latlng_to_cell(latlng[0], latlng[1], 8)


def test_intersections_need_street_count_of_three_or_more():
    nodes = gpd.GeoDataFrame(
        {"street_count": [1, 2, 3, 4]}, geometry=[point(A)] * 4, crs="EPSG:4326"
    )
    empty = gpd.GeoSeries([], crs="EPSG:4326")
    counts = build_node_counts(nodes, nodes.iloc[:0], empty)
    assert counts["intersections"][hex_of(A)] == 2  # only the 3 and the 4


def test_edge_midpoint_decides_the_hex():
    # A very short edge at A and a long edge from A to Plano. The long edge's
    # midpoint is far from A, so it must land in a different hex than its start.
    edges = gpd.GeoDataFrame(
        geometry=[LineString([point(A), point((A[0] + 0.0001, A[1]))]), LineString([point(A), point(B)])],
        crs="EPSG:4326",
    )
    hexes = points_to_hex(edge_midpoints(edges))
    assert hexes.iloc[0] == hex_of(A)
    assert hexes.iloc[1] != hex_of(A)
    assert hexes.iloc[1] == hex_of(((A[0] + B[0]) / 2, (A[1] + B[1]) / 2))


def test_speed_defaults_by_road_type_and_real_values_win():
    highway = pd.Series(["motorway", "residential", "footway", "primary_link", ["secondary", "tertiary"]])
    maxspeed = pd.Series([None, "20 mph", None, np.nan, "40"])
    speed, is_real = fill_speeds(highway, maxspeed)
    assert list(speed) == [65, 20, 25, 45, 40]
    assert list(is_real) == [False, True, False, False, True]


def test_parse_maxspeed_handles_units_and_junk():
    assert parse_maxspeed("35 mph") == 35
    assert parse_maxspeed(["30", "40"]) == 30
    assert round(parse_maxspeed("80 km/h")) == 50
    assert np.isnan(parse_maxspeed("none"))
    assert np.isnan(parse_maxspeed(None))


def test_unsignalized_share_clips_and_handles_no_intersections():
    signals = pd.Series([2, 0, 5, 0])
    intersections = pd.Series([4, 3, 2, 0])
    share = unsignalized_share(signals, intersections)
    assert share[0] == 0.5
    assert share[1] == 1.0
    assert share[2] == 0.0  # 5 signals / 2 intersections would be -1.5 without the clip
    assert np.isnan(share[3])


def test_road_stats_weights_speed_by_length_and_highway_share():
    # Same hex: 3 km of motorway (65 mph) and 1 km of residential with real 20 mph.
    p = point(A)
    near = LineString([p, point((A[0] + 0.0001, A[1]))])
    edges = gpd.GeoDataFrame(
        {"length": [3000.0, 1000.0], "highway": ["motorway_link", "residential"], "maxspeed": [None, "20 mph"]},
        geometry=[near, near],
        crs="EPSG:4326",
    )
    row = build_road_stats(edges).loc[hex_of(A)]
    assert row["road_km"] == 4
    assert row["highway_km_share"] == 0.75
    assert row["mean_speed_mph"] == (65 * 3 + 20 * 1) / 4


def test_combine_fills_empty_hexes_with_zero_or_nan():
    ids = [hex_of(A), hex_of(B)]
    counts = {"intersections": pd.Series({hex_of(A): 3}, name="intersections"), "signals": pd.Series({hex_of(A): 1}, name="signals"),
              "schools": pd.Series(dtype=int, name="schools")}
    road_stats = pd.DataFrame({"road_km": [2.0], "highway_km_share": [0.0], "mean_speed_mph": [30.0]},
                              index=[hex_of(A)])
    table = combine(ids, counts, road_stats, pd.Series(dtype=float, name="construction_km")).set_index("h3_id")
    assert table.loc[hex_of(B), "intersections"] == 0
    assert table.loc[hex_of(B), "road_km"] == 0
    assert np.isnan(table.loc[hex_of(B), "mean_speed_mph"])
    assert np.isnan(table.loc[hex_of(B), "unsignalized_share"])
    assert round(table.loc[hex_of(A), "unsignalized_share"], 3) == 0.667


# --- download side (pure helpers only, no PBF needed) ---
from shapely.geometry import box

from src.download.osm import centroid_of_nodes, in_bbox, is_drivable, padded_bbox


def test_is_drivable_keeps_roads_and_drops_service_private_and_areas():
    assert is_drivable({"highway": "residential"})
    assert is_drivable({"highway": "motorway_link"})
    assert not is_drivable({"highway": "service"})  # parking aisles, like osmnx
    assert not is_drivable({"highway": "footway"})
    assert not is_drivable({"amenity": "school"})
    assert not is_drivable({"highway": "residential", "access": "private"})
    assert not is_drivable({"highway": "residential", "motor_vehicle": "no"})
    assert not is_drivable({"highway": "tertiary", "motorcar": "no"})
    assert not is_drivable({"highway": "pedestrian", "area": "yes"})
    assert not is_drivable({"highway": "residential", "area": "yes"})


def test_bbox_helpers():
    bbox = padded_bbox(box(-97.0, 32.0, -96.0, 33.0), buffer=0.5)
    assert bbox == (-97.5, 31.5, -95.5, 33.5)
    assert in_bbox(-96.5, 32.5, bbox)
    assert not in_bbox(-98.0, 32.5, bbox)


def test_centroid_of_nodes_is_the_mean():
    p = centroid_of_nodes([(0, 0), (2, 0), (2, 2), (0, 2)])
    assert (p.x, p.y) == (1, 1)
