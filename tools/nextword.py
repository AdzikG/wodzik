"""How often the suggestion bar holds the word that comes next, on text the model never saw.

Reads build/<lang>.heldout.txt (written by build_ngrams.py) and, for every word, asks for
suggestions twice: before the word is started (next-word guess) and after its first letter.
Compares the model without word triples with a few weights of the triples.
The user's own history is not loaded.
Usage: python tools/nextword.py [lang] [words] [--ngrams DIR] [--heldout NAME]     defaults: pl 5000
  --ngrams DIR     pairs and triples from DIR (e.g. build/ngrams-clean) instead of the shipped ones
  --heldout NAME   build/<lang>.<NAME>.heldout.txt (e.g. tatoeba) instead of the subtitle lines
"""
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import wodzik  # noqa: E402,F401  (before numpy)
from wodzik.engine import predictor as model  # noqa: E402
from wodzik.engine.predictor import Predictor  # noqa: E402
from wodzik.engine.textutil import context_of, fold  # noqa: E402

WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
RANKS = (1, 3, 5, 15)
WEIGHTS = (0.4, 0.6, 0.8)


def option(args: list[str], name: str) -> str | None:
    """Removes --name VALUE from args and returns VALUE."""
    if name not in args:
        return None
    at = args.index(name)
    value = args[at + 1]
    del args[at:at + 2]
    return value


def use_ngrams(predictor: Predictor, folder: str) -> None:
    """Replace the pairs and triples of every language that has files in folder."""
    import numpy as np
    for lang, lex in predictor.lexicons.items():
        path = Path(folder)
        if not path.is_absolute():
            path = ROOT / path
        if not (path / f"{lang}.bigrams.npz").exists():
            continue
        with np.load(path / f"{lang}.bigrams.npz") as data:
            assert int(data["size"]) == len(lex), f"{lang}: built for another dictionary"
            lex.set_bigrams(data["offsets"], data["successors"], data["logp"])
        with np.load(path / f"{lang}.trigrams.npz") as data:
            lex.set_trigrams(data["keys"], data["offsets"], data["successors"], data["logp"])


def cases(lang: str, limit: int, heldout: str | None = None) -> list[tuple[str, object]]:
    """(word, context) pairs from the held-out lines, in reading order."""
    out = []
    name = f"{lang}.{heldout}.heldout.txt" if heldout else f"{lang}.heldout.txt"
    for line in (ROOT / "build" / name).read_text(encoding="utf-8").splitlines():
        line = line.strip().lstrip("-– ")
        for match in WORD.finditer(line):
            context = context_of(line[:match.start()])
            if context is not None:
                out.append((match.group(), context))
            if len(out) >= limit:
                return out
    return out


def evaluate(predictor: Predictor, data, label: str) -> None:
    hits = {"next": [0] * len(RANKS), "1 letter": [0] * len(RANKS)}
    times = []
    for word, context in data:
        target = word.lower()
        for kind, typed in (("next", ""), ("1 letter", fold(word[0]))):
            start = time.perf_counter()
            found = [w.lower() for w in predictor.suggest(typed, 15, context)]
            times.append(time.perf_counter() - start)
            if target in found:
                rank = found.index(target) + 1
                for i, limit in enumerate(RANKS):
                    hits[kind][i] += rank <= limit
    times.sort()
    cells = "  ".join(f"{kind}: " + " ".join(f"{h / len(data):6.1%}" for h in counts) for kind, counts in hits.items())
    print(f"{label:<14}{cells}   median {times[len(times) // 2] * 1000:.2f} ms, "
          f"p99 {times[int(len(times) * 0.99)] * 1000:.2f} ms", flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    folder, heldout = option(args, "--ngrams"), option(args, "--heldout")
    lang = args[0] if args else "pl"
    limit = int(args[1]) if len(args) > 1 else 5000
    predictor = Predictor.load(lang)
    if folder:
        use_ngrams(predictor, folder)
    data = cases(lang, limit, heldout)
    print(f"{lang}: {len(data)} words of {heldout or 'subtitles'}, n-grams {folder or 'shipped'}; share of words found in the top {', '.join(map(str, RANKS))}")
    predictor.trigrams = False
    evaluate(predictor, data, "pairs only")
    predictor.trigrams = True
    for weight in WEIGHTS:
        model.TRIGRAM_WEIGHT = weight
        evaluate(predictor, data, f"triples {weight}")


if __name__ == "__main__":
    main()
