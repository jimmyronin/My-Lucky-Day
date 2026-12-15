"""Find draws that are missing from the database.

Builds the list of every draw that SHOULD exist (one per night before
2021-07-26, then midday + evening every day) and reports which ones
are not in the database. It only reports; it never changes data.
"""
import sqlite3
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

DB_FILE = Path(__file__).resolve().parent.parent / "data" / "take5.db"
TWICE_DAILY_START = date(2021, 7, 26)


def expected_draws(first, last):
    day = first
    while day <= last:
        if day >= TWICE_DAILY_START:
            yield (day, "midday")
        yield (day, "evening")
        day += timedelta(days=1)


def main():
    conn = sqlite3.connect(DB_FILE)
    rows = conn.execute("SELECT draw_date, session FROM draws").fetchall()
    conn.close()

    have = {(date.fromisoformat(d), s) for d, s in rows}
    first = min(d for d, _ in have)
    last = max(d for d, _ in have)
    missing = [x for x in expected_draws(first, last) if x not in have]

    print(f"Checked {first} -> {last}")
    print(f"Draws in database: {len(have)}")
    print(f"Missing draws:     {len(missing)}\n")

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

    print("\nMissing in the twice-daily era (full list):")
    for d, s in missing:
        if d >= TWICE_DAILY_START:
            print(f"   {d} {d:%a} {s}")


if __name__ == "__main__":
    main()