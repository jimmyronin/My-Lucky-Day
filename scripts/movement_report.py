"""Text version of the number-movement map and draw-structure patterns.

Shows the last few draws with an arrow for each sorted position, each
draw's shape (zones, odd count, gaps), and the evidence the movement and
structure methods would use for the NEXT draw. This is an evidence
viewer, not a promise: check the backtester to see whether any of this
has ever beaten chance.

Run from the project folder:
    python -m scripts.movement_report --game take5
    python -m scripts.movement_report --game millionaire --last 15
"""
import argparse
from collections import Counter

from engine.backtest import load_draws
from engine.games import get_game
from engine.movement import ARROWS, MovementStore
from engine.structure import ShapeStore


def features(shapes, i, numbers):
    low, mid, high, odd = shapes.shapes["zones_odd"][i]
    gaps = shapes.shapes["gaps"][i]
    return f"L/M/H {low}/{mid}/{high}  odd {odd}  gaps {gaps}  sum {sum(numbers):>3}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--game", required=True, help="take5 or millionaire")
    parser.add_argument("--last", type=int, default=10, help="how many recent draws to show")
    args = parser.parse_args()

    game = get_game(args.game)
    draws = load_draws(game)
    store = MovementStore().update(draws)
    shapes = ShapeStore().update(draws, game.pool)
    n = len(draws)

    print(f"{game.name} -- movement map, last {args.last} draws")
    print("Each column is a sorted position (1 = lowest number). "
          "Arrow = move since the draw before.\n")
    for i in range(n - args.last, n):
        d = draws[i]
        cells = []
        for pos, value in enumerate(d.numbers):
            arrow = ARROWS[store.sigs[i][pos]] if store.sigs[i] else " "
            step = f"{store.deltas[i][pos]:+d}" if store.deltas[i] else ""
            cells.append(f"{value:>2}{arrow}{step:<4}")
        bonus = f"  {game.bonus_name[:4]} {d.bonus}" if game.bonus_pool else ""
        print(f"{d.draw_date} {d.session[:3]}  " + " ".join(cells) + f"   {features(shapes, i, d.numbers)}{bonus}")

    current = draws[-1].numbers
    print(f"\nLatest movement: {store.sigs[-1]}  (U = up, D = down, S = same)")
    for label, length, loose in (("move_match_1: same exact pattern, last 1 move", 1, False),
                                 ("move_match_2: same up/down counts, last 2 moves", 2, True)):
        _, matches = store.analogs(n, length, loose)
        votes = Counter()
        for j in matches:
            for value, step in zip(current, store.deltas[j + 1]):
                if 1 <= value + step <= game.pool:
                    votes[value + step] += 1
        print(f"\n{label}")
        print(f"   matched {len(matches)} times in history")
        if matches:
            recent = ", ".join(draws[j].draw_date for j in matches[-3:])
            print(f"   most recent matches: {recent}")
            top = ", ".join(f"{x} ({c})" for x, c in votes.most_common(8))
            print(f"   candidates for next draw (votes): {top}")
        else:
            print("   no matches -- this method would fall back to a random pick")

    print("\n--- Structure patterns (shape of the latest draw) ---")
    for label, name in (("struct_match: same low/mid/high + odd count", "zones_odd"),
                        ("gap_match: same spacing pattern", "gaps")):
        shape, matches = shapes.analogs(n, name)
        votes = Counter(x for j in matches for x in draws[j + 1].numbers)
        print(f"\n{label}  {shape}")
        print(f"   matched {len(matches)} times in history")
        if matches:
            top = ", ".join(f"{x} ({c})" for x, c in votes.most_common(8))
            print(f"   numbers in the draw AFTER each match (votes): {top}")

    print("\nReminder: run `python -m engine.backtest --game "
          f"{game.key}` to see whether these methods have ever beaten chance.")


if __name__ == "__main__":
    main()