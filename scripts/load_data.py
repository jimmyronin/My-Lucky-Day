"""Load a game's raw CSV into a clean, validated SQLite database.

Rules enforced (rules for each game come from engine/games.py):
- Only draws from the game's start_date onward are loaded. For Take 5
  that is 2001-01-01: before then the game did not draw every night.
- Each CSV row (one day) becomes one draw per session (Midday, Evening).
- Every draw must have exactly `pick` different whole numbers in 1..pool,
  and a bonus ball in 1..bonus_pool if the game has one.
- Draws are ordered by (date, session) -- NEVER by file order or row id.
- Each draw gets a 'seq' number: 1 = oldest loaded draw, counting up.
  All backtesting uses seq, so a prediction for draw N can only
  ever see draws with seq < N (no peeking at the future).
- Missing draws are never invented; scripts/check_gaps.py reports them.
- Manually entered draws (scripts/manual_draws.py) fill in results the
  official file has not posted yet. They are labeled source = 'manual'.
  Official data always wins; a warning is printed if they disagree.

Run from the project folder:
    python -m scripts.load_data --game take5
    python -m scripts.load_data --game millionaire
"""
import argparse
import csv
import sqlite3
from datetime import datetime

from engine.games import get_game
from scripts.manual_draws import list_manual

SESSION_ORDER = {"midday": 0, "evening": 1}  # midday happens first each day

SCHEMA = """
DROP TABLE IF EXISTS draws;
CREATE TABLE draws (
    seq        INTEGER PRIMARY KEY,   -- chronological order, 1 = oldest
    draw_date  TEXT NOT NULL,         -- YYYY-MM-DD
    session    TEXT NOT NULL CHECK (session IN ('midday', 'evening')),
    era        TEXT NOT NULL,         -- nightly / twice_daily
    n1 INTEGER NOT NULL, n2 INTEGER NOT NULL, n3 INTEGER NOT NULL,
    n4 INTEGER NOT NULL, n5 INTEGER NOT NULL,
    bonus      INTEGER,               -- bonus ball, NULL if the game has none
    source     TEXT NOT NULL,
    UNIQUE (draw_date, session)
);
"""


def parse_numbers(text):
    """'07 09 11 16 22' -> [7, 9, 11, 16, 22], or None if the cell is blank."""
    text = (text or "").strip()
    if not text:
        return None
    return sorted(int(part) for part in text.split())


def validate(game, numbers, bonus):
    """Return a problem description, or None if the draw is valid."""
    if len(numbers) != game.pick:
        return f"expected {game.pick} numbers, got {len(numbers)}"
    if len(set(numbers)) != game.pick:
        return "duplicate number inside one draw"
    if not all(1 <= n <= game.pool for n in numbers):
        return f"number outside 1-{game.pool}"
    if game.bonus_pool:
        if bonus is None:
            return f"missing {game.bonus_name}"
        if not 1 <= bonus <= game.bonus_pool:
            return f"{game.bonus_name} outside 1-{game.bonus_pool}"
    return None


def load(game):
    draws, problems = [], []
    skipped_early = 0

    with open(game.raw_file, newline="") as f:
        for line_no, row in enumerate(csv.DictReader(f), start=2):
            day = datetime.strptime(row[game.date_column], "%m/%d/%Y").date()
            if day < game.start_date:
                skipped_early += 1
                continue
            for session, (num_col, bonus_col) in game.columns.items():
                numbers = parse_numbers(row[num_col])
                if numbers is None:
                    continue  # no draw for this session on this day
                bonus_text = (row[bonus_col] or "").strip() if bonus_col else ""
                bonus = int(bonus_text) if bonus_text else None
                problem = validate(game, numbers, bonus)
                if problem:
                    problems.append(f"line {line_no} {session}: {problem} -> {row[num_col]}")
                    continue
                draws.append((day, session, numbers, bonus, f"ny_open_data_{game.dataset_id}"))

    # Manual draws fill gaps only; official data wins.
    official = {(d[0], d[1]): d for d in draws}
    manual_used, conflicts = 0, []
    for m in list_manual(game):
        day = datetime.strptime(m["draw_date"], "%Y-%m-%d").date()
        key = (day, m["session"])
        if key in official:
            o = official[key]
            if tuple(o[2]) != m["numbers"] or (game.bonus_pool and o[3] != m["bonus"]):
                conflicts.append(f"{day} {m['session']}: you entered {m['numbers']}, official is {tuple(o[2])}")
            continue
        draws.append((day, m["session"], list(m["numbers"]), m["bonus"], "manual"))
        manual_used += 1

    # Chronological order: by date, then midday before evening.
    draws.sort(key=lambda d: (d[0], SESSION_ORDER[d[1]]))

    # Catch the same date+session appearing twice in the source.
    seen, duplicates = set(), []
    for day, session, _, _, _ in draws:
        if (day, session) in seen:
            duplicates.append(f"{day} {session}")
        seen.add((day, session))
    if duplicates:
        raise SystemExit(f"Duplicate draws found, fix before loading: {duplicates[:10]}")

    conn = sqlite3.connect(game.db_file)
    conn.executescript(SCHEMA)
    conn.executemany(
        "INSERT INTO draws (seq, draw_date, session, era, n1, n2, n3, n4, n5, bonus, source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (seq, day.isoformat(), session, game.era_for(day), *numbers, bonus, source)
            for seq, (day, session, numbers, bonus, source) in enumerate(draws, start=1)
        ],
    )
    conn.commit()

    print(f"{game.name}: saved {game.db_file}")
    print(f"Skipped days before {game.start_date}: {skipped_early}")
    print(f"Valid draws loaded: {len(draws)}")
    print(f"Rejected draws: {len(problems)}")
    for p in problems[:10]:
        print("   ", p)
    print(f"Manual draws used: {manual_used}")
    for c in conflicts:
        print(f"   WARNING -- manual entry differs from official data (official kept): {c}")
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
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", required=True, help="take5 or millionaire")
    load(get_game(parser.parse_args().game))