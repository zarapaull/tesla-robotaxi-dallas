"""Expansion optimizer: grow Tesla's current Dallas zone one hex at a time.

Run from the project root:  python -m src.optimizer
"""

import heapq
import math
from pathlib import Path

import h3
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROCESSED = PROJECT_ROOT / "data" / "processed"
DEMAND_PATH = PROCESSED / "hex_demand.csv"
DIFFICULTY_PATH = PROCESSED / "hex_difficulty.csv"
OUTPUT_PATH = PROCESSED / "expansion_scenarios.csv"

# H3 resolution 8 hexes around Dallas measure ~0.32 sq mi each (see src/grid.py).
SQ_MI_PER_HEX = 0.32

# The zone Tesla served before the Nov 25 expansion, and the zone added on Nov 25.
BEFORE_ZONE = "served_before_nov25"
ADDED_ZONE = "added_nov25"
CURRENT_ZONES = [BEFORE_ZONE, ADDED_ZONE]

# Why these defaults: Tesla's current zone is harder to drive than average
# (difficulty about 67 vs 49 outside it) yet very high-demand. That suggests
# Tesla weighs demand above difficulty, so demand counts fully and difficulty
# counts half. 0.5 is a STARTING ASSUMPTION, not a fitted value: the backtest
# (src/backtest.py) and the sensitivity check will test it.
DEFAULT_DEMAND_WEIGHT = 1.0
DEFAULT_DIFFICULTY_WEIGHT = 0.5

# Small / medium / large expansion budgets, in hexes (about 16 / 48 / 96 sq mi).
SCENARIOS = {"small": 50, "medium": 150, "large": 300}

OCTANTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]

# TODO: demand_score is a 0-100 index, NOT rides. Turning it into rides per day
# needs a calibration source (e.g. real trip counts from Chicago or RideAustin).
# Until we have one, we do not print any rides/day number.


def net_score(demand, difficulty, demand_weight=DEFAULT_DEMAND_WEIGHT,
              difficulty_weight=DEFAULT_DIFFICULTY_WEIGHT):
    """How attractive a hex is: reward demand, penalise difficulty."""
    return demand_weight * demand - difficulty_weight * difficulty


def load_scores():
    """One row per hex: zone, demand, difficulty, servable flag and center lat/lng."""
    demand = pd.read_csv(DEMAND_PATH)[["h3_id", "zone", "demand_score"]]
    difficulty = pd.read_csv(DIFFICULTY_PATH)[["h3_id", "servable", "difficulty_score"]]
    df = demand.merge(difficulty, on="h3_id", how="inner")
    centers = [h3.cell_to_latlng(cell) for cell in df["h3_id"]]
    df["lat"] = [lat for lat, _ in centers]
    df["lng"] = [lng for _, lng in centers]
    return df


def build_candidates(df, demand_weight=DEFAULT_DEMAND_WEIGHT,
                     difficulty_weight=DEFAULT_DIFFICULTY_WEIGHT):
    """Dict of h3_id -> net score for every servable hex (the hexes we may add)."""
    servable = df[df["servable"]]
    scores = net_score(servable["demand_score"], servable["difficulty_score"],
                       demand_weight, difficulty_weight)
    return dict(zip(servable["h3_id"], scores))


def grow_contiguous(start_ids, candidates, budget):
    """Greedily add the best-scoring neighbouring hex until the budget is used.

    start_ids: hexes already in the zone. candidates: dict h3_id -> score for
    hexes we may add (the caller leaves out unservable hexes). Returns the list
    of added hex ids, in the order they were added.

    Why contiguity: a service zone must be one connected area that riders can
    drive across, so every new hex must touch the zone that already exists.

    Limitation of greedy: it cannot "jump" over a weak hex to reach a strong
    cluster behind it. An integer program with connectivity constraints could,
    but greedy is easy to explain and fast.
    """
    region = set(start_ids)
    added = []
    heap = []  # entries are (-score, h3_id): heapq pops the smallest, so negate
    queued = set()  # hexes already pushed on the heap, so none is pushed twice

    def push_neighbours(cell):
        for neighbour in h3.grid_disk(cell, 1):
            if neighbour in candidates and neighbour not in region and neighbour not in queued:
                heapq.heappush(heap, (-candidates[neighbour], neighbour))
                queued.add(neighbour)

    for cell in start_ids:
        push_neighbours(cell)

    while heap and len(added) < budget:
        _, best = heapq.heappop(heap)
        region.add(best)
        added.append(best)
        push_neighbours(best)  # the new hex opens up new neighbours
    return added


def centroid(df):
    """Mean center lat/lng of a set of hexes (fine at city scale)."""
    return df["lat"].mean(), df["lng"].mean()


def offset_km(lat, lng, origin_lat, origin_lng):
    """(east, north) distance in km from the origin, flat-earth approximation."""
    north = (lat - origin_lat) * 111.0
    # One degree of longitude is shorter the further we are from the equator.
    east = (lng - origin_lng) * 111.0 * math.cos(math.radians(origin_lat))
    return east, north


def octant_of(lat, lng, origin_lat, origin_lng):
    """Compass octant (N, NE, ...) of a point as seen from the origin."""
    east, north = offset_km(lat, lng, origin_lat, origin_lng)
    bearing = math.degrees(math.atan2(east, north)) % 360  # 0 = north, clockwise
    return OCTANTS[int((bearing + 22.5) // 45) % 8]


def octant_shares(hexes, origin):
    """Share of the given hexes (a DataFrame with lat/lng) in each octant."""
    labels = [octant_of(lat, lng, *origin) for lat, lng in zip(hexes["lat"], hexes["lng"])]
    return pd.Series(labels).value_counts(normalize=True).reindex(OCTANTS, fill_value=0.0)


def run_scenario(df, name, budget):
    """Grow from the current zone and return the added hexes as a table."""
    current = df[df["zone"].isin(CURRENT_ZONES)]
    candidates = build_candidates(df)
    added_ids = grow_contiguous(current["h3_id"], candidates, budget)

    origin = centroid(current)
    table = df.set_index("h3_id").loc[added_ids].reset_index()
    table["scenario"] = name
    table["order_added"] = range(1, len(table) + 1)
    table["net_score"] = [candidates[cell] for cell in added_ids]
    table["octant"] = [octant_of(lat, lng, *origin) for lat, lng in zip(table["lat"], table["lng"])]
    return table


def print_scenario(name, table, origin):
    n = len(table)
    print(f"\n{name.upper()} scenario: {n} hexes, {n * SQ_MI_PER_HEX:.1f} sq mi")
    print(f"  mean demand {table['demand_score'].mean():.1f}, "
          f"mean difficulty {table['difficulty_score'].mean():.1f}")
    lat, lng = centroid(table)
    print(f"  added-area centroid: {lat:.4f}, {lng:.4f}  "
          f"(current zone centroid: {origin[0]:.4f}, {origin[1]:.4f})")
    shares = octant_shares(table, origin)
    print("  direction of added hexes: "
          + ", ".join(f"{o} {s:.0%}" for o, s in shares.items()))


def main():
    df = load_scores()
    current = df[df["zone"].isin(CURRENT_ZONES)]
    origin = centroid(current)
    print(f"Current zone: {len(current)} hexes, {len(current) * SQ_MI_PER_HEX:.0f} sq mi")

    tables = []
    for name, budget in SCENARIOS.items():
        table = run_scenario(df, name, budget)
        print_scenario(name, table, origin)
        tables.append(table)

    columns = ["h3_id", "scenario", "order_added", "demand_score",
               "difficulty_score", "net_score", "octant"]
    output = pd.concat(tables)[columns].round(3)
    output.to_csv(OUTPUT_PATH, index=False)
    print(f"\nWrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
