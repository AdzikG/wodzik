"""Frequency dictionary of one language with prefix lookup on diacritic-folded forms."""
import os
import re
import tempfile
from bisect import bisect_left
from pathlib import Path

import numpy as np

from .keytree import DEPTH, KeyTree
from .textutil import START, fold

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


CACHE_DIR = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "Wodzik" / "cache"
CACHE_VERSION = 1   # raise when the layout of a cached index changes


def _cache_name(lex: "Lexicon", kind: str) -> str:
    return f"{kind}-{lex.cache_key}-v{CACHE_VERSION}.npz"


def load_cached(lex: "Lexicon", kind: str) -> dict | None:
    """Arrays of an index saved for this exact dictionary file, or None.

    Indexes are derived from the shipped dictionaries only; nothing about the user is cached.
    """
    if lex.cache_key is None:
        return None
    path = CACHE_DIR / _cache_name(lex, kind)
    try:
        # opened here: numpy leaves its own handle open on a damaged file, which could not be deleted then
        with open(path, "rb") as fh, np.load(fh, allow_pickle=False) as data:   # numbers only, never code
            return {name: data[name] for name in data.files}
    except FileNotFoundError:
        return None
    except Exception:   # damaged (BadZipFile, a cut file...): built again and saved over it
        try:
            path.unlink()
        except OSError:
            pass
        return None


def save_cached(lex: "Lexicon", kind: str, **arrays) -> None:
    if lex.cache_key is None:
        return
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_DIR / f"{kind}-{lex.cache_key}.tmp.npz"
        np.savez(tmp, **arrays)
        tmp.replace(CACHE_DIR / _cache_name(lex, kind))
    except OSError:
        pass  # the cache is only a shortcut


def dictionary_key(lang: str) -> str:
    """Names the version of a shipped dictionary file; its cached indexes carry it."""
    stat = (DATA_DIR / f"{lang}.tsv").stat()
    return f"{lang}-{stat.st_size}-{stat.st_mtime_ns}"


_CACHE_FILE = re.compile(r"^.+-([a-z]{2})-(\d+-\d+)-v(\d+)\.npz$")


def prune_cache() -> None:
    """Delete cached indexes of earlier versions of the dictionaries (60 MB a version) and leftovers
    of a save cut short: they are never read again. Indexes of a language not used yet stay."""
    try:
        files = list(CACHE_DIR.iterdir())
    except OSError:
        return
    current: dict[str, str] = {}
    for path in files:
        match = _CACHE_FILE.match(path.name)
        stale = path.name.endswith(".tmp.npz")
        if match and not stale:
            lang = match.group(1)
            if lang not in current:
                try:
                    current[lang] = dictionary_key(lang)
                except OSError:
                    current[lang] = ""   # no such dictionary any more
            stale = f"{lang}-{match.group(2)}" != current[lang] or int(match.group(3)) != CACHE_VERSION
        if stale:
            try:
                path.unlink()
            except OSError:
                pass


class Lexicon:
    """Words sorted by folded form, so every prefix is one contiguous slice."""

    cache_key: str | None = None   # identifies the dictionary file an index may be cached for

    def __init__(self, entries: list[tuple[str, float]], presorted: bool = False):
        if not presorted:
            entries = sorted(entries, key=lambda e: (fold(e[0]), e[0]))
        self.words = [e[0] for e in entries]
        # Folding one joined string is far faster than folding word by word.
        self.folds = fold("\n".join(self.words)).split("\n") if self.words else []
        self.zipf = np.array([e[1] for e in entries], dtype=np.float32)
        self._tree: KeyTree | None = None
        self._index = {w: i for i, w in enumerate(self.words)}
        # Bigrams: followers of word i are _successors[_offsets[i]:_offsets[i + 1]];
        # row len(words) holds the words that start sentences.
        self._offsets: np.ndarray | None = None
        self._successors: np.ndarray | None = None
        self._logp: np.ndarray | None = None
        # Trigrams: _tri_keys holds first * (len(words) + 1) + second, sorted; the followers of the
        # pair at position k are _tri_successors[_tri_offsets[k]:_tri_offsets[k + 1]].
        self._tri_keys: np.ndarray | None = None
        self._tri_offsets: np.ndarray | None = None
        self._tri_successors: np.ndarray | None = None
        self._tri_logp: np.ndarray | None = None

    @classmethod
    def load(cls, lang: str) -> "Lexicon":
        """Read data/<lang>.tsv, which build_dicts.py writes sorted by folded form."""
        text = (DATA_DIR / f"{lang}.tsv").read_text(encoding="utf-8")
        entries = []
        for line in text.splitlines():
            word, _, zipf = line.partition("\t")
            entries.append((word, float(zipf)))
        lex = cls(entries, presorted=True)
        lex.cache_key = dictionary_key(lang)
        bigrams = DATA_DIR / f"{lang}.bigrams.npz"
        if bigrams.exists():
            with np.load(bigrams) as data:
                if int(data["size"]) == len(lex):  # indices are only valid for the dictionary they were built from
                    lex.set_bigrams(data["offsets"], data["successors"], data["logp"])
        trigrams = DATA_DIR / f"{lang}.trigrams.npz"
        if trigrams.exists():
            with np.load(trigrams) as data:
                if int(data["size"]) == len(lex):
                    lex.set_trigrams(data["keys"], data["offsets"], data["successors"], data["logp"])
        return lex

    @staticmethod
    def shipped_words(lang: str) -> set[str]:
        """The words of a dictionary alone, for a question about a language that is not loaded."""
        text = (DATA_DIR / f"{lang}.tsv").read_text(encoding="utf-8")
        return {line.partition("\t")[0] for line in text.splitlines()}

    def tree(self) -> KeyTree | None:
        """The words as a tree of plain letters, for clicks that missed; None without words."""
        if self._tree is None and self.words:
            saved = load_cached(self, "letters")
            if saved is not None and all(name in saved for name in KeyTree.FIELDS):
                self._tree = KeyTree(saved, self.zipf)
            else:
                self._tree = KeyTree.build(np.array([f.encode("utf-8")[:DEPTH] for f in self.folds], dtype=f"S{DEPTH}"),
                                           self.zipf)
                save_cached(self, "letters", **self._tree.arrays())
        return self._tree

    def set_bigrams(self, offsets, successors, logp) -> None:
        self._offsets, self._successors, self._logp = np.asarray(offsets), np.asarray(successors), np.asarray(logp)

    def set_trigrams(self, keys, offsets, successors, logp) -> None:
        self._tri_keys, self._tri_offsets = np.asarray(keys, dtype=np.int64), np.asarray(offsets)
        self._tri_successors, self._tri_logp = np.asarray(successors), np.asarray(logp)

    def __len__(self) -> int:
        return len(self.words)

    def __contains__(self, word: str) -> bool:
        return word in self._index or word.lower() in self._index

    def index(self, word: str) -> int | None:
        """Position of a word, ignoring how it was capitalised when typed."""
        for form in (word, word.lower(), word.capitalize()):
            i = self._index.get(form)
            if i is not None:
                return i
        return None

    def frequency(self, word: str) -> float:
        i = self.index(word)
        return float(self.zipf[i]) if i is not None else 0.0

    def followers(self, context: str | None) -> dict[str, float]:
        """Words that tend to follow `context` (a word or START) with log10 of their probability."""
        if self._offsets is None or context is None:
            return {}
        i = len(self.words) if context == START else self.index(context)
        if i is None:
            return {}
        lo, hi = int(self._offsets[i]), int(self._offsets[i + 1])
        return {self.words[int(j)]: float(p) for j, p in zip(self._successors[lo:hi], self._logp[lo:hi])}

    def followers_after_pair(self, before: str | None, word: str) -> dict[str, float]:
        """Words that tend to follow the two words `before word` (`before` may be START),
        with log10 of their probability; empty when the pair is unknown or too rare."""
        if self._tri_keys is None or before is None:
            return {}
        first = len(self.words) if before == START else self.index(before)
        second = self.index(word)
        if first is None or second is None:
            return {}
        key = first * (len(self.words) + 1) + second
        k = int(np.searchsorted(self._tri_keys, key))
        if k == len(self._tri_keys) or int(self._tri_keys[k]) != key:
            return {}
        lo, hi = int(self._tri_offsets[k]), int(self._tri_offsets[k + 1])
        return {self.words[int(j)]: float(p) for j, p in zip(self._tri_successors[lo:hi], self._tri_logp[lo:hi])}

    def has_prefix(self, prefix: str) -> bool:
        lo = bisect_left(self.folds, prefix)
        return lo < len(self.folds) and self.folds[lo].startswith(prefix)

    def complete(self, prefix: str, k: int) -> list[tuple[str, float]]:
        """Top-k most frequent words whose folded form starts with the folded prefix."""
        lo = bisect_left(self.folds, prefix)
        hi = bisect_left(self.folds, prefix + "￿")
        return self._top(lo, hi, k)

    def exact(self, folded: str) -> list[tuple[str, float]]:
        """All words whose folded form equals `folded` (zolw -> żółw)."""
        lo = bisect_left(self.folds, folded)
        hi = lo
        while hi < len(self.folds) and self.folds[hi] == folded:
            hi += 1
        return [(self.words[i], float(self.zipf[i])) for i in range(lo, hi)]

    def _top(self, lo: int, hi: int, k: int) -> list[tuple[str, float]]:
        n = hi - lo
        if n <= 0:
            return []
        z = self.zipf[lo:hi]
        idx = np.argpartition(-z, k)[:k] if n > k else np.arange(n)
        return [(self.words[lo + int(i)], float(z[i])) for i in idx]
