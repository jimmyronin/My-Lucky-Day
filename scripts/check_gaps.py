"""Find draws that are missing from a game's database.

Builds the list of every draw that SHOULD exist (using the game's
schedule from engine/games.py) and reports which ones are not in the
database. It only reports; it never changes data.

Run from the project folder:
    python -m scripts.check_gaps --game take5
    python -m scripts.check_gaps --game millionaire
"""
import argparse
import sqlite3
from collections import Counter
from datetime import date, timedelta

from engine.games import get_game


def expected_draws(game, first, last):
    day = first
    while day <= last:
        for session in game.sessions_on(day):
            yield (day, session)
        day += timedelta(days=1)


def main(game):
    conn = sqlite3.connect(game.db_file)
    rows = conn.execute("SELECT draw_date, session FROM draws").fetchall()
    conn.close()

    have = {(date.fromisoformat(d), s) for d, s in rows}
    first = min(d for d, _ in have)
    last = max(d for d, _ in have)
    missing = [x for x in expected_draws(game, first, last) if x not in have]

    print(f"{game.name}: checked {first} -> {last}")
    print(f"Draws in database: {len(have)}")
    print(f"Missing draws:     {len(missing)}\n")
    if not missing:
        return

    print("Missing by year:")
    for year, n in sorted(Counter(d.year for d, _ in missing).items()):
        print(f"   {year}: {n}")

    print("\nMissing by calendar day (top 10, spots holidays):")
    for (m, dd), n in Counter((d.month, d.day) for d, _ in missing).most_common(10):
        print(f"   {m:02d}-{dd:02d}: {n} times")

    print("\nMissing by weekday:")
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for wd, n in sorted(Counter(d.weekday() for d, _ in missing).items()):
        print(f"   {names[wd]}: {n}")

    print("\nMost recent 15 missing draws:")
    for d, s in missing[-15:]:
        print(f"   {d} {d:%a} {s}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", required=True, help="take5 or millionaire")
    main(get_game(parser.parse_args().game))