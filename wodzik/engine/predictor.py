"""Ranks completion, correction and next-word candidates."""
from math import log10

from .lexicon import Lexicon
from .personal import BASE_ZIPF as PERSONAL_ZIPF
from .textutil import NEIGHBORS, POLISH_DIACRITICS, START, fold, match_case, respects_diacritics

LANGUAGES = ("pl", "en")
LANGUAGE_MODES = {"pl": ("pl",), "en": ("en",), "pl+en": ("pl", "en")}

EXACT_BONUS = 1.5         # a word of exactly the typed length beats longer completions
NEIGHBOR_PENALTY = 2.5    # corrections of a missed click rank below literal matches
EXTRA_LETTER_PENALTY = 2.5
SWAP_PENALTY = 2.5
MISSING_LETTER_PENALTY = 3.0
SHORT_WORD_ZIPF = 5.3      # one or two letters typed: only common words are offered for a missed click (i: o, ns: na)
SHORT_WORDS = 2            # ... this many: more pushed the words being typed out of sight (fo: to, do, co, go)
SHORT_PREFIX_PENALTY = 0.5  # per letter below 5: short prefixes are close to too many words
ALPHABET = "abcdefghijklmnopqrstuvwxyz"
MIN_CORRECTION_LEN = 3
MIN_TWO_SLIPS_LEN = 5     # two slips are only searched in longer fragments
SPARSE_BAR = 5            # ... and only while fewer candidates than this were found, however long the bar is
# Word probability = mix of its overall frequency and how often it follows the previous word.
UNIGRAM_WEIGHT = 0.3
BIGRAM_WEIGHT = 0.7
TRIGRAM_WEIGHT = 0.6      # share of what followed the last two words when mixed with what followed the last one
HISTORY_WEIGHT = 0.6      # share of the user's own word pairs when mixed with the language model's
RECENT_WEIGHT = 0.1       # how much the words typed lately count next to the language model, while clicking
PAIR_WEIGHT = 0.7         # within the user's history: share of what followed the last two words


def is_abbreviation(word: str) -> bool:
    """Two or more letters, all capitals (SLA, NIP, MP3): typed so on purpose."""
    return sum(ch.isalpha() for ch in word) >= 2 and word.isupper()


class Predictor:
    def __init__(self, lexicons: dict[str, Lexicon], mode: str = "pl"):
        self.lexicons = lexicons
        self.personal: Lexicon | None = None        # the user's own words, searched like one more language
        self.quarantine: frozenset[str] = frozenset()  # personal words not yet suggested, lowercased
        self.history = None                         # PersonalDictionary: which word the user types after which
        self.trigrams = True                        # use the language model's word triples (off: for comparison)
        # Code mode: the dictionary of a programming language and the user's own names in it replace
        # the natural languages, except in comments and strings (prose).
        self.code_lexicon: Lexicon | None = None
        self.code_personal: Lexicon | None = None
        self.code_quarantine: frozenset[str] = frozenset()
        self.code_history = None
        self.prose = False
        self.set_mode(mode)

    @classmethod
    def load(cls, mode: str = "pl") -> "Predictor":
        return cls({lang: Lexicon.load(lang) for lang in LANGUAGES}, mode)

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in LANGUAGE_MODES else "pl"
        if self.coding:
            self.languages = [self.code_lexicon]
            self.active = self.languages + ([self.code_personal] if self.code_personal is not None else [])
            return
        # comments and strings in code may be Polish or English: both dictionaries there
        mode = "pl+en" if self.code_lexicon is not None else self.mode
        self.languages = [self.lexicons[lang] for lang in LANGUAGE_MODES[mode] if lang in self.lexicons]
        self.active = self.languages + ([self.personal] if self.personal is not None else [])

    def set_personal(self, lexicon: Lexicon | None, quarantine: frozenset[str] = frozenset()) -> None:
        self.personal = lexicon if lexicon is not None and len(lexicon) else None
        self.quarantine = quarantine
        self.set_mode(self.mode)

    # --- code mode ------------------------------------------------------------------

    @property
    def coding(self) -> bool:
        """Suggesting names of a programming language (code mode, outside comments and strings)."""
        return self.code_lexicon is not None and not self.prose

    def set_code(self, lexicon: Lexicon | None, history=None) -> None:
        """Enter the code mode with a language's dictionary and the user's history in it; None leaves it."""
        self.code_lexicon, self.code_history = lexicon, history
        self.code_personal, self.code_quarantine, self.prose = None, frozenset(), False
        self.set_mode(self.mode)

    def set_code_personal(self, lexicon: Lexicon | None, quarantine: frozenset[str] = frozenset()) -> None:
        self.code_personal = lexicon if lexicon is not None and len(lexicon) else None
        self.code_quarantine = quarantine
        self.set_mode(self.mode)

    def set_prose(self, prose: bool) -> None:
        """In code: the caret is in a comment or a string, where the natural languages apply."""
        if prose != self.prose:
            self.prose = prose
            self.set_mode(self.mode)

    @property
    def active_history(self):
        return self.code_history if self.coding else self.history

    def canonical(self, word: str) -> str | None:
        """The dictionary's own spelling of a word (dom for Dom at a sentence start), None if unknown."""
        for lex in self.active:
            i = lex.index(word)
            if i is not None:
                return lex.words[i]
        return None

    def followers(self, lex: Lexicon, context: str | None) -> dict[str, float]:
        """Words of `lex` that tend to follow `context`, with log10 of their probability.

        The language model's pairs are mixed with the user's own history, which weighs more:
        what this person types after a word beats what people in general do.
        """
        base = lex.followers(context)
        if self.trigrams and context is not None and context != START:
            after_two = lex.followers_after_pair(getattr(context, "before", None), context)
            if after_two:   # what follows these two words says more than what follows the last one
                base = {w: log10(TRIGRAM_WEIGHT * 10 ** after_two.get(w, -99.0)
                                 + (1 - TRIGRAM_WEIGHT) * 10 ** base.get(w, -99.0))
                        for w in {*base, *after_two}}
        own = self.own_followers(context)
        if not own:
            return base
        mixed = dict(base)
        for word, share in own.items():
            if word in lex:
                general = 10 ** base[word] if word in base else 0.0
                mixed[word] = log10((1 - HISTORY_WEIGHT) * general + HISTORY_WEIGHT * share)
        return mixed

    def own_followers(self, context: str | None) -> dict[str, float]:
        """What the user has typed after `context`, with each word's share of those uses; what followed
        the last two words weighs more than what followed the last one alone."""
        history = self.active_history
        if history is None or context is None:
            return {}
        own = history.followers(context if context == START else context.lower())
        pair = getattr(context, "pair", None)   # the two previous words, see textutil.Context
        after_pair = history.followers(pair) if pair else {}
        if after_pair:
            own = {w: PAIR_WEIGHT * after_pair.get(w, 0.0) + (1 - PAIR_WEIGHT) * own.get(w, 0.0)
                   for w in {*own, *after_pair}}
        return own

    def blocked(self, word: str) -> bool:
        """The user removed this word from the suggestions; it can still be typed letter by letter."""
        history = self.active_history
        return history is not None and word.lower() in history.blocked

    def knows(self, word: str) -> bool:
        """True for dictionary words and for the user's own, so neither is autocorrected."""
        quarantine = self.code_quarantine if self.coding else self.quarantine
        return any(word in lex for lex in self.active) or word.lower() in quarantine

    def in_languages(self, word: str) -> bool:
        return any(word in lex for lex in self.languages)

    def common(self, word: str) -> bool:
        """A dictionary word frequent enough that the personal dictionary could not rank it higher."""
        return any(lex.frequency(word) >= PERSONAL_ZIPF for lex in self.languages)

    def next_words(self, context: str | None, k: int = 5) -> list[str]:
        """Most likely words after `context` (a word, or START at the beginning of a sentence).
        What the user has typed there comes first, the most repeated first; the language model fills the rest."""
        best: dict[str, float] = {}
        for lex in self.active:
            for word, logp in self.followers(lex, context).items():
                if logp > best.get(word, -99.0) and not self.blocked(word):
                    best[word] = logp
        own = self.own_followers(context)
        return sorted(best, key=lambda w: (-own.get(w, 0.0), -best[w], w))[:k]

    def suggest(self, typed: str, k: int = 5, context: str | None = None) -> list[str]:
        """Candidates for the suggestion bar, best first, in the typed capitalisation.

        `context` is the previous word (or START); it reorders candidates by how
        likely they are to follow it. With nothing typed the result is the next-word guess.
        """
        if not typed:
            return self.next_words(context, k)
        prefix = fold(typed)
        followers = [self.followers(lex, context) for lex in self.active]
        scores: dict[str, float] = {}
        # a letter or two leave many words open: one typed a moment ago is then likelier than its frequency says
        history = None if self.coding else self.active_history
        recent = history.recent if history is not None else None

        def rate(source: int, word: str, zipf: float) -> float:
            follow = followers[source]
            lately = RECENT_WEIGHT * recent.share(word) if recent is not None else 0.0
            if not follow:
                return log10(10 ** (zipf - 9) + lately) + 9 if lately else zipf
            logp = follow.get(word)
            bigram = BIGRAM_WEIGHT * 10 ** logp if logp is not None else 0.0
            return log10(UNIGRAM_WEIGHT * 10 ** (zipf - 9) + bigram + lately) + 9

        def offer(word: str, score: float) -> None:
            if score > scores.get(word, float("-inf")) and not self.blocked(word):
                scores[word] = score

        def offer_completions(source: int, lex: Lexicon, variant: str, penalty: float) -> None:
            for word, zipf in lex.complete(variant, k):
                bonus = EXACT_BONUS if len(fold(word)) == len(variant) else 0.0
                offer(word, rate(source, word, zipf) + bonus - penalty)

        lately_typed = recent.starting(prefix) if recent is not None else ()
        for source, lex in enumerate(self.active):
            literal = lex.exact(prefix) + lex.complete(prefix, k * 6)
            # likely followers may be too rare overall to make the frequency cut above
            literal += [(w, lex.frequency(w)) for w in followers[source] if fold(w).startswith(prefix)]
            literal += [(lex.words[i], float(lex.zipf[i])) for i in map(lex.index, lately_typed) if i is not None]
            for word, zipf in literal:
                if respects_diacritics(typed, word):
                    bonus = EXACT_BONUS if len(fold(word)) == len(prefix) else 0.0
                    offer(word, rate(source, word, zipf) + bonus)

        if len(prefix) < MIN_CORRECTION_LEN and not self.coding and not POLISH_DIACRITICS.intersection(typed.lower()):
            missed = {prefix[:i] + alt + prefix[i + 1:] for i, ch in enumerate(prefix) for alt in NEIGHBORS.get(ch, "")}
            meant: dict[str, float] = {}
            for source, lex in enumerate(self.active):
                for word, zipf in (entry for variant in missed for entry in lex.exact(variant)):
                    if zipf >= SHORT_WORD_ZIPF and not self.blocked(word):
                        meant[word] = max(meant.get(word, -99.0), rate(source, word, zipf))
            for word in sorted(meant, key=lambda w: (-meant[w], w))[:SHORT_WORDS]:
                offer(word, meant[word] + EXACT_BONUS - NEIGHBOR_PENALTY)

        # Clicking slips must not empty the bar: odfpo -> odpowiedź. A digit comes from another layer,
        # not from a missed letter key, and trying letters for it cost 12 ms per key (terg4).
        if (len(prefix) >= MIN_CORRECTION_LEN and not POLISH_DIACRITICS.intersection(typed.lower())
                and not any(ch.isdigit() for ch in prefix)):
            length_penalty = SHORT_PREFIX_PENALTY * max(0, 5 - len(prefix))
            one_slip = self._slips(prefix)
            for variant, (penalty, _) in one_slip.items():
                for source, lex in enumerate(self.active):
                    offer_completions(source, lex, variant, penalty + length_penalty)
            # Two slips cost far more work, so they are tried only when the bar is not full.
            if len(scores) < min(k, SPARSE_BAR) and len(prefix) >= MIN_TWO_SLIPS_LEN:
                tried = set(one_slip) | {prefix}
                for variant, (penalty, settled) in one_slip.items():
                    # the second slip lies to the right of the first, so the left part must already fit
                    if not any(lex.has_prefix(variant[:settled]) for lex in self.active):
                        continue
                    for second, (penalty2, _) in self._slips(variant, settled).items():
                        if second in tried:
                            continue
                        tried.add(second)
                        for source, lex in enumerate(self.active):
                            if lex.has_prefix(second):
                                offer_completions(source, lex, second, penalty + penalty2)

        ranked = sorted(scores, key=lambda w: (-scores[w], w))
        out: list[str] = []
        for word in ranked:
            cased = match_case(typed, word)
            if cased not in out:
                out.append(cased)
            if len(out) == k:
                break
        return out

    def autocorrect(self, typed: str) -> str | None:
        """Replacement for a finished word that is not in the dictionary, or None to keep it.

        Only the dictionary's spelling of the very same letters is applied automatically: restored
        diacritics, capitals and apostrophes (pozno -> późno, warszawa -> Warszawa, dont -> don't).
        A word that merely resembles the typed one (dobrt -> dobry) is offered in the bar and never
        forced: a typed word that is new to the dictionary has to survive Space.
        A word typed all in capitals is an abbreviation (SLA, KPI) and stays as typed, not ŚLĄ.
        """
        if not typed or self.knows(typed) or is_abbreviation(typed):
            return None
        prefix = fold(typed)
        exact = [c for lex in self.active for c in lex.exact(prefix) if respects_diacritics(typed, c[0])]
        exact = [c for c in exact if not self.blocked(c[0])]
        if not exact:
            return None
        best = max(exact, key=lambda c: c[1])[0]
        fixed = match_case(typed, best)
        return fixed if fixed != typed else None

    @staticmethod
    def _slips(prefix: str, start: int = 0) -> dict[str, tuple[float, int]]:
        """Prefixes one clicking slip away, at position `start` or later.

        Maps each variant to (penalty, settled): `settled` is the length of the
        part of the variant that the slip has already fixed.
        """
        out: dict[str, tuple[float, int]] = {}

        def add(variant: str, penalty: float, settled: int) -> None:
            if variant != prefix and penalty < out.get(variant, (99.0, 0))[0]:
                out[variant] = (penalty, settled)

        n = len(prefix)
        for i in range(start, n):
            for alt in NEIGHBORS.get(prefix[i], ""):          # clicked the key next to the target
                add(prefix[:i] + alt + prefix[i + 1:], NEIGHBOR_PENALTY, i + 1)
            if i > 0:
                add(prefix[:i] + prefix[i + 1:], EXTRA_LETTER_PENALTY, i)          # an extra click
                for ch in ALPHABET:                                                # a click that did not register
                    add(prefix[:i] + ch + prefix[i:], MISSING_LETTER_PENALTY, i + 1)
            if i + 1 < n:
                add(prefix[:i] + prefix[i + 1] + prefix[i] + prefix[i + 2:], SWAP_PENALTY, i + 2)
        return out
