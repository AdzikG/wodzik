"""Build wodzik/data/<lang>.tsv: wordfreq frequencies filtered by a Hunspell dictionary.

wordfreq (subtitles, Wikipedia, web, news; data CC BY-SA 4.0) gives frequencies
but contains misspellings such as "prosze". Hunspell decides what is a real word
and restores the capital letter of proper nouns ("warszawa" -> "Warszawa").

Inputs (not in git), from https://github.com/LibreOffice/dictionaries:
    tools/hunspell/pl_PL.{dic,aff}, tools/hunspell/en_US.{dic,aff}
Usage: python tools/build_dicts.py        (takes several minutes)
"""
import re
import sys
from pathlib import Path

from spylls.hunspell import Dictionary
from wordfreq import get_frequency_dict, zipf_frequency

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wodzik.engine.textutil import fold  # noqa: E402

OUT = ROOT / "wodzik" / "data"
HUNSPELL = {"pl": "pl_PL", "en": "en_US"}
PATTERNS = {"pl": re.compile(r"[a-ząćęłńóśźż]+"), "en": re.compile(r"[a-z]+(?:'[a-z]+)?")}
ONE_LETTER = {"pl": set("aiouwz"), "en": {"a", "i"}}
MIN_ZIPF = {"pl": 1.0, "en": 1.6}
# Words Hunspell does not know (slang, brands) are kept only when this common.
MIN_ZIPF_UNKNOWN = {"pl": 4.3, "en": 3.6}


def build(lang: str) -> list[tuple[str, float]]:
    speller = Dictionary.from_files(str(ROOT / "tools" / "hunspell" / HUNSPELL[lang]))
    accepted: dict[str, float] = {}
    unknown: dict[str, float] = {}
    for word in get_frequency_dict(lang, wordlist="large"):
        if not PATTERNS[lang].fullmatch(word):
            continue
        if len(word) == 1 and word not in ONE_LETTER[lang]:
            continue
        zipf = zipf_frequency(word, lang, wordlist="large")
        if zipf < MIN_ZIPF[lang]:
            continue
        capitalized = word[0].upper() + word[1:]
        if lang == "en" and (word == "i" or word.startswith("i'")):
            accepted[capitalized] = zipf  # Hunspell accepts "i" as a numeral; the pronoun is what people type
        elif speller.lookup(word):
            accepted[word] = zipf
        elif speller.lookup(capitalized):
            accepted[capitalized] = zipf
        else:
            unknown[word] = zipf

    # An unknown word that folds to a real one is a misspelling of it ("moze", "dont").
    real_folds = {fold(w) for w in accepted}
    for word, zipf in unknown.items():
        if zipf >= MIN_ZIPF_UNKNOWN[lang] and fold(word) not in real_folds:
            accepted[word] = zipf
    return sorted(accepted.items(), key=lambda kv: (fold(kv[0]), kv[0]))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for lang in sys.argv[1:] or ("pl", "en"):
        entries = build(lang)
        with open(OUT / f"{lang}.tsv", "w", encoding="utf-8", newline="\n") as fh:
            for word, zipf in entries:
                fh.write(f"{word}\t{zipf:.2f}\n")
        print(f"{lang}: {len(entries)} words", flush=True)


if __name__ == "__main__":
    main()
