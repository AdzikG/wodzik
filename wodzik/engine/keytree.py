"""Words as a tree of the keys that type them, walked with the prices of clicks that missed.

A word typed with a key beside the right one, with a click missing or one too many, is found in one pass:
all the places in the tree the clicks may have led to are kept in arrays and moved on together, click by
click. The walk of a whole word costs about as much as a few numpy calls per click.
"""
import numpy as np

DEPTH = 24            # keys of a word the tree holds; longer words end there
LONGER_FROM = 24      # places whose longer words are looked at, the most promising first
MAX_PLACES = 4000     # the dearest ones are dropped beyond this


class KeyTree:
    """Nodes in breadth-first order: the children of node n are first[n] to first[n + 1]; the words that begin
    with its keys are lo[n] to hi[n] of the sorted key sequences."""

    FIELDS = ("char", "lo", "hi", "first", "best")

    def __init__(self, arrays: dict, zipf: np.ndarray):
        self.char, self.lo, self.hi, self.first, self.best = (arrays[name] for name in self.FIELDS)
        self.zipf = zipf

    def arrays(self) -> dict:
        return {name: getattr(self, name) for name in self.FIELDS}

    @classmethod
    def build(cls, keys: np.ndarray, zipf: np.ndarray) -> "KeyTree":
        """keys: the sequences as a sorted bytes array (S24)."""
        size = len(keys)
        table = keys.view(np.uint8).reshape(size, -1)
        differs = table[1:] != table[:-1]
        # the first key at which a sequence leaves the one before it
        leaves = np.concatenate([[0], np.where(differs.any(axis=1), differs.argmax(axis=1), DEPTH)])
        levels = [(np.zeros(1, np.uint8), np.zeros(1, np.int32), np.array([size], np.int32))]
        for depth in range(table.shape[1]):
            starts = np.flatnonzero(leaves <= depth)
            ends = np.append(starts[1:], size)
            chars = table[starts, depth]
            there = chars != 0
            if not there.any():
                break
            levels.append((chars[there], starts[there].astype(np.int32), ends[there].astype(np.int32)))
        firsts, after = [], 1
        for (_, lo, _), following in zip(levels, [*levels[1:], None]):
            firsts.append(after + np.searchsorted(following[1], lo) if following else np.full(len(lo), after))
            after += len(following[1]) if following else 0
        char, lo, hi = (np.concatenate(column) for column in zip(*levels))
        # sentinels, so that the last node has an end of its children too
        first = np.append(np.concatenate(firsts), after).astype(np.int32)
        edges = np.column_stack([lo, hi]).ravel()
        best = np.maximum.reduceat(np.append(zipf, np.float32(0)), edges)[::2].astype(np.float16)
        return cls({"char": char, "lo": lo, "hi": hi, "first": first, "best": best}, zipf)

    def _children(self, nodes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(which of `nodes`, its child) for every child."""
        start = self.first[nodes]
        counts = self.first[nodes + 1] - start
        of = np.repeat(np.arange(len(nodes)), counts)
        return of, np.arange(len(of)) + np.repeat(start - np.cumsum(counts) + counts, counts)

    def walk(self, clicks: list[tuple[int, np.ndarray]], budget: float, edits: tuple | None,
             longer: int, most_edits: int = 1) -> list[tuple[int, bool, int, float]]:
        """Words the clicks may stand for other than what their keys say: (position, whole, keys of the word
        the clicks cover, price), for every whole word and for the `longer` most frequent longer ones of the
        likeliest places.

        clicks: the key hit and the price of every key (by its byte) for it, inf for those too far away.
        budget: what all the misses of a word may cost. edits: (a click missing, missing after the same key,
        one too many, the same key twice, two swapped or None), at most `most_edits` in a word and never at
        the first click (but for a swap); None for no edits.
        """
        none = np.zeros(0, np.intp), np.zeros(0, np.float32), np.zeros(0, bool), np.zeros(0, np.uint8), np.zeros(0, np.uint8)
        here = np.zeros(1, np.intp), np.zeros(1, np.float32), np.zeros(1, bool), np.zeros(1, np.uint8), np.zeros(1, np.uint8)
        swapped = none   # places two clicks on
        for at, (key, prices) in enumerate(clicks):
            ahead, swapped = [swapped], none
            if edits is not None:
                missed, missed_same, extra, extra_same, swap = edits
                plain = here[3] < most_edits
                if at and plain.any():
                    previous = clicks[at - 1][0]
                    nodes, price, _, edited, depth = (a[plain] for a in here)
                    cost = price + (extra_same if key == previous else extra)
                    fits = cost <= budget
                    sure = np.ones(int(fits.sum()), bool)
                    ahead.append((nodes[fits], cost[fits], sure, edited[fits] + 1, depth[fits]))
                    of, child = self._children(nodes)
                    cost = price[of] + np.where(self.char[child] == previous, missed_same, missed)
                    fits = cost <= budget
                    sure = np.ones(int(fits.sum()), bool)
                    skipped = (child[fits], cost[fits].astype(np.float32), sure, edited[of[fits]] + 1,
                               depth[of[fits]] + 1)
                if swap is not None and at + 1 < len(clicks) and clicks[at + 1][0] != key and plain.any():
                    nodes, price, _, edited, depth = (a[plain] for a in here)
                    for wanted in (clicks[at + 1][0], key):
                        of, child = self._children(nodes)
                        match = self.char[child] == wanted
                        nodes, price = child[match], price[of[match]]
                        edited, depth = edited[of[match]], depth[of[match]] + 1
                    fits = price + swap <= budget
                    sure = np.ones(int(fits.sum()), bool)
                    swapped = nodes[fits], price[fits] + np.float32(swap), sure, edited[fits] + 1, depth[fits]
                if at and plain.any():
                    here = tuple(np.concatenate(parts) for parts in zip(here, skipped))
            nodes, price, changed, edited, depth = here
            of, child = self._children(nodes)
            chars = self.char[child]
            cost = price[of] + prices[chars]
            fits = cost <= budget
            of = of[fits]
            ahead.append((child[fits], cost[fits].astype(np.float32), changed[of] | (chars[fits] != key),
                          edited[of], depth[of] + 1))
            here = tuple(np.concatenate(parts) for parts in zip(*ahead))
            if len(here[0]) > MAX_PLACES:
                keep = np.argpartition(here[1], MAX_PLACES)[:MAX_PLACES]
                here = tuple(a[keep] for a in here)
        changed = here[2]
        nodes, price, depth = here[0][changed], here[1][changed], here[4][changed]
        if not len(nodes):
            return []
        # one way to each place is enough: the cheapest
        order = np.lexsort((price, nodes))
        order = order[np.concatenate([[True], nodes[order][1:] != nodes[order][:-1]])]
        nodes, price, depth = nodes[order], price[order], depth[order]
        lo, hi, child = self.lo[nodes], self.hi[nodes], self.first[nodes]
        inner = self.first[nodes + 1] > child
        middle = np.where(inner, self.lo[np.minimum(child, len(self.lo) - 1)], hi)   # whole words come first
        counts = middle - lo
        of = np.repeat(np.arange(len(nodes)), counts)
        place = np.arange(len(of)) + np.repeat(lo - np.cumsum(counts) + counts, counts)
        if len(place) > 60:
            top = np.argpartition(price[of] - self.zipf[place], 60)[:60]
            of, place = of[top], place[top]
        found = [(p, True, d, c) for p, d, c in zip(place.tolist(), depth[of].tolist(), price[of].tolist())]
        if longer:
            open_ = np.flatnonzero(hi > middle)
            if len(open_) > LONGER_FROM:
                open_ = open_[np.argpartition(price[open_] - self.best[nodes[open_]], LONGER_FROM)[:LONGER_FROM]]
            for i in open_.tolist():
                a, b = int(middle[i]), int(hi[i])
                z = self.zipf[a:b]
                top = np.argpartition(-z, longer)[:longer] if b - a > longer else np.arange(b - a)
                found += [(a + j, False, int(depth[i]), float(price[i])) for j in top.tolist()]
        return found
