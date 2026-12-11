"""Tests for LODES -> H3 aggregation. No internet: all tables are made in the test."""

import h3
import pandas as pd

from src.clean.lodes import assign_hex, build_hex_jobs

# Three points in Dallas. A and B are metres apart (same hex); C is far away.
A = (32.7767, -96.7970)
B = (32.7768, -96.7971)
C = (33.0198, -96.6989)  # Plano


def make_blocks():
    return pd.DataFrame(
        {
            "block": ["481130001001001", "481130001001002", "480850001001001"],
            "cty": ["48113", "48113", "48085"],
            "lat": [A[0], B[0], C[0]],
            "lng": [A[1], B[1], C[1]],
        }
    )


def make_counts(values):
    return pd.DataFrame({"block": make_blocks()["block"], "count": values})


def hex_of(point):
    return h3.latlng_to_cell(point[0], point[1], 8)


def test_sums_per_hex_are_correct():
    empty_hex = h3.latlng_to_cell(32.0, -97.0, 8)
    grid_ids = [hex_of(A), hex_of(C), empty_hex]
    table = build_hex_jobs(grid_ids, make_blocks(), make_counts([10, 5, 7]), make_counts([1, 2, 3]))
    row = table.set_index("h3_id")
    assert row.loc[hex_of(A), "jobs"] == 15  # blocks A + B share a hex
    assert row.loc[hex_of(C), "jobs"] == 7
    assert row.loc[hex_of(A), "workers_resident"] == 3
    assert row.loc[hex_of(C), "workers_resident"] == 3


def test_hexes_without_blocks_get_zero():
    empty_hex = h3.latlng_to_cell(32.0, -97.0, 8)
    table = build_hex_jobs([hex_of(A), empty_hex], make_blocks(), make_counts([10, 5, 7]), make_counts([1, 2, 3]))
    row = table.set_index("h3_id").loc[empty_hex]
    assert row["jobs"] == 0 and row["workers_resident"] == 0
    assert len(table) == 2  # every grid hex is kept


def test_geoids_keep_leading_zeros(tmp_path):
    # A GEOID starting with 0 (e.g. Alabama, FIPS 01) must survive reading as text.
    from src.clean.lodes import load_block_counts

    path = tmp_path / "wac.csv"
    path.write_text("w_geocode,C000\n010010201001000,4\n")
    counts = load_block_counts(path, "w_geocode")
    assert counts["block"].iloc[0] == "010010201001000"


def test_assign_hex_adds_resolution_8_cells():
    blocks = assign_hex(make_blocks())
    assert all(h3.get_resolution(c) == 8 for c in blocks["h3_id"])
