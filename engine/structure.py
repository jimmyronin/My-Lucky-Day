"""Draw structure: the "shape" of a draw, ignoring its exact numbers.

Two kinds of shape (spec section 3):

  zones + odd/even  -- how many numbers are low / mid / high (pool split
                       into thirds) and how many are odd.
                       e.g. Take 5 draw 1 16 21 23 26 -> zones 1/4/0, 3 odd

  gaps              -- spacing between the sorted numbers, each gap
                       bucketed as T (tight, 1-2), M (medium, 3-8) or
                       W (wide, 9+).
                       e.g. 1 16 21 23 26 -> gaps 15,5,2,3 -> "WMTM"

Analog search finds earlier draws with the SAME shape as the latest one,
so we can look at the draw that came NEXT. Like movement.py, it only
ever uses `history`, so it cannot see the future.
"""
from bisect import bisect_left


def zone_of(n, pool):
    if n <= pool / 3:
        return 0  # low
    if n <= 2 * pool / 3:
        return 1  # mid
    return 2      # high


def zone_counts(numbers, pool):
    counts = [0, 0, 0]
    for n in numbers:
        counts[zone_of(n, pool)] += 1
    return tuple(counts)


def zones_odd_shape(numbers, pool):
    return zone_counts(numbers, pool) + (sum(n % 2 for n in numbers),)


def gap_shape(numbers, pool=None):
    out = ""
    for a, b in zip(numbers, numbers[1:]):
        gap = b - a
        out += "T" if gap <= 2 else "M" if gap <= 8 else "W"
    return out


SHAPES = {"zones_odd": zones_odd_shape, "gaps": gap_shape}


class ShapeStore:
    """Caches each draw's shapes and an index shape -> [positions], growing
    one draw at a time like movement.MovementStore."""

    def __init__(self):
        self.reset(None)

    def reset(self, first):
        self.first = first
        self.seqs = []
        self.shapes = {name: [] for name in SHAPES}
        self.index = {name: {} for name in SHAPES}

    def update(self, history, pool):
        first = (history[0].seq, history[0].numbers, pool)
        m = min(len(self.seqs), len(history))
        if first != self.first or (m and self.seqs[m - 1] != history[m - 1].seq):
            self.reset(first)  # different game or different data: start over
        for i in range(len(self.seqs), len(history)):
            self.seqs.append(history[i].seq)
            for name, fn in SHAPES.items():
                shape = fn(history[i].numbers, pool)
                self.shapes[name].append(shape)
                self.index[name].setdefault(shape, []).append(i)
        return self

    def analogs(self, n, name):
        """Positions i (before the latest draw) whose shape equals the
        latest draw's shape AND whose next draw i+1 is inside history."""
        shape = self.shapes[name][n - 1]
        positions = self.index[name].get(shape, [])
        return shape, positions[: bisect_left(positions, n - 1)]


STORE = ShapeStore()