"""Manually entered draws -- for results the official file has not posted yet.

Rules:
- Same checks as official data: correct count of different numbers in
  range, bonus ball in range, a real session for that day, not in the
  future, not before the game's start date.
- Stored in their own table (manual_draws), so reloading official data
  never deletes them, and always labeled source = 'manual'.
- Official data wins: once the official file has a draw for the same
  date + session, load_data uses the official one and warns if your
  manual numbers were different.
- Only manual draws can be deleted (to fix a typo).

Run from the project folder (the web app's "add draw" page does the same):
    python -m scripts.manual_draws --game take5 --date 2026-12-15 --session midday --numbers 3 8 15 22 39
    python -m scripts.manual_draws --game millionaire --date 2026-12-15 --session evening --numbers 4 9 18 33 51 --bonus 2
    python -m scripts.manual_draws --game take5 --list
    python -m scripts.manual_draws --game take5 --delete 3
"""
import argparse
import sqlite3
from datetime import date, datetime

from engine.games import get_game

MANUAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS manual_draws (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    draw_date  TEXT NOT NULL,      -- YYYY-MM-DD
    session    TEXT NOT NULL,
    n1 INTEGER NOT NULL, n2 INTEGER NOT NULL, n3 INTEGER NOT NULL,
    n4 INTEGER NOT NULL, n5 INTEGER NOT NULL,
    bonus      INTEGER,
    entered_at TEXT NOT NULL,
    UNIQUE (draw_date, session)
);
"""


def _connect(game):
    game.db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(game.db_file)
    conn.executescript(MANUAL_SCHEMA)
    return conn


def list_manual(game):
    conn = _connect(game)
    rows = conn.execute(
        "SELECT id, draw_date, session, n1, n2, n3, n4, n5, bonus, entered_at "
        "FROM manual_draws ORDER BY draw_date, session"
    ).fetchall()
    conn.close()
    return [{"id": r[0], "draw_date": r[1], "session": r[2], "numbers": tuple(r[3:8]),
             "bonus": r[8], "entered_at": r[9]} for r in rows]


def check(game, day, session, numbers, bonus):
    """Return a list of problems (empty list = valid)."""
    problems = []
    if day > date.today():
        problems.append("that date is in the future")
    if day < game.start_date:
        problems.append(f"the app only uses draws from {game.start_date} on")
    if session not in game.sessions_on(day):
        problems.append(f"{game.name} has no {session} draw on {day}")
    if len(numbers) != game.pick:
        problems.append(f"enter exactly {game.pick} numbers (got {len(numbers)})")
    elif len(set(numbers)) != game.pick:
        problems.append("a number is repeated")
    if any(not 1 <= n <= game.pool for n in numbers):
        problems.append(f"every number must be 1-{game.pool}")
    if game.bonus_pool:
        if bonus is None:
            problems.append(f"enter the {game.bonus_name}")
        elif not 1 <= bonus <= game.bonus_pool:
            problems.append(f"{game.bonus_name} must be 1-{game.bonus_pool}")
    elif bonus is not None:
        problems.append(f"{game.name} has no bonus ball")
    return problems


def add_manual(game, day, session, numbers, bonus=None):
    """Validate and save. Returns a list of problems (empty = saved)."""
    numbers = sorted(numbers)
    problems = check(game, day, session, numbers, bonus)
    conn = _connect(game)
    try:
        official = conn.execute(
            "SELECT 1 FROM draws WHERE draw_date = ? AND session = ? AND source != 'manual'",
            (day.isoformat(), session),
        ).fetchone()
    except sqlite3.OperationalError:  # draws table not built yet
        official = None
    if official:
        problems.append(f"{day} {session} is already in the official data")
    if conn.execute("SELECT 1 FROM manual_draws WHERE draw_date = ? AND session = ?",
                    (day.isoformat(), session)).fetchone():
        problems.append(f"you already entered {day} {session} -- delete it first to change it")
    if not problems:
        conn.execute(
            "INSERT INTO manual_draws (draw_date, session, n1, n2, n3, n4, n5, bonus, entered_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (day.isoformat(), session, *numbers, bonus, datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
    conn.close()
    return problems


def delete_manual(game, draw_id):
    conn = _connect(game)
    deleted = conn.execute("DELETE FROM manual_draws WHERE id = ?", (draw_id,)).rowcount
    conn.commit()
    conn.close()
    return deleted == 1


def main():
    parser = argparse.ArgumentParser(description="Add, list or delete manually entered draws")
    parser.add_argument("--game", required=True, help="take5 or millionaire")
    parser.add_argument("--date", help="YYYY-MM-DD")
    parser.add_argument("--session", choices=["midday", "evening"])
    parser.add_argument("--numbers", type=int, nargs="+")
    parser.add_argument("--bonus", type=int)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--delete", type=int, metavar="ID")
    args = parser.parse_args()
    game = get_game(args.game)

    if args.delete:
        print("Deleted." if delete_manual(game, args.delete) else "No manual draw with that id.")
    elif args.list:
        for m in list_manual(game):
            bonus = f"  {game.bonus_name} {m['bonus']}" if game.bonus_pool else ""
            print(f"#{m['id']}  {m['draw_date']} {m['session']:<8} {' '.join(map(str, m['numbers']))}{bonus}")
        return
    else:
        if not (args.date and args.session and args.numbers):
            raise SystemExit("To add a draw give --date, --session and --numbers (and --bonus if needed).")
        problems = add_manual(game, date.fromisoformat(args.date), args.session, args.numbers, args.bonus)
        if problems:
            raise SystemExit("Not saved: " + "; ".join(problems))
        print("Saved as a manual draw.")

    from scripts.load_data import load
    print("Rebuilding the database...\n")
    load(game)


if __name__ == "__main__":
    main()