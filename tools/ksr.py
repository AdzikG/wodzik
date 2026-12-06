"""Keystroke savings rate of the predictor on the test sentences (no window needed).

Simulates a user who clicks letters without diacritics and takes a word from the
suggestion bar as soon as it shows up. Baseline: one click per character.
The user's own history is not loaded, so real typing saves somewhat more.
Usage: python tools/ksr.py [slots] [--ngrams DIR]     slots: how many suggestions the user looks at (default 15,
       the whole bar); --ngrams: pairs and triples from DIR instead of the shipped ones (see nextword.py)
"""
import re
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wodzik.engine import code  # noqa: E402
from wodzik.engine.predictor import Predictor  # noqa: E402
from wodzik.engine.textutil import CODE_BREAKS, context_of, fold  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import nextword  # noqa: E402

LANGUAGE = {"potoczne": "pl", "formalne": "pl", "english": "en", "kod": "en"}
WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")


def word_cost(predictor: Predictor, word: str, context: str | None, times: list[float],
              slots: int) -> tuple[int, bool]:
    """Clicks needed for the word plus the space after it, and whether the bar helped."""
    plain = fold(word)
    plain = word[0] + plain[1:] if word[0].isupper() else plain  # capitals come from auto-shift
    for n in range(0, len(plain)):
        start = time.perf_counter()
        found = predictor.suggest(plain[:n], slots, context)
        times.append(time.perf_counter() - start)
        if n == 0 and word[0].isupper():
            found = [w[0].upper() + w[1:] for w in found]
        if word in found:
            return n + 1, True       # n letters + one click on the bar (space is automatic)
    return len(plain) + 1, False     # every letter + space


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    groups = yaml.safe_load((ROOT / "wodzik" / "data" / "sentences.yaml").read_text(encoding="utf-8"))
    predictor = Predictor.load()
    args = sys.argv[1:]
    if folder := nextword.option(args, "--ngrams"):
        nextword.use_ngrams(predictor, folder)
        print(f"n-grams: {folder}")
    slots = int(args[0]) if args else 15
    print(f"suggestions looked at: {slots}")
    times: list[float] = []
    print(f"{'group':<26}{'baseline':>9}{'clicks':>8}{'KSR':>8}{'words from bar':>17}")
    for group, sentences in groups.items():
        runs = [(group, LANGUAGE.get(group, "en"), None)]
        if group.startswith("kod"):   # code: the English dictionary of the text mode against the code mode
            lang_id = group.split("-", 1)[1] if "-" in group else "python"
            runs = [(f"{group} (tryb tekst)", "en", None), (f"{group} (tryb kod)", "en", lang_id)]
        for label, mode, lang_id in runs:
            predictor.set_code(code.lexicon(code.LANGUAGES[lang_id]) if lang_id else None)
            predictor.set_mode(mode)
            baseline = clicks = picked = total = 0
            for sentence in sentences:
                words = WORD.findall(sentence)
                others = len(sentence) - sum(len(w) for w in words) - sentence.count(" ")
                baseline += len(sentence) + 1
                clicks += others
                for match in WORD.finditer(sentence):
                    before = sentence[:match.start()]
                    context = context_of(before, "_0123456789", CODE_BREAKS) if lang_id else context_of(before)
                    cost, hit = word_cost(predictor, match.group(), context, times, slots)
                    clicks += cost
                    picked += hit
                    total += 1
            print(f"{label:<26}{baseline:>9}{clicks:>8}{1 - clicks / baseline:>8.1%}{picked:>10}/{total}")
    predictor.set_code(None)
    times.sort()
    print(f"suggest(): median {times[len(times) // 2] * 1000:.2f} ms, "
          f"p99 {times[int(len(times) * 0.99)] * 1000:.2f} ms, max {times[-1] * 1000:.2f} ms")


if __name__ == "__main__":
    main()
