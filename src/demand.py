"""Weighted demand index: one 0-100 score per hex from public proxies.

Run from the project root:  python -m src.demand
"""

from pathlib import Path

import geopandas as gpd
import h3
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROCESSED = PROJECT_ROOT / "data" / "processed"
GRID_PATH = PROCESSED / "hex_grid.geojson"
JOBS_PATH = PROCESSED / "hex_jobs.csv"
ACS_PATH = PROCESSED / "hex_acs.csv"
OUTPUT_PATH = PROCESSED / "hex_demand.csv"

# Each feature gets a weight; the weights are our judgement, not fitted to data.
DEMAND_WEIGHTS = {
    "pop_density_per_sqmi": 0.30,  # residents start trips where they live
    "jobs": 0.30,  # commutes, lunches, meetings end where people work (hexes are near-equal area, so jobs per hex is a density)
    "pop_growth_abs": 0.15,  # Tesla is choosing for the next years, so growing areas matter
    "zero_car_share": 0.15,  # households without a car rely on rides
    "median_income": 0.10,  # riders need to afford it
}
assert abs(sum(DEMAND_WEIGHTS.values()) - 1) < 1e-9, "weights must sum to 1"

# Short column names for the percentile of each feature.
PERCENTILE_COLUMNS = {
    "pop_density_per_sqmi": "p_density",
    "jobs": "p_jobs",
    "pop_growth_abs": "p_growth",
    "zero_car_share": "p_zero_car",
    "median_income": "p_income",
}

TOP_N = 500


def percentile_score(series):
    """Rank each value as a percentile between 0 and 1 (1 = highest in the series).

    Why percentiles and not min-max: our data is very skewed (one hex has 47k
    jobs), so min-max would squash almost every hex near 0. Percentiles also
    put features with different units (people, dollars, shares) on one scale.
    Tied values get the average of their ranks.
    """
    return series.rank(pct=True, method="average")


def load_inputs():
    """Join the grid labels, jobs and ACS tables into one row per hex."""
    grid = gpd.read_file(GRID_PATH)
    jobs = pd.read_csv(JOBS_PATH)
    acs = pd.read_csv(ACS_PATH)
    df = pd.DataFrame(grid[["h3_id", "zone"]])
    # Left joins keep every hex even if a source table misses it.
    df = df.merge(jobs[["h3_id", "jobs"]], on="h3_id", how="left")
    df = df.merge(
        acs[["h3_id", "pop_latest", "pop_growth_abs", "pop_density_per_sqmi",
             "zero_car_share", "median_income"]],
        on="h3_id",
        how="left",
    )
    df["jobs"] = df["jobs"].fillna(0)  # no LODES jobs recorded = zero jobs
    return df


def compute_demand(df):
    """Add percentile columns, demand_score (0-100) and demand_rank (1 = highest)."""
    df = df.copy()
    for feature, column in PERCENTILE_COLUMNS.items():
        # Missing values (e.g. no income reported) rank as 0 = lowest, as agreed.
        df[column] = percentile_score(df[feature]).fillna(0)

    weighted = sum(DEMAND_WEIGHTS[f] * df[c] for f, c in PERCENTILE_COLUMNS.items())
    df["demand_score"] = 100 * weighted

    # Empty land (lakes, airport fields, farmland) can still get a high percentile
    # on e.g. income by accident, so we force the score to 0 where nobody lives or works.
    empty = (df["pop_latest"].fillna(0) == 0) & (df["jobs"] == 0)
    df.loc[empty, "demand_score"] = 0.0

    # method="min": tied hexes share the better rank; 1 = highest demand.
    df["demand_rank"] = df["demand_score"].rank(ascending=False, method="min").astype(int)
    return df


def compare_zones(df):
    """Return mean demand_score by zone.

    This is only a sanity check, NOT validation: Tesla did not choose its zone
    with our formula, so agreement (or not) says little about whether our index
    is right.
    """
    return df.groupby("zone")["demand_score"].mean()


def summarize_by_zone(df):
    """Count, mean and median demand_score per zone."""
    return df.groupby("zone")["demand_score"].agg(["count", "mean", "median"]).round(1)


def top_hexes(df, n=15):
    """Top-n hexes with their center lat/lng and component percentiles."""
    top = df.nsmallest(n, "demand_rank").copy()
    centers = [h3.cell_to_latlng(cell) for cell in top["h3_id"]]
    top["lat"] = [round(lat, 4) for lat, _ in centers]
    top["lng"] = [round(lng, 4) for _, lng in centers]
    columns = ["demand_rank", "h3_id", "zone", "lat", "lng", "demand_score"]
    columns += list(PERCENTILE_COLUMNS.values())
    return top[columns].round(2)


def served_share_of_top(df, n=TOP_N):
    """Share of the top-n hexes already inside Tesla's service area."""
    top = df.nsmallest(n, "demand_rank")
    return top["zone"].isin(["served_before_nov25", "added_nov25"]).mean()


def main():
    df = compute_demand(load_inputs())
    output = df[["h3_id", "zone"] + list(PERCENTILE_COLUMNS.values())
                + ["demand_score", "demand_rank"]].round(4)
    output.to_csv(OUTPUT_PATH, index=False)

    print("Demand score by zone:")
    print(summarize_by_zone(df).to_string())
    print("\nTop 15 hexes:")
    print(top_hexes(df).to_string(index=False))
    print(f"\nShare of top {TOP_N} hexes already served: {served_share_of_top(df):.1%}")
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
