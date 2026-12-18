"""T9: one key press per letter on eight keys; the dictionary works out the word, also when some clicks missed."""
from functools import lru_cache
from math import log, log10
from typing import NamedTuple

import numpy as np

from .keytree import KeyTree
from .lexicon import Lexicon, load_cached, save_cached
from .swipe import _rate
from .textutil import fold

T9_KEYS = {"2": "abc", "3": "def", "4": "ghi", "5": "jkl", "6": "mno", "7": "pqrs", "8": "tuv", "9": "wxyz"}
# Polish letters live on the key of their base letter; shown on the keys, matched through fold()
T9_POLISH = {"2": "ąć", "3": "ę", "5": "ł", "6": "ńó", "7": "ś", "9": "źż"}
_TO_DIGITS = str.maketrans({ch: digit for digit, letters in T9_KEYS.items() for ch in letters})
T9_SIGMA, T9_END_RADIUS = 0.5, 1.7   # swipe tolerances for fields 2.4 keys wide (see SwipeDecoder)
KEY_WIDTH = 24        # digits kept per word; longer sequences match on this prefix
CONTINUED = 500       # completions searched for those that go on from given letters
EXACT_LIMIT = 40      # words of exactly the typed length that get scored
EXACT_BONUS = 2.5     # zipf steps by which a complete word beats the beginning of a longer one
# Missed clicks, priced in zipf steps (measured in the Android version, checked here with tools/slips.py)
SIDE_SLIP, CORNER_SLIP = 2.1, 2.7   # a click in the very middle of a field meant for the one beside it, or across a corner
MOST_DOUBT = 1.5      # the field that was hit never costs more
MISSED, REPEAT = 2.8, 2.2   # a click missing or one too many; the same of the key clicked just before (a double click)
EDIT_FROM = 4         # clicks from which one may be missing or too many
HABIT_FROM = 4        # clicks from which a longer word the user types often has its place in the bar
ONE_SLIP, TWO_SLIPS = 2.9, 4.5   # what the misses of a word may cost in all: up to 4 clicks, longer
DOUBT = 1.0           # below it a click was so near the edge that another reading may be typed by itself
SLIP_LONGER = 4       # longer words looked at for each way the clicks may be read
CLICK_SCATTER = 0.2   # of clicks around the middle of a field, in its widths and heights (recorded swipe starts)


def digits_of(word: str) -> str:
    """The key sequence of a word: 'żółw' -> '9659'."""
    return fold(word).translate(_TO_DIGITS)


class Press(NamedTuple):
    """A click on a field: its digit, what it costs to have meant it, and the same for every key (by its byte)."""
    digit: str
    price: float
    prices: np.ndarray


def press(digit: str, at: tuple[float, float] | None = None) -> Press:
    """A click on the field `digit`, `at` from its centre in widths and heights of the field (0.5 is its edge).

    The likeliest field costs nothing: on the edge both fields do, in the middle of one only the chance of a
    plain mistake is left to the others. Without a place the click counts as one in the middle."""
    return _press(digit, *(round(max(-0.5, min(0.5, v)), 2) for v in at or (0.0, 0.0)))


@lru_cache(maxsize=1024)
def _press(digit: str, x: float, y: float) -> Press:
    unit = 2 * CLICK_SCATTER ** 2 * log(10)
    row, column = divmod(int(digit) - 1, 3)
    own = (x * x + y * y) / unit
    chances = {digit: 1.0}
    for other in T9_KEYS:
        down, across = (a - b for a, b in zip(divmod(int(other) - 1, 3), (row, column)))
        if other == digit or max(abs(down), abs(across)) > 1:
            continue
        away = ((x - across) ** 2 + (y - down) ** 2) / unit
        mistake = SIDE_SLIP if not down or not across else CORNER_SLIP
        chances[other] = 10 ** min(own - away, MOST_DOUBT) + 10 ** -mistake
    best = max(chances.values())
    prices = np.full(256, np.inf, np.float32)
    for other, chance in chances.items():
        prices[ord(other)] = log10(best / chance)
    return Press(digit, log10(best), prices)


class Reading(NamedTuple):
    """A word the clicks may stand for; its first `letters` letters are typed. guess: some click was read as
    another one; price: of the misses."""
    word: str
    score: float
    whole: bool
    guess: bool
    price: float
    letters: int


class T9Index:
    """Words of one lexicon sorted by key sequence, so every typed prefix is one contiguous range."""

    def __init__(self, lex: Lexicon):
        saved = load_cached(lex, "t9")
        if saved is not None and len(saved.get("keys", ())) and int(saved["size"]) == len(lex):
            self.keys, self.lengths, self.order, self.zipf = (saved[n] for n in ("keys", "lengths", "order", "zipf"))
            return
        digits = "\n".join(lex.folds).translate(_TO_DIGITS).split("\n") if lex.folds else []
        entries = sorted((d, i) for i, (d, f) in enumerate(zip(digits, lex.folds)) if f.isascii() and f.isalpha())
        self.keys = np.array([d for d, _ in entries], dtype=f"S{KEY_WIDTH}")
        self.lengths = np.array([len(d) for d, _ in entries], dtype=np.int16)
        self.order = np.array([i for _, i in entries], dtype=np.int32)
        self.zipf = lex.zipf[self.order] if len(entries) else np.zeros(0, dtype=np.float32)
        save_cached(lex, "t9", keys=self.keys, lengths=self.lengths, order=self.order, zipf=self.zipf,
                    size=np.int64(len(lex)))

    def tree(self, lex: Lexicon) -> KeyTree:
        if getattr(self, "_tree", None) is None:
            saved = load_cached(lex, "t9tree")
            if saved is not None and all(name in saved for name in KeyTree.FIELDS):
                self._tree = KeyTree(saved, self.zipf)
            else:
                self._tree = KeyTree.build(self.keys, self.zipf)
                save_cached(lex, "t9tree", **self._tree.arrays())
        return self._tree

    def span(self, sequence: str) -> tuple[int, int]:
        prefix = sequence[:KEY_WIDTH].encode("ascii")
        return int(np.searchsorted(self.keys, prefix)), int(np.searchsorted(self.keys, prefix + b"\xff"))


class T9Decoder:
    def __init__(self, predictor):
        self.predictor = predictor

    @staticmethod
    def index_for(lex: Lexicon) -> T9Index:
        index = getattr(lex, "_t9_index", None)
        if index is None:
            index = lex._t9_index = T9Index(lex)
        return index

    def prepare(self, lexicons) -> None:
        for lex in lexicons:
            index = self.index_for(lex)
            if len(index.keys):
                index.tree(lex)

    def candidates(self, sequence: str, k: int = 5, context: str | None = None) -> tuple[list[str], list[str]]:
        """(words with exactly this key sequence, longer words that start with it), each best first."""
        exact, longer = self._scored(sequence, k, context)
        return _ranked(exact, k), _ranked(longer, k)

    def is_word(self, sequence: str) -> bool:
        """Some word has exactly this key sequence."""
        for lex in self.predictor.active:
            index = self.index_for(lex)
            lo, hi = index.span(sequence)
            if hi > lo and (index.lengths[lo:hi] == len(sequence)).any():
                return True
        return False

    def read(self, presses: list[Press], k: int, context: str | None, repair: bool = True,
             start: str = "") -> tuple[Reading | None, list[str]]:
        """(the reading to show, words for the bar, best first).

        Words whose keys lie beside those clicked, or with one click more or less, are offered by likelihood.
        They are shown by themselves only when the clicks were doubtful or lead to no word, and never without
        `repair` (the autocorrect setting).
        start: the word goes on from these letters, which already stand in the text: only words that begin so
        are shown (their accents may change when none keeps them: stół, stołu), the others wait in the bar."""
        sequence = "".join(p.digit for p in presses)
        price = sum(p.price for p in presses)
        exact, longer = self._scored(sequence, CONTINUED if start else k, context)
        guesses = self._guesses(presses, context)
        if not start:
            return self._choose(exact, longer, guesses, k, price, len(presses), repair)
        for begins in (lambda w: w.lower().startswith(start.lower()), lambda w: fold(w).startswith(fold(start))):
            on = [{w: s for w, s in found.items() if begins(w)} for found in (exact, longer)]
            if any(on):
                break
        meant = [g for g in guesses if begins(g.word) and g.letters > len(start)]
        first, words = self._choose(*on, meant, k, price, len(presses), repair)
        others = self._choose(exact, longer, guesses, k, price, len(presses), repair)[1]
        return first, list(dict.fromkeys(words + others))[:k]

    def _choose(self, exact: dict[str, float], longer: dict[str, float], guesses: list[Reading], k: int, price: float,
                count: int, repair: bool) -> tuple[Reading | None, list[str]]:
        whole = [Reading(w, exact[w] + EXACT_BONUS - price, True, False, price, count) for w in _ranked(exact, k)]
        begun = [Reading(w, longer[w] - price, False, False, price, count) for w in _ranked(longer, k)]
        # a longer word counted as the user's own waits in the bar: on the screen it would put its beginning in place
        # of a whole word, and Space would leave that (zast for żart)
        starts = [r for r in begun if not self.predictor.often(r.word, 1)] if whole else begun
        first = max(whole[:1] + starts[:1], key=lambda r: r.score, default=None)
        if repair:
            doubtful = next((g for g in guesses if first is None or g.price - price < DOUBT), None)
            if doubtful is not None and (first is None or doubtful.score > first.score):
                first = doubtful
        # completions of what is on the screen come before those that read the keys differently:
        # after key 9 shows "w", words in w- are offered ahead of words in z-
        shown = fold(letters_prefix(first.word, first.letters)) if first else ""
        begun.sort(key=lambda r: not fold(r.word).startswith(shown))   # stable: likelihood order is kept within
        straight, meant, out = whole + begun, list(guesses), {}
        while straight or meant:
            other = not straight or ((out or not whole) and meant and meant[0].score > straight[0].score)
            out.setdefault((meant if other else straight).pop(0).word)
        words = list(out)
        # whole words come before all the longer ones, so a long word would lie far behind them however often it
        # is typed (9278: żart, wart, was... zastawka): it goes right after the first
        habit = _ranked({w: s for w, s in longer.items() if self.predictor.often(w)}, 1) if count >= HABIT_FROM else []
        if habit and habit[0] not in words[:2]:
            words = [w for w in words if w != habit[0]]
            words.insert(1, habit[0])
        return first, words[:k]

    def repaired(self, presses: list[Press], context: str | None) -> str | None:
        """The likeliest whole word if some of the clicks missed, None when there is none."""
        return next((g.word for g in self._guesses(presses, context) if g.whole), None)

    def _guesses(self, presses: list[Press], context: str | None) -> list[Reading]:
        """Words on keys that differ a little from those clicked, the likeliest first."""
        count = len(presses)
        if not 0 < count < KEY_WIDTH:
            return []
        budget = DOUBT if count < 3 else ONE_SLIP if count < 5 else TWO_SLIPS   # a short word is near half of all short ones
        edits = (MISSED, REPEAT, MISSED, REPEAT, None) if count >= EDIT_FROM else None
        clicks = [(ord(p.digit), p.prices) for p in presses]
        found: dict[str, Reading] = {}
        for lex in self.predictor.active:
            index = self.index_for(lex)
            if not len(index.keys):
                continue
            followers = self.predictor.followers(lex, context)
            for at, whole, letters, price in index.tree(lex).walk(clicks, budget, edits, SLIP_LONGER):
                word = lex.words[int(index.order[at])]
                score = _rate(float(index.zipf[at]), followers, word) + (EXACT_BONUS if whole else 0.0) - price
                if (word not in found or score > found[word].score) and not self.predictor.blocked(word):
                    found[word] = Reading(word, score, whole, True, price, letters)
        return sorted(found.values(), key=lambda r: (-r.score, r.word))

    def _scored(self, sequence: str, k: int, context: str | None) -> tuple[dict[str, float], dict[str, float]]:
        exact: dict[str, float] = {}
        longer: dict[str, float] = {}
        for lex in self.predictor.active:
            index = self.index_for(lex)
            lo, hi = index.span(sequence)
            if hi <= lo:
                continue
            followers = self.predictor.followers(lex, context)
            is_exact = index.lengths[lo:hi] == len(sequence)
            for mask, limit, found in ((is_exact, EXACT_LIMIT, exact), (~is_exact, k * 2, longer)):
                positions = np.flatnonzero(mask)
                if len(positions) > limit:
                    positions = positions[np.argpartition(-index.zipf[lo:hi][positions], limit)[:limit]]
                for pos in positions.tolist():
                    word = lex.words[int(index.order[lo + pos])]
                    if found is longer and self.predictor.blocked(word):
                        continue  # a blocked word is not offered as a completion; its exact keys still type it
                    score = _rate(float(index.zipf[lo + pos]), followers, word)
                    if score > found.get(word, float("-inf")):
                        found[word] = score

        return exact, longer


def _ranked(found: dict[str, float], k: int) -> list[str]:
    return sorted(found, key=lambda w: (-found[w], w))[:k]


def letters_prefix(word: str, count: int) -> str:
    """The start of a word that covers `count` key presses (an apostrophe takes none)."""
    out, letters = [], 0
    for ch in word:
        if letters == count:
            break
        out.append(ch)
        letters += ch != "'"
    return "".join(out)
