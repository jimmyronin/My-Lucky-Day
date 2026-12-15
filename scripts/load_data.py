"""Load the raw Take 5 CSV into a clean, validated SQLite database.

Rules enforced:
- Only draws from START_DATE (2001-01-01) onward are loaded. Before then
  the game did not draw every night (the gap check showed 108 missing
  nights in 2000, mostly Wed/Sat/Sun). From 2001 the schedule is steady:
  nightly, then twice daily from 2021-07-26. The raw CSV keeps everything.
- Each CSV row (one day) becomes up to two draws: Midday, then Evening.
- Every draw must have exactly 5 different whole numbers between 1 and 39.
- Draws are ordered by (date, session) -- NEVER by file order or row id.
- Each draw gets a 'seq' number: 1 = oldest loaded draw, counting up.
  All backtesting uses seq, so a prediction for draw N can only
  ever see draws with seq < N (no peeking at the future).
- Missing draws are never invented. Known gaps (e.g. Christmas, and six
  full days in 2022-2024) are reported by scripts/check_gaps.py.
"""
import csv
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_FILE = ROOT / "data" / "raw" / "take5_raw.csv"
DB_FILE = ROOT / "data" / "take5.db"

MIN_NUM, MAX_NUM, PICK = 1, 39, 5
SESSION_ORDER = {"midday": 0, "evening": 1}  # midday happens first each day
START_DATE = datetime(2001, 1, 1)            # first full year of nightly draws
TWICE_DAILY_START = datetime(2021, 7, 26)    # Midday draws added on this date

SCHEMA = """
DROP TABLE IF EXISTS draws;
CREATE TABLE draws (
    seq        INTEGER PRIMARY KEY,   -- chronological order, 1 = oldest
    draw_date  TEXT NOT NULL,         -- YYYY-MM-DD
    session    TEXT NOT NULL CHECK (session IN ('midday', 'evening')),
    era        TEXT NOT NULL,         -- nightly / twice_daily
    n1 INTEGER NOT NULL, n2 INTEGER NOT NULL, n3 INTEGER NOT NULL,
    n4 INTEGER NOT NULL, n5 INTEGER NOT NULL,
    source     TEXT NOT NULL DEFAULT 'ny_open_data_dg63-4siq',
    UNIQUE (draw_date, session)
);
"""


def era_for(date):
    if date < TWICE_DAILY_START:
        return "nightly"
    return "twice_daily"


def parse_numbers(text):
    """'07 09 11 16 22' -> [7, 9, 11, 16, 22], or None if the cell is blank."""
    text = (text or "").strip()
    if not text:
        return None
    return sorted(int(part) for part in text.split())


def validate(numbers):
    """Return a problem description, or None if the draw is valid."""
    if len(numbers) != PICK:
        return f"expected {PICK} numbers, got {len(numbers)}"
    if len(set(numbers)) != PICK:
        return "duplicate number inside one draw"
    if not all(MIN_NUM <= n <= MAX_NUM for n in numbers):
        return f"number outside {MIN_NUM}-{MAX_NUM}"
    return None


def load():
    draws, problems = [], []
    skipped_early = 0

    with open(RAW_FILE, newline="") as f:
        for line_no, row in enumerate(csv.DictReader(f), start=2):
            date = datetime.strptime(row["Draw Date"], "%m/%d/%Y")
            if date < START_DATE:
                skipped_early += 1
                continue  # skip draws before START_DATE
            for session, column in (("midday", "Midday Winning Numbers"),
                                    ("evening", "Evening Winning Numbers")):
                numbers = parse_numbers(row[column])
                if numbers is None:
                    continue  # no draw for this session on this day
                problem = validate(numbers)
                if problem:
                    problems.append(f"line {line_no} {session}: {problem} -> {row[column]}")
                    continue
                draws.append((date, session, numbers))

    # Chronological order: by date, then midday before evening.
    draws.sort(key=lambda d: (d[0], SESSION_ORDER[d[1]]))

    # Catch the same date+session appearing twice in the source.
    seen, duplicates = set(), []
    for date, session, _ in draws:
        key = (date, session)
        if key in seen:
            duplicates.append(f"{date:%Y-%m-%d} {session}")
        seen.add(key)
    if duplicates:
        raise SystemExit(f"Duplicate draws found, fix before loading: {duplicates[:10]}")

    conn = sqlite3.connect(DB_FILE)
    conn.executescript(SCHEMA)
    conn.executemany(
        "INSERT INTO draws (seq, draw_date, session, era, n1, n2, n3, n4, n5) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (seq, f"{date:%Y-%m-%d}", session, era_for(date), *numbers)
            for seq, (date, session, numbers) in enumerate(draws, start=1)
        ],
    )
    conn.commit()

    print(f"Saved {DB_FILE}")
    print(f"Skipped days before {START_DATE:%Y-%m-%d}: {skipped_early}")
    print(f"Valid draws loaded: {len(draws)}")
    print(f"Rejected draws: {len(problems)}")
    for p in problems[:10]:
        print("   ", p)
    print("\nDraws per era:")
    for era, count, first, last in conn.execute(
        "SELECT era, COUNT(*), MIN(draw_date), MAX(draw_date) "
        "FROM draws GROUP BY era ORDER BY MIN(seq)"
    ):
        print(f"   {era:<12} {count:>6}   {first} -> {last}")
    print("\nFirst draw:", conn.execute("SELECT * FROM draws ORDER BY seq LIMIT 1").fetchone())
    print("Last draw: ", conn.execute("SELECT * FROM draws ORDER BY seq DESC LIMIT 1").fetchone())
    conn.close()


if __name__ == "__main__":
    load()