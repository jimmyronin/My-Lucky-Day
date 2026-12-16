"""Number-movement map: how each sorted position moves from draw to draw.

For two consecutive draws (each sorted low -> high), every position 1-5
gets a direction and a size:

    previous  07 12 20 31 38
    current   03 15 20 29 39
    direction  D  U  S  D  U      (U = up, D = down, S = same)
    delta     -4 +3  0 -2 +1

A "movement pattern" is the direction string (e.g. "DUSDU"), or a looser
version that only counts how many positions went up and down (e.g. 2 up,
2 down). Analog search finds earlier places in history where the same
pattern happened, so we can look at what movement came NEXT.

Everything here works on `history` only (draws before the one being
predicted), so it can never see the future.
"""
from bisect import bisect_left

UP, DOWN, SAME = "U", "D", "S"
ARROWS = {UP: "↑", DOWN: "↓", SAME: "="}


def direction_string(prev, cur):
    return "".join(UP if c > p else DOWN if c < p else SAME for p, c in zip(prev, cur))


def deltas(prev, cur):
    return tuple(c - p for p, c in zip(prev, cur))


def exact_code(sig):
    """'UDSUD' -> a whole number 0-242 (3 choices x 5 positions)."""
    code = 0
    for ch in sig:
        code = code * 3 + "UDS".index(ch)
    return code


def loose_code(sig):
    """Only how many went up and how many went down: 0-35."""
    return sig.count(UP) * 6 + sig.count(DOWN)


class MovementStore:
    """Caches movement data so the backtester stays fast.

    The backtester calls methods with history that grows one draw at a
    time, so we extend the cache instead of recomputing. Index i always
    describes the move INTO history[i] (index 0 has no move).
    """

    def __init__(self):
        self.reset(None)

    def reset(self, first):
        self.first = first
        self.seqs, self.sigs, self.deltas = [], [], []
        self.windows = {}  # (length, loose) -> {"codes": [...], "index": {code: [ends]}}

    def update(self, history):
        first = (history[0].seq, history[0].numbers)
        m = min(len(self.seqs), len(history))
        if first != self.first or (m and self.seqs[m - 1] != history[m - 1].seq):
            self.reset(first)  # different game or different data: start over
        for i in range(len(self.seqs), len(history)):
            self.seqs.append(history[i].seq)
            if i == 0:
                self.sigs.append(None)
                self.deltas.append(None)
            else:
                prev, cur = history[i - 1].numbers, history[i].numbers
                self.sigs.append(direction_string(prev, cur))
                self.deltas.append(deltas(prev, cur))
        return self

    def _window(self, length, loose):
        """Window code for the `length` moves ending at index j."""
        key = (length, loose)
        if key not in self.windows:
            self.windows[key] = {"codes": [], "index": {}}
        w = self.windows[key]
        to_code = loose_code if loose else exact_code
        for j in range(len(w["codes"]), len(self.sigs)):
            if j < length:
                w["codes"].append(None)
                continue
            code = tuple(to_code(self.sigs[t]) for t in range(j - length + 1, j + 1))
            w["codes"].append(code)
            w["index"].setdefault(code, []).append(j)
        return w

    def analogs(self, n, length, loose):
        """Indexes j where the `length` moves ending at j match the moves
        ending at n-1 (the latest draw), and where the NEXT move (into j+1)
        is also inside history. Returns (pattern, list of j)."""
        if n < length + 2:
            return None, []
        w = self._window(length, loose)
        target = w["codes"][n - 1]
        ends = w["index"].get(target, [])
        return target, ends[: bisect_left(ends, n - 1)]


STORE = MovementStore()