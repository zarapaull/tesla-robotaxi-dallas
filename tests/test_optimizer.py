"""Tests for the optimizer and backtest helpers. No internet: tiny synthetic hex set."""

import random

import h3
import pandas as pd

from src.backtest import grow_random, jaccard, overlap, random_overlaps
from src.optimizer import build_candidates, grow_contiguous, net_score, octant_of

CENTER = h3.latlng_to_cell(32.78, -96.80, 8)  # downtown Dallas
DISK = list(h3.grid_disk(CENTER, 4))  # 61 real, connected hexes


def test_net_score_rewards_demand_and_penalises_difficulty():
    assert net_score(80, 40, 1.0, 0.5) == 60
    assert net_score(80, 40, 1.0, 0) == 80


def test_region_stays_contiguous_and_respects_budget():
    start = [CENTER]
    candidates = {cell: i % 7 for i, cell in enumerate(DISK) if cell != CENTER}
    added = grow_contiguous(start, candidates, budget=20)
    assert len(added) == 20
    region = set(start)
    for cell in added:
        # Each new hex must touch the region as it was at that moment.
        assert region & set(h3.grid_disk(cell, 1))
        region.add(cell)


def test_never_adds_unservable_or_start_hexes():
    df = pd.DataFrame({"h3_id": DISK, "demand_score": 50.0, "difficulty_score": 10.0,
                       "servable": True})
    blocked = set(h3.grid_ring(CENTER, 1))  # the whole first ring is unservable
    df.loc[df["h3_id"].isin(blocked), "servable"] = False
    candidates = build_candidates(df)
    assert not blocked & set(candidates)
    added = grow_contiguous([CENTER], candidates, budget=10)
    assert added == []  # the start hex is walled in
    start = [CENTER] + list(h3.grid_ring(CENTER, 1))
    added = grow_contiguous(start, candidates, budget=10)
    assert not set(added) & set(start) and not set(added) & blocked


def test_picks_higher_scoring_neighbour_first():
    ring = list(h3.grid_ring(CENTER, 1))
    candidates = {cell: 1.0 for cell in ring}
    candidates[ring[3]] = 9.0
    assert grow_contiguous([CENTER], candidates, budget=1) == [ring[3]]


def test_stops_when_frontier_is_empty():
    ring = list(h3.grid_ring(CENTER, 1))
    candidates = {cell: 1.0 for cell in ring}
    assert len(grow_contiguous([CENTER], candidates, budget=50)) == 6


def test_random_baseline_reproducible_with_seed():
    candidates = {cell: 0.0 for cell in DISK if cell != CENTER}
    first = grow_random([CENTER], candidates, 15, random.Random(1))
    second = grow_random([CENTER], candidates, 15, random.Random(1))
    assert first == second
    actual = DISK[:15]
    assert random_overlaps([CENTER], candidates, actual, runs=5, seed=3) == \
        random_overlaps([CENTER], candidates, actual, runs=5, seed=3)


def test_overlap_and_jaccard_on_toy_sets():
    picked, actual = ["a", "b", "c", "d"], ["c", "d", "e", "f"]
    assert overlap(picked, actual) == 0.5
    assert jaccard(picked, actual) == 2 / 6
    assert overlap(actual, actual) == 1 and jaccard(actual, actual) == 1


def test_octant_of_compass_directions():
    assert octant_of(33.0, -96.8, 32.8, -96.8) == "N"
    assert octant_of(32.8, -96.5, 32.8, -96.8) == "E"
    assert octant_of(32.6, -96.8, 32.8, -96.8) == "S"
    assert octant_of(33.0, -96.5, 32.8, -96.8) == "NE"
