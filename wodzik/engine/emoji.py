"""Emoji found by Polish words (serce -> ❤️), from Unicode CLDR annotations (data/emoji_pl.tsv).

Indexed once: every name, keyword and single word of them points to its emoji. A lookup per key
press is a few dictionary hits and one binary search over the sorted words, well under a millisecond.
"""
from bisect import bisect_left
from pathlib import Path

from .textutil import fold

DATA = Path(__file__).resolve().parent.parent / "data" / "emoji_pl.tsv"
MIN_PREFIX = 3   # shorter beginnings match too many words (ko: kot, koń, kosmos...)
# words that say nothing about an emoji: "się" is in a hundred names
STOP = frozenset(fold(w) for w in "a i o u w z na do od po za ze we się the of in to".split())
FAMILIAR_BONUS = 2   # emoji the user knows (the keyboard's set, recent, pinned) rise this many tiers
# how well a word matches, best first: the name is the word (dom: 🏠), the name holds it (serce:
# czerwone serce), a keyword is the word, a keyword holds it, a word of them starts with it
NAME, IN_NAME, KEYWORD, IN_KEYWORD, PREFIX = range(5)


class EmojiIndex:
    def __init__(self, path: Path = DATA):
        self.emoji: list[str] = []
        self.name_words: list[int] = []   # length of each emoji's name: shorter names are more to the point
        self.hits: dict[str, dict[int, int]] = {}   # folded phrase or word -> emoji -> best tier
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for rank, line in enumerate(lines):
            emoji, name, *keywords = line.split("\t")
            self.emoji.append(emoji)
            name = fold(name)
            self.name_words.append(len(name.split()))
            self._add(name, rank, NAME)
            for word in name.split():
                self._add(word, rank, IN_NAME)
            for keyword in map(fold, keywords):
                self._add(keyword, rank, KEYWORD)
                for word in keyword.split():
                    self._add(word, rank, IN_KEYWORD)
        self.sorted_words = sorted(self.hits)

    def _add(self, key: str, rank: int, tier: int) -> None:
        tiers = self.hits.setdefault(key, {})
        tiers[rank] = min(tier, tiers.get(rank, tier))

    def search(self, word: str, k: int = 3, familiar: frozenset[str] = frozenset()) -> list[str]:
        """Up to k emoji for a typed word, the best match first. `familiar` emoji (the keyboard's own
        set, the user's recent and pinned) come first among close matches: serce gives ❤️, not 🫀."""
        query = fold(word)
        if len(query) < 2 or query in STOP:
            return []
        found = dict(self.hits.get(query, {}))
        if not found and len(query) >= MIN_PREFIX:   # nothing whole: words that begin with it (kotek: kot...)
            i = bisect_left(self.sorted_words, query)
            while i < len(self.sorted_words) and self.sorted_words[i].startswith(query):
                for rank in self.hits[self.sorted_words[i]]:
                    found.setdefault(rank, PREFIX)
                i += 1
        best = sorted(found, key=lambda r: (found[r] - (FAMILIAR_BONUS if self.emoji[r] in familiar else 0),
                                            self.name_words[r], r))
        return [self.emoji[r] for r in best[:k]]
