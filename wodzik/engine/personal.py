"""What the keyboard learns from the user: their own words, which word they type after which,
and the emoji they use (recent and pinned).

A new word is quarantined: recorded on its first use but only offered from the second one,
so a one-off typo leaves no suggestion. A pair counts from its first use: only dictionary words
are recorded in pairs, so it holds no typos, and the next word is wanted at once.
Rare dictionary words (below BASE_ZIPF) are recorded too: the user's use lifts them
above the common words that share their beginning (wodzik over wódz).
Everything lives in one file, encrypted for the Windows account (see protect.py).
"""
import json
import re
import sqlite3
from pathlib import Path
from typing import Callable

from ..protect import protect, unprotect, write_atomic
from .hand import Hand
from .lexicon import Lexicon
from .textutil import fold

MIN_USES = 2          # uses before a word is suggested
MIN_PAIR_USES = 1     # times a pair must be typed before it shapes the suggestions
MAX_PAIRS = 30000     # the history is trimmed back when it grows past this
MIN_LEN, MAX_LEN = 2, 30
BASE_ZIPF, ZIPF_PER_DOUBLING, MAX_ZIPF = 4.4, 0.5, 6.5
MAX_SMILEYS = 15      # recent emoji kept, and favourites allowed (the length of the suggestion bar)
MAX_SMILEY_LEN = 16   # an emoji sequence or an emoticon like ¯\_(ツ)_/¯; longer text is no smiley
MAX_IMPORT_WORDS = 50_000    # words, and blocked words, taken from a backup file
MAX_IMPORT_COUNT = 1_000_000  # uses of a word or a pair in a backup file
RECENT_HALF = 200     # words typed after which a recent word weighs half as much
RECENT_MAX = 600
LEGACY_NAME = "personal.db"   # plain SQLite file of the first version, imported once and removed


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
MAX_EMAIL_LEN = 60


def learnable(word: str) -> bool:
    """Letters, or letters and digits (TERG4, mp3); never a number alone (a phone number, a PIN, a year).
    An e-mail address too (test@gmail.com), so that it comes back after its first letters."""
    if "@" in word:
        return len(word) <= MAX_EMAIL_LEN and EMAIL.fullmatch(word) is not None
    return MIN_LEN <= len(word) <= MAX_LEN and word.isalnum() and any(ch.isalpha() for ch in word)


def _rank(uses: int) -> int:
    """-1 while in the quarantine, then one step per doubling of the uses."""
    return -1 if uses < MIN_USES else (uses // MIN_USES).bit_length() - 1


def build_lexicon(uses: dict[str, int]) -> Lexicon | None:
    """The suggested words of a uses map as a lexicon; frequent ones rank higher."""
    entries = [(w, min(MAX_ZIPF, BASE_ZIPF + ZIPF_PER_DOUBLING * _rank(n))) for w, n in uses.items() if n >= MIN_USES]
    return Lexicon(entries) if entries else None


class RecentWords:
    """The words typed lately, the latest weighing most: a text goes on about what it is about.
    Kept in memory only, until the program closes."""

    def __init__(self) -> None:
        self._words: dict[str, tuple[float, int, str]] = {}   # lowercased -> (weight, at which word, folded)
        self._now = 0

    def add(self, word: str, change: int = 1) -> None:
        word = word.lower()
        if change > 0:
            self._now += 1
        weight = self._weight(word) + change
        if weight > 0.01:
            self._words[word] = weight, self._now, fold(word)
        else:
            self._words.pop(word, None)
        if len(self._words) > RECENT_MAX:
            del self._words[min(self._words, key=self._weight)]

    def _weight(self, word: str) -> float:
        weight, at, _ = self._words.get(word, (0.0, 0, ""))
        return weight * 0.5 ** ((self._now - at) / RECENT_HALF)

    def share(self, word: str) -> float:
        """How much of the recent text this word makes up, 0 to 1."""
        word = word.lower()
        return self._weight(word) / (RECENT_HALF / 0.693) if word in self._words else 0.0

    def starting(self, prefix: str) -> list[str]:
        return [word for word, (_, _, folded) in self._words.items() if folded.startswith(prefix)]

    def clear(self) -> None:
        self._words.clear()


class PersonalDictionary:
    def __init__(self, path: Path | None = None, accepts=learnable):
        """path=None keeps everything in memory only. accepts: which words may be recorded
        (natural-language words by default; identifiers for a programming language)."""
        self.path = path
        self.accepts = accepts
        self.uses: dict[str, int] = {}                 # word -> times used
        # context -> next word -> times; the context is the previous word (lowercase, or START)
        # or the previous two words joined by a space
        self.pairs: dict[str, dict[str, int]] = {}
        self.recent = RecentWords()
        self.hand = Hand()                             # how the user swipes
        self.blocked: set[str] = set()                 # lowercased words the user never wants suggested
        self.recent_smileys: list[str] = []            # emoji and emoticons, the last used first
        self.favourite_smileys: list[str] = []         # pinned by the user, in the order pinned
        self.names_checked = path is None or not path.exists()   # restore_names() has nothing (more) to do
        self.dirty = False
        self.load_error: str | None = None
        self.on_change: Callable[[], None] | None = None   # the set of words changed
        self._lexicon: Lexicon | None | bool = None    # cached lexicon(); False: no words, None: stale
        self._version = 0                              # raised whenever the cached lexicon goes stale
        self._load()

    # --- storage --------------------------------------------------------------

    def _load(self) -> None:
        if self.path is None:
            return
        if self.path.exists():
            try:
                raw = unprotect(self.path.read_bytes())
                if raw is None:
                    raise ValueError("the file belongs to another Windows account or is damaged")
                data = json.loads(raw.decode("utf-8"))
                self.uses = {str(w): int(n) for w, n in data.get("words", {}).items()}
                self.pairs = {str(p): {str(w): int(n) for w, n in ws.items()}
                              for p, ws in data.get("pairs", {}).items()}
                self.blocked = {str(w) for w in data.get("blocked", [])}
                self.recent_smileys = [str(s) for s in data.get("recent_smileys", [])][:MAX_SMILEYS]
                self.favourite_smileys = [str(s) for s in data.get("favourite_smileys", [])][:MAX_SMILEYS]
                self.hand.load(data.get("hand"))
                self.names_checked = data.get("names_checked") is True
            except (OSError, ValueError, AttributeError, TypeError) as exc:
                # Keep the unreadable file; this session learns in memory and does not overwrite it.
                self.load_error = str(exc)
                self.path = None
            return
        legacy = self.path.with_name(LEGACY_NAME)
        if legacy.exists():
            try:
                db = sqlite3.connect(str(legacy))
                self.uses = {str(w): int(n) for w, n in db.execute("SELECT word, uses FROM words")}
                db.close()
            except sqlite3.Error:
                return
            self.dirty = True
            self.save()
            if self.path.exists():   # the words are safe in the encrypted file; drop the plain copy
                legacy.unlink(missing_ok=True)

    def save(self) -> None:
        if not self.dirty or self.path is None:
            return
        # the hand stays out of a backup: another computer has another mouse
        data = json.dumps({**self.export_data(), "hand": self.hand.dump(), "names_checked": self.names_checked},
                          ensure_ascii=False)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(self.path, protect(data.encode("utf-8")))
            self.dirty = False
        except OSError:
            pass  # try again at the next save

    def _changed(self, words: bool) -> None:
        self.dirty = True
        if words and self.on_change:
            self.on_change()

    def export_data(self) -> dict:
        """Everything learned, as plain data (for the file on disk and for a backup the user asks for)."""
        return {"version": 1, "words": self.uses, "pairs": self.pairs, "blocked": sorted(self.blocked),
                "recent_smileys": self.recent_smileys, "favourite_smileys": self.favourite_smileys}

    @staticmethod
    def clean_import(data: dict, longest: int = MAX_LEN) -> dict:
        """The usable part of a backup file, which may come from anywhere: counts are whole numbers from
        1 to MAX_IMPORT_COUNT, texts are printable and short, and there are at most MAX_IMPORT_WORDS
        words (the most used), MAX_PAIRS pairs and MAX_IMPORT_WORDS blocked words. Anything else is
        left out, so a damaged or crafted file can neither break the keyboard nor slow it down.
        longest: the longest word (longer for the names of the code mode)."""
        def count(value) -> int:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
                return 0
            return int(min(max(value, 0), MAX_IMPORT_COUNT))

        def text(value, longest: int = 2 * longest + 1) -> str:
            # printable, but the joiner of emoji sequences (👨‍👩‍👧) is a format character
            fine = isinstance(value, str) and 0 < len(value) <= longest and value.replace("‍", "").isprintable()
            return value if fine else ""

        def mapping(value) -> dict:
            return value if isinstance(value, dict) else {}

        def listing(value) -> list:
            return value if isinstance(value, list) else []

        words = {w: n for w, n in ((text(w, longest), count(n)) for w, n in mapping(data.get("words")).items())
                 if w and n}
        words = dict(sorted(words.items(), key=lambda e: -e[1])[:MAX_IMPORT_WORDS])
        pairs: dict[str, dict[str, int]] = {}
        room = MAX_PAIRS
        for previous, after in mapping(data.get("pairs")).items():
            previous = text(previous)
            if not previous or not room:
                continue
            for word, uses in mapping(after).items():
                word, uses = text(word), count(uses)
                if word and uses and room:
                    pairs.setdefault(previous, {})[word] = uses
                    room -= 1
        blocked = [w for w in map(text, listing(data.get("blocked"))[:MAX_IMPORT_WORDS]) if w]
        smileys = {key: [s for s in (text(s, MAX_SMILEY_LEN) for s in listing(data.get(key))[:MAX_SMILEYS]) if s]
                   for key in ("recent_smileys", "favourite_smileys")}
        return {"words": words, "pairs": pairs, "blocked": blocked, **smileys}

    def import_data(self, data: dict) -> None:
        """Merge a backup into what is known: counts take the higher value, nothing is removed."""
        data = self.clean_import(data)
        for word, uses in data["words"].items():
            if self.accepts(word):
                self.uses[word] = max(self.uses.get(word, 0), uses)
        for previous, after in data["pairs"].items():
            mine = self.pairs.setdefault(previous, {})
            for word, uses in after.items():
                mine[word] = max(mine.get(word, 0), uses)
        if self.pair_count() > MAX_PAIRS:
            self._trim()
        self.blocked.update(w.lower() for w in data["blocked"])
        for smiley in data["favourite_smileys"]:
            if smiley not in self.favourite_smileys and len(self.favourite_smileys) < MAX_SMILEYS:
                self.favourite_smileys.append(smiley)
        self._stale()
        for smiley in data["recent_smileys"]:
            if smiley not in self.recent_smileys and len(self.recent_smileys) < MAX_SMILEYS:
                self.recent_smileys.append(smiley)
        self.names_checked = False   # an old backup may bring such names back
        self._changed(words=True)

    # --- blocked suggestions ----------------------------------------------------

    def block(self, word: str) -> None:
        self.blocked.add(word.lower())
        self._changed(words=True)

    def unblock(self, word: str) -> None:
        self.blocked.discard(word.lower())
        self._changed(words=True)

    # --- words ----------------------------------------------------------------

    def learn(self, word: str, confirmed: bool = False) -> None:
        """Count one use; `confirmed` (added by hand, autocorrect undone) skips the quarantine."""
        if not self.accepts(word):
            return
        before = self.uses.get(word, 0)
        uses = max(before + 1, MIN_USES) if confirmed else before + 1
        self.uses[word] = uses
        if _rank(before) != _rank(uses):
            self._stale()
        # The listener rebuilds the swipe and T9 indexes: only when the suggested words or their
        # ranks change, or a new word enters the quarantine, not at every use of a known word.
        self._changed(words=self._lexicon is None or before == 0)

    def learn_many(self, words: list[str]) -> None:
        """Add several words as confirmed (skipping the quarantine), with one rebuild for all."""
        added = False
        for word in words:
            if self.accepts(word) and self.uses.get(word, 0) < MIN_USES:
                self.uses[word] = MIN_USES
                added = True
        if added:
            self._stale()
            self._changed(words=True)

    def restore_names(self, is_name: Callable[[str], bool]) -> None:
        """Once: up to 0.14.0 a name that opened a sentence was counted in small letters (adrian), and then
        typed and offered so. Its uses go to the name; later small letters are the user's own choice."""
        if self.names_checked:
            return
        self.names_checked = self.dirty = True
        wrong = [w for w in self.uses if w == w.lower() and is_name(w)]
        for word in wrong:
            name = word.capitalize()
            self.uses[name] = self.uses.get(name, 0) + self.uses.pop(word)
        if wrong:
            self._stale()
            self._changed(words=True)

    def unlearn(self, word: str) -> None:
        """Take back one use counted by mistake (a swiped word the user replaced or deleted)."""
        before = self.uses.get(word, 0)
        if not before:
            return
        if before == 1:
            del self.uses[word]
        else:
            self.uses[word] = before - 1
        if _rank(before) != _rank(before - 1):
            self._stale()
        self._changed(words=self._lexicon is None or before == 1)

    def forget(self, word: str) -> bool:
        if word not in self.uses:
            return False
        del self.uses[word]
        self._stale()
        self._changed(words=True)
        return True

    def entries(self) -> list[tuple[str, int]]:
        """All words with their use counts, alphabetically."""
        return sorted(self.uses.items(), key=lambda e: (e[0].lower(), e[0]))

    def lexicon(self) -> Lexicon | None:
        """Words past the quarantine as a lexicon; frequent ones rank higher.

        The same object is returned until a word enters, leaves or changes its rank, so the
        indexes built on it (swipe, T9) are reused."""
        if self._lexicon is None:
            self._lexicon = build_lexicon(self.uses) or False
        return self._lexicon or None

    @property
    def lexicon_current(self) -> bool:
        """lexicon() would return the cached object, without building anything."""
        return self._lexicon is not None

    def snapshot(self) -> tuple[int, dict[str, int]]:
        """(version, a copy of the uses), cheap to take: a large lexicon is built from it off the
        UI thread with build_lexicon() and handed back with adopt()."""
        return self._version, dict(self.uses)

    def adopt(self, version: int, lexicon: Lexicon | None) -> bool:
        """Take a lexicon built elsewhere from snapshot(); False if the words changed since."""
        if version != self._version:
            return False
        self._lexicon = lexicon or False
        return True

    def _stale(self) -> None:
        self._lexicon = None
        self._version += 1

    def pending(self) -> frozenset[str]:
        """Lowercased words still in quarantine: known, but not suggested yet."""
        return frozenset(w.lower() for w, n in self.uses.items() if n < MIN_USES)

    # --- word pairs -----------------------------------------------------------

    def note_pair(self, previous: str, word: str, change: int = 1) -> None:
        """Count (change=1) or take back (change=-1) one time `word` was typed after `previous`."""
        after = self.pairs.setdefault(previous, {})
        uses = after.get(word, 0) + change
        if uses > 0:
            after[word] = uses
        else:
            after.pop(word, None)
            if not after:
                del self.pairs[previous]
        if change > 0 and self.pair_count() > MAX_PAIRS:
            self._trim()
        self._changed(words=False)

    def _trim(self) -> None:
        """Drop the least used pairs until a tenth of the room is free again."""
        keep = int(MAX_PAIRS * 0.9)
        ranked = sorted(((n, p, w) for p, ws in self.pairs.items() for w, n in ws.items()), reverse=True)[:keep]
        self.pairs = {}
        for uses, previous, word in ranked:
            self.pairs.setdefault(previous, {})[word] = uses

    def followers(self, previous: str) -> dict[str, float]:
        """Words the user has typed after `previous` often enough, with their share of those uses."""
        after = {w: n for w, n in self.pairs.get(previous, {}).items() if n >= MIN_PAIR_USES}
        total = sum(after.values())
        return {w: n / total for w, n in after.items()} if total else {}

    def pair_count(self) -> int:
        return sum(len(ws) for ws in self.pairs.values())

    def pair_entries(self, limit: int | None = 300) -> list[tuple[str, str, int]]:
        """(previous, word, uses) of the most used pairs; limit=None gives all of them."""
        ranked = sorted(((n, p, w) for p, ws in self.pairs.items() for w, n in ws.items()),
                        key=lambda e: (-e[0], e[1], e[2]))
        return [(p, w, n) for n, p, w in ranked[:limit]]

    def forget_pair(self, previous: str, word: str) -> None:
        self.note_pair(previous, word, change=-self.pairs.get(previous, {}).get(word, 0))

    def clear_pairs(self) -> None:
        self.pairs = {}
        self.recent.clear()
        self._changed(words=False)

    def clear(self) -> None:
        """Forget everything: words, history and blocked suggestions."""
        self.uses, self.pairs = {}, {}
        self.recent.clear()
        self.hand.clear()
        self.blocked.clear()
        self.recent_smileys, self.favourite_smileys = [], []
        self._stale()
        self._changed(words=True)

    # --- the hand ---------------------------------------------------------------

    def note_swipe(self, path, key: str, centers) -> None:
        """A swipe whose word is settled; see Hand.learn."""
        if self.hand.learn(path, key, centers):
            self._changed(words=False)

    # --- emoji and emoticons ------------------------------------------------------

    def note_smiley(self, smiley: str) -> None:
        """One use: the smiley moves to the front of the recent ones."""
        if smiley in self.recent_smileys:
            self.recent_smileys.remove(smiley)
        self.recent_smileys = [smiley, *self.recent_smileys][:MAX_SMILEYS]
        self._changed(words=False)

    def toggle_favourite(self, smiley: str) -> bool:
        """Pin or unpin a smiley; True if it is now a favourite. Pinning beyond the limit drops the oldest pin."""
        if smiley in self.favourite_smileys:
            self.favourite_smileys.remove(smiley)
            pinned = False
        else:
            self.favourite_smileys = [*self.favourite_smileys, smiley][-MAX_SMILEYS:]
            pinned = True
        self._changed(words=False)
        return pinned

    def smiley_bar(self, count: int) -> tuple[list[str], list[str]]:
        """(favourites, recent ones that are not favourites), together at most `count`."""
        favourites = self.favourite_smileys[:count]
        recent = [s for s in self.recent_smileys if s not in favourites][:count - len(favourites)]
        return favourites, recent
