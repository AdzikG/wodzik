"""Reading a swipe without a dictionary: the swipe network's letters, kept to likely letter sequences.

The decoder only finds words of its dictionaries. When the network reads a swipe clearly better as some
other letters than as the decoder's best word, those letters may be a word the dictionaries lack (a name,
a new word): the bar offers them, it never types them by itself. A letter model (tools/build_letter_model.py)
keeps the reading to sequences that look like words: the network alone read 28% of the user's recorded
swipes right, with the letter model 54% of words it had never seen (2026-12-11). No Qt here.
"""
import math
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"
ORDER = 4            # the letter model sees the three keys before
SYMBOLS = 27         # 0: the start or end of the word, 1-26: a-z
WIDTH = 12           # readings kept at each point of the path
TOP = 5              # letters tried at each point: the likeliest after the network
SURE_BLANK = 0.98    # a point the network is this sure holds no letter starts no new one
LETTER_WEIGHT = 1.0  # how much the letter model counts against the network
MIN_KEYS = 3         # shorter readings are not offered


class LetterModel:
    """log chance of the next key after the three before it, for one language."""

    def __init__(self, path: Path):
        with np.load(path) as saved:
            self.log = saved["log"]   # float16: 1 MB; a row is read a few hundred times a swipe

    @classmethod
    def load(cls, lang: str) -> "LetterModel | None":
        path = DATA / f"{lang}.letters.npz"
        return cls(path) if path.exists() else None

    def row(self, codes: tuple) -> np.ndarray:
        """log chances of each symbol after the last three codes (0 before the word's start)."""
        a, b, c = (0, 0, 0, *codes)[-3:]
        return self.log[(a * SYMBOLS + b) * SYMBOLS + c]


def free_cost(chances: np.ndarray) -> float:
    """-log of the single likeliest labelling of the path: no word fits the network better than this."""
    return float(-np.log(chances.max(axis=1) + 1e-12).sum())


def spell(chances: np.ndarray, model: LetterModel, k: int = 1) -> list[str]:
    """The k likeliest key sequences (a path_key) for the network's letters() of a path, under the letter
    model: a CTC prefix beam search. A few milliseconds: most points hold no letter and branch nothing."""
    chances = chances.astype(np.float64)
    # prefix (tuple of codes) -> [chance ending in no letter, chance ending in its last letter, letter-model log]
    beams: dict[tuple, list[float]] = {(): [1.0, 0.0, 0.0]}
    for row in chances:
        blank = row[0]
        grown: dict[tuple, list[float]] = {}
        for prefix, (pb, pl, lm) in beams.items():
            last = prefix[-1] if prefix else 0
            entry = grown.setdefault(prefix, [0.0, 0.0, lm])
            entry[0] += (pb + pl) * blank
            if last:
                entry[1] += pl * row[last]
        if blank < SURE_BLANK:
            letters = np.argpartition(-row[1:], TOP)[:TOP] + 1
            for prefix, (pb, pl, lm) in beams.items():
                last = prefix[-1] if prefix else 0
                after = model.row(prefix)
                for code in letters.tolist():
                    new = prefix + (code,)
                    entry = grown.get(new)
                    if entry is None:
                        entry = grown[new] = [0.0, 0.0, lm + LETTER_WEIGHT * float(after[code])]
                    entry[1] += (pb if code == last else pb + pl) * row[code]
        ranked = sorted(grown.items(), key=lambda kv: math.log(kv[1][0] + kv[1][1] + 1e-300) + kv[1][2],
                        reverse=True)[:WIDTH]
        total = sum(v[0] + v[1] for _, v in ranked) or 1.0
        beams = {p: [v[0] / total, v[1] / total, v[2]] for p, v in ranked}
    ends = sorted(((math.log(v[0] + v[1] + 1e-300) + v[2] + LETTER_WEIGHT * float(model.row(p)[0]), p)
                   for p, v in beams.items() if p), reverse=True)
    return ["".join(chr(96 + c) for c in p) for _, p in ends[:k]]
