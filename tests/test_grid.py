"""Tests for the H3 grid. No internet needed: all shapes are made in the test."""

import geopandas as gpd
import h3
from shapely.geometry import box

from src.grid import H3_RESOLUTION, build_hex_grid, label_service_zones

# A small box in Dallas (about 5 km x 5 km).
SMALL_AREA = gpd.GeoDataFrame(geometry=[box(-96.85, 32.75, -96.80, 32.80)], crs="EPSG:4326")


def test_cells_are_valid_resolution_8_and_unique():
    grid = build_hex_grid(SMALL_AREA, H3_RESOLUTION)
    assert len(grid) > 10
    assert grid["h3_id"].is_unique
    for cell_id in grid["h3_id"]:
        assert h3.is_valid_cell(cell_id)
        assert h3.get_resolution(cell_id) == 8


def test_hex_coordinates_are_in_lng_lat_order():
    grid = build_hex_grid(SMALL_AREA, H3_RESOLUTION)
    minx, miny, maxx, maxy = grid.total_bounds
    assert -180 <= minx and maxx <= 180
    assert -90 <= miny and maxy <= 90
    # Dallas is near lng -96.8, lat 32.8; a lat/lng swap would break this.
    assert -97 < minx < maxx < -96.6
    assert 32.6 < miny < maxy < 33.0


def test_zone_labels(tmp_path):
    grid = build_hex_grid(SMALL_AREA, H3_RESOLUTION)
    # Two nested squares: "pre" is the left half of the area, "current" is the
    # whole area except a thin strip on the right, so the right strip is outside.
    pre = box(-96.85, 32.75, -96.83, 32.80)
    current = box(-96.85, 32.75, -96.81, 32.80)
    pre_path = tmp_path / "pre.geojson"
    current_path = tmp_path / "current.geojson"
    gpd.GeoSeries([pre], crs="EPSG:4326").to_file(pre_path, driver="GeoJSON")
    gpd.GeoSeries([current], crs="EPSG:4326").to_file(current_path, driver="GeoJSON")

    labeled = label_service_zones(grid, current_path, pre_path)
    assert set(labeled["zone"]) == {"served_before_nov25", "added_nov25", "outside"}
