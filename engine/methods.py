"""Prediction methods for Take 5.

Every method has the same shape:

    method(history, k, rng) -> list of k different numbers from 1-39

- history: ONLY the draws that happened before the draw being predicted,
  oldest first. A method can never see the draw it is predicting.
- k: how many numbers to pick (the "prediction budget").
- rng: a seeded random generator, used to break ties fairly, so results
  can be repeated exactly.

These first methods are the classic "hot / cold / due" ideas. They are
here to be TESTED, not because they are expected to work.
"""
from collections import Counter
from functools import partial

ALL_NUMBERS = range(1, 40)


def random_pick(history, k, rng):
    """Baseline: k numbers chosen completely at random."""
    return sorted(rng.sample(ALL_NUMBERS, k))


def hot_numbers(history, k, rng, window=100):
    """Numbers drawn MOST often in the last `window` draws."""
    counts = Counter(n for draw in history[-window:] for n in draw.numbers)
    ranked = sorted(ALL_NUMBERS, key=lambda n: (-counts[n], rng.random()))
    return sorted(ranked[:k])


def cold_numbers(history, k, rng, window=100):
    """Numbers drawn LEAST often in the last `window` draws."""
    counts = Counter(n for draw in history[-window:] for n in draw.numbers)
    ranked = sorted(ALL_NUMBERS, key=lambda n: (counts[n], rng.random()))
    return sorted(ranked[:k])


def overdue_numbers(history, k, rng):
    """Numbers that have gone the longest without being drawn ("due")."""
    last_seen = {}
    for position, draw in enumerate(history):
        for n in draw.numbers:
            last_seen[n] = position
    ranked = sorted(ALL_NUMBERS, key=lambda n: (last_seen.get(n, -1), rng.random()))
    return sorted(ranked[:k])


def repeat_last(history, k, rng):
    """Bet that numbers from the previous draw come back."""
    last = list(history[-1].numbers)
    if k <= len(last):
        return sorted(rng.sample(last, k))
    others = [n for n in ALL_NUMBERS if n not in last]
    return sorted(last + rng.sample(others, k - len(last)))


# Every method listed here gets backtested. "random" must always stay.
METHODS = {
    "random": random_pick,
    "hot_100": partial(hot_numbers, window=100),
    "hot_500": partial(hot_numbers, window=500),
    "cold_100": partial(cold_numbers, window=100),
    "overdue": overdue_numbers,
    "repeat_last": repeat_last,
}