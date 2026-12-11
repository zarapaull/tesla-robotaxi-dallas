"""Download Census county boundaries and load the three study counties."""

from pathlib import Path

import geopandas as gpd
import requests

COUNTY_URL = "https://www2.census.gov/geo/tiger/TIGER2024/COUNTY/tl_2024_us_county.zip"
RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"
COUNTY_ZIP = RAW_DIR / "tl_2024_us_county.zip"

# Dallas, Collin and Denton counties. GEOID = state FIPS (48 = Texas) + county FIPS.
STUDY_GEOIDS = ["48113", "48085", "48121"]


def download_counties(dest=COUNTY_ZIP):
    """Download the US county zip once; skip if we already have it."""
    dest = Path(dest)
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    response = requests.get(COUNTY_URL, timeout=120)
    response.raise_for_status()  # stop loudly on a failed download
    dest.write_bytes(response.content)
    return dest


def load_study_counties():
    """Return Dallas, Collin and Denton counties as a GeoDataFrame in EPSG:4326."""
    zip_path = download_counties()
    counties = gpd.read_file(zip_path)
    study = counties[counties["GEOID"].isin(STUDY_GEOIDS)]
    # TIGER uses NAD83 (EPSG:4269); convert to WGS84 lat/lng, which H3 expects.
    return study.to_crs(epsg=4326).reset_index(drop=True)
