"""Put LODES jobs (by workplace) and resident workers (by home) onto the H3 grid.

Run from the project root:  python -m src.clean.lodes
"""

from pathlib import Path

import geopandas as gpd
import h3
import pandas as pd

from src.download.counties import STUDY_GEOIDS
from src.download.lodes import download_rac, download_wac, download_xwalk
from src.grid import H3_RESOLUTION

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GRID_PATH = PROJECT_ROOT / "data" / "processed" / "hex_grid.geojson"
OUTPUT_PATH = PROJECT_ROOT / "data" / "processed" / "hex_jobs.csv"


def load_block_points(xwalk_path):
    """Return one row per census block in our 3 counties: block, county, lat, lng."""
    # dtype=str keeps GEOIDs like "48113..." intact (numbers would drop leading zeros).
    xwalk = pd.read_csv(
        xwalk_path,
        dtype=str,
        usecols=["tabblk2020", "cty", "blklatdd", "blklondd"],
    )
    xwalk = xwalk[xwalk["cty"].isin(STUDY_GEOIDS)].copy()
    xwalk["lat"] = xwalk["blklatdd"].astype(float)
    xwalk["lng"] = xwalk["blklondd"].astype(float)
    return xwalk.rename(columns={"tabblk2020": "block"})[["block", "cty", "lat", "lng"]]


def load_block_counts(csv_path, block_column):
    """Return block -> total jobs (C000) from a WAC or RAC file."""
    counts = pd.read_csv(csv_path, dtype={block_column: str}, usecols=[block_column, "C000"])
    return counts.rename(columns={block_column: "block", "C000": "count"})


def assign_hex(blocks, resolution=H3_RESOLUTION):
    """Add an h3_id column: the hex containing each block's internal point.

    Point assignment is fine here because a census block is far smaller than a
    resolution-8 hex (most are a city block, ~0.01 km^2 vs ~0.8 km^2), so a block
    almost never straddles two hexes. Census TRACTS are bigger than hexes and would
    need areal interpolation (splitting by overlap area) instead.
    """
    blocks = blocks.copy()
    blocks["h3_id"] = [
        h3.latlng_to_cell(lat, lng, resolution) for lat, lng in zip(blocks["lat"], blocks["lng"])
    ]
    return blocks


def sum_per_hex(blocks, counts, column_name):
    """Sum block counts within each hex. Returns a Series named column_name."""
    # Inner merge: blocks outside our counties (or with no points) drop out.
    merged = blocks.merge(counts, on="block", how="inner")
    return merged.groupby("h3_id")["count"].sum().rename(column_name)


def build_hex_jobs(grid_ids, blocks, wac, rac):
    """Return h3_id, jobs, workers_resident for EVERY hex in grid_ids (0 if none)."""
    blocks = assign_hex(blocks)
    jobs = sum_per_hex(blocks, wac, "jobs")
    workers = sum_per_hex(blocks, rac, "workers_resident")
    table = pd.DataFrame({"h3_id": list(grid_ids)})
    # Left join onto the full grid so hexes without any blocks/jobs are kept, as 0.
    table = table.merge(jobs, on="h3_id", how="left").merge(workers, on="h3_id", how="left")
    table[["jobs", "workers_resident"]] = table[["jobs", "workers_resident"]].fillna(0).astype(int)
    return table


def main():
    wac_path, rac_path, xwalk_path = download_wac(), download_rac(), download_xwalk()
    grid = gpd.read_file(GRID_PATH)
    blocks = load_block_points(xwalk_path)
    wac = load_block_counts(wac_path, "w_geocode")
    rac = load_block_counts(rac_path, "h_geocode")

    table = build_hex_jobs(grid["h3_id"], blocks, wac, rac)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUTPUT_PATH, index=False)

    # Sanity checks: totals per county (via the block's county) and overall.
    for name, df in [("jobs", wac), ("workers_resident", rac)]:
        per_county = blocks.merge(df, on="block").groupby("cty")["count"].sum()
        print(f"{name} per county:\n{per_county.to_string()}")
    print(f"Grid totals: jobs={table['jobs'].sum():,}, workers_resident={table['workers_resident'].sum():,}")
    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
