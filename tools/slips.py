"""Clicks that miss their key: does the word still come out? Simulated clicks over words in their context.

Every click scatters around the middle of the key it is meant for. "place" uses where in the key the click
fell, "keys" only which key it was, "before" is the reading without any slips (T9 only). QWERTY is also asked
in the middle of the word, and words with a miss are counted apart.
Usage: python tools/slips.py t9|qwerty [words]     (held-out text of nextword.py, needs build/)
"""
import random
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import wodzik  # noqa: E402,F401  (before numpy's threads start)
from wodzik.engine.letters import letter_click  # noqa: E402
from wodzik.engine.predictor import Predictor  # noqa: E402
from wodzik.engine.t9 import Press, T9Decoder, digits_of, press  # noqa: E402
from wodzik.engine.textutil import LETTER_PLACES, fold  # noqa: E402

import nextword  # noqa: E402

SCATTERS = (0.05, 0.15, 0.2, 0.28)   # in widths of a key; the user's own swipes start 0.15-0.2 of a T9 field off
TOPS = (1, 5, 15)


def click_t9(digit: str, scatter: float, rng: random.Random) -> tuple[str, tuple[float, float]]:
    row, column = divmod(int(digit) - 1, 3)
    while True:
        x, y = column + 0.5 + rng.gauss(0, scatter), row + 0.5 + rng.gauss(0, scatter)
        if 0 <= x < 3 and 0 <= y < 3 and (int(x), int(y)) != (0, 0):   # 1 is no letter field
            return str(int(y) * 3 + int(x) + 1), (x - int(x) - 0.5, y - int(y) - 0.5)


class Score:
    def __init__(self) -> None:
        self.places: list[int] = []
        self.times: list[float] = []

    def add(self, words: list[str], meant: str, seconds: float) -> None:
        low = [w.lower() for w in words]
        self.places.append(low.index(meant) if meant in low else 99)
        self.times.append(seconds)

    def told(self) -> str:
        n = len(self.places)
        tops = "  ".join(f"top-{t} {sum(p < t for p in self.places) / n:6.1%}" for t in TOPS)
        return f"{tops}   {1000 * np.median(self.times):5.2f} ms, p95 {1000 * np.percentile(self.times, 95):5.2f}"


def t9(cases: list[tuple[str, object]], predictor: Predictor) -> None:
    decoder = T9Decoder(predictor)
    decoder.prepare(predictor.active)

    def read(presses: list[Press], context) -> list[str]:
        first, words = decoder.read(presses, 15, context)
        shown = [first.word] if first is not None and first.whole else []   # a beginning is not the word yet
        return list(dict.fromkeys(shown + words))

    def before(keys: str, context) -> list[str]:
        exact, longer = decoder.candidates(keys, 15, context)
        return exact + longer

    def line(label: str, sample, reader) -> None:
        score = Score()
        for (word, context), clicked in sample:
            start = time.perf_counter()
            words = reader(clicked, context)
            score.add(words, word, time.perf_counter() - start)
        print(f"  {label:<8}{score.told()}")

    for scatter in SCATTERS:
        rng = random.Random(1)
        sample = [(case, [click_t9(d, scatter, rng) for d in digits_of(case[0])]) for case in cases]
        missed = sum("".join(d for d, _ in clicked) != digits_of(case[0]) for case, clicked in sample)
        print(f"scatter {scatter}: {missed / len(cases):.0%} of words with a miss")
        line("before", sample, lambda c, context: before("".join(d for d, _ in c), context))
        line("keys", sample, lambda c, context: read([press(d) for d, _ in c], context))
        line("place", sample, lambda c, context: read([press(d, at) for d, at in c], context))
    for name in ("missing", "double"):
        rng, sample = random.Random(2), []
        for case in cases:
            keys = digits_of(case[0])
            if len(keys) < 5:
                continue
            at = rng.randrange(1, len(keys))
            sample.append((case, keys[:at] + keys[at + 1:] if name == "missing" else keys[:at] + keys[at - 1:]))
        print(f"one click {name}: {len(sample)} words")
        line("before", sample, before)
        line("keys", sample, lambda keys, context: read([press(d) for d in keys], context))


def click_letter(letter: str, scatter: float, rng: random.Random) -> tuple[str, tuple[float, float]]:
    """scatter: in key widths; up and down it is 0.7 of that, as in the recorded swipe starts."""
    while True:
        x = LETTER_PLACES[letter][0] + rng.gauss(0, scatter)
        y = LETTER_PLACES[letter][1] + rng.gauss(0, 0.7 * scatter)
        for hit, (a, b) in LETTER_PLACES.items():
            if abs(x - a) <= 0.5 and abs(y - b) <= 0.5:
                return hit, (x - a, y - b)


def qwerty(cases: list[tuple[str, object]], predictor: Predictor) -> None:
    cases = [case for case in cases if len(case[0]) > 2]
    predictor.suggest("start", 15)   # the tree of the letters is loaded at the first use
    for scatter in SCATTERS:
        rng = random.Random(1)
        sample = [(case, [click_letter(ch, scatter, rng) for ch in fold(case[0])]) for case in cases]
        for part in ("the whole word", "half of it"):
            print(f"scatter {scatter}, {part}")
            for label in ("keys", "place"):
                hit, missed = Score(), Score()
                for (word, context), clicked in sample:
                    if part == "half of it":
                        clicked = clicked[:max(3, len(clicked) // 2)]
                    typed = "".join(ch for ch, _ in clicked)
                    clicks = [letter_click(ch, at) for ch, at in clicked] if label == "place" else None
                    start = time.perf_counter()
                    words = predictor.suggest(typed, 15, context, clicks)
                    spent = time.perf_counter() - start
                    (hit if fold(word).startswith(typed) else missed).add(words, word, spent)
                print(f"  {label:<6} no miss {hit.told()}")
                if missed.places:
                    print(f"         {len(missed.places) / len(cases):6.1%} missed {missed.told()}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if not args or args[0] not in LAYOUTS:
        sys.exit(__doc__)
    predictor = Predictor.load()
    known = predictor.active[0]
    cases = [(word.lower(), context) for word, context in nextword.cases("pl", 4 * int((args + ["1000"])[1]), "tatoeba")
             if digits_of(word).isdigit() and fold(word).isalpha() and len(word) > 1 and word in known]
    LAYOUTS[args[0]](cases[:int((args + ["1000"])[1])], predictor)


LAYOUTS = {"t9": t9, "qwerty": qwerty}

if __name__ == "__main__":
    main()
