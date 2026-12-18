"""Text helpers shared by the lexicon, predictor and composer."""
import unicodedata

_FOLD = str.maketrans("ąćęłńóśźż", "acelnoszz")

# Right-click variants of letter keys (x -> ź as on the Polish programmer layout).
POLISH_ALT = {"a": "ą", "c": "ć", "e": "ę", "l": "ł", "n": "ń", "o": "ó", "s": "ś", "z": "ż", "x": "ź"}
POLISH_DIACRITICS = frozenset("ąćęłńóśźż")

_ROWS = (("qwertyuiop", 0.0), ("asdfghjkl", 0.5), ("zxcvbnm", 1.0))   # as drawn: layouts.letter_centers()
LETTER_PLACES = {ch: (x + off, y) for y, (row, off) in enumerate(_ROWS) for x, ch in enumerate(row)}


def fold(text: str) -> str:
    """Lowercase, strip Polish diacritics and apostrophes: 'Żółw' -> 'zolw', "don't" -> 'dont'."""
    return text.lower().translate(_FOLD).replace("'", "")


def _joins(ch: str) -> bool:
    """A character that belongs to the one before it on the screen: an accent, a variation selector,
    a skin tone, the zero width joiner."""
    return (unicodedata.combining(ch) > 0 or ch in "︎️‍" or "\U0001f3fb" <= ch <= "\U0001f3ff"
            or "\U000e0020" <= ch <= "\U000e007f")


def graphemes(text: str) -> list[str]:
    """`text` split into what an arrow key steps over: a letter with its accents, an emoji with its
    selector, skin tone and joined parts (👩‍💻), a flag (two regional letters). Simplified Unicode rules:
    enough for text this keyboard typed."""
    out: list[str] = []
    for ch in text:
        regional = "\U0001f1e6" <= ch <= "\U0001f1ff"
        if out and (_joins(ch) or out[-1].endswith("‍")
                    or (regional and len(out[-1]) == 1 and "\U0001f1e6" <= out[-1] <= "\U0001f1ff")):
            out[-1] += ch
        else:
            out.append(ch)
    return out


def is_word_char(ch: str, extra: str = "") -> bool:
    """Letters, digits (TERG4, mp3, 2026) and the apostrophe of don't."""
    return ch.isalpha() or ch.isdigit() or ch == "'" or ch in extra


def trailing_word(text: str, extra: str = "") -> str:
    """The word at the end of `text`; `extra` adds characters that belong to words (code: digits and _)."""
    i = len(text)
    while i > 0 and is_word_char(text[i - 1], extra):
        i -= 1
    return text[i:]


START = "<s>"  # context marker: the next word begins a sentence


_SKIPPED = " ,;:\"'()"


class Context(str):
    """The previous word; `pair` adds the word before it ("w związku"), lowercased, when there is one.
    `before` is that earlier word as typed, or START when the previous word opened the sentence:
    the key of the language model's word triples."""
    pair: str | None = None
    before: str | None = None


SENTENCE_BREAKS = ".?!\n"
CODE_BREAKS = "\n;{}"   # in code a dot is member access, not the end of a statement


def context_of(before: str, extra: str = "", breaks: str = SENTENCE_BREAKS) -> str | None:
    """The word that precedes the one being typed, START at a sentence start, None if unknown.

    `before` is the known text up to the current word. Commas and similar marks are
    skipped ("wiem, że" -> wiem) because the bigram counts skip them too.
    `extra`: more word characters, as in trailing_word; `breaks`: characters that end a sentence.
    """
    text = before.rstrip(_SKIPPED)
    if not text or text[-1] in breaks:
        return START
    word = trailing_word(text, extra)
    if not word or word.isdigit():   # a number is no word the language model knows: "mam 5 |"
        return None
    context = Context(word)
    earlier = text[: len(text) - len(word)].rstrip(_SKIPPED)
    if earlier and earlier[-1] not in breaks and trailing_word(earlier, extra):
        context.before = trailing_word(earlier, extra)
        context.pair = f"{context.before} {word}".lower()
    elif not earlier or earlier[-1] in breaks:
        context.before = START
    return context


def _build_neighbors() -> dict[str, str]:
    out = {}
    for a, (ax, ay) in LETTER_PLACES.items():
        out[a] = "".join(
            b for b, (bx, by) in LETTER_PLACES.items()
            if b != a and (ax - bx) ** 2 + (ay - by) ** 2 < 1.6
        )
    return out


# Keys physically adjacent on QWERTY; used to correct clicks that land next to the target.
NEIGHBORS = _build_neighbors()


def match_case(typed: str, word: str) -> str:
    """Apply the capitalisation pattern of what the user typed to a dictionary word."""
    if not typed or not typed[0].isupper():
        return word
    if len(typed) > 1 and typed.isupper():
        return word.upper()
    return word[0].upper() + word[1:]


def respects_diacritics(typed: str, word: str) -> bool:
    """A diacritic the user entered explicitly must be kept by the candidate."""
    stripped = word.replace("'", "").lower()
    plain = typed.replace("'", "").lower()
    if len(stripped) < len(plain):
        return False
    return all(t == w for t, w in zip(plain, stripped) if t in POLISH_DIACRITICS)
