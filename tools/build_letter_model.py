"""Build wodzik/data/<lang>.letters.npz: which key a swipe visits next after the three before it.

From the shipped word lists (wodzik/data/<lang>.tsv), each word once, as the keys its swipe visits
(path_key of the folded word: no diacritics, no doubled letters). Interpolated absolute discounting
down to single letters. Stored as float16 log chances, (27 ** 3 contexts, 27 symbols): symbol 0 is
the start of the word in a context and its end as the next symbol, 1-26 are a-z.
Used by engine/spell.py to read a swipe the dictionary has no word for.
Usage: python tools/build_letter_model.py [pl en]
"""
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import wodzik  # noqa: E402,F401  (before numpy: it limits the threads numpy starts)
import numpy as np  # noqa: E402

from wodzik.engine.spell import ORDER, SYMBOLS  # noqa: E402
from wodzik.engine.swipe import path_key  # noqa: E402
from wodzik.engine.textutil import fold  # noqa: E402

DATA = ROOT / "wodzik" / "data"
DISCOUNT = 0.75


def keys_of(lang: str) -> set[str]:
    keys = set()
    for line in (DATA / f"{lang}.tsv").open(encoding="utf-8"):
        word = line.split("\t", 1)[0]
        key = path_key(fold(word.lower()))
        if key.isascii() and key.isalpha():
            keys.add(key)
    return keys


def build(keys: set[str]) -> np.ndarray:
    # counts[n][context of n symbols][next symbol], symbols as 0 (start/end) and 1-26
    counts = [defaultdict(lambda: np.zeros(SYMBOLS)) for _ in range(ORDER)]
    for key in keys:
        codes = [0] * (ORDER - 1) + [ord(c) - 96 for c in key] + [0]
        for i in range(ORDER - 1, len(codes)):
            for n in range(ORDER):
                counts[n][tuple(codes[i - n:i])][codes[i]] += 1
    lower = np.full(SYMBOLS, 1.0 / SYMBOLS)
    tables = {(): None}
    for n in range(ORDER):
        level = {}
        for context, row in counts[n].items():
            below = lower if n == 0 else tables_below(tables, context[1:], lower)
            total = row.sum()
            level[context] = np.maximum(row - DISCOUNT, 0) / total + DISCOUNT * (row > 0).sum() / total * below
        tables = {"level": n, "prev": tables, "rows": level}
    out = np.empty((SYMBOLS ** (ORDER - 1), SYMBOLS), dtype=np.float32)
    for index in range(len(out)):
        context = tuple((index // SYMBOLS ** p) % SYMBOLS for p in reversed(range(ORDER - 1)))
        out[index] = tables_below(tables, context, lower)
    return np.log(out)


def tables_below(tables, context: tuple, lower: np.ndarray) -> np.ndarray:
    """The chances after `context` from the highest level that knows it (or its shorter ends)."""
    while tables and "rows" in tables:
        n = tables["level"]
        tail = context[len(context) - n:] if n else ()
        if len(tail) == n and tail in tables["rows"]:
            return tables["rows"][tail]
        tables = tables["prev"]
    return lower


def main() -> None:
    for lang in sys.argv[1:] or ["pl", "en"]:
        keys = keys_of(lang)
        table = build(keys)
        out = DATA / f"{lang}.letters.npz"
        np.savez_compressed(out, log=table.astype(np.float16), order=ORDER)
        print(f"{lang}: {len(keys)} keys -> {out.name}, {out.stat().st_size // 1024} kB")


if __name__ == "__main__":
    main()
