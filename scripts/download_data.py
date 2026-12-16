"""Download a game's official draw history from NY Open Data.

Saves the raw CSV exactly as published, so we always keep an
untouched copy of the source before any cleaning happens.

Run from the project folder:
    python -m scripts.download_data --game take5
    python -m scripts.download_data --game millionaire
"""
import argparse
from datetime import datetime

import requests

from engine.games import get_game


def download(game):
    game.raw_file.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {game.name} history from NY Open Data ({game.dataset_id})...")
    response = requests.get(game.csv_url, timeout=60)
    response.raise_for_status()  # stop with a clear error if the download failed
    game.raw_file.write_bytes(response.content)

    lines = response.text.strip().splitlines()
    print(f"Saved {game.raw_file}")
    print(f"Rows (days) downloaded: {len(lines) - 1}")
    print(f"Header: {lines[0]}")
    print(f"Downloaded at: {datetime.now():%Y-%m-%d %H:%M}")
    print("(File order is not date order -- the loader sorts by date.)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", required=True, help="take5 or millionaire")
    download(get_game(parser.parse_args().game))