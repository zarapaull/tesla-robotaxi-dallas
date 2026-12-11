"""Tests for ACS -> H3 interpolation. No internet: tracts and hexes are made in the test."""

import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import box

from src.clean.acs import add_growth_and_density, interpolate_to_hexes, weighted_average
from src.download.acs import clean_missing_codes, rows_to_dataframe, VARIABLES

CRS = "EPSG:32614"  # meters, so box sizes below are real meters


def make_tracts():
    # Tract A: 0-1000 m wide, 1000 people. Tract B: 1000-2000 m wide, 3000 people.
    return gpd.GeoDataFrame(
        {
            "GEOID": ["A", "B"],
            "population": [1000.0, 3000.0],
            "households": [400.0, 1200.0],
            "zero_car_households": [40.0, 60.0],
            "median_income": [50000.0, 100000.0],
            "median_age": [30.0, 40.0],
        },
        geometry=[box(0, 0, 1000, 1000), box(1000, 0, 2000, 1000)],
        crs=CRS,
    )


def make_hexes():
    # Four "hexes" (squares are fine for testing): h1 + h2 split tract A in half,
    # h3 + h4 split tract B in half.
    return gpd.GeoDataFrame(
        {"h3_id": ["h1", "h2", "h3", "h4"]},
        geometry=[box(0, 0, 500, 1000), box(500, 0, 1000, 1000), box(1000, 0, 1500, 1000), box(1500, 0, 2000, 1000)],
        crs=CRS,
    )


def test_counts_sum_back_to_tract_totals_when_hexes_cover_tracts():
    result = interpolate_to_hexes(make_hexes(), make_tracts())
    assert np.isclose(result["population"].sum(), 4000)
    assert np.isclose(result["households"].sum(), 1600)
    assert np.isclose(result["zero_car_households"].sum(), 100)
    assert np.isclose(result.loc["h1", "population"], 500)  # half of tract A


def test_median_is_population_weighted_across_pieces():
    # One big hex covering both tracts: 1000 people at 50k and 3000 at 100k -> 87.5k.
    big = gpd.GeoDataFrame({"h3_id": ["big"]}, geometry=[box(0, 0, 2000, 1000)], crs=CRS)
    result = interpolate_to_hexes(big, make_tracts())
    assert np.isclose(result.loc["big", "median_income"], 87500)
    assert np.isclose(result.loc["big", "median_age"], 37.5)


def test_weighted_average_ignores_nan_values():
    values = pd.Series([10.0, np.nan, 30.0])
    weights = pd.Series([1.0, 5.0, 1.0])
    assert weighted_average(values, weights) == 20.0
    assert np.isnan(weighted_average(pd.Series([np.nan]), pd.Series([3.0])))


def test_missing_codes_become_nan():
    header = [*VARIABLES, "state", "county", "tract"]
    row = ["100", "-666666666", "50", "5", "5", "-999999999", "48", "113", "000100"]
    table = rows_to_dataframe([header, row])
    assert np.isnan(table.loc[0, "median_income"])
    assert np.isnan(table.loc[0, "median_age"])
    assert table.loc[0, "population"] == 100
    assert table.loc[0, "GEOID"] == "48113000100"


def test_growth_pct_is_nan_for_tiny_base():
    table = pd.DataFrame(
        {
            "population_latest": [500.0, 1100.0],
            "population_2019": [10.0, 1000.0],
            "households": [100.0, 400.0],
            "zero_car_households": [0.0, 40.0],
            "median_income": [np.nan, 60000.0],
            "median_age": [30.0, 35.0],
        },
        index=["tiny", "normal"],
    )
    out = add_growth_and_density(table, pd.Series([0.32, 0.32], index=table.index))
    assert out.loc["tiny", "pop_growth_abs"] == 490
    assert np.isnan(out.loc["tiny", "pop_growth_pct"])
    assert np.isclose(out.loc["normal", "pop_growth_pct"], 10.0)
    assert np.isclose(out.loc["normal", "zero_car_share"], 0.1)
    assert np.isclose(out.loc["normal", "pop_density_per_sqmi"], 1100 / 0.32)
