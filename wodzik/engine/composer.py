"""Typing state machine: turns key presses into text sent to the target application.

The composer only knows the text it has sent itself since the last reset, so any
caret movement outside its control (shortcuts, clicks in the application) must
call reset().
"""
import re
from dataclasses import dataclass

from .code import SEPARATORS, CodeLanguage, in_prose, join, spaced_after, word_chars
from .letters import letter_click
from .personal import MIN_USES
from .predictor import LANGUAGE_MODES
from .swipe import path_key
from .t9 import T9_KEYS, Press, Reading, T9Decoder, digits_of, letters_prefix, press
from .textutil import CODE_BREAKS, START, context_of, fold, graphemes, is_word_char, match_case, trailing_word

SENTENCE_END = ".?!"
ATTACHING_PUNCTUATION = ".,?!:;"
SHORT_KEYS = 3   # a swiped word over at most this many keys is learned only if it is common or was picked
OPENING = "([{\"'„«-/@#"  # a swiped word follows these without a space
SPACED_MARKS = ",?!:;)]}”»…"   # a T9 word right after these gets the space; not after a dot (onet.pl, plik.txt)
ADDRESS_JOINERS = "@./:-_#?=&"   # an address that ends with one of these goes on without a space
MAX_CONTEXT = 200
T9_WORDS = 16     # words read for the bar at every T9 key
SWIPE_ALTERNATIVES = 5   # other readings of a swipe shown in the bar at most; the rest of it guesses the next word
# After a sure swipe (swipe.SURE_MARGIN) fewer: on recorded gestures 3 lost 1 correction in 2300 against 5, and the next
# word comes sooner. Other forms of the word (przykładu: przykłady) are no longer offered: picked 4 times in 2255 swipes.
SWIPE_SURE_ALTERNATIVES = 3
ONE_LETTER_WORDS = {"pl": "aiouwz", "en": "ai"}   # letters that are words by themselves
ADDRESS_CHARS = "@.-_+:/"   # an e-mail address or a web address is one word: no correction, no sentence end
DOTTED = re.compile(r"[^\W_]\.[^\W_]")   # a dot inside a word: onet.pl, plik.txt, m.in, 3.14
# Abbreviations that rarely end a sentence: the next word keeps its small letter (np. dom). Those that
# often do (itd., itp., r.) are left out; Shift takes an unwanted capital back.
# Editing a word typed earlier (tap the text preview): the words offered, how far back the caret may go
# with arrows (more makes some programs lag behind the keys), and the corrections shown for a word.
EDIT_WORDS = 12
EDIT_REACH = 80
EDIT_CHOICES = 6
# a word that can be edited: letters, joined by an apostrophe or a hyphen (don't, biało-czerwony),
# with punctuation around it but nothing else glued on (no e-mail address, number or emoji)
_EDIT_TOKEN = re.compile(r"(?<!\S)[\"'„«(\[]*([^\W\d_]+(?:['’-][^\W\d_]+)*)[.,;:!?…\"'”»)\]]*(?!\S)")


_PLAIN = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")   # Polish letters without marks


def caret_matches(seen: str | None, expected: str) -> bool:
    """The text an application reports before its caret (`seen`, None if it reports none) ends with
    the text the keyboard believes it typed there: only then may the caret be moved back into it."""
    if seen is None or not expected:
        return False
    def norm(s: str) -> str:
        return s.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    return norm(seen).endswith(norm(expected))


ABBREVIATIONS = frozenset(
    "np m.in tzn tj ok godz ul al os pl zob por wg ds prof dr mgr inż hab św gen płk tys pt ww jw nt "
    "e.g i.e vs mr mrs ms".split())


@dataclass
class TypingOptions:
    autocorrect: bool = True
    auto_space: bool = True
    auto_capitalize: bool = True
    next_word: bool = True
    learn: bool = True
    no_space_before: str = ""   # these take the automatic space away and add none after them (test/, (dom))
    double_space_period: bool = False   # a second space right after a word's space turns it into ". "


class Composer:
    def __init__(self, output, predictor, options: TypingOptions | None = None, personal=None):
        self.out = output
        self.predictor = predictor
        self.personal = personal     # PersonalDictionary or None: where new words are recorded
        self.code: CodeLanguage | None = None   # the language of the code mode, None for text
        self.code_personal = None    # PersonalDictionary of the user's names in that language
        self._join: dict | None = None   # joining words into one name, see start_join
        self.secret = False          # typing into a password field: nothing is suggested, recorded or kept in self.text
        self.t9 = T9Decoder(predictor)
        self._t9 = ""                # T9 keys pressed for the word in progress
        self._t9_shown = ""          # what that word currently looks like in the application
        self._t9_case = ""           # "", "title" or "upper"
        self._presses: list[Press] = []   # the same keys with where in the field each was clicked
        self._t9_first: Reading | None = None   # the reading on the screen, and the words for the bar
        self._t9_words: list[str] = []
        self._t9_kept = ""           # letters that already stood in the text and that the word goes on from
        self._clicks: list[tuple[str, tuple[float, float] | None]] = []   # letters of the word in progress, see type_char
        self.options = options or TypingOptions()
        self.text = ""
        self._foreign = 0            # leading characters of self.text that were pasted, not typed
        self.auto_space = False      # the trailing space was inserted by us, not the user
        self.cap_pending = False     # next letter starts a sentence
        self._spaced: str | None = None   # self.text right after the last Space: a second one makes ". "
        self._revert: tuple[str, str] | None = None  # (typed, corrected) of the last autocorrect
        self._meant: set[tuple[str, str]] = set()   # (word before, word) whose Polish letters the user took back
        self._revert_learns = True   # taking it back says "this is a word"; not for T9, where only keys were typed
        self._swiped: tuple[str, list[str]] | None = None  # (typed word, other readings) of the last swipe
        self._spelled = ""   # its letters read without a dictionary, offered after the readings (offer_spelled)
        self._swipe_noted = False   # its word pair was recorded
        self._swipe_learned: str | None = None   # the use of the swiped word counted in the personal dictionary
        self._finished: tuple | None = None   # (typed, corrected or None, learned or None) of the last finished word
        self._dot: tuple | None = None        # (text, *_finished) right after a dot that finished a word
        # the text after the caret while it stands where a word was taken out to be typed again
        # (retype_word); typing, Backspace and Enter leave it as it is, anything else resets it
        self.tail = ""
        # called once per swipe when its word is final: with the word that stayed, None if it was deleted
        self.on_swipe_settled = None

    @property
    def word(self) -> str:
        # a paste is not a word in progress: its letters are never completed, offered or learned
        return trailing_word(self.typed_text if self._foreign else self.text, self._extra)

    # --- code mode ----------------------------------------------------------------

    def set_code(self, language: CodeLanguage | None, personal=None) -> None:
        """Type code in `language` (None: back to text); `personal` records the user's names in it."""
        self.code, self.code_personal = language, personal
        self._sync_prose()

    @property
    def coding(self) -> bool:
        """In the code mode and not inside a comment or a string."""
        return self.code is not None and self.predictor.coding

    @property
    def _extra(self) -> str:
        if self.coding:
            return word_chars(self.code)
        return ADDRESS_CHARS if self._in_address() else ""

    def _in_address(self, ch: str = "") -> bool:
        """The text since the last space (with `ch` about to be typed) is an e-mail or web address:
        test@gmail.com, www.onet.pl, https://... Its dots end no sentence and nothing in it is corrected."""
        if self.coding:
            return False
        text = self.text + ch
        if not text or text[-1].isspace():
            return False
        token = text.rsplit(None, 1)[-1]
        return "@" in token or "://" in token or token[:4].lower() == "www." or DOTTED.search(token) is not None

    def _continues_address(self) -> bool:
        """A swiped or pasted word carries on the address before the caret (test@ + gmail, without a space)
        while the address is being typed, or when it ends with a character that joins its parts. After a
        whole address that was pasted or read from the field (a link) it is a new word."""
        if not self._in_address():
            return False
        return len(self.text) > self._foreign or self.text[-1] in ADDRESS_JOINERS

    def _context(self, before: str) -> str | None:
        if self.coding:
            return context_of(before, self._extra, CODE_BREAKS)
        return context_of(before)

    def _sync_prose(self) -> None:
        """A comment or an open string on the current line switches the suggestions to natural language."""
        if self.code is None:
            return
        line = self.text.rsplit("\n", 1)[-1]
        self.predictor.set_prose(in_prose(line, self.code))

    @property
    def learner(self):
        """Where words are recorded: the language's own names in code, the personal dictionary elsewhere."""
        return self.code_personal if self.coding else self.personal


    # --- joining words into one name (naming styles) ------------------------------

    @property
    def joining(self) -> bool:
        return self._join is not None

    def start_join(self, style: str) -> None:
        """Words typed from now on make one name: Space starts the next part, in `style`.
        A word in progress, or one just picked, becomes the first part."""
        self._end_swipe()
        if self.auto_space and self.text.endswith(" "):   # get| + style key: the name goes on from get
            self.out.backspace(1)
            self.text = self.text[:-1]
        self.auto_space = False
        word = self.word
        start = len(self.text) - len(word)
        # start: where the name begins; part: where its current part begins; parts: parts finished before it
        self._join = {"style": style, "start": start, "part": start, "parts": 0}
        if word:   # max + style key: max is the first part and the next word joins it (maxValue)
            self._replace(word, self._part_cased(word))
            self._join_boundary()

    def end_join(self) -> None:
        """The name is complete; it is learned as one word."""
        state, self._join = self._join, None
        if state is None:
            return
        name = self.text[state["start"]:] if state["start"] <= len(self.text) else ""
        if name and not any(ch.isspace() for ch in name):
            self._learn(name)

    def _join_part(self) -> str:
        """What has been typed of the current part of the name."""
        return self.text[self._join["part"]:] if self._join["part"] <= len(self.text) else ""

    def _join_boundary(self) -> None:
        """Space while joining: the next word is a new part of the same name."""
        state = self._join
        if not self._join_part():
            return
        separator = SEPARATORS.get(state["style"], "")
        if separator:
            self._emit(separator)
        state["part"] = len(self.text)
        state["parts"] += 1

    def _part_cased(self, word: str) -> str:
        """A part of the name in the style's case: the first part as the style starts a name
        (getUser, GetUser), the others as it continues one (User in both)."""
        style = self._join["style"]
        if self._join["parts"] == 0:
            return join([word], style)
        if style in ("camel", "pascal"):
            return word[:1].upper() + word[1:]
        return word.upper() if style == "upper" else word.lower()

    def _join_type(self, ch: str) -> None:
        """A letter or digit typed into the name: the case follows the style."""
        part = self._join_part()
        if part:
            self._replace(part, self._part_cased(part + ch))
        else:
            self._emit(self._part_cased(ch))

    def _join_put(self, word: str) -> None:
        """A whole word (picked or swiped) as the current part: it replaces what was typed of it."""
        part = self._join_part()
        if part:
            self._replace(part, self._part_cased(word))
        else:
            self._emit(self._part_cased(word))

    def reset(self) -> None:
        self._join = None   # the caret may be anywhere now: the name being joined is out of reach
        self.text = ""
        self._clicks = []
        self._foreign = 0
        self.auto_space = False
        self.cap_pending = False
        self._revert = None
        self._dot = None
        self.tail = ""
        self._end_swipe()
        self._t9_end()

    def pasted(self, text: str) -> None:
        """Text before the caret became known from outside: it was pasted, or read from the field after
        Ster moved the caret. Its end becomes the text before the caret, as if typed, so a swiped word
        gets its space after it, a period attaches to it, and the next word is guessed from its last one.
        Nothing is kept in a password field. This text only guides the suggestions: it is not shown in
        the text preview (typed_text) and nothing is learned from it."""
        if self.secret or not text:
            return
        self.reset()
        self._remember(text[-MAX_CONTEXT:])
        self._foreign = len(self.text)
        self.cap_pending = self.options.auto_capitalize and (
            text.rstrip(" ")[-1:] in tuple(SENTENCE_END) or text.endswith("\n"))
        self._sync_prose()

    def suggestions(self, k: int = 5, capitalize: bool = False) -> tuple[list[str], str | None]:
        """Candidates for the bar and the one that Space would substitute, if any.

        With no word in progress these are guesses of the next word; `capitalize`
        says that Shift is on, so they should start with a capital letter.
        """
        if self.secret:
            return [], None
        self._sync_prose()
        if self._t9:  # other words for the same keys, then longer words that start with them
            if k > T9_WORDS:
                self._t9_read(k)
            words = dict.fromkeys(self._t9_fitted(w) for w in self._t9_words)
            return [w for w in words if w != self._t9_shown][:k], None
        if self._swiped_tail():
            # the other readings of the swipe just made, then guesses of the next word
            items = self.swipe_alternatives()
            if self.options.next_word:
                taken = {w.lower() for w in items} | {self._swiped[0].lower()}
                following = self.predictor.suggest("", k, self._context(self.text))
                if capitalize:
                    following = [w[0].upper() + w[1:] for w in following]
                items = items + [w for w in dict.fromkeys(following) if w.lower() not in taken]
            return items[:k], None
        word = self._join_part() if self._join is not None else self.word   # joining: the part being typed
        context = self._context(self.text[: len(self.text) - len(word)])
        if not word:
            if not self.options.next_word:
                return [], None
            items = self.predictor.suggest("", k, context)
            if capitalize:
                items = list(dict.fromkeys(w[0].upper() + w[1:] for w in items))
            return items, None
        items = self.predictor.suggest(word, k, context, self._clicks_of(word))
        auto = self._correction(word)
        if auto and auto not in items:
            items = [auto] + items[: k - 1]
        return items, auto

    def _clicks_of(self, word: str) -> list | None:
        """How the letters of the word in progress were clicked; None when they were not all clicked one by one."""
        plain = fold(word)
        if len(self._clicks) != len(plain) or any(ch != there for (ch, _), there in zip(self._clicks, plain)):
            return None
        return [letter_click(ch, at) for ch, at in self._clicks]

    # --- T9 ---------------------------------------------------------------------

    def t9_key(self, digit: str, case: str = "", at: tuple[float, float] | None = None) -> None:
        """One press of a T9 key: the word in progress becomes the best match for the keys so far.

        case: "title" or "upper", read when the press starts a new word.
        at: where in the field it was clicked, from its centre in widths and heights of the field.
        """
        self._end_swipe()
        self._revert = None
        self.auto_space = False
        if not self._t9 and not self._t9_go_on(case):
            if (self.options.auto_space and self.text and self.text[-1] in SPACED_MARKS
                    and not self._continues_address()):
                self._emit(" ")   # dom,kot: a new word begins
            self._t9_case = case
            self._t9_shown = ""
        self.cap_pending = False
        self._t9 += digit
        self._presses.append(press(digit, at))
        letter = T9_KEYS[digit][0]
        upper = self._t9_case == "upper" or (self._t9_case == "title" and not self._t9_shown)
        self._t9_show(fallback=self._t9_shown + (letter.upper() if upper else letter))

    def _t9_go_on(self, case: str) -> bool:
        """The caret stands right after letters (ankiet, left of ankieta): the next key goes on with that
        word. Not after Shift, which begins a new one."""
        letters = trailing_word(self.text)
        digits = digits_of(letters)
        if case or not letters or len(digits) != len(letters) or not set(digits) <= T9_KEYS.keys() or self._in_address():
            return False
        self._t9_case = "upper" if len(letters) > 1 and letters.isupper() else "title" if letters[0].isupper() else ""
        self._t9, self._presses = digits, [press(d) for d in digits]
        self._t9_kept = self._t9_shown = letters
        return True

    def _t9_read(self, k: int = T9_WORDS) -> None:
        before = self.text[: len(self.text) - len(self._t9_shown)]
        self._t9_first, self._t9_words = self.t9.read(self._presses, k, self._context(before), self.options.autocorrect,
                                                      self._t9_kept)

    def _t9_fitted(self, word: str) -> str:
        """A word in the capitals asked for; the letters it goes on from stay as they stand."""
        word, kept = self._cased(word), self._t9_kept
        return kept + word[len(kept):] if word.lower().startswith(kept.lower()) else word

    def _t9_show(self, fallback: str) -> None:
        """Replace the visible word in progress with the current best reading of the keys."""
        self._t9_read()
        first = self._t9_first
        best = letters_prefix(self._t9_fitted(first.word), first.letters) if first else fallback
        self._replace(self._t9_shown, best)
        self._t9_shown = best

    def _replace(self, old: str, new: str) -> None:
        """Turn `old`, the last thing in the text, into `new`, retyping only the part that differs.

        Completing "odp" to "odpowiedź" then needs no Backspace at all; the fewer synthetic
        deletions an application has to digest in one burst, the less can go wrong in it.
        """
        keep = 0
        while keep < min(len(old), len(new)) and old[keep] == new[keep]:
            keep += 1
        drop = len(old) - keep
        if drop:
            self.out.backspace(drop)
            self.text = self.text[:-drop]
        if new[keep:]:
            self._emit(new[keep:])

    def _cased(self, word: str) -> str:
        if self._t9_case == "upper":
            return word.upper()
        return word[:1].upper() + word[1:] if self._t9_case == "title" else word

    def _t9_end(self) -> bool:
        """Leave the word in progress as it stands; True if there was one."""
        active = bool(self._t9)
        self._t9 = self._t9_shown = self._t9_case = self._t9_kept = ""
        self._presses, self._t9_first, self._t9_words = [], None, []
        return active

    # --- swipe ------------------------------------------------------------------

    def swipe_context(self) -> str | None:
        """The word a swiped word will follow (a word in progress counts as finished)."""
        return self._context(self.text)

    def swipe(self, words: list[str]) -> None:
        """Type the best reading of a swipe; the others stay in the bar and replace it when picked."""
        if not words:
            return
        self._end_swipe()
        self._revert = None
        if self._join is not None:   # each swiped word is the next part of the name
            self._join_boundary()
            self._join_put(words[0])
            return
        address = self._continues_address()
        if address:   # test@ + gmail: an address is lowercase, its parts carry on without spaces
            words = [w.lower() for w in words]
        self._finish_word()
        self._sync_prose()
        if self._space_before_swipe():
            self._emit(" ")
        self._emit(words[0])
        # a short rare word may be a misreading nobody notices (jaj for jak): learned, it would win more and more often
        self._swipe_noted = len(path_key(fold(words[0]))) > SHORT_KEYS or self.coding or self.predictor.common(words[0])
        if self._swipe_noted:
            self._swipe_learned = self._learn(words[0])
            self._note_pair(words[0])
        space = self._space_after(words[0]) and not address
        if space:
            self._emit(" ")
        self.auto_space = space
        self.cap_pending = False
        self._swiped = (words[0], list(words[1:]))

    def before_insert(self, text: str) -> None:
        """`text` from the paste button is about to land at the caret: like a swiped word it starts a new
        word, so after a word it gets a space ("zobacz" + a link), unless it starts with a space or
        attaches to what is before it (. , ) and the like). The word in progress is finished first."""
        if self.secret or not text:
            return
        self._end_swipe()
        self._revert = None
        if self._join is not None:
            return   # joining a name in code: the pasted text is part of it
        self._finish_word()
        self._sync_prose()
        if not text[0].isspace() and text[0] not in ATTACHING_PUNCTUATION + ")]}" and self._space_before_swipe():
            self._emit(" ")
        self.auto_space = False

    def _space_before_swipe(self) -> bool:
        """A swiped word is a new word: it gets a space after a word, but not after ( [ " and the like.
        In code only after a name: self.|name, foo(|bar and x =|... need none or have one already."""
        if not self.text or self.text[-1].isspace() or self._continues_address():
            return False
        if self.coding:
            return self.text[-1].isalnum() or self.text[-1] in self._extra
        return self.text[-1] not in OPENING

    def _space_after(self, word: str) -> bool:
        """Whether a picked or swiped word gets its space: always in text; in code only after
        words like return or import, since a name is usually followed by ( or ."""
        if not self.options.auto_space:
            return False
        return spaced_after(self.code, word) if self.coding else True

    def _end_swipe(self, deleted: bool = False) -> None:
        """The readings of the last swipe leave the bar; its word is now final."""
        swiped, self._swiped = self._swiped, None
        self._spelled = ""
        if deleted:
            self._unlearn_swipe()
            if swiped and self._swipe_noted:   # the text still ends with it: what it followed is taken back too
                self._note_pair(swiped[0], change=-1)
        self._swipe_learned = None
        if swiped and self.on_swipe_settled:
            self.on_swipe_settled(None if deleted else swiped[0])

    def swipe_alternatives(self) -> list[str]:
        """Other readings of the last swipe that the bar offers; picking one replaces the typed word.
        The letters read without a dictionary (offer_spelled) come last."""
        if not self._swiped_tail():
            return []
        items = self._swiped[1][:SWIPE_ALTERNATIVES]
        return items + [self._spelled] if self._spelled and self._spelled not in items else items

    def offer_spelled(self, word: str) -> None:
        """Letters of the last swipe that no dictionary word fits (SwipeDecoder.spelled): offered after its
        readings, never typed by themselves. Picked, they replace the word and are learned like any word."""
        if self._swiped and word and word.lower() not in {w.lower() for w in (self._swiped[0], *self._swiped[1])}:
            self._spelled = word

    def swiped_word(self) -> str:
        """The word of the last swipe while its readings are still offered, else ''."""
        return self._swiped[0] if self._swiped_tail() else ""

    def _swiped_tail(self) -> str:
        """The swiped word with its automatic space while it is still the last thing typed, else ''."""
        if not self._swiped:
            return ""
        tail = self._swiped[0] + (" " if self.auto_space else "")
        return tail if self.text.endswith(tail) else ""

    def _new_word_after_swipe(self, ch: str) -> bool:
        """Without automatic spaces a swiped word has none after it. A digit, or a letter that is a word
        by itself (z, w, i...), typed right after it starts a new word, unless the two make a known
        word (kot + a: kota, an ending added to the swiped word; mp + 3)."""
        word = self.swiped_word()
        if not word or self.auto_space or self.coding or self._join is not None:
            return False
        singles = set().union(*(ONE_LETTER_WORDS.get(lang, ()) for lang in LANGUAGE_MODES[self.predictor.mode]))
        return (ch.isdigit() or ch.lower() in singles) and not self.predictor.in_languages(word + ch)

    def type_char(self, ch: str, at: tuple[float, float] | None = None) -> None:
        """at: where on its key a letter was clicked, from the centre in widths and heights of the key: near
        the edge the letter beside it may have been meant, which the suggestions take into account."""
        self._type_char(ch)
        if self.secret or not is_word_char(ch, self._extra):
            return
        if len(self.word) <= 1:
            self._clicks = []
        self._clicks.append((fold(ch), at))

    def _type_char(self, ch: str) -> None:
        if self._new_word_after_swipe(ch):
            self._emit(" ")
        self._end_swipe()
        self._revert = None
        if self._join is not None:
            if ch.isalnum():
                self._join_type(ch)
                return
            self.end_join()   # a symbol ends the name: get_user_name(
        self._dotted(ch)
        if ch == "." and not self.auto_space and self._in_address(ch):   # gmail.com: one word goes on
            self._t9_end()
            self._emit(ch)
            self.cap_pending = False
            return
        if self.auto_space and ch in self.options.no_space_before and ch not in ATTACHING_PUNCTUATION:
            self.out.backspace(1)   # "test /" -> "test/": the space came from us, not from the user
            self.text = self.text[:-1]
            self.auto_space = False
            self._emit(ch)
            self.cap_pending = False
            return
        if ch in ATTACHING_PUNCTUATION:
            reattach = self.auto_space
            self._finished = None
            if reattach:
                self.out.backspace(1)
                self.text = self.text[:-1]
            else:
                self._finish_word()
            self._emit(ch)
            if self.coding:   # self.name, f(a, b): only a comma keeps the space that was there
                self.auto_space = reattach and ch == ","
                if self.auto_space:
                    self._emit(" ")
                return
            if reattach:
                self._emit(" ")
            if ch in SENTENCE_END:   # not after np. or m.in.; a letter right after it stays small (glued)
                self.cap_pending = self._sentence_ends(self.text.rstrip(" "))
            if not reattach and ch == "." and self._finished:   # onet. + p: a domain or a file name, see _dotted
                self._dot = (self.text, *self._finished)
            return
        self.auto_space = False
        self._t9_end()  # a character typed directly continues the word as plain text
        self._emit(ch)
        if not ch.isspace():
            self.cap_pending = False

    def space(self) -> None:
        self._end_swipe()
        if self._join is not None:
            if self._join_part():   # the next word is the next part of the name
                self._join_boundary()
                return
            self.end_join()         # Space twice: the name is done, and here is a real space
        spaced, self._spaced = self._spaced, None
        if self._double_space(spaced):
            self.auto_space = True   # the space goes back after the dot, as with a dot typed after a word
            self.type_char(".")
            return
        if self.auto_space:  # the space is already there
            self.auto_space = False
            self._revert = None
            self._spaced = self.text   # the press that met the automatic space counts as the first one
            return
        self._revert = self._finish_word()
        self._emit(" ")
        self._spaced = self.text

    def _double_space(self, spaced: str | None) -> bool:
        """A second Space right after the one that ended a word: "kot  " becomes "kot. " (as on phones).
        Not after a dot or a comma, in an address, in code or in a password (options off there)."""
        text = self.text
        return (self.options.double_space_period and not self.coding and spaced == text and len(text) >= 2
                and text[-1] == " " and (text[-2].isalnum() or text[-2] in ")]\"'”»") and not self._t9
                and not self._in_address())

    @property
    def glued(self) -> bool:
        """The caret stands right after . ? or ! with no space: a letter typed now continues a word
        (plik.txt, co?nie), so the automatic capital waits for the space."""
        return bool(self.text) and self.text[-1] in SENTENCE_END

    def _sentence_ends(self, before: str) -> bool:
        """`before` ends with . ? or ! that closes a sentence: not an abbreviation (np., m.in., godz.),
        not an address, and not in code."""
        if not self.options.auto_capitalize or self.coding:
            return False
        if not before.endswith("."):
            return True
        token = before.rsplit(None, 1)[-1] if before.strip() else ""
        if "@" in token or "://" in token or token[:4].lower() == "www.":
            return False
        return token[:-1].lower().lstrip("(„\"'") not in ABBREVIATIONS

    def _dotted(self, ch: str) -> None:
        """A letter or digit right after a dot (onet.pl, plik.txt, m.in., 3.14): the dot did not end a
        word. The correction and the learning done at the dot are taken back; the whole is one word."""
        dot, self._dot = self._dot, None
        if not dot or dot[0] != self.text or not ch.isalnum():
            return
        _, typed, fixed, learned = dot
        learner = self.learner
        if learned and learner is not None:
            learner.unlearn(learned)
        self._note_pair(fixed or typed, -1)
        if fixed:   # Onet. -> onet.
            self._replace(fixed + ".", typed + ".")

    def backspace(self, whole_swipe: bool = True) -> None:
        """One character back. whole_swipe: right after a swipe the whole swiped word goes."""
        if self._t9:  # take back the last key press of the word in progress
            self._t9 = self._t9[:-1]
            self._presses.pop()
            if self._t9_kept and len(self._t9) <= len(self._t9_kept):   # back to the letters that stood there
                self._replace(self._t9_shown, self._t9_kept)
                self._t9_end()
            elif self._t9:
                self._t9_show(fallback=self._t9_shown[:-1])
            else:
                self.out.backspace(len(self._t9_shown))
                self.text = self.text[: len(self.text) - len(self._t9_shown)]
                self._t9_end()
            return
        tail = self._swiped_tail() if whole_swipe else ""
        self._end_swipe(deleted=bool(tail))
        if tail:  # right after a swipe Backspace takes the whole word back
            self.out.backspace(len(tail))
            self.text = self.text[: -len(tail)]
            self.auto_space = False
            self._revert = None
            return
        if self._revert and self.text.endswith(self._revert[1] + " "):
            self._take_back()
            return
        self._revert = None
        self.auto_space = False
        self.out.backspace(1)
        self.text = self.text[:-1]
        self._clicks = self._clicks[:-1]
        self._after_deletion()

    def backspace_word(self) -> bool:
        """The word before the caret goes, with the spaces after it (as Ctrl+Backspace); a punctuation
        mark goes alone. False when nothing is known of the text there: the caller sends Ctrl+Backspace."""
        stripped = self.text.rstrip()
        i = len(stripped)
        if i and is_word_char(stripped[-1], self._extra):
            while i and is_word_char(stripped[i - 1], self._extra):
                i -= 1
        elif i:
            i -= 1
        count = len(self.text) - i
        if not count:
            return False
        tail = self._swiped_tail()
        self._end_swipe(deleted=bool(tail) and count >= len(tail))
        self._t9_end()
        self._revert = None
        self.auto_space = False
        self.out.backspace(count)
        self.text = self.text[:i]
        self._after_deletion()
        return True

    def _after_deletion(self) -> None:
        """Text was deleted at the end: a name being joined may have lost parts, or all of itself."""
        if self._join is not None:
            if len(self.text) <= self._join["start"]:
                self._join = None   # the whole name is gone
            elif len(self.text) < self._join["part"]:
                # back into an earlier part: what is left of the name continues as one part
                self._join["part"], self._join["parts"] = self._join["start"], 0

    def enter(self, shift: bool = False) -> None:
        """A new line; shift: sent as Shift+Enter, the line break of chats where Enter sends."""
        self._end_swipe()
        self.end_join()
        self._revert = None
        self._finish_word()
        self.auto_space = False
        if shift:
            self.out.combo(["shift", "enter"])
            self._remember("\n")
        else:
            self._emit("\n")
        if self.options.auto_capitalize:
            self.cap_pending = True

    def pick(self, suggestion: str) -> None:
        """Replace the word being typed with a suggestion from the bar."""
        if self._join is not None:   # the suggestion becomes the current part of the name
            self._join_put(suggestion)
            return
        tail = self._swiped_tail()
        if tail and suggestion in self.swipe_alternatives():
            typed, others = self._swiped
            if self._swipe_noted:
                self._note_pair(typed, change=-1)   # the first reading was not what the user meant
            self._replace(tail, suggestion + tail[len(typed):])
            self._unlearn_swipe()
            self._swipe_learned = self._learn(suggestion)
            self._note_pair(suggestion)
            self._swipe_noted = True
            # The choice is made: the other readings leave the bar, which now guesses the next word.
            # The word still counts as swiped, so Backspace right after it takes the whole word back.
            self._swiped = (suggestion, [])
            self._spelled = ""
            return
        self._end_swipe()
        self._t9_end()
        self._sync_prose()
        self._clicks = []   # picked: Space after it changes nothing
        self._replace(self.word, suggestion)
        self._learn(suggestion)  # a personal word that gets picked moves up
        self._note_pair(suggestion)
        space = self._space_after(suggestion)
        if space:
            self._emit(" ")
        self.auto_space = space
        self.cap_pending = False
        self._revert = None

    def pick_emoji(self, emoji: str) -> None:
        """An emoji found by the word being typed takes the word's place (serce -> ❤️), then a space.
        Right after a swipe the swiped word is replaced, with the space that came with it."""
        tail = self._swiped_tail()
        if tail:
            word = self._swiped[0]
            self._end_swipe()
            self._replace(tail, emoji + tail[len(word):])
            self._revert = None
            return
        self._end_swipe()
        self._t9_end()
        self._replace(self.word, emoji)
        space = self.options.auto_space
        if space:
            self._emit(" ")
        self.auto_space = space
        self.cap_pending = False
        self._revert = None

    def retype_last(self, ch: str) -> None:
        """Change the character just typed into another one (multi-tap stepping through a key's letters)."""
        if self.secret:   # the character is not known here, nor needed: it goes and the new one comes
            self.out.backspace(1)
            self.out.text(ch)
        elif self.text:
            self._replace(self.text[-1], ch)

    def retype_mark(self, old: str, new: str) -> None:
        """Change the punctuation mark just typed into another one (T9's key 1: . , ? !). A mark after a
        word with its automatic space came before that space ("dom. "): the space stays after the new one."""
        if self.secret:
            self.out.backspace(1)
            self.out.text(new)
            return
        tail = old + " " if self.text.endswith(old + " ") else old
        if not self.text.endswith(tail):
            return
        self._replace(tail, new + tail[len(old):])
        # "dom." starts a sentence, "dom," does not
        self.cap_pending = new in SENTENCE_END and self._sentence_ends(self.text.rstrip(" "))

    def drop_suggestion(self, word: str) -> None:
        """The user blocked a word: take it out of the readings of the last swipe or of the T9 keys as well."""
        if self._t9:
            self._t9_read()
        if self._swiped:
            self._swiped = (self._swiped[0], [w for w in self._swiped[1] if w.lower() != word.lower()])
        if self._spelled.lower() == word.lower():
            self._spelled = ""

    def correction_undo(self) -> str | None:
        """The word as typed, while the autocorrect Space just made can still be taken back (sla for ślą)."""
        if self.secret or not self._revert or not self.text.endswith(self._revert[1] + " "):
            return None
        return self._revert[0]

    def undo_correction(self) -> None:
        """Bring back the word as typed in place of its correction; it goes into the personal dictionary,
        so it is not corrected again (as Backspace right after the correction, but asked for in the bar)."""
        if self.correction_undo() is not None:
            self._take_back(asked=True)

    # --- editing a word typed earlier ----------------------------------------------

    def _line_start(self) -> int:
        """Where the current line of self.text starts, after any pasted text."""
        return max(min(self._foreign, len(self.text)), self.text.rfind("\n") + 1)

    def editable_words(self, since: int = 0) -> list[tuple[int, str]]:
        """Words typed here on the current line from `since` on (the part the text preview shows) that
        it offers to correct or delete, as (start in self.text, word): the last EDIT_WORDS, at most
        EDIT_REACH characters back from the end. None in a password field, in code (a name is not a
        word) or while a name is being joined."""
        if self.secret or self._join is not None or self.coding:
            return []
        start = max(self._line_start(), since)
        found = [(m.start(1), m.group(1)) for m in _EDIT_TOKEN.finditer(self.text, start)]
        # characters, not graphemes: never more steps than that, and cheap on every key
        found = [(at, w) for at, w in found if len(self.text) - at <= EDIT_REACH]
        return found[-EDIT_WORDS:]

    def caret_context(self) -> str:
        """What the application must show right before its caret for an edit to go where it is meant:
        the current line as this keyboard knows it (see caret_matches)."""
        return self.text[self._line_start():]

    def corrections(self, at: int, word: str, k: int = EDIT_CHOICES) -> list[str]:
        """Other words for `word`, typed at `at`, none much longer: first the same letters with other
        Polish marks (część: cześć), the most common first, then words a slip or two away and other
        forms, read with the word before it. Unlike suggestions while typing, a Polish letter typed
        need not be kept, and slips are also tried on the letters without their marks: correcting
        a finished word is asking for something else."""
        if self.secret or self.text[at:at + len(word)] != word:
            return []
        predictor = self.predictor
        same: dict[str, float] = {}
        for lex in predictor.active:
            for found, zipf in lex.exact(fold(word)):
                if not predictor.blocked(found):
                    same[found] = max(zipf, same.get(found, zipf))
        variants = [match_case(word, w) for w in sorted(same, key=lambda w: -same[w])]
        context = self._context(self.text[:at])
        plain = word.translate(_PLAIN)
        near = predictor.suggest(word, k * 3, context)
        if plain != word:
            near += predictor.suggest(plain, k * 3, context)
        found = [w for w in variants + near if w != word and len(w) <= len(word) + 2]
        # a proper name for a word typed in lowercase comes last (może: not the river's Mozę first)
        if not word[:1].isupper():
            found.sort(key=lambda w: w[:1].isupper())
        return list(dict.fromkeys(found))[:k]

    def edit_word(self, at: int, word: str, new: str) -> bool:
        """Turn `word`, typed at `at` in self.text, into `new`; "" deletes it with the space after it (or
        before it, at the end). The caret goes back with arrows, only the letters that differ are
        retyped, and it comes back to the end. False, and nothing sent, if the text there is not
        `word` any more. The caller has checked that the application shows the same text."""
        if self.secret or at < self._line_start() or self.text[at:at + len(word)] != word:
            return False
        self._end_swipe()
        self._t9_end()
        end = at + len(word)
        if not new:   # with one space, so no double space is left behind
            if self.text[end:end + 1] == " ":
                end += 1
            elif at > self._line_start() and self.text[at - 1] == " ":
                at -= 1
        old = self.text[at:end]
        keep = 0
        while keep < min(len(old), len(new)) and old[keep] == new[keep]:
            keep += 1
        tail = 0
        while tail < min(len(old), len(new)) - keep and old[-1 - tail] == new[-1 - tail]:
            tail += 1
        back = len(graphemes(self.text[end - tail:]))   # what the caret passes over on its way back
        self.out.move(-back)
        dropped = old[keep:len(old) - tail]
        if dropped:
            self.out.backspace(len(graphemes(dropped)))
        if new[keep:len(new) - tail]:
            self.out.text(new[keep:len(new) - tail])
        self.out.move(back)
        self.text = self.text[:at] + new + self.text[end:]
        self._revert = None   # "undo correction" and the dot's take-back refer to the old text
        self._dot = None
        self._unlearn_edited(word)
        if new:
            self._learn(new)   # as a picked suggestion: a personal word chosen here moves up
        return True

    def _unlearn_edited(self, word: str) -> None:
        """A word typed earlier was replaced, deleted or taken out to be typed again: the use counted
        for it when it was finished is taken back, so a typo does not stay on its way into the
        personal dictionary (in the form _learn counted: lowercase at a sentence start)."""
        learner = self.learner
        if learner is None or self.secret:
            return
        for form in dict.fromkeys((word, word.lower())):
            if form in learner.uses:
                learner.unlearn(form)
                return

    def retype_word(self, at: int, word: str) -> bool:
        """Take `word` (typed at `at`) out with the space after it and leave the caret in its place, so
        the word can be typed or swiped again there; the text after the caret is kept in `tail` for
        to_end. False, and nothing sent, if the text there is not `word` any more."""
        if self.secret or at < self._line_start() or self.text[at:at + len(word)] != word:
            return False
        self._end_swipe()
        self._t9_end()
        end = at + len(word) + (1 if self.text[at + len(word):at + len(word) + 1] == " " else 0)
        self.out.move(-len(graphemes(self.text[end:])))
        self.out.backspace(len(graphemes(self.text[at:end])))
        self.tail = self.text[end:] + self.tail
        self.text = self.text[:at]
        self._unlearn_edited(word)
        self._revert = None
        self._dot = None
        self.auto_space = False
        before = self.text.rstrip(" ")
        self.cap_pending = self.options.auto_capitalize and (not before or before[-1] in SENTENCE_END)
        return True

    def to_end(self) -> None:
        """The caret back to the end of the text after typing in place of a word (retype_word)."""
        if not self.tail:
            return
        self._end_swipe()
        self._t9_end()
        self.out.move(len(graphemes(self.tail)))
        self._remember(self.tail)
        self.tail = ""
        self.auto_space = False   # the space at the end, if any, was typed earlier, not just added
        self.cap_pending = False
        self._revert = None
        self._dot = None

    def addable_word(self) -> str | None:
        """The word being typed, or the one just finished, if it could be added to the personal dictionary."""
        learner = self.learner
        if learner is None or self.secret or self._t9:
            return None
        finished = self.typed_text.rstrip(" ")
        last = (finished.rsplit(None, 1) or [""])[-1]   # finished may be only a line break
        extra = self._extra or (ADDRESS_CHARS if "@" in last and not self.coding else "")   # a whole address
        word = self.word or trailing_word(finished, extra).rstrip(".:-/")
        if self._foreign and self._typed_before(word) is None:
            return None   # part of it was pasted
        if not learner.accepts(word) or self.predictor.in_languages(word):
            return None
        if self.word and any(lex.has_prefix(fold(word)) for lex in self.predictor.languages):
            return None  # still on the way to a dictionary word; the offer comes once it is finished
        uses = max(learner.uses.get(word, 0), learner.uses.get(word.lower(), 0))
        return word if uses < MIN_USES else None

    def add_word(self) -> None:
        """Put the addable word into the personal dictionary right away, skipping the quarantine."""
        word = self.addable_word()
        if word:
            self._learn(word, confirmed=True, asked=True)

    def _unlearn_swipe(self) -> None:
        """The swiped word was not meant: the use counted for it is taken back."""
        learned, self._swipe_learned = self._swipe_learned, None
        if learned and self.learner is not None:
            self.learner.unlearn(learned)

    def _learn(self, word: str, confirmed: bool = False, asked: bool = False) -> str | None:
        """Count a use of `word`, the last word in self.text, if it is not a common dictionary word.

        A rare dictionary word is counted like a new one: the personal rank lifts it over common
        words with the same beginning. asked: the user requested it, so the "learn new words"
        switch does not apply. Returns the form that was counted, None if nothing was.
        """
        learner = self.learner
        if learner is None or self.secret or self.predictor.common(word):
            return None
        if not (self.options.learn or asked):
            return None
        if self._foreign and self._typed_before(word) is None:
            return None   # part of it was pasted
        if not self.coding:   # in code the case is part of the name: User and user are two names
            before = self.text[: self.text.rfind(word)] if word in self.text else ""
            # the capital came from the sentence start, not from the word; but Adrian is never adrian
            if (self._context(before) == START and word == word.capitalize()
                    and not self.predictor.only_capitalized(word)):
                word = word.lower()
            if word not in learner.uses and word.lower() in learner.uses:
                word = word.lower()  # a known word typed with a capital is still that word
        if not learner.accepts(word):
            return None
        learner.learn(word, confirmed)
        return word

    def _note_pair(self, word: str, change: int = 1) -> None:
        """Record that `word`, the last word in self.text, followed the word before it.

        Only dictionary words are recorded (in the dictionary's spelling), so the history
        holds no typos, numbers or fragments. change=-1 takes a recorded pair back.
        """
        learner = self.learner
        if learner is None or self.secret or not self.options.learn:
            return
        if self._foreign:
            before = self._typed_before(word)
            if before is None or not any(ch.isalnum() for ch in before):
                return   # the word before it was pasted: pairs come from typed words only
            previous = self._context(before)
        else:
            previous = self._context(self.text[: self.text.rfind(word)]) if word and word in self.text else None
        current = self.predictor.canonical(word)
        if current is None:
            return
        learner.recent.add(current, change)
        if previous is None:
            return
        pair = getattr(previous, "pair", None)   # "word-before previous", see textutil.Context
        if previous != START:
            previous = self.predictor.canonical(previous)
            if previous is None:
                return
            previous = previous.lower()
        learner.note_pair(previous, current, change)
        if pair and self.predictor.canonical(pair.split(" ")[0]) is not None:
            learner.note_pair(pair, current, change)   # also after the two previous words

    def _correction(self, word: str) -> str | None:
        """What Space puts in place of `word`, the one in progress; None to keep it. A known word gets its Polish
        letters from the context (ze: że) only when it was clicked letter by letter: one picked or swiped is meant."""
        if not word or not self.options.autocorrect:
            return None
        fixed = self.predictor.autocorrect(word)
        if fixed or self._join is not None or self._clicks_of(word) is None or self._meant_here(word) in self._meant:
            return fixed
        return self.predictor.accented(word, self._context(self.text[: len(self.text) - len(word)]))

    def _meant_here(self, word: str, end: str = "") -> tuple[str, str]:
        """The word before `word`, which ends the text (with `end` after it), and the word itself."""
        before = self._context(self.text[: len(self.text) - len(word) - len(end)])
        return (before or "").lower(), word.lower()

    def _take_back(self, asked: bool = False) -> None:
        """Put the word as typed in place of the correction Space has just made."""
        typed, corrected = self._revert
        self._revert = None
        known = self._revert_learns and self.predictor.knows(typed)   # only its Polish letters came from the context
        if known:
            self._note_pair(corrected, change=-1)
        self._replace(corrected + " ", typed + " ")
        if self._revert_learns:
            self._learn(typed, confirmed=True, asked=asked)   # undoing the correction says: this is a word
        if known:
            self._note_pair(typed)
            self._meant.add(self._meant_here(typed, " "))

    def _finish_word(self) -> tuple[str, str] | None:
        self._sync_prose()   # a word in a comment is learned as text, a name in code as code
        self._revert_learns = not self._t9
        if self._t9:
            return self._t9_finish()
        word = self.word
        if not word:
            return None
        if self._in_address():   # kept as typed; an e-mail address is learned whole, without a closing dot
            self._learn(word.rstrip(".:-/"))
            return None
        fixed = self._correction(word)
        self._clicks = []
        if not fixed:
            self._finished = (word, None, self._learn(word))
            self._note_pair(word)
            return None
        self._replace(word, fixed)
        self._note_pair(fixed)
        self._finished = (word, fixed, None)
        return word, fixed

    def _t9_finish(self) -> tuple[str, str] | None:
        """The T9 word is over. A dictionary word is right as it is: its use is counted, as for one typed on
        QWERTY, unless it is a guess on other keys, as a wrong one would win more and more often. When the
        keys make none, only the beginning of a longer one, a whole word on keys that differ a little is
        likelier than that; Backspace brings the letters back."""
        shown, first = self._t9_shown, self._t9_first
        exact = self.t9.is_word(self._t9)
        whole = exact or (first is not None and first.whole)
        meant = None
        if not whole and not self._t9_kept and self.options.autocorrect and not self.secret:
            meant = self.t9.repaired(self._presses, self._context(self.text[: len(self.text) - len(shown)]))
            meant = meant and self._cased(meant)
        self._t9_end()
        if not meant or meant == shown:
            if exact and not (first is not None and first.guess) and self.predictor.canonical(shown) is not None:
                self._learn(shown)
            self._note_pair(shown)
            return None
        self._replace(shown, meant)
        return shown, meant

    def _emit(self, text: str) -> None:
        self.out.text(text)
        self._remember(text)

    def _remember(self, text: str) -> None:
        """Keep what was sent as context, except in a password field: a password is never held in memory."""
        if not self.secret:
            joined = self.text + text
            cut = max(0, len(joined) - MAX_CONTEXT)
            self._foreign = max(0, min(self._foreign, len(self.text)) - cut)   # Backspace may have eaten into it
            self.text = joined[cut:]

    @property
    def typed_text(self) -> str:
        """self.text without what was pasted: the text typed here since the last paste or reset."""
        return self.text[min(self._foreign, len(self.text)):]

    def _typed_before(self, word: str) -> str | None:
        """The typed text before `word`, the last word in self.text; None if the word itself is not all
        typed (a paste continued with letters: a pasted password must not become a learned word)."""
        typed = self.typed_text
        at = typed.rfind(word) if word else -1
        start = len(self.text) - len(typed)
        if at == 0 and start and self.text[start - 1].isalnum():
            return None   # it goes on from a pasted word
        return typed[:at] if at >= 0 else None
