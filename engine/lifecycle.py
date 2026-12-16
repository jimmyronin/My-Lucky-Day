"""Pattern Life Cycle Engine (Phase 3).

Runs every pattern method side by side, draw after draw, and keeps a
ledger of what each one picked and how many numbers it hit. From that
ledger it:

  1. tracks each method's life cycle -- when it turns "hot" (its last
     `window` draws are above chance), how long the hot spell lasts,
     and how many separate spells it has had;
  2. tests continuation vs reversal -- when a method HAS BEEN hot, does
     it STAY above chance on the very next draw? (measured, not assumed);
  3. makes two adaptive predictions and scores them against chance:
       adaptive       weighted vote of all methods; weights rise and fall
                      with each method's results, with a floor so no
                      method is ever dropped for good
       follow_leader  use only the method with the best recent window

Everything is walk-forward: the prediction for draw i only uses draws
and results from BEFORE draw i.

Run from the project folder:
    python -m engine.lifecycle --game take5
    python -m engine.lifecycle --game millionaire
"""
import argparse
import random
from collections import Counter, deque
from math import exp, sqrt

from engine.backtest import chance_mean_and_sd, edge_bar, load_draws
from engine.games import get_game
from engine.methods import METHODS

HOT_Z = 1.0    # a method is "hot" when its recent window is this many luck-steps above chance
ETA = 0.05     # how fast adaptive weights react to each result
FLOOR = 0.05   # share of weight always spread evenly, so no method dies out


def build_ledger(draws, start, k, pool, seed):
    """Each method's pick and hits for every draw from `start` on.
    Pick for draw i is made from draws[:i] only."""
    names = [m for m in METHODS if m != "random"]
    rngs = {name: random.Random(seed) for name in names}
    picks = {name: [] for name in names}
    hits = {name: [] for name in names}
    for i in range(start, len(draws)):
        history = draws[:i]  # ONLY the past
        assert history[-1].seq < draws[i].seq, "look-ahead leak!"
        winners = set(draws[i].numbers)
        for name in names:
            pick = METHODS[name](history, k, rngs[name], pool)
            picks[name].append(pick)
            hits[name].append(len(set(pick) & winners))
    return names, picks, hits


def z_score(avg, mean, sd, n):
    return (avg - mean) / (sd / sqrt(n)) if n else 0.0


def run(game, draws, k, test, warmup, window, seed):
    mean, sd = chance_mean_and_sd(game, k)
    start = len(draws) - test - warmup
    names, picks, hits = build_ledger(draws, start, k, game.pool, seed)

    weights = {n: 1 / len(names) for n in names}
    recent = {n: deque(maxlen=window) for n in names}
    hot = {n: False for n in names}
    spells = {n: 0 for n in names}
    spell_len = {n: 0 for n in names}
    longest = {n: 0 for n in names}
    hits_when_hot = {n: [] for n in names}
    adaptive_hits, leader_hits, leader_used = [], [], Counter()
    rng = random.Random(seed + 1)

    for t in range(test + warmup):
        i = start + t
        if t >= warmup:
            # ---- predict draw i using only what is known before it ----
            votes = Counter()
            for n in names:
                for x in picks[n][t]:
                    votes[x] += weights[n]
            ranked = sorted(range(1, game.pool + 1), key=lambda x: (-votes[x], rng.random()))
            adaptive_hits.append(len(set(ranked[:k]) & set(draws[i].numbers)))

            leader = max(names, key=lambda n: (sum(recent[n]) / len(recent[n]), rng.random()))
            leader_hits.append(hits[leader][t])
            leader_used[leader] += 1

            for n in names:
                if hot[n]:
                    hits_when_hot[n].append(hits[n][t])

        # ---- draw i is now known: update every method's life cycle ----
        for n in names:
            h = hits[n][t]
            recent[n].append(h)
            weights[n] *= exp(ETA * (h - mean))
        total = sum(weights.values())
        for n in names:
            weights[n] = (1 - FLOOR) * weights[n] / total + FLOOR / len(names)

        for n in names:
            if len(recent[n]) < window:
                continue
            now_hot = z_score(sum(recent[n]) / window, mean, sd, window) > HOT_Z
            if now_hot:
                if not hot[n]:
                    spells[n] += 1
                    spell_len[n] = 0
                spell_len[n] += 1
                longest[n] = max(longest[n], spell_len[n])
            hot[n] = now_hot

    return {
        "mean": mean, "sd": sd, "names": names, "start": start,
        "weights": weights, "recent": recent, "hot": hot, "spells": spells,
        "longest": longest, "hits_when_hot": hits_when_hot,
        "adaptive_hits": adaptive_hits, "leader_hits": leader_hits,
        "leader_used": leader_used,
    }


def main():
    parser = argparse.ArgumentParser(description="Pattern Life Cycle Engine")
    parser.add_argument("--game", required=True, help="take5 or millionaire")
    parser.add_argument("--k", type=int, default=5, help="main numbers picked per draw")
    parser.add_argument("--test", type=int, help="draws to score the adaptive predictions on")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    game = get_game(args.game)
    draws = load_draws(game)
    test = args.test or game.default_test
    warmup = game.min_history            # draws used only to warm up weights and windows
    window = max(20, warmup // 5)        # recent window for hot / fading status
    if len(draws) - test - warmup < 2:
        raise SystemExit(f"Not enough draws: use --test {len(draws) - warmup - 2} or less.")

    r = run(game, draws, args.k, test, warmup, window, args.seed)
    mean, sd = r["mean"], r["sd"]
    first_test = draws[len(draws) - test]

    print(f"{game.name} -- Pattern Life Cycle Engine")
    print(f"Warm-up: {warmup} draws from {draws[r['start']].draw_date}. "
          f"Test: {test} draws from {first_test.draw_date} {first_test.session}.")
    print(f"{len(r['names'])} pattern methods tracked. Recent window = {window} draws. "
          f"Picking {args.k} of 1-{game.pool}.")
    if test < 500:
        print(f"NOTE: only {test} test draws. Results this small are weak evidence either way.")

    bar = edge_bar(2)
    print(f"\n--- 1. Adaptive predictions vs chance (real edge needs z > {bar:.2f}) ---")
    print(f"{'strategy':<15}{'avg hits':>9}{'z':>7}")
    print(f"{'(chance)':<15}{mean:>9.3f}")
    for label, h in (("adaptive", r["adaptive_hits"]), ("follow_leader", r["leader_hits"])):
        avg = sum(h) / len(h)
        z = z_score(avg, mean, sd, len(h))
        note = "  <- beats chance? re-test on a NEW period before believing it" if z > bar else ""
        print(f"{label:<15}{avg:>9.3f}{z:>7.2f}{note}")
    top_leaders = ", ".join(f"{n} ({c})" for n, c in r["leader_used"].most_common(3))
    print(f"follow_leader used most often: {top_leaders}")

    print(f"\n--- 2. Does a hot streak continue? (continuation vs reversal) ---")
    print(f"A method is 'hot' when its last {window} draws are above chance by z > {HOT_Z}.")
    print("If hot streaks are real, hot methods should beat chance on the NEXT draw.\n")
    print(f"{'method':<14}{'draws hot':>10}{'next-draw avg':>15}{'z':>7}")
    pooled = []
    for n in r["names"]:
        h = r["hits_when_hot"][n]
        pooled += h
        if h:
            avg = sum(h) / len(h)
            print(f"{n:<14}{len(h):>10}{avg:>15.3f}{z_score(avg, mean, sd, len(h)):>7.2f}")
        else:
            print(f"{n:<14}{0:>10}{'-':>15}")
    if pooled:
        avg = sum(pooled) / len(pooled)
        print(f"{'ALL (pooled)':<14}{len(pooled):>10}{avg:>15.3f}{z_score(avg, mean, sd, len(pooled)):>7.2f}"
              "   (methods overlap, so treat this z as rough)")

    print(f"\n--- 3. Life cycle status now (after the latest draw) ---")
    print(f"{'method':<14}{'last ' + str(window):>9}{'z':>7}  {'status':<8}{'hot spells':>11}"
          f"{'longest':>9}{'weight':>8}")
    for n in sorted(r["names"], key=lambda n: -r["weights"][n]):
        recent = r["recent"][n]
        avg = sum(recent) / len(recent)
        z = z_score(avg, mean, sd, len(recent))
        status = "hot" if z > HOT_Z else "fading" if z < -HOT_Z else "neutral"
        print(f"{n:<14}{avg:>9.3f}{z:>7.2f}  {status:<8}{r['spells'][n]:>11}"
              f"{r['longest'][n]:>9}{r['weights'][n]:>8.1%}")
    print(f"\nEven weight would be {1 / len(r['names']):.1%} each. "
          "'longest' = longest hot spell, in draws.")
    print("z = how many 'luck-sized steps' above chance. Between -2 and 2 is normal luck.")


if __name__ == "__main__":
    main()