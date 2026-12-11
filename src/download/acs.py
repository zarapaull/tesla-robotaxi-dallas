"""Download Census ACS 5-year tract data (and tract outlines) for the 3 study counties.

Needs a free Census API key in the environment variable CENSUS_API_KEY
(put it in the gitignored .env file at the project root).
Files are saved into data/raw/acs/ (gitignored) and skipped if already there.

Two vintages are used:
  * the LATEST 5-year ACS (we try 2024 first, then fall back to 2023)
  * the 2019 5-year ACS (2015-2019), used to measure population growth.

Tract boundaries change every 10 years: the 2019 ACS uses the 2010 tracts, the
2024 ACS uses the 2020 tracts. Rather than building a tract-to-tract crosswalk,
src/clean/acs.py spreads EACH vintage onto the hexes with ITS OWN tract outlines
and only then compares the two per hex.
"""

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "acs"

# Texas = state FIPS 48. Counties: Dallas 113, Collin 085, Denton 121.
STATE_FIPS = "48"
COUNTY_FIPS = ["113", "085", "121"]

# Newest first. The first one the Census API accepts is used.
LATEST_CANDIDATES = [2024, 2023]
GROWTH_BASE_YEAR = 2019

# Census variable code -> readable column name.
VARIABLES = {
    "B01003_001E": "population",
    "B19013_001E": "median_income",
    "B25044_001E": "households",
    "B25044_003E": "zero_car_owner",  # owner-occupied households with no vehicle
    "B25044_010E": "zero_car_renter",  # renter-occupied households with no vehicle
    "B01002_001E": "median_age",
}


def get_api_key():
    """Read the Census API key from the environment; stop with a clear message if absent."""
    # Explicit path: find_dotenv() can fail depending on where Python was started.
    load_dotenv(PROJECT_ROOT / ".env")
    key = os.getenv("CENSUS_API_KEY")
    if not key:
        raise RuntimeError(
            "CENSUS_API_KEY is not set. Get a free key at "
            "https://api.census.gov/data/key_signup.html and add the line "
            "CENSUS_API_KEY=your_key to the .env file in the project root."
        )
    return key


def clean_missing_codes(df):
    """Turn Census 'missing' codes into NaN.

    The Census stores 'no data' as big negative numbers such as -666666666
    (e.g. median income for a tract with no households). Left alone, they would
    wreck any average or sum, so every negative value becomes NaN.
    """
    df = df.copy()
    for column in VARIABLES.values():
        df[column] = pd.to_numeric(df[column], errors="coerce")
        df.loc[df[column] < 0, column] = np.nan
    return df


def rows_to_dataframe(rows):
    """Convert the API's list-of-lists JSON (first row = header) into a tidy DataFrame."""
    table = pd.DataFrame(rows[1:], columns=rows[0])
    table = table.rename(columns=VARIABLES)
    # GEOID = state + county + tract code, as a string so leading zeros survive.
    table["GEOID"] = table["state"] + table["county"] + table["tract"]
    table = clean_missing_codes(table)
    return table[["GEOID", *VARIABLES.values()]]


def fetch_county(year, county_fips, api_key):
    """Call the Census API for every tract in one county. Returns the raw JSON rows."""
    url = f"https://api.census.gov/data/{year}/acs/acs5"
    params = {
        "get": ",".join(VARIABLES),
        "for": "tract:*",
        "in": f"state:{STATE_FIPS} county:{county_fips}",
        "key": api_key,
    }
    response = requests.get(url, params=params, timeout=120)
    if response.status_code != 200:
        # Do not use raise_for_status(): its message contains the full URL, API key included.
        raise RuntimeError(f"Census API returned HTTP {response.status_code} for {year} county {county_fips}")
    return response.json()


def download_acs_year(year, raw_dir=RAW_DIR):
    """Return a DataFrame of tract data for all 3 counties in one ACS year (cached as JSON)."""
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    api_key = None
    frames = []
    for county in COUNTY_FIPS:
        cache = raw_dir / f"acs5_{year}_tx_{county}.json"
        if cache.exists():
            rows = json.loads(cache.read_text())
        else:
            api_key = api_key or get_api_key()
            rows = fetch_county(year, county, api_key)
            cache.write_text(json.dumps(rows))
        frames.append(rows_to_dataframe(rows))
    return pd.concat(frames, ignore_index=True)


def download_latest(raw_dir=RAW_DIR):
    """Try each candidate year, newest first. Returns (year_used, DataFrame)."""
    for year in LATEST_CANDIDATES:
        try:
            return year, download_acs_year(year, raw_dir)
        except RuntimeError as error:
            if "CENSUS_API_KEY" in str(error):
                raise  # a missing key is not a reason to try an older year
            print(f"ACS {year} not available ({error}); trying an older year.")
    raise RuntimeError(f"None of the years {LATEST_CANDIDATES} worked.")


def download_tracts(year, raw_dir=RAW_DIR):
    """Download the Texas TIGER/Line tract shapefile zip for a year; skip if cached."""
    raw_dir = Path(raw_dir)
    dest = raw_dir / f"tl_{year}_48_tract.zip"
    if dest.exists():
        return dest
    raw_dir.mkdir(parents=True, exist_ok=True)
    url = f"https://www2.census.gov/geo/tiger/TIGER{year}/TRACT/tl_{year}_48_tract.zip"
    response = requests.get(url, timeout=300)
    response.raise_for_status()
    dest.write_bytes(response.content)
    return dest
