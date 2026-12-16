"""Rules and official data sources for every game the app supports.

Everything that differs between games lives here, so the loader,
gap checker, methods and backtester never hard-code a game's rules.
To add a game later: add one Game(...) entry to GAMES.
"""
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Game:
    key: str                  # short id used in commands and file names
    name: str
    pool: int                 # main numbers are drawn from 1..pool
    pick: int                 # how many main numbers are drawn
    bonus_pool: int | None    # bonus ball drawn from 1..bonus_pool (None = no bonus)
    bonus_name: str | None
    dataset_id: str           # NY Open Data dataset id
    date_column: str
    columns: dict             # session -> (numbers column, bonus column or None)
    start_date: date          # first draw we analyze
    midday_start: date | None  # date Midday draws began (None = never)
    default_test: int         # draws the backtester tests by default
    min_history: int          # draws that must exist before the test period

    @property
    def csv_url(self):
        # NY Open Data (Socrata) export endpoint. The older
        # /api/views/<id>/rows.csv address started returning 410 Gone in Dec 2026.
        return f"https://data.ny.gov/api/v3/views/{self.dataset_id}/export.csv"

    @property
    def raw_file(self):
        return ROOT / "data" / "raw" / f"{self.key}_raw.csv"

    @property
    def db_file(self):
        return ROOT / "data" / f"{self.key}.db"

    def sessions_on(self, day):
        """Draw sessions that should happen on a given day, in order."""
        sessions = []
        if "midday" in self.columns and self.midday_start and day >= self.midday_start:
            sessions.append("midday")
        if "evening" in self.columns:
            sessions.append("evening")
        return sessions

    def era_for(self, day):
        if self.midday_start and day >= self.midday_start:
            return "twice_daily"
        return "nightly"


GAMES = {
    "take5": Game(
        key="take5",
        name="NY Take 5",
        pool=39, pick=5,
        bonus_pool=None, bonus_name=None,
        dataset_id="dg63-4siq",
        date_column="Draw Date",
        columns={
            "midday": ("Midday Winning Numbers", None),
            "evening": ("Evening Winning Numbers", None),
        },
        start_date=date(2001, 1, 1),     # first full year of nightly draws
        midday_start=date(2021, 7, 26),
        default_test=2000,
        min_history=500,
    ),
    "millionaire": Game(
        key="millionaire",
        name="Millionaire for Life",
        pool=58, pick=5,
        bonus_pool=5, bonus_name="Millionaire Ball",
        dataset_id="a4w9-a3tp",
        date_column="draw_date",
        columns={"evening": ("winning_numbers", "mill_ball")},
        start_date=date(2026, 2, 22),    # first ever draw
        midday_start=None,
        default_test=150,                # young game: small test, weak evidence
        min_history=100,
    ),
}


def get_game(key):
    if key not in GAMES:
        raise SystemExit(f"Unknown game '{key}'. Choose from: {', '.join(GAMES)}")
    return GAMES[key]