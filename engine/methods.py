"""Prediction methods.

Main-number methods all have the same shape:

    method(history, k, rng, pool) -> list of k different numbers from 1..pool

Bonus-ball methods (games with a bonus ball, like the Millionaire Ball):

    method(history, rng, bonus_pool) -> one number from 1..bonus_pool

- history: ONLY the draws that happened before the draw being predicted,
  oldest first. A method can never see the draw it is predicting.
- k: how many numbers to pick (the "prediction budget").
- rng: a seeded random generator, used to break ties fairly, so results
  can be repeated exactly.
- pool / bonus_pool: the game's number range, from engine/games.py.

The classic "hot / cold / due" ideas and the Phase 2 movement and
structure methods are all here to be TESTED, not because they are expected to work.
"""
from collections import Counter
from functools import partial

from engine.movement import STORE
from engine.structure import STORE as SHAPE_STORE
from engine.structure import zone_of


# ---------- main numbers ----------

def random_pick(history, k, rng, pool):
    """Baseline: k numbers chosen completely at random."""
    return sorted(rng.sample(range(1, pool + 1), k))


def hot_numbers(history, k, rng, pool, window=100):
    """Numbers drawn MOST often in the last `window` draws."""
    counts = Counter(n for draw in history[-window:] for n in draw.numbers)
    ranked = sorted(range(1, pool + 1), key=lambda n: (-counts[n], rng.random()))
    return sorted(ranked[:k])


def cold_numbers(history, k, rng, pool, window=100):
    """Numbers drawn LEAST often in the last `window` draws."""
    counts = Counter(n for draw in history[-window:] for n in draw.numbers)
    ranked = sorted(range(1, pool + 1), key=lambda n: (counts[n], rng.random()))
    return sorted(ranked[:k])


def overdue_numbers(history, k, rng, pool):
    """Numbers that have gone the longest without being drawn ("due")."""
    last_seen = {}
    for position, draw in enumerate(history):
        for n in draw.numbers:
            last_seen[n] = position
    ranked = sorted(range(1, pool + 1), key=lambda n: (last_seen.get(n, -1), rng.random()))
    return sorted(ranked[:k])


def repeat_last(history, k, rng, pool):
    """Bet that numbers from the previous draw come back."""
    last = list(history[-1].numbers)
    if k <= len(last):
        return sorted(rng.sample(last, k))
    others = [n for n in range(1, pool + 1) if n not in last]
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


# ---------- bonus ball ----------

def random_bonus(history, rng, bonus_pool):
    """Baseline: a random bonus ball."""
    return rng.randint(1, bonus_pool)


def hot_bonus(history, rng, bonus_pool, window=30):
    """The bonus ball drawn most often in the last `window` draws."""
    counts = Counter(draw.bonus for draw in history[-window:])
    return min(range(1, bonus_pool + 1), key=lambda b: (-counts[b], rng.random()))


def repeat_last_bonus(history, rng, bonus_pool):
    """Bet that the previous bonus ball comes back."""
    return history[-1].bonus


BONUS_METHODS = {
    "random": random_bonus,
    "hot_30": partial(hot_bonus, window=30),
    "repeat_last": repeat_last_bonus,
}


# ---------- movement methods (Phase 2) ----------


def _rank(votes, k, rng, pool):
    ranked = sorted(range(1, pool + 1), key=lambda x: (-votes[x], rng.random()))
    return sorted(ranked[:k])


def movement_match(history, k, rng, pool, length=1, loose=False):
    """Find past moments whose last `length` moves look like the latest
    ones, take the move that came NEXT each time, apply it to the current
    draw's positions, and vote. No matches -> random pick."""
    STORE.update(history)
    _, matches = STORE.analogs(len(history), length, loose)
    current = history[-1].numbers
    votes = Counter()
    for j in matches:
        for value, step in zip(current, STORE.deltas[j + 1]):
            if 1 <= value + step <= pool:
                votes[value + step] += 1
    return _rank(votes, k, rng, pool)


def trend(history, k, rng, pool, mode="continue"):
    """Each position repeats its last move ("continue") or undoes it
    ("reverse"). Competing hypotheses, tested side by side."""
    prev, cur = history[-2].numbers, history[-1].numbers
    votes = Counter()
    for p, c in zip(prev, cur):
        x = c + (c - p) if mode == "continue" else c - (c - p)
        if 1 <= x <= pool:
            votes[x] += 1
    return _rank(votes, k, rng, pool)


METHODS.update({
    "move_match_1": partial(movement_match, length=1, loose=False),
    "move_match_2": partial(movement_match, length=2, loose=True),
    "trend_cont": partial(trend, mode="continue"),
    "trend_rev": partial(trend, mode="reverse"),
})


# ---------- structure methods (Phase 2, part 2) ----------


def structure_match(history, k, rng, pool, shape="zones_odd"):
    """Find past draws with the same shape as the latest draw and vote for
    the numbers that appeared in the draw right AFTER each of them."""
    SHAPE_STORE.update(history, pool)
    _, matches = SHAPE_STORE.analogs(len(history), shape)
    votes = Counter(n for i in matches for n in history[i + 1].numbers)
    return _rank(votes, k, rng, pool)


def zone_forecast(history, k, rng, pool):
    """Use same-shape matches to estimate how many winners each zone
    (low / mid / high) gets next, per number in that zone, and pick from
    the zone with the best rate. Numbers inside a zone are chosen at random."""
    SHAPE_STORE.update(history, pool)
    _, matches = SHAPE_STORE.analogs(len(history), "zones_odd")
    totals = [0, 0, 0]
    for i in matches:
        for n in history[i + 1].numbers:
            totals[zone_of(n, pool)] += 1
    sizes = [0, 0, 0]
    for n in range(1, pool + 1):
        sizes[zone_of(n, pool)] += 1
    rate = {z: totals[z] / sizes[z] for z in range(3)}
    votes = Counter({n: rate[zone_of(n, pool)] for n in range(1, pool + 1)})
    return _rank(votes, k, rng, pool)


METHODS.update({
    "struct_match": partial(structure_match, shape="zones_odd"),
    "gap_match": partial(structure_match, shape="gaps"),
    "zone_pick": zone_forecast,
})