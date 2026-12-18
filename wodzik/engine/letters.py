"""Clicks on the letters of QWERTY: which letters a click may have been meant for, and at what price."""
from functools import lru_cache
from math import log, log10
from typing import NamedTuple

import numpy as np

from .textutil import LETTER_PLACES, NEIGHBORS

MISTAKE = 2.5     # zipf steps: a letter beside the one clicked in its very middle
MOST_DOUBT = 1.5  # the letter that was hit never costs more
SCATTER = 0.24, 0.18   # of clicks around the middle of a key, in its widths and heights (recorded swipe starts)
MISSED, EXTRA, SWAPPED = 3.0, 2.5, 2.5   # a letter left out, one too many, two that changed places
EDITS = MISSED, MISSED, EXTRA, EXTRA, SWAPPED   # as KeyTree.walk takes them


class LetterClick(NamedTuple):
    """The character clicked, what it costs to have meant it, and the same for every key (by its byte)."""
    letter: str
    price: float
    prices: np.ndarray


def letter_click(letter: str, at: tuple[float, float] | None = None) -> LetterClick:
    """A click on the key of a plain letter (anything else, _ in code, is taken as it is), `at` from its centre in widths and heights of the key. Between two
    letters both cost next to nothing. Without a place it counts as one in the middle."""
    return _click(letter, *(round(max(-0.5, min(0.5, v)), 1) for v in at or (0.0, 0.0)))


@lru_cache(maxsize=4096)
def _click(letter: str, x: float, y: float) -> LetterClick:
    prices = np.full(256, np.inf, np.float32)
    if letter not in LETTER_PLACES:
        prices[ord(letter)] = 0.0
        return LetterClick(letter, 0.0, prices)
    column, row = LETTER_PLACES[letter]

    def away(other: str) -> float:
        there = LETTER_PLACES[other]
        return (((column + x - there[0]) / SCATTER[0]) ** 2 + ((row + y - there[1]) / SCATTER[1]) ** 2) / (2 * log(10))

    own = away(letter)
    chances = {other: 10 ** min(own - away(other), MOST_DOUBT) + 10 ** -MISTAKE for other in NEIGHBORS[letter]}
    chances[letter] = 1.0
    best = max(chances.values())
    for other, chance in chances.items():
        prices[ord(other)] = log10(best / chance)
    return LetterClick(letter, log10(best), prices)
