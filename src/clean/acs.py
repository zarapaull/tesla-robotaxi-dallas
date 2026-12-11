"""Spread Census ACS tract data onto the H3 grid, including population growth.

Run from the project root:  python -m src.clean.acs
"""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from src.download.acs import GROWTH_BASE_YEAR, download_latest, download_acs_year, download_tracts

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GRID_PATH = PROJECT_ROOT / "data" / "processed" / "hex_grid.geojson"
OUTPUT_PATH = PROJECT_ROOT / "data" / "processed" / "hex_acs.csv"

# UTM zone 14N: a flat map in METERS that fits Dallas. Latitude/longitude are angles
# in degrees, and a degree of longitude is shorter than a degree of latitude, so
# areas computed in degrees are wrong. We need real areas to split tracts fairly.
METRIC_CRS = "EPSG:32614"
SQ_METERS_PER_SQ_MILE = 2_589_988.11

# Counts can be split by area; medians cannot (see weighted_average below).
COUNT_COLUMNS = ["population", "households", "zero_car_households"]
MEDIAN_COLUMNS = ["median_income", "median_age"]

# A % change from a base of 5 people to 500 would read "+9900%". Below this many
# people in 2019 we report NaN for the percentage (the absolute change is still kept).
MIN_BASE_POP_FOR_PCT = 50


def load_tracts(zip_path, acs_table):
    """Read a tract shapefile, attach ACS numbers, and project to meters.

    The inner merge keeps only tracts that have ACS rows, i.e. our 3 counties.
    """
    tracts = gpd.read_file(zip_path)[["GEOID", "geometry"]]
    table = acs_table.copy()
    table["zero_car_households"] = table["zero_car_owner"] + table["zero_car_renter"]
    tracts = tracts.merge(table.drop(columns=["zero_car_owner", "zero_car_renter"]), on="GEOID")
    return tracts.to_crs(METRIC_CRS)


def weighted_average(values, weights):
    """Average of values weighted by weights, ignoring NaN values. NaN if nothing usable."""
    usable = values.notna() & (weights > 0)
    if not usable.any():
        return np.nan
    return np.average(values[usable], weights=weights[usable])


def interpolate_to_hexes(hexes, tracts):
    """Areal interpolation: split each tract among the hexes it overlaps.

    Both inputs must already be in a metric CRS. Returns one row per hex that
    overlaps at least one tract, with COUNT_COLUMNS and MEDIAN_COLUMNS.
    """
    tracts = tracts.copy()
    tracts["tract_area"] = tracts.geometry.area
    pieces = gpd.overlay(hexes[["h3_id", "geometry"]], tracts, how="intersection", keep_geom_type=True)
    # weight = the share of the tract's area that lies inside this hex. We assume
    # people are spread evenly over the tract (simple, but real tracts have empty
    # parks and dense apartment blocks, so small hexes carry some error).
    pieces["weight"] = pieces.geometry.area / pieces["tract_area"]

    for column in COUNT_COLUMNS:
        pieces[column] = pieces[column] * pieces["weight"]
    counts = pieces.groupby("h3_id")[COUNT_COLUMNS].sum(min_count=1)

    # A median of a tract can't be cut in pieces. Approximation: average the medians
    # of the tracts touching the hex, weighted by how many people each piece holds.
    medians = {}
    for column in MEDIAN_COLUMNS:
        medians[column] = pieces.groupby("h3_id").apply(
            lambda g, c=column: weighted_average(g[c], g["population"]), include_groups=False
        )
    return counts.join(pd.DataFrame(medians))


def add_growth_and_density(table, hex_area_sq_mi):
    """Combine the two vintages into the final per-hex columns."""
    out = pd.DataFrame(index=table.index)
    out["pop_latest"] = table["population_latest"]
    out["pop_2019"] = table["population_2019"]
    out["pop_growth_abs"] = out["pop_latest"] - out["pop_2019"]
    growth_pct = out["pop_growth_abs"] / out["pop_2019"] * 100
    out["pop_growth_pct"] = growth_pct.where(out["pop_2019"] >= MIN_BASE_POP_FOR_PCT)
    out["pop_density_per_sqmi"] = out["pop_latest"] / hex_area_sq_mi
    out["households"] = table["households"]
    out["zero_car_households"] = table["zero_car_households"]
    # Dividing by 0 households gives inf/NaN; NaN is the honest answer there.
    out["zero_car_share"] = (out["zero_car_households"] / out["households"]).replace([np.inf, -np.inf], np.nan)
    out["median_income"] = table["median_income"]
    out["median_age"] = table["median_age"]
    return out


def build_hex_acs(hexes_4326, tracts_latest, tracts_2019):
    """Return the final per-hex table for EVERY hex (counts 0 and medians NaN where no tracts)."""
    hexes = hexes_4326.to_crs(METRIC_CRS)
    latest = interpolate_to_hexes(hexes, tracts_latest)
    old = interpolate_to_hexes(hexes, tracts_2019)

    all_ids = pd.Index(hexes["h3_id"], name="h3_id")
    # reindex adds a row for hexes with no overlap; then counts become 0, medians stay NaN.
    latest = latest.reindex(all_ids)
    old = old.reindex(all_ids)
    latest[COUNT_COLUMNS] = latest[COUNT_COLUMNS].fillna(0)
    old[COUNT_COLUMNS] = old[COUNT_COLUMNS].fillna(0)

    table = latest.copy()
    table["population_latest"] = latest["population"]
    table["population_2019"] = old["population"]
    area_sq_mi = pd.Series(hexes.geometry.area.values / SQ_METERS_PER_SQ_MILE, index=all_ids)
    return add_growth_and_density(table, area_sq_mi).reset_index()


def main():
    latest_year, latest_acs = download_latest()
    acs_2019 = download_acs_year(GROWTH_BASE_YEAR)
    tracts_latest = load_tracts(download_tracts(latest_year), latest_acs)
    tracts_2019 = load_tracts(download_tracts(GROWTH_BASE_YEAR), acs_2019)
    hexes = gpd.read_file(GRID_PATH)

    table = build_hex_acs(hexes, tracts_latest, tracts_2019)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    table.round(4).to_csv(OUTPUT_PATH, index=False)

    # Sanity checks: totals should match the tract sums (small loss at county edges).
    print(f"Latest vintage used: ACS {latest_year} 5-year; growth base: ACS {GROWTH_BASE_YEAR}")
    print(f"Tract population: latest={tracts_latest['population'].sum():,.0f}, 2019={tracts_2019['population'].sum():,.0f}")
    print(f"Hex population:   latest={table['pop_latest'].sum():,.0f}, 2019={table['pop_2019'].sum():,.0f}")
    print(f"Median income range: {table['median_income'].min():,.0f} to {table['median_income'].max():,.0f}")
    print(f"Overall zero-car share: {table['zero_car_households'].sum() / table['households'].sum():.3%}")
    # Centroids are computed in meters (accurate), then converted back to lat/lng.
    points = hexes.to_crs(METRIC_CRS).geometry.centroid.to_crs(4326)
    centers = pd.DataFrame({"h3_id": hexes["h3_id"], "lat": points.y.values, "lng": points.x.values})
    top = table.nlargest(10, "pop_growth_abs").merge(centers[["h3_id", "lat", "lng"]], on="h3_id")
    print("Top 10 hexes by absolute growth:")
    print(top[["h3_id", "pop_2019", "pop_latest", "pop_growth_abs", "lat", "lng"]].round(3).to_string(index=False))
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
