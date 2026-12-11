"""Download LEHD LODES job data for Texas (jobs by workplace, workers by home).

LODES = LEHD Origin-Destination Employment Statistics, from the US Census.
Files are saved into data/raw/lodes/ (gitignored) and skipped if already there.
"""

from pathlib import Path

import requests

# Latest year chosen by reading the directory listing at
# https://lehd.ces.census.gov/data/lodes/LODES8/tx/wac/ (and .../rac/) on 2026-12-11:
# 2024 was the newest year present in BOTH folders. Change this if a newer one appears.
LODES_YEAR = 2024

BASE_URL = "https://lehd.ces.census.gov/data/lodes/LODES8/tx"
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "lodes"

# S000 = all workers (no age/earnings split), JT00 = all jobs (not just primary jobs).
WAC_FILE = f"tx_wac_S000_JT00_{LODES_YEAR}.csv.gz"  # jobs by WORKPLACE block
RAC_FILE = f"tx_rac_S000_JT00_{LODES_YEAR}.csv.gz"  # workers by HOME block
XWALK_FILE = "tx_xwalk.csv.gz"  # block -> county, lat/lon, etc.


def download_file(url, dest):
    """Download url to dest once; skip if we already have it."""
    dest = Path(dest)
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    response = requests.get(url, timeout=300)
    response.raise_for_status()  # stop loudly on a failed download
    dest.write_bytes(response.content)
    return dest


def download_wac(dest_dir=RAW_DIR):
    return download_file(f"{BASE_URL}/wac/{WAC_FILE}", Path(dest_dir) / WAC_FILE)


def download_rac(dest_dir=RAW_DIR):
    return download_file(f"{BASE_URL}/rac/{RAC_FILE}", Path(dest_dir) / RAC_FILE)


def download_xwalk(dest_dir=RAW_DIR):
    return download_file(f"{BASE_URL}/{XWALK_FILE}", Path(dest_dir) / XWALK_FILE)
