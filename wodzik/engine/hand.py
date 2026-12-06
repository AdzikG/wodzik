"""How this user's hand swipes: where the path starts and ends next to the keys it aims at.

A habit of aiming low, of stopping early, or a hand that trembles puts the path beside the key centres the
decoder expects. Only distances are kept, never words, and they are used only once they are clear and steady:
a hand that aims well is decoded exactly as before.
"""
import random
from collections import deque

import numpy as np

KEEP = 300              # swipes remembered
ENOUGH = 30             # ... before anything is used
FAR = 1.2               # further from the key than this (key widths) was another word, not a habit
SHIFT_MIN = 0.12        # a steady offset smaller than this is left alone
SHORT_MIN = 0.25        # ... and stopping short of, or passing, the last key by less than this
CERTAIN = 4.0           # ... or one not this many standard errors from none
STRETCH = 1.2           # the last part of the path, in key widths, that is moved when it stops short
SPREAD_TYPICAL, SPREAD_WIDE = 0.30, 0.40   # scatter around the keys: the tolerance grows from the first
TOLERANCE_MAX = 1.8                        # ... and reaches this at the second


class Hand:
    def __init__(self):
        # (start x, start y, end x, end y, how far past the last key) of each swipe, from the keys meant
        self._swipes: deque[tuple[float, ...]] = deque(maxlen=KEEP)
        self.tolerance = 1.0   # how much further from the keys than usual the path may lie
        self._habit: tuple[tuple[float, float], float] = (0.0, 0.0), 0.0   # one value: decoding runs on two threads

    def dump(self) -> list[list[float]]:
        """For the file: each distance in an order of its own, so no row belongs to one word."""
        columns = [random.sample(column, len(column)) for column in zip(*self._swipes)]
        return [[round(v, 2) for v in row] for row in zip(*columns)]

    def load(self, rows) -> None:
        self._swipes.clear()
        for row in rows if isinstance(rows, list) else ():
            if isinstance(row, list) and len(row) == 5 and all(
                    isinstance(v, (int, float)) and abs(v) <= FAR for v in row):
                self._swipes.append(tuple(map(float, row)))
        self._update()

    def clear(self) -> None:
        self.load([])

    def learn(self, path, key: str, centers: np.ndarray) -> bool:
        """A swipe along `path` was meant as the keys `key` (swipe.path_key); centers: (26, 2), a to z.
        False if it tells nothing about the hand."""
        if len(key) < 2:
            return False
        first, before, last = (centers[ord(ch) - 97] for ch in (key[0], key[-2], key[-1]))
        start, end = np.asarray(path[0]) - first, np.asarray(path[-1]) - last
        if max(np.hypot(*start), np.hypot(*end)) > FAR:
            return False
        way = last - before
        self._swipes.append((*start.tolist(), *end.tolist(), float(end @ way / np.hypot(*way))))
        self._update()
        return True

    def _update(self) -> None:
        shift, short, tolerance = np.zeros(2), 0.0, 1.0
        if len(self._swipes) >= ENOUGH:
            data = np.array(self._swipes)
            middle = np.median(data, axis=0)   # medians: a few misread words do not count
            spread = 1.48 * np.median(np.abs(data - middle), axis=0)   # as a standard deviation
            error = 1.25 * spread / np.sqrt(len(data))
            steady = np.abs(middle) > CERTAIN * error
            shift = np.where(steady[:2] & (np.abs(middle[:2]) > SHIFT_MIN), middle[:2], 0.0)
            if not shift.any() and steady[4] and abs(middle[4]) > SHORT_MIN:
                short = float(middle[4])
            wide = (float(np.sqrt(np.mean(spread[:4] ** 2))) - SPREAD_TYPICAL) / (SPREAD_WIDE - SPREAD_TYPICAL)
            tolerance += (TOLERANCE_MAX - 1.0) * min(1.0, max(0.0, wide))
        self._habit, self.tolerance = ((float(shift[0]), float(shift[1])), short), tolerance

    def correct(self, path: np.ndarray, ended: bool = True) -> np.ndarray:
        """The path as a hand without these habits would have drawn it. ended: it stops at the last letter."""
        shift, short = self._habit
        if any(shift):
            return path - np.array(shift, dtype=path.dtype)
        if short and ended:
            way = path[-1] - path[-min(len(path), 12)]
            size = float(np.hypot(*way))
            if size > 0.05:
                steps = np.hypot(*np.diff(path, axis=0).T)
                rest = np.concatenate([np.cumsum(steps[::-1])[::-1], [0.0]])
                part = np.clip(1 - rest / STRETCH, 0, 1)[:, None]
                return (path - way / size * short * part).astype(path.dtype)
        return path
