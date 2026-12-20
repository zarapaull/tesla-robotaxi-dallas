"""Backtest: would our optimizer have picked Tesla's Nov 25 expansion?

Run from the project root:  python -m src.backtest
"""

import random

import h3
import numpy as np
import pandas as pd

from src.optimizer import (
    ADDED_ZONE,
    BEFORE_ZONE,
    DEFAULT_DIFFICULTY_WEIGHT,
    PROCESSED,
    build_candidates,
    centroid,
    grow_contiguous,
    load_scores,
    octant_shares,
    offset_km,
)

OUTPUT_PATH = PROCESSED / "backtest_results.csv"
RANDOM_RUNS = 500
SEED = 42
DIFFICULTY_WEIGHT_SWEEP = [0, 0.25, 0.5, 0.75, 1.0, 1.5]


def overlap(picked, actual):
    """Share of the actual hexes that we picked.

    Our budget equals the number of actual hexes, so this is both precision
    and recall.
    """
    return len(set(picked) & set(actual)) / len(set(actual))


def jaccard(picked, actual):
    """Intersection over union: 1 = identical sets, 0 = nothing in common."""
    picked, actual = set(picked), set(actual)
    return len(picked & actual) / len(picked | actual)


def grow_random(start_ids, candidates, budget, rng):
    """Baseline 1: each step adds a RANDOM hex from the frontier (still contiguous)."""
    region = set(start_ids)
    frontier = {n for cell in region for n in h3.grid_disk(cell, 1)
                if n in candidates and n not in region}
    added = []
    while frontier and len(added) < budget:
        # sorted() makes the choice depend only on the seed, not on set ordering.
        pick = rng.choice(sorted(frontier))
        frontier.discard(pick)
        region.add(pick)
        added.append(pick)
        frontier |= {n for n in h3.grid_disk(pick, 1) if n in candidates and n not in region}
    return added


def grow_nearest_first(start_ids, candidates, budget, df):
    """Baseline 2: always add the frontier hex closest to the original centroid.

    A pure compactness rule with no knowledge of demand or difficulty. We reuse
    grow_contiguous by scoring each hex as minus its distance (closer = higher).
    """
    start = df[df["h3_id"].isin(set(start_ids))]
    origin = centroid(start)
    coords = df.set_index("h3_id")[["lat", "lng"]]
    closeness = {}
    for cell in candidates:
        east, north = offset_km(coords.at[cell, "lat"], coords.at[cell, "lng"], *origin)
        closeness[cell] = -((east ** 2 + north ** 2) ** 0.5)
    return grow_contiguous(start_ids, closeness, budget)


def random_overlaps(start_ids, candidates, actual, runs=RANDOM_RUNS, seed=SEED):
    """Overlap of each of `runs` random growths; one seeded generator, so reproducible."""
    rng = random.Random(seed)
    return [overlap(grow_random(start_ids, candidates, len(actual), rng), actual)
            for _ in range(runs)]


def direction_table(df, picked, actual, origin):
    """Octant shares of the actual added hexes vs ours."""
    by_id = df.set_index("h3_id")[["lat", "lng"]]
    return pd.DataFrame({
        "actual": octant_shares(by_id.loc[list(actual)], origin),
        "ours": octant_shares(by_id.loc[picked], origin),
    })


def main():
    df = load_scores()
    start_ids = list(df.loc[df["zone"] == BEFORE_ZONE, "h3_id"])
    actual = list(df.loc[df["zone"] == ADDED_ZONE, "h3_id"])
    budget = len(actual)
    origin = centroid(df[df["zone"] == BEFORE_ZONE])

    servable = set(df.loc[df["servable"], "h3_id"])
    n_unservable = sum(cell not in servable for cell in actual)
    print(f"Start: {len(start_ids)} hexes; Tesla added {budget} on Nov 25 "
          f"({n_unservable} of them unservable by our road filter, so unreachable for us).")

    rows = []
    # Our model with default weights.
    candidates = build_candidates(df)
    ours = grow_contiguous(start_ids, candidates, budget)
    rows.append(("our_model_default", DEFAULT_DIFFICULTY_WEIGHT,
                 overlap(ours, actual), jaccard(ours, actual)))

    # Baseline 1: random contiguous growth.
    randoms = random_overlaps(start_ids, candidates, actual)
    mean_random, p95_random = np.mean(randoms), np.percentile(randoms, 95)
    rows.append(("random_mean", None, mean_random, None))
    rows.append(("random_p95", None, p95_random, None))

    # Baseline 2: nearest-first.
    nearest = grow_nearest_first(start_ids, candidates, budget, df)
    rows.append(("nearest_first", None, overlap(nearest, actual), jaccard(nearest, actual)))

    # Weight sweep.
    # CAUTION: picking the best weight here and quoting its score is IN-SAMPLE
    # (we tune on the very answer we then score), so it can overfit. Read it as
    # "which trade-off best matches Tesla's choice", NOT as accuracy.
    sweep = []
    for weight in DIFFICULTY_WEIGHT_SWEEP:
        picked = grow_contiguous(start_ids, build_candidates(df, difficulty_weight=weight), budget)
        sweep.append((weight, overlap(picked, actual)))
        rows.append((f"sweep_difficulty_weight_{weight}", weight,
                     overlap(picked, actual), jaccard(picked, actual)))

    pd.DataFrame(rows, columns=["method", "difficulty_weight", "overlap", "jaccard"]
                 ).round(4).to_csv(OUTPUT_PATH, index=False)

    print(f"\nOur model (difficulty_weight {DEFAULT_DIFFICULTY_WEIGHT}): "
          f"overlap {rows[0][2]:.1%}, Jaccard {rows[0][3]:.3f}")
    print(f"Random contiguous ({RANDOM_RUNS} runs, seed {SEED}): "
          f"mean {mean_random:.1%}, 95th percentile {p95_random:.1%}")
    print(f"Nearest-first: overlap {overlap(nearest, actual):.1%}, "
          f"Jaccard {jaccard(nearest, actual):.3f}")
    ours_overlap, nearest_overlap = rows[0][2], overlap(nearest, actual)
    print("Beats random 95th percentile:", "YES" if ours_overlap > p95_random else "NO")
    print("Beats nearest-first:", "YES" if ours_overlap > nearest_overlap else "NO")

    print("\nWeight sweep (in-sample; shows which trade-off best matches Tesla, not accuracy):")
    for weight, value in sweep:
        print(f"  difficulty_weight {weight:<5} overlap {value:.1%}")

    print("\nDirection of added hexes, share by octant from the pre-expansion centroid:")
    print(direction_table(df, ours, actual, origin).round(3).to_string())
    print(f"\nWrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1e3:.1f} KB)")


if __name__ == "__main__":
    main()
