"""Walk-forward backtester.

For every draw in the test period, each method is given ONLY the draws
before it, makes its pick, and is scored by how many numbers it hit.
Results are compared with what pure chance gives for the same budget.
Games with a bonus ball also get a separate bonus-ball test.

Run from the project folder:
    python -m engine.backtest --game take5
    python -m engine.backtest --game millionaire
    python -m engine.backtest --game take5 --k 3 --test 4000
"""
import argparse
import random
import sqlite3
from dataclasses import dataclass
from math import comb, sqrt
from statistics import NormalDist

from engine.games import get_game
from engine.methods import BONUS_METHODS, METHODS


@dataclass(frozen=True)
class Draw:
    seq: int
    draw_date: str
    session: str
    numbers: tuple
    bonus: int | None


def load_draws(game):
    conn = sqlite3.connect(game.db_file)
    rows = conn.execute(
        "SELECT seq, draw_date, session, n1, n2, n3, n4, n5, bonus FROM draws ORDER BY seq"
    ).fetchall()
    conn.close()
    return [Draw(r[0], r[1], r[2], tuple(r[3:8]), r[8]) for r in rows]


# ---------- what pure chance gives (exact math, no simulation) ----------

def chance_of_hits(game, h, k):
    """Probability that k random picks contain exactly h of the winners."""
    w, p = game.pick, game.pool
    return comb(w, h) * comb(p - w, k - h) / comb(p, k)


def chance_mean_and_sd(game, k):
    w, p = game.pick, game.pool
    mean = k * w / p
    var = k * (w / p) * ((p - w) / p) * ((p - k) / (p - 1))
    return mean, sqrt(var)


def edge_bar(n_methods):
    """Testing several methods makes a lucky result more likely, so the
    bar rises with the number of methods (Bonferroni, one-sided, 5%)."""
    return NormalDist().inv_cdf(1 - 0.05 / max(n_methods, 1))


def verdict(name, z, bar):
    if name == "random":
        return "  <- baseline"
    if z > bar:
        return "  <- beats chance? re-test on a NEW period before believing it"
    return ""


# ---------- the walk-forward loop ----------

def walk_forward(draws, test_size, rng_seed, predict_and_score):
    rng = random.Random(rng_seed)
    results = []
    for i in range(len(draws) - test_size, len(draws)):
        target = draws[i]
        history = draws[:i]  # ONLY the past
        assert history[-1].seq < target.seq, "look-ahead leak!"
        results.append(predict_and_score(history, target, rng))
    return results


def test_main_numbers(game, draws, k, n, seed):
    mean, sd = chance_mean_and_sd(game, k)
    bar = edge_bar(len(METHODS) - 1)
    max_h = min(k, game.pick)

    print(f"--- Main numbers: picking {k} of 1-{game.pool} per draw ---")
    print(f"Pure chance: {mean:.3f} hits per draw. Real edge needs z > {bar:.2f}\n")
    header = "".join(f"{h:>7}" for h in range(max_h + 1))
    print(f"{'method':<12}{'avg hits':>9}{'z':>7}   share of draws with h hits:{header}")
    expected = "".join(f"{chance_of_hits(game, h, k):>7.1%}" for h in range(max_h + 1))
    print(f"{'(chance)':<12}{mean:>9.3f}{'':>7}   {'':<27}{expected}")

    for name, method in METHODS.items():
        def predict_and_score(history, target, rng):
            pick = method(history, k, rng, game.pool)
            if len(pick) != k or len(set(pick)) != k or not all(1 <= x <= game.pool for x in pick):
                raise ValueError(f"{name} returned an invalid pick: {pick}")
            return len(set(pick) & set(target.numbers))

        hits = walk_forward(draws, n, seed, predict_and_score)
        avg = sum(hits) / n
        z = (avg - mean) / (sd / sqrt(n))
        dist = "".join(f"{hits.count(h) / n:>7.1%}" for h in range(max_h + 1))
        print(f"{name:<12}{avg:>9.3f}{z:>7.2f}   {'':<27}{dist}{verdict(name, z, bar)}")


def test_bonus(game, draws, n, seed):
    p = 1 / game.bonus_pool
    sd = sqrt(p * (1 - p))
    bar = edge_bar(len(BONUS_METHODS) - 1)

    print(f"\n--- {game.bonus_name}: picking 1 of 1-{game.bonus_pool} per draw ---")
    print(f"Pure chance: {p:.1%} of draws. Real edge needs z > {bar:.2f}\n")
    print(f"{'method':<12}{'hit rate':>9}{'z':>7}")
    for name, method in BONUS_METHODS.items():
        def predict_and_score(history, target, rng):
            guess = method(history, rng, game.bonus_pool)
            if not 1 <= guess <= game.bonus_pool:
                raise ValueError(f"{name} returned an invalid bonus: {guess}")
            return guess == target.bonus

        hits = walk_forward(draws, n, seed, predict_and_score)
        rate = sum(hits) / n
        z = (rate - p) / (sd / sqrt(n))
        print(f"{name:<12}{rate:>9.1%}{z:>7.2f}{verdict(name, z, bar)}")


def main():
    parser = argparse.ArgumentParser(description="Walk-forward backtest vs random chance")
    parser.add_argument("--game", required=True, help="take5 or millionaire")
    parser.add_argument("--k", type=int, default=5, help="main numbers picked per draw")
    parser.add_argument("--test", type=int, help="how many recent draws to test")
    parser.add_argument("--seed", type=int, default=42, help="random seed (repeatable results)")
    args = parser.parse_args()

    game = get_game(args.game)
    draws = load_draws(game)
    n = args.test or game.default_test
    if n > len(draws) - game.min_history:
        raise SystemExit(
            f"Test period too long: {game.name} has {len(draws)} draws and needs "
            f"{game.min_history} before the test period. Use --test {len(draws) - game.min_history} or less."
        )
    if not 1 <= args.k < game.pool:
        raise SystemExit(f"--k must be between 1 and {game.pool - 1}")

    test_draws = draws[-n:]
    print(f"{game.name} -- walk-forward backtest")
    print(f"Test period: {n} draws, {test_draws[0].draw_date} {test_draws[0].session}"
          f" -> {test_draws[-1].draw_date} {test_draws[-1].session}")
    if n < 500:
        print(f"NOTE: only {n} test draws. Results this small are weak evidence either way.")
    print()

    test_main_numbers(game, draws, args.k, n, args.seed)
    if game.bonus_pool:
        test_bonus(game, draws, n, args.seed)

    print("\nz = how many 'luck-sized steps' above chance. Between -2 and 2 is normal luck.")


if __name__ == "__main__":
    main()