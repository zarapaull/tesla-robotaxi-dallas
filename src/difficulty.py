"""Weighted autonomous-driving difficulty score: one 0-100 score per hex from OSM road features.

Run from the project root:  python -m src.difficulty
"""

from pathlib import Path

import geopandas as gpd
import h3
import pandas as pd

from src.demand import percentile_score

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROCESSED = PROJECT_ROOT / "data" / "processed"
GRID_PATH = PROCESSED / "hex_grid.geojson"
ROADS_PATH = PROCESSED / "hex_roads.csv"
DEMAND_PATH = PROCESSED / "hex_demand.csv"
OUTPUT_PATH = PROCESSED / "hex_difficulty.csv"

# Hexes with less road than this are lakes, airfields or empty land. A robotaxi
# cannot serve them, and their features would just add noise to the percentiles.
MIN_ROAD_KM = 0.5

# Each feature gets a weight; the weights are our judgement, not fitted to data.
DEFAULT_WEIGHTS = {
    "intersections": 0.30,  # each intersection is a decision point with cross traffic
    # Count, not share: the share is 1.0 in a rural hex with only 2 intersections,
    # which would wrongly look hard. Stop signs and unprotected turns are harder
    # than signals. Rough: OSM signals are tagged per direction, so signals (and
    # therefore the unsignalized count) are overcounted/undercounted.
    "unsignalized_intersections": 0.20,
    "mean_speed_mph": 0.20,  # faster = less reaction time and bigger consequences
    "highway_km_share": 0.15,  # high-speed merges and lane changes
    "schools": 0.10,  # children, drop-off lines, school-zone speed changes
    # Low weight: OSM highway=construction includes roads planned for years that
    # are not actually being built yet.
    "construction_km": 0.05,
}

# Crash data is not available yet. When TxDOT crash data arrives, add a feature
# `crashes_per_road_km` with a weight around 0.30 by setting CRASH_WEIGHT = 0.30
# (or calling with_crash_weight directly); the other weights are scaled down
# proportionally so the total stays 1.
CRASH_WEIGHT = 0.0
CRASH_FEATURE = "crashes_per_road_km"


def with_crash_weight(weights, crash_weight):
    """Return a new weights dict with the crash feature added and the rest scaled to fit.

    Every old weight is multiplied by (1 - crash_weight), so their relative
    proportions stay the same and the total is still 1. With crash_weight = 0
    the weights come back unchanged (no crash feature is added).
    """
    if not 0 <= crash_weight < 1:
        raise ValueError("crash_weight must be at least 0 and below 1")
    if crash_weight == 0:
        return dict(weights)
    scaled = {name: weight * (1 - crash_weight) for name, weight in weights.items()}
    scaled[CRASH_FEATURE] = crash_weight
    return scaled


DIFFICULTY_WEIGHTS = with_crash_weight(DEFAULT_WEIGHTS, CRASH_WEIGHT)
assert abs(sum(DIFFICULTY_WEIGHTS.values()) - 1) < 1e-9, "weights must sum to 1"

# Short column names for the percentile of each feature.
PERCENTILE_COLUMNS = {
    "intersections": "d_intersections",
    "unsignalized_intersections": "d_unsignalized",
    "mean_speed_mph": "d_speed",
    "highway_km_share": "d_highway",
    "schools": "d_schools",
    "construction_km": "d_construction",
    CRASH_FEATURE: "d_crashes",
}

TOP_N = 10


def load_inputs():
    """Join the grid zone labels with the road features into one row per hex."""
    grid = gpd.read_file(GRID_PATH)
    roads = pd.read_csv(ROADS_PATH)
    df = pd.DataFrame(grid[["h3_id", "zone"]])
    return df.merge(roads, on="h3_id", how="left")


def compute_difficulty(df, weights=None):
    """Add servable, percentile columns, difficulty_score (0-100) and difficulty_rank (1 = hardest)."""
    weights = DIFFICULTY_WEIGHTS if weights is None else weights
    df = df.copy()
    df["road_km"] = df["road_km"].fillna(0)
    df["servable"] = df["road_km"] >= MIN_ROAD_KM

    # unsignalized_share is NaN where there are no intersections; no intersections
    # means no unsignalized ones, so 0.
    df["unsignalized_intersections"] = df["intersections"] * df["unsignalized_share"].fillna(0)

    # Percentiles are computed ONLY among servable hexes, so empty land does not
    # push real roads up or down the ranking.
    servable = df[df["servable"]]
    used = [feature for feature in weights if feature in df.columns]
    weighted = 0
    for feature in used:
        column = PERCENTILE_COLUMNS[feature]
        # Missing values (e.g. no speed data) rank as 0 = easiest.
        df[column] = percentile_score(servable[feature]).reindex(df.index).fillna(0)
        weighted = weighted + weights[feature] * df[column]
    # Unservable hexes get no score at all (NaN), so the optimizer cannot pick them by accident.
    df["difficulty_score"] = (100 * weighted).where(df["servable"])
    for column in PERCENTILE_COLUMNS.values():
        if column in df.columns:
            df.loc[~df["servable"], column] = float("nan")

    # method="min": tied hexes share the better rank; 1 = hardest.
    ranks = df["difficulty_score"].rank(ascending=False, method="min")
    df["difficulty_rank"] = ranks.astype("Int64")  # nullable int keeps the NaN rows
    return df


def summarize_by_zone(df):
    """Count, mean and median difficulty_score per zone (servable hexes only)."""
    servable = df[df["servable"]]
    return servable.groupby("zone")["difficulty_score"].agg(["count", "mean", "median"]).round(1)


def with_centers(df):
    """Add each hex's center lat/lng."""
    df = df.copy()
    centers = [h3.cell_to_latlng(cell) for cell in df["h3_id"]]
    df["lat"] = [round(lat, 4) for lat, _ in centers]
    df["lng"] = [round(lng, 4) for _, lng in centers]
    return df


def extreme_hexes(df, n=TOP_N, hardest=True):
    """The n hardest (or easiest) servable hexes with lat/lng and component percentiles."""
    servable = df[df["servable"]]
    picked = servable.nlargest(n, "difficulty_score") if hardest else servable.nsmallest(n, "difficulty_score")
    picked = with_centers(picked)
    columns = ["difficulty_rank", "h3_id", "zone", "lat", "lng", "difficulty_score"]
    columns += [c for c in PERCENTILE_COLUMNS.values() if c in picked.columns]
    return picked[columns].round(2)


def demand_difficulty_correlation(difficulty):
    """Correlation between demand_score and difficulty_score over servable hexes."""
    demand = pd.read_csv(DEMAND_PATH)[["h3_id", "demand_score"]]
    both = difficulty[difficulty["servable"]].merge(demand, on="h3_id")
    return both["demand_score"].corr(both["difficulty_score"])


def main():
    df = compute_difficulty(load_inputs())
    columns = ["h3_id", "zone", "servable"] + [
        c for c in PERCENTILE_COLUMNS.values() if c in df.columns
    ] + ["difficulty_score", "difficulty_rank"]
    df[columns].round(4).to_csv(OUTPUT_PATH, index=False)

    print(f"Servable hexes (road_km >= {MIN_ROAD_KM}): {df['servable'].sum():,} of {len(df):,}")
    print("\nDifficulty score by zone (servable hexes):")
    print(summarize_by_zone(df).to_string())
    print(f"\nTop {TOP_N} hardest hexes:")
    print(extreme_hexes(df, hardest=True).to_string(index=False))
    print(f"\nTop {TOP_N} easiest hexes:")
    print(extreme_hexes(df, hardest=False).to_string(index=False))

    # A positive correlation means the busiest places are also the hardest to drive:
    # that is the core trade-off the optimizer must handle.
    corr = demand_difficulty_correlation(df)
    print(f"\nCorrelation of demand_score and difficulty_score: {corr:.2f}")
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
