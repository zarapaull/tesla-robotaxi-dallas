"""Tests for the demand index. No internet: all tables are made in the test."""

import pandas as pd

from src.demand import DEMAND_WEIGHTS, compute_demand, percentile_score


def make_hexes():
    # Hex "a" is better than "b" on every feature; "e" is empty land.
    return pd.DataFrame(
        {
            "h3_id": ["a", "b", "c", "e"],
            "zone": ["outside"] * 4,
            "pop_latest": [900.0, 500.0, 100.0, 0.0],
            "jobs": [900, 500, 100, 0],
            "pop_density_per_sqmi": [3000.0, 2000.0, 100.0, 0.0],
            "pop_growth_abs": [90.0, 50.0, 10.0, 0.0],
            "zero_car_share": [0.3, 0.2, 0.05, 0.9],
            "median_income": [90000.0, 60000.0, float("nan"), 200000.0],
        }
    )


def test_weights_sum_to_one():
    assert abs(sum(DEMAND_WEIGHTS.values()) - 1) < 1e-9


def test_percentile_is_between_0_and_1_and_monotonic():
    series = pd.Series([5, 1, 100, 3, 3])
    pct = percentile_score(series)
    assert pct.between(0, 1).all()
    # Sorting by value must also sort the percentiles.
    assert pct[series.sort_values().index].is_monotonic_increasing


def test_better_on_every_feature_scores_higher():
    df = compute_demand(make_hexes()).set_index("h3_id")
    assert df.loc["a", "demand_score"] > df.loc["b", "demand_score"] > df.loc["c", "demand_score"]
    assert df.loc["a", "demand_rank"] == 1


def test_empty_hex_scores_zero_even_with_high_income_percentile():
    df = compute_demand(make_hexes()).set_index("h3_id")
    assert df.loc["e", "demand_score"] == 0


def test_score_is_bounded_0_to_100():
    df = compute_demand(make_hexes())
    assert df["demand_score"].between(0, 100).all()
