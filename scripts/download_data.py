"""Download the official NY Take 5 history from NY Open Data.

Saves the raw CSV exactly as published, so we always keep an
untouched copy of the source before any cleaning happens.
"""
from datetime import datetime
from pathlib import Path

import requests

SOURCE_URL = "https://data.ny.gov/api/views/dg63-4siq/rows.csv?accessType=DOWNLOAD"
RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
RAW_FILE = RAW_DIR / "take5_raw.csv"


def download():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    print("Downloading Take 5 history from NY Open Data...")
    response = requests.get(SOURCE_URL, timeout=60)
    response.raise_for_status()  # stop with a clear error if the download failed
    RAW_FILE.write_bytes(response.content)

    lines = response.text.strip().splitlines()
    print(f"Saved {RAW_FILE}")
    print(f"Rows (days) downloaded: {len(lines) - 1}")
    print(f"Header: {lines[0]}")
    print(f"Newest row: {lines[1]}")
    print(f"Oldest row: {lines[-1]}")
    print(f"Downloaded at: {datetime.now():%Y-%m-%d %H:%M}")


if __name__ == "__main__":
    download()