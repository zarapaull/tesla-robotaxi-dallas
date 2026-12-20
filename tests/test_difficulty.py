"""Tests for the difficulty score. No internet: all tables are made in the test."""

import numpy as np
import pandas as pd

from src.difficulty import (
    CRASH_FEATURE,
    DEFAULT_WEIGHTS,
    DIFFICULTY_WEIGHTS,
    compute_difficulty,
    with_crash_weight,
)


def make_hexes():
    # "hard" is worse than "mid", which is worse than "easy", on every feature.
    # "lake" has almost no road.
    return pd.DataFrame(
        {
            "h3_id": ["hard", "mid", "easy", "lake"],
            "zone": ["outside"] * 4,
            "intersections": [100.0, 50.0, 2.0, 0.0],
            "signals": [10.0, 10.0, 0.0, 0.0],
            "unsignalized_share": [0.9, 0.8, 1.0, np.nan],
            "road_km": [40.0, 20.0, 3.0, 0.1],
            "highway_km_share": [0.4, 0.2, 0.0, np.nan],
            "mean_speed_mph": [55.0, 40.0, 25.0, np.nan],
            "schools": [3.0, 1.0, 0.0, 0.0],
            "construction_km": [2.0, 1.0, 0.0, 0.0],
        }
    )


def test_weights_sum_to_one():
    assert abs(sum(DIFFICULTY_WEIGHTS.values()) - 1) < 1e-9
    assert abs(sum(DEFAULT_WEIGHTS.values()) - 1) < 1e-9


def test_with_crash_weight_keeps_sum_and_proportions():
    new = with_crash_weight(DEFAULT_WEIGHTS, 0.30)
    assert abs(sum(new.values()) - 1) < 1e-9
    assert new[CRASH_FEATURE] == 0.30
    # Ratio between any two old weights is unchanged.
    assert abs(new["intersections"] / new["schools"]
               - DEFAULT_WEIGHTS["intersections"] / DEFAULT_WEIGHTS["schools"]) < 1e-9


def test_with_crash_weight_zero_changes_nothing():
    assert with_crash_weight(DEFAULT_WEIGHTS, 0.0) == DEFAULT_WEIGHTS


def test_unservable_hex_is_nan_and_not_servable():
    df = compute_difficulty(make_hexes()).set_index("h3_id")
    assert not df.loc["lake", "servable"]
    assert np.isnan(df.loc["lake", "difficulty_score"])
    assert df.loc[["hard", "mid", "easy"], "servable"].all()


def test_worse_on_every_feature_scores_higher():
    df = compute_difficulty(make_hexes()).set_index("h3_id")
    assert df.loc["hard", "difficulty_score"] > df.loc["mid", "difficulty_score"] > df.loc["easy", "difficulty_score"]
    assert df.loc["hard", "difficulty_rank"] == 1


def test_score_is_bounded_0_to_100():
    df = compute_difficulty(make_hexes())
    scores = df["difficulty_score"].dropna()
    assert scores.between(0, 100).all()


def test_score_still_bounded_with_crash_feature():
    hexes = make_hexes()
    hexes[CRASH_FEATURE] = [5.0, 2.0, 0.0, 0.0]
    df = compute_difficulty(hexes, weights=with_crash_weight(DEFAULT_WEIGHTS, 0.30))
    assert df["difficulty_score"].dropna().between(0, 100).all()
