"""Walk-forward backtester for Take 5.

For every draw in the test period, each method is given ONLY the draws
before it, makes its pick, and is scored by how many numbers it hit.
Results are compared with what pure chance gives for the same budget.

Run from the project folder:
    python -m engine.backtest                 # 5 picks, last 2000 draws
    python -m engine.backtest --k 3 --test 4000
"""
import argparse
import random
import sqlite3
from dataclasses import dataclass
from math import comb, sqrt
from pathlib import Path
from statistics import NormalDist

from engine.methods import METHODS

DB_FILE = Path(__file__).resolve().parent.parent / "data" / "take5.db"
POOL, WINNERS = 39, 5  # Take 5: 5 winning numbers drawn from 1-39


@dataclass(frozen=True)
class Draw:
    seq: int
    draw_date: str
    session: str
    numbers: tuple


def load_draws():
    conn = sqlite3.connect(DB_FILE)
    rows = conn.execute(
        "SELECT seq, draw_date, session, n1, n2, n3, n4, n5 FROM draws ORDER BY seq"
    ).fetchall()
    conn.close()
    return [Draw(r[0], r[1], r[2], tuple(r[3:])) for r in rows]


# ---------- what pure chance gives (exact math, no simulation) ----------

def chance_of_hits(h, k):
    """Probability that k random picks contain exactly h of the 5 winners."""
    return comb(WINNERS, h) * comb(POOL - WINNERS, k - h) / comb(POOL, k)


def chance_mean_and_sd(k):
    mean = k * WINNERS / POOL
    var = k * (WINNERS / POOL) * ((POOL - WINNERS) / POOL) * ((POOL - k) / (POOL - 1))
    return mean, sqrt(var)


# ---------- the walk-forward loop ----------

def check_pick(pick, k, name):
    if len(pick) != k or len(set(pick)) != k or not all(1 <= n <= POOL for n in pick):
        raise ValueError(f"{name} returned an invalid pick: {pick}")


def run_method(name, method, draws, k, test_size, seed):
    rng = random.Random(seed)
    start = len(draws) - test_size
    hits = []
    for i in range(start, len(draws)):
        target = draws[i]
        history = draws[:i]  # ONLY the past
        assert history[-1].seq < target.seq, "look-ahead leak!"
        pick = method(history, k, rng)
        check_pick(pick, k, name)
        hits.append(len(set(pick) & set(target.numbers)))
    return hits


def main():
    parser = argparse.ArgumentParser(description="Walk-forward backtest vs random chance")
    parser.add_argument("--k", type=int, default=5, help="numbers picked per draw (1-10)")
    parser.add_argument("--test", type=int, default=2000, help="how many recent draws to test")
    parser.add_argument("--seed", type=int, default=42, help="random seed (repeatable results)")
    args = parser.parse_args()

    draws = load_draws()
    if args.test >= len(draws) - 500:
        raise SystemExit("Test period too long: leave at least 500 draws of history before it.")

    k, n = args.k, args.test
    mean, sd = chance_mean_and_sd(k)
    test_draws = draws[-n:]

    # Testing several methods at once makes a lucky result more likely,
    # so the bar for "real edge" rises with the number of methods
    # (Bonferroni correction, one-sided, 5% overall).
    tested = [m for m in METHODS if m != "random"]
    z_bar = NormalDist().inv_cdf(1 - 0.05 / max(len(tested), 1))

    print(f"Walk-forward backtest: picking {k} numbers per draw")
    print(f"Test period: {n} draws, {test_draws[0].draw_date} {test_draws[0].session}"
          f" -> {test_draws[-1].draw_date} {test_draws[-1].session}")
    print(f"Pure chance: {mean:.3f} hits per draw on average")
    print(f"To count as a real edge, a method needs z > {z_bar:.2f}\n")

    max_h = min(k, WINNERS)
    header = "".join(f"{h:>7}" for h in range(max_h + 1))
    print(f"{'method':<12}{'avg hits':>9}{'z':>7}   share of draws with h hits:{header}")
    expected = "".join(f"{chance_of_hits(h, k):>7.1%}" for h in range(max_h + 1))
    print(f"{'(chance)':<12}{mean:>9.3f}{'':>7}   {'':<27}{expected}")

    for name, method in METHODS.items():
        hits = run_method(name, method, draws, k, n, args.seed)
        avg = sum(hits) / n
        z = (avg - mean) / (sd / sqrt(n))
        dist = "".join(f"{hits.count(h) / n:>7.1%}" for h in range(max_h + 1))
        if name == "random":
            note = "  <- baseline"
        elif z > z_bar:
            note = "  <- beats chance? re-test on a NEW period before believing it"
        else:
            note = ""
        print(f"{name:<12}{avg:>9.3f}{z:>7.2f}   {'':<27}{dist}{note}")

    print("\nz = how many 'luck-sized steps' above chance. Between -2 and 2 is normal luck.")


if __name__ == "__main__":
    main()