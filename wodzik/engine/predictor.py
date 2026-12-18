"""Ranks completion, correction and next-word candidates."""
from math import log10

from .letters import EDITS, LetterClick, letter_click
from .lexicon import Lexicon
from .personal import BASE_ZIPF as PERSONAL_ZIPF
from .textutil import POLISH_DIACRITICS, START, fold, match_case, respects_diacritics

LANGUAGES = ("pl", "en")
LANGUAGE_MODES = {"pl": ("pl",), "en": ("en",), "pl+en": ("pl", "en")}

EXACT_BONUS = 1.5         # a word of exactly the typed length beats longer completions
ONE_SLIP = 2.5            # what a miss costs (letters.py): corrections of a click rank below literal matches
MAX_SLIPS = 5.0           # ... and what all the misses of a word may
TWO_EDITS = 6.0           # ... when two letters may be missing, extra or swapped, which is searched only in
MIN_TWO_EDITS_LEN = 5     # longer fragments
SPARSE_BAR = 5            # ... and while fewer candidates than this were found, however long the bar is
CLOSE_CALL = 0.4          # share of ONE_SLIP below which a click was so near the edge that it may be either key
OFTEN = 3                  # uses from which a word is the user's habit (T9 offers it before it is typed to the end)
SHORT_WORD_ZIPF = 5.3      # one or two letters typed: only common words are offered for a missed click (i: o, ns: na)
SHORT_WORDS = 2            # ... this many: more pushed the words being typed out of sight (fo: to, do, co, go)
SHORT_PREFIX_PENALTY = 0.5  # per letter below 5: short prefixes are close to too many words
MIN_CORRECTION_LEN = 3
ACCENTS_CLEARLY = 1.0     # zipf steps by which a word with Polish letters must beat the known word typed (ze: że)
# Word probability = mix of its overall frequency and how often it follows the previous word.
UNIGRAM_WEIGHT = 0.3
BIGRAM_WEIGHT = 0.7
TRIGRAM_WEIGHT = 0.6      # share of what followed the last two words when mixed with what followed the last one
HISTORY_WEIGHT = 0.6      # share of the user's own word pairs when mixed with the language model's
RECENT_WEIGHT = 0.1       # how much the words typed lately count next to the language model, while clicking
PAIR_WEIGHT = 0.7         # within the user's history: share of what followed the last two words


def _rate(zipf: float, followers: dict[str, float], word: str, lately: float = 0.0) -> float:
    """How likely the word is here, in zipf steps: its frequency mixed with how often it follows the context."""
    if not followers:
        return log10(10 ** (zipf - 9) + lately) + 9 if lately else zipf
    logp = followers.get(word)
    bigram = BIGRAM_WEIGHT * 10 ** logp if logp is not None else 0.0
    return log10(UNIGRAM_WEIGHT * 10 ** (zipf - 9) + bigram + lately) + 9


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

    def often(self, word: str, uses: int = OFTEN) -> bool:
        """The user's own habit; common dictionary words are not counted, so they are none."""
        history = self.active_history
        return history is not None and history.uses.get(word, 0) >= uses

    def in_languages(self, word: str) -> bool:
        return any(word in lex for lex in self.languages)

    def only_capitalized(self, word: str) -> bool:
        """A name: the dictionaries know the word with a capital and not in small letters."""
        return self.in_languages(word.capitalize()) and not self.in_languages(word.lower())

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

    def suggest(self, typed: str, k: int = 5, context: str | None = None,
                clicks: list[LetterClick] | None = None) -> list[str]:
        """Candidates for the suggestion bar, best first, in the typed capitalisation.

        `context` is the previous word (or START); it reorders candidates by how
        likely they are to follow it. With nothing typed the result is the next-word guess.
        `clicks`: where on their keys the letters were clicked, one for each; without it they count as
        clicked in the middle.
        """
        if not typed:
            return self.next_words(context, k)
        prefix = fold(typed)
        followers = [self.followers(lex, context) for lex in self.active]
        scores: dict[str, float] = {}
        # Clicking slips must not empty the bar: odfpo -> odpowiedź. A digit comes from another layer, not
        # from a missed letter key; one or two characters of a name in code are too little to guess from.
        forgiving = (not POLISH_DIACRITICS.intersection(typed.lower()) and not any(ch.isdigit() for ch in prefix)
                     and prefix.isascii() and bool(prefix) and not (self.coding and len(prefix) < MIN_CORRECTION_LEN))
        if forgiving and (clicks is None or len(clicks) != len(prefix)):
            clicks = [letter_click(ch) for ch in prefix]
        own_price = sum(c.price for c in clicks) if forgiving else 0.0   # what the letters typed cost themselves
        # a letter or two leave many words open: one typed a moment ago is then likelier than its frequency says
        history = None if self.coding else self.active_history
        recent = history.recent if history is not None else None

        def rate(source: int, word: str, zipf: float) -> float:
            return _rate(zipf, followers[source], word, RECENT_WEIGHT * recent.share(word) if recent is not None else 0.0)

        def offer(word: str, score: float) -> None:
            if score > scores.get(word, float("-inf")) and not self.blocked(word):
                scores[word] = score

        lately_typed = recent.starting(prefix) if recent is not None else ()
        for source, lex in enumerate(self.active):
            literal = lex.exact(prefix) + lex.complete(prefix, k * 6)
            # likely followers may be too rare overall to make the frequency cut above
            literal += [(w, lex.frequency(w)) for w in followers[source] if fold(w).startswith(prefix)]
            literal += [(lex.words[i], float(lex.zipf[i])) for i in map(lex.index, lately_typed) if i is not None]
            for word, zipf in literal:
                if respects_diacritics(typed, word):
                    bonus = EXACT_BONUS if len(fold(word)) == len(prefix) else 0.0
                    offer(word, rate(source, word, zipf) + bonus - own_price)

        if forgiving:
            few = len(prefix) < MIN_CORRECTION_LEN
            length_penalty = SHORT_PREFIX_PENALTY * max(0, 5 - len(prefix))
            meant: dict[str, float] = {}
            keys = [(ord(c.letter), c.prices) for c in clicks]
            trees = [(source, lex, tree) for source, lex in enumerate(self.active) if (tree := lex.tree()) is not None]

            def read(budget: float, edits: tuple | None, most_edits: int = 1) -> None:
                for source, lex, tree in trees:
                    for at, whole, _, price in tree.walk(keys, budget, edits, k, most_edits):
                        consider(source, lex, at, whole, price)

            def consider(source: int, lex: Lexicon, at: int, whole: bool, price: float) -> None:
                word, zipf = lex.words[at], float(lex.zipf[at])
                if self.blocked(word):
                    return
                # a click between two keys is as good for either; the farther from that, the more has to
                # speak for the word
                doubt = min(1.0, max(0.0, (price - own_price) / ONE_SLIP))
                if few and doubt > CLOSE_CALL and (not whole or zipf < SHORT_WORD_ZIPF):
                    return
                score = rate(source, word, zipf) + (EXACT_BONUS if whole else 0.0) - price
                meant[word] = max(meant.get(word, -99.0), score - (0.0 if few else length_penalty * doubt))

            read(ONE_SLIP if few else MAX_SLIPS, None if few else EDITS)
            # two letters missing, extra or swapped (dopowidz: odpowiedź) cost more work and fit more words:
            # only when hardly anything else does
            if len({*scores, *meant}) < min(k, SPARSE_BAR) and len(prefix) >= MIN_TWO_EDITS_LEN:
                read(TWO_EDITS, EDITS, most_edits=2)
            for word in sorted(meant, key=lambda w: (-meant[w], w))[:SHORT_WORDS if few else None]:
                offer(word, meant[word])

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

    def accented(self, typed: str, context: str | None) -> str | None:
        """The same letters with Polish marks in place of a word typed without any, when that is clearly likelier
        after `context` (wiem, ze -> że; ze mną stays); None to keep the word.

        autocorrect() leaves such words alone, as both are in the dictionary. A typed Polish letter says that
        the user puts them in, so the word is meant as it is; names and code are left out.
        """
        if (self.coding or len(typed) < 2 or not self.knows(typed) or is_abbreviation(typed)
                or POLISH_DIACRITICS.intersection(typed.lower())):
            return None
        prefix, plain = fold(typed), typed.lower()
        found = [(lex, word, zipf) for lex in self.active for word, zipf in lex.exact(prefix)]
        if not any(word != plain and len(word) == len(plain) and word.islower() for _, word, _ in found):
            return None
        followers = {id(lex): self.followers(lex, context) for lex in {id(lex): lex for lex, _, _ in found}.values()}
        stands, best, fixed = None, float("-inf"), None
        for lex, word, zipf in found:
            score = _rate(zipf, followers[id(lex)], word)
            if word.lower() == plain:
                stands = score if stands is None else max(stands, score)
            elif len(word) == len(plain) and word.islower() and score > best and not self.blocked(word):
                best, fixed = score, word
        if fixed is None or stands is None or best < stands + ACCENTS_CLEARLY:   # no stands: a new word of the user's
            return None
        return match_case(typed, fixed)
