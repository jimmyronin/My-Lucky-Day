"""Prediction engine (Phase 4).

Makes the prediction for the NEXT draw (and 2-3 draws ahead), explains
it, scores the evidence behind it, saves it, and later scores it against
what actually happened.

Honesty rules (spec sections 6, 7 and 10):
- A number is only RECOMMENDED if a method that picked it has beaten
  chance in walk-forward testing (z above the multiple-testing bar).
- If no method has, the verdict is "EVIDENCE TOO WEAK" and nothing is
  recommended. Pattern votes are still shown, clearly labeled as
  exploration, not advice.
- The evidence score is a backtest z, NOT a probability of winning.
- Saved predictions are locked: running again for the same latest draw
  never overwrites the first prediction.

Run from the project folder:
    python -m engine.predict --game take5             # predict + save
    python -m engine.predict --game take5 --history   # score saved predictions
"""
import argparse
import json
import random
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta
from math import sqrt

from engine.backtest import chance_mean_and_sd, edge_bar, load_draws
from engine.games import get_game
from engine.lifecycle import build_ledger
from engine.methods import BONUS_METHODS, METHODS

HORIZONS = (1, 2, 3)

PREDICTIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    made_at       TEXT NOT NULL,
    after_date    TEXT NOT NULL,    -- latest draw known when predicting
    after_session TEXT NOT NULL,
    horizon       INTEGER NOT NULL, -- 1 = next draw, 2 = the one after...
    k             INTEGER NOT NULL,
    numbers       TEXT NOT NULL,    -- pattern-consensus pick, e.g. "3 7 21 26 33"
    recommended   TEXT NOT NULL,    -- validated numbers only (often empty)
    bonus         INTEGER,          -- bonus-ball pick, if the game has one
    verdict       TEXT NOT NULL,
    details       TEXT NOT NULL,    -- JSON: evidence per method
    UNIQUE (after_date, after_session, horizon, k)
);
"""


def next_draw_label(game, last_date, last_session):
    day = date.fromisoformat(last_date)
    sessions = game.sessions_on(day)
    if last_session in sessions and sessions.index(last_session) + 1 < len(sessions):
        return f"{day} {sessions[sessions.index(last_session) + 1]}"
    day += timedelta(days=1)
    return f"{day} {game.sessions_on(day)[0]}"


def method_evidence(game, draws, k, test, seed):
    """Walk-forward z for every method at horizons 1-3.
    Horizon h: the pick made before draw i is scored against draw i+h-1."""
    mean, sd = chance_mean_and_sd(game, k)
    start = len(draws) - test - (max(HORIZONS) - 1)
    names, picks, _ = build_ledger(draws, start, k, game.pool, seed)
    evidence = {}
    for name in names:
        evidence[name] = {}
        for h in HORIZONS:
            hits = [
                len(set(picks[name][t]) & set(draws[start + t + h - 1].numbers))
                for t in range(len(picks[name]) - (h - 1))
            ][-test:]
            avg = sum(hits) / len(hits)
            evidence[name][h] = (avg - mean) / (sd / sqrt(len(hits)))
    return evidence


def bonus_evidence(game, draws, test, seed):
    p = 1 / game.bonus_pool
    sd = sqrt(p * (1 - p))
    out = {}
    for name, method in BONUS_METHODS.items():
        if name == "random":
            continue
        rng = random.Random(seed)
        hits = [method(draws[:i], rng, game.bonus_pool) == draws[i].bonus
                for i in range(len(draws) - test, len(draws))]
        out[name] = (sum(hits) / test - p) / (sd / sqrt(test))
    return out


def label(z, bar):
    return "validated" if z > bar else "weak" if z > 0 else "none"


def predict(game, k, test, seed):
    draws = load_draws(game)
    latest = draws[-1]
    names = [m for m in METHODS if m != "random"]
    bar = edge_bar(len(names))
    evidence = method_evidence(game, draws, k, test, seed)

    # Every method's pick for the next draw, made from ALL known draws.
    picks_now = {n: METHODS[n](draws, k, random.Random(seed), game.pool) for n in names}
    votes = Counter(x for n in names for x in picks_now[n])
    supporters = {x: [n for n in names if x in picks_now[n]] for x in votes}
    tie = random.Random(seed)
    ranked = sorted(votes, key=lambda x: (-votes[x], -max(evidence[n][1] for n in supporters[x]), tie.random()))
    consensus = sorted(ranked[:k])

    validated = {h: [n for n in names if evidence[n][h] > bar] for h in HORIZONS}
    recommended = {h: sorted({x for n in validated[h] for x in picks_now[n]}) for h in HORIZONS}

    bonus_pick, bonus_z, bonus_ok = None, {}, []
    if game.bonus_pool:
        bonus_z = bonus_evidence(game, draws, test, seed)
        bonus_bar = edge_bar(len(bonus_z))
        bonus_ok = [n for n, z in bonus_z.items() if z > bonus_bar]
        bonus_votes = Counter(BONUS_METHODS[n](draws, random.Random(seed), game.bonus_pool) for n in bonus_z)
        bonus_pick = bonus_votes.most_common(1)[0][0]

    return {
        "draws": draws, "latest": latest, "names": names, "bar": bar,
        "evidence": evidence, "picks_now": picks_now, "votes": votes,
        "supporters": supporters, "ranked": ranked, "consensus": consensus,
        "validated": validated, "recommended": recommended,
        "bonus_pick": bonus_pick, "bonus_z": bonus_z, "bonus_ok": bonus_ok,
    }


def save(game, k, r):
    conn = sqlite3.connect(game.db_file)
    conn.executescript(PREDICTIONS_SCHEMA)
    saved = []
    for h in HORIZONS:
        verdict = "VALIDATED" if r["recommended"][h] else "EVIDENCE TOO WEAK"
        details = json.dumps({n: round(r["evidence"][n][h], 3) for n in r["names"]})
        cur = conn.execute(
            "INSERT OR IGNORE INTO predictions (made_at, after_date, after_session, horizon, k, "
            "numbers, recommended, bonus, verdict, details) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), r["latest"].draw_date,
             r["latest"].session, h, k, " ".join(map(str, r["consensus"])),
             " ".join(map(str, r["recommended"][h])), r["bonus_pick"], verdict, details),
        )
        saved.append(cur.rowcount == 1)
    conn.commit()
    conn.close()
    return all(saved), any(saved)


def show_prediction(game, k, test, r):
    latest, bar = r["latest"], r["bar"]
    print(f"{game.name} -- prediction")
    print(f"Latest draw in data: {latest.draw_date} {latest.session}  "
          f"({' '.join(map(str, latest.numbers))})")
    print(f"Predicting: next draw ({next_draw_label(game, latest.draw_date, latest.session)}) "
          f"and the 2 after it")
    print(f"Evidence: walk-forward backtest on the last {test} draws. "
          f"A method is 'validated' only if z > {bar:.2f}.\n")

    if r["recommended"][1]:
        print("=== VERDICT: VALIDATED EVIDENCE FOUND ===")
        print(f"Recommended numbers (next draw): {' '.join(map(str, r['recommended'][1]))}")
        print(f"Backed by: {', '.join(r['validated'][1])}")
        print("Re-test on new draws before trusting this: one good period is not proof.")
    else:
        print("=== VERDICT: EVIDENCE TOO WEAK ===")
        print("No pattern method has beaten chance in walk-forward testing.")
        print("Recommended numbers: NONE. Any numbers below are no better than a random pick.")

    print(f"\n--- Method evidence (z by how far ahead: 1 = next draw) ---")
    print(f"{'method':<14}{'z(1)':>7}{'z(2)':>7}{'z(3)':>7}  {'status':<10}picks now")
    for n in sorted(r["names"], key=lambda n: -r["evidence"][n][1]):
        e = r["evidence"][n]
        print(f"{n:<14}{e[1]:>7.2f}{e[2]:>7.2f}{e[3]:>7.2f}  {label(e[1], bar):<10}"
              f"{' '.join(f'{x:>2}' for x in r['picks_now'][n])}")

    print(f"\n--- Pattern votes for the next draw (EXPLORATION, not a recommendation) ---")
    print(f"{'rank':<6}{'number':>6}{'votes':>7}   {'best z':>7}  supported by")
    for rank, x in enumerate(r["ranked"][:10], start=1):
        sup = r["supporters"][x]
        best = max(r["evidence"][n][1] for n in sup)
        print(f"{rank:<6}{x:>6}{r['votes'][x]:>7}   {best:>7.2f}  {', '.join(sup)}")
    print(f"\nPattern-consensus combination: {' '.join(map(str, r['consensus']))}"
          "   (for tracking only)")

    if game.bonus_pool:
        print(f"\n--- {game.bonus_name} ---")
        for n, z in r["bonus_z"].items():
            print(f"{n:<14}z = {z:>5.2f}")
        if r["bonus_ok"]:
            print(f"Validated: {', '.join(r['bonus_ok'])}. Pick: {r['bonus_pick']}")
        else:
            print(f"EVIDENCE TOO WEAK. Pattern vote (exploration only): {r['bonus_pick']}")


def load_history(game):
    """Every saved prediction, scored against the real draw if it has
    happened. Returns (rows, summary) for the CLI and the web page."""
    draws = load_draws(game)
    position = {(d.draw_date, d.session): i for i, d in enumerate(draws)}
    conn = sqlite3.connect(game.db_file)
    conn.executescript(PREDICTIONS_SCHEMA)
    saved = conn.execute(
        "SELECT id, made_at, after_date, after_session, horizon, k, numbers, recommended, bonus "
        "FROM predictions ORDER BY id"
    ).fetchall()
    conn.close()

    rows, scored = [], {h: [] for h in HORIZONS}
    for pid, made, a_date, a_sess, h, k, nums, rec, bonus in saved:
        i = position.get((a_date, a_sess))
        target = draws[i + h] if i is not None and i + h < len(draws) else None
        pick = {int(x) for x in nums.split()}
        rec_pick = {int(x) for x in rec.split()}
        row = {"id": pid, "made_at": made, "after": f"{a_date} {a_sess}", "horizon": h,
               "numbers": nums, "recommended": rec, "bonus": bonus, "target": None,
               "target_numbers": None, "hits": None, "rec_hits": None, "bonus_hit": None}
        if target:
            row["target"] = f"{target.draw_date} {target.session}"
            row["target_numbers"] = target.numbers
            row["hits"] = len(pick & set(target.numbers))
            row["rec_hits"] = len(rec_pick & set(target.numbers)) if rec_pick else None
            if game.bonus_pool and bonus is not None:
                row["bonus_hit"] = bonus == target.bonus
            scored[h].append((k, row["hits"]))
        rows.append(row)

    summary = []
    for h in HORIZONS:
        if scored[h]:
            n = len(scored[h])
            mean, _ = chance_mean_and_sd(game, scored[h][0][0])
            dist = Counter(x for _, x in scored[h])
            summary.append({"horizon": h, "n": n, "avg": sum(x for _, x in scored[h]) / n,
                            "chance": mean, "dist": dict(sorted(dist.items()))})
    return rows, summary


def show_history(game):
    rows, summary = load_history(game)
    print(f"{game.name} -- saved predictions and how they did\n")
    if not rows:
        print("No saved predictions yet. Run without --history to make one.")
        return
    print(f"{'#':>4} {'made after':<19}{'h':>2}  {'target draw':<19}{'consensus':<18}{'hits':>5}"
          f"{'recommended':>14}{'hits':>5}")
    for r in rows:
        after = r["after"][:14]
        when = r["target"][:14] if r["target"] else "not drawn yet"
        if r["bonus_hit"]:
            when += "*"
        hits = "?" if r["hits"] is None else r["hits"]
        rec_hits = "-" if r["rec_hits"] is None else r["rec_hits"]
        print(f"{r['id']:>4} {after:<19}{r['horizon']:>2}  {when:<19}{r['numbers']:<18}{hits:>5}"
              f"{r['recommended'] or 'none':>14}{rec_hits:>5}")
    print()
    for s in summary:
        spread = ", ".join(f"{m} hits: {c}" for m, c in s["dist"].items())
        print(f"horizon {s['horizon']}: {s['n']} scored, avg {s['avg']:.2f} hits "
              f"vs chance {s['chance']:.2f}  ({spread})")
    if game.bonus_pool:
        print(f"* = {game.bonus_name} matched")
    print("A handful of saved predictions proves nothing either way; the backtest is the real test.")


def main():
    parser = argparse.ArgumentParser(description="Predict the next draw, honestly")
    parser.add_argument("--game", required=True, help="take5 or millionaire")
    parser.add_argument("--k", type=int, default=5, help="numbers to pick")
    parser.add_argument("--test", type=int, help="draws used as evidence")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--history", action="store_true", help="show and score saved predictions")
    args = parser.parse_args()

    game = get_game(args.game)
    if args.history:
        show_history(game)
        return
    test = args.test or game.default_test
    r = predict(game, args.k, test, args.seed)
    show_prediction(game, args.k, test, r)
    all_new, any_new = save(game, args.k, r)
    if all_new:
        print(f"\nSaved. After the next draws are loaded, run with --history to score it.")
    elif not any_new:
        print(f"\nAlready saved a prediction after {r['latest'].draw_date} {r['latest'].session}. "
              "Kept the original (predictions are locked once made).")


if __name__ == "__main__":
    main()