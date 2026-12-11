"""Build the H3 hex grid over the study counties and label Tesla service zones.

Run from the project root:  python -m src.grid
"""

from pathlib import Path

import geopandas as gpd
import h3
from shapely.geometry import Point, Polygon

from src.download.counties import load_study_counties

# Resolution 8 hexes average 0.74 km^2 (0.29 sq mi) worldwide, but H3 cells vary
# in size by location: around Dallas they measure ~0.82 km^2 (0.32 sq mi).
# Use 0.32 sq mi when converting hex counts to area here. This size is small enough to show
# neighborhood-level differences, big enough that each hex holds enough people
# and jobs for stable numbers (res 9 would be noisy, res 7 too blurry).
H3_RESOLUTION = 8

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PRE_PATH = PROJECT_ROOT / "research" / "boundaries" / "dallas_2026-11-20_pre_expansion.geojson"
CURRENT_PATH = PROJECT_ROOT / "research" / "boundaries" / "dallas_2026-11-25_current.geojson"
OUTPUT_PATH = PROJECT_ROOT / "data" / "processed" / "hex_grid.geojson"


def build_hex_grid(area_gdf, resolution=H3_RESOLUTION):
    """Return a GeoDataFrame (EPSG:4326) with one row per hex: h3_id, geometry."""
    area_gdf = area_gdf.to_crs(epsg=4326)
    # Merge all counties into one shape so hexes on shared borders are not duplicated.
    area = area_gdf.union_all()
    shape = h3.geo_to_h3shape(area)
    # polygon_to_cells keeps a hex when its CENTER lies inside the area, so hexes
    # along the edge may poke slightly outside it. That is fine for our purposes.
    cell_ids = sorted(h3.h3shape_to_cells(shape, resolution))
    polygons = [hex_polygon(cell) for cell in cell_ids]
    return gpd.GeoDataFrame({"h3_id": cell_ids}, geometry=polygons, crs="EPSG:4326")


def hex_polygon(cell_id):
    """Turn an H3 cell id into a shapely polygon."""
    # h3 gives (lat, lng) but shapely wants (x, y) = (lng, lat), so we swap.
    boundary = h3.cell_to_boundary(cell_id)
    return Polygon([(lng, lat) for lat, lng in boundary])


def hex_centers(grid):
    """Return the hex center points (lng, lat) as a list of shapely Points."""
    centers = []
    for cell_id in grid["h3_id"]:
        lat, lng = h3.cell_to_latlng(cell_id)
        centers.append(Point(lng, lat))
    return centers


def label_service_zones(grid, current_path, pre_path):
    """Add a 'zone' column: served_before_nov25, added_nov25 or outside."""
    grid = grid.copy()
    # We test the hex CENTER, not the whole hex, so each hex gets exactly one label.
    centers = gpd.GeoSeries(hex_centers(grid), index=grid.index, crs="EPSG:4326")
    current = gpd.read_file(current_path).to_crs(epsg=4326).union_all()
    pre = gpd.read_file(pre_path).to_crs(epsg=4326).union_all()
    in_current = centers.within(current)
    in_pre = centers.within(pre)

    grid["zone"] = "outside"
    # Order matters: mark "added" first, then let "before" take priority.
    grid.loc[in_current & ~in_pre, "zone"] = "added_nov25"
    grid.loc[in_pre, "zone"] = "served_before_nov25"
    return grid


def main():
    counties = load_study_counties()
    grid = build_hex_grid(counties, H3_RESOLUTION)
    grid = label_service_zones(grid, CURRENT_PATH, PRE_PATH)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    # COORDINATE_PRECISION=6 rounds coordinates (~0.1 m) to keep the file small.
    grid.to_file(OUTPUT_PATH, driver="GeoJSON", COORDINATE_PRECISION=6)

    print(f"Total hexes: {len(grid)}")
    print(grid["zone"].value_counts().to_string())
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
