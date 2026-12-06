"""T9: one key press per letter on eight keys; the dictionary works out the word."""
import numpy as np

from .lexicon import Lexicon, load_cached, save_cached
from .swipe import _rate
from .textutil import fold

T9_KEYS = {"2": "abc", "3": "def", "4": "ghi", "5": "jkl", "6": "mno", "7": "pqrs", "8": "tuv", "9": "wxyz"}
# Polish letters live on the key of their base letter; shown on the keys, matched through fold()
T9_POLISH = {"2": "ąć", "3": "ę", "5": "ł", "6": "ńó", "7": "ś", "9": "źż"}
_TO_DIGITS = str.maketrans({ch: digit for digit, letters in T9_KEYS.items() for ch in letters})
T9_SIGMA, T9_END_RADIUS = 0.5, 1.7   # swipe tolerances for fields 2.4 keys wide (see SwipeDecoder)
KEY_WIDTH = 24        # digits kept per word; longer sequences match on this prefix
EXACT_LIMIT = 40      # words of exactly the typed length that get scored
EXACT_BONUS = 2.5     # zipf steps by which a complete word beats the beginning of a longer one


def digits_of(word: str) -> str:
    """The key sequence of a word: 'żółw' -> '9659'."""
    return fold(word).translate(_TO_DIGITS)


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
            self.index_for(lex)

    def candidates(self, sequence: str, k: int = 5, context: str | None = None) -> tuple[list[str], list[str]]:
        """(words with exactly this key sequence, longer words that start with it), each best first."""
        exact, longer = self._scored(sequence, k, context)
        return _ranked(exact, k), _ranked(longer, k)

    def display(self, sequence: str, context: str | None = None) -> str | None:
        """The word to show while typing: the likeliest one, complete or not.

        A complete word gets a bonus, but a rare one (kęs) does not hide the common word the
        keys are on the way to (jest); showing its beginning keeps the screen close to the intent.
        """
        exact, longer = self._scored(sequence, 3, context)
        scores = {w: s + EXACT_BONUS for w, s in exact.items()}
        for word, score in longer.items():
            scores.setdefault(word, score)
        return _ranked(scores, 1)[0] if scores else None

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
