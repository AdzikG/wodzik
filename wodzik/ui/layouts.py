"""Key layouts: letters, two symbol layers, the tool strip and the shortcut panel."""
from dataclasses import replace

from ..engine.t9 import T9_KEYS, T9_POLISH
from ..engine.textutil import POLISH_ALT
from ..shortcut_edit import combo_label
from .keygrid import AUTOCLICK_KEY, MACRO_SEPARATOR, NUMBER_KEY, Key, panel_icon, word_count

# Segoe Fluent Icons glyphs
ICON_BACKSPACE = ""
ICON_ENTER = ""
ICON_SHIFT = ""
ICON_SETTINGS = ""
ICON_MICROPHONE = ""
ICON_PAUSE = ""
ICON_PANEL_HIDE, ICON_PANEL_SHOW = "\ue89f", "\ue8a0"
ICON_MINIMIZE = "\ue921"
ICON_LOCK = "\ue72e"
ICON_AUTOCLICK = ""   # a pointer: auto-click
ICON_CLOSE =""

LANGUAGE_LABELS = {"pl": "PL", "en": "EN", "pl+en": "PL+EN"}

# Every key shows at most two characters: its own and, in the corner, the one Shift, a hold or a right
# click types. An entry of two characters is such a pair; the frame's keys (- = ( ) , . ?) are added
# around these: 10 + 9 + 7 keys, the counts of the letter rows, so no key moves between layers.
_SYMBOLS = {
    # what the letters lack: ' " ; : < > are there, + beside the digits, „ for Polish quotes
    "sym1": (list("1234567890"), ["@", "#", "$€", "%", "&", "*×", "+±", "/\\", "|~"],
             ["{", "}", "<≤", ">≥", "^`", "°…", "\"„"]),
    "sym2": (list("€£¥¢©®™§¶•"), ["„”", "«»", "‹›", "‘’", "–—", "·…", "×÷", "²³", "½¼"],
             list("≈≠√∞µ‰¤")),
}
# The full layout has the digits above the letters: sym1 puts others in their place
_SYMBOLS_FULL = {"sym1": list("§•–—„”«»¿¡")}
# The character a symbol key types with Shift (also on a hold or a right click)
_PAIRS = {"-": "_", "=": "+", "(": "[", ")": "]", ",": ";", ".": ":", "?": "!", "'": '"'}
ROW_UNITS = 15.0  # every row of the main grid adds up to this width
T9_FIELD = 2.4    # width of one T9 letter field
T9_SIDE = 1.5     # Esc, Tab, Shift, Backspace and Enter beside the fields
T9_MARKS = ".,?!"  # the T9 key 1: quick clicks step through these, as the letters of a field in multi-tap
T9_UNITS = 3 * T9_FIELD + 2 * T9_SIDE   # width of the T9 grid; the window narrows by T9_UNITS / ROW_UNITS
SYMBOLS_LABEL = "&123"  # digits and symbols, as on the Windows touch keyboard
STYLE_CHOICES = ("a_b", "aB", "Ab", "A_B", "a-b")   # labels of the naming styles, as in engine/code.py
# Held symbols of the code mode's row: the operators that start with them, the symbol itself first.
# A bracket pair puts the caret between the brackets.
OPERATORS = {
    "=": ("=", "==", "!=", "<=", ">=", "+=", "-=", "=>"), "<": ("<", "<=", "<<", "<>"), ">": (">", ">=", ">>", "=>"),
    "-": ("-", "->", "-=", "--"), "!": ("!", "!="), "&": ("&", "&&"), "|": ("|", "||"), ":": (":", "::", ":="),
    "*": ("*", "**", "*="), "/": ("/", "//", "/*"), "(": ("(", "()"), "[": ("[", "[]"), "{": ("{", "{}"),
    '"': ('"', '""'), "'": ("'", "''"), "%": ("%", "%="),
}
PAIRS = ("()", "[]", "{}", '""', "''")
# What a letter does with Ctrl or Win held (and Shift with them): shown on the key instead of the letter.
# Common Windows and browser shortcuts only; programs may give the others their own meaning.
SHORTCUT_LABELS: dict[frozenset, dict[str, str]] = {
    frozenset({"ctrl"}): {
        "a": "Zaznacz wszystko", "c": "Kopiuj", "v": "Wklej", "x": "Wytnij", "z": "Cofnij", "y": "Ponów",
        "s": "Zapisz", "f": "Szukaj", "h": "Zamień", "p": "Drukuj", "n": "Nowy", "o": "Otwórz",
        "w": "Zamknij", "t": "Nowa karta", "r": "Odśwież", "b": "Pogrub", "i": "Kursywa", "u": "Podkreśl",
        "k": "Link", "l": "Pasek adresu",
    },
    frozenset({"ctrl", "shift"}): {
        "t": "Przywróć kartę", "n": "Okno prywatne", "v": "Wklej tekst", "z": "Ponów", "s": "Zapisz jako",
        "w": "Zamknij okno",
    },
    frozenset({"win"}): {
        # at most 8 letters a word, or the label gets too small on a key
        "d": "Pulpit", "e": "Pliki", "l": "Zablokuj", "v": "Schowek", "i": "Opcje Windows", "r": "Uruchom",
        "s": "Szukaj", "a": "Szybkie opcje", "x": "Menu", "m": "Ukryj okna", "h": "Dyktuj",
        "n": "Powiado-\nmienia", "w": "Widżety", "p": "Ekran", ".": "Emoji", "tab": "Widok zadań",
    },
    frozenset({"win", "shift"}): {"s": "Wycinek ekranu"},
}


def shortcut_labels(held: set[str]) -> dict[str, str] | None:
    """Names of the shortcuts the letter keys make with the modifiers `held`; None when no Ctrl or Win
    is held (the letters type text) or Alt is among them (no common shortcuts known)."""
    if not held & {"ctrl", "win"}:
        return None
    return SHORTCUT_LABELS.get(frozenset(held), {})
EMOJI_LABEL = "\U0001F642"
SMILEY_LAYERS = ("emoji", "emoticons")
# 12 + 11 + 10 keys per set: the same counts as the letter rows, so the frame of special keys stays put
_SMILEYS = {
    "emoji": (
        "😀 😁 😂 🤣 😊 😉 😍 😘 😎 🤔 😅 🙃",
        "🙂 😇 😋 😜 😏 😢 😭 😡 😱 🤗 😴",
        "👍 👎 👏 🙏 💪 👌 👋 ❤️ 🔥 🎉",
    ),
    "emoticons": (
        ":) :D ;) :P :( :O :* :/ :| <3 xD =)",
        ":-) :-D ;-) :-P :-( :'( B) ^^ -_- :] </3",
        "^_^ o_O :> :3 >:( \\o/ :-* :-/ T_T ;(",
    ),
}
EMOJI_SAMPLE = _SMILEYS["emoji"][0]   # drawn off screen after the start, so the emoji font is loaded


def _chars(text: str, polish: bool = False, extra: str = "") -> list[Key]:
    """Character keys. extra: one more alternative per key, in order (the digits of the top letter row)."""
    return [Key(f"c:{ch}", ch, "char", ch, alt=POLISH_ALT.get(ch, "") if polish else "", extra=extra[i:i + 1])
            for i, ch in enumerate(text)]


# The rows follow a physical keyboard: Esc, Tab, Shift and Ctrl down the left edge, Backspace, Enter,
# Shift and Del down the right one; - = after the top letters, ; ' after the home row, comma, period and
# question mark after the last letter, Alt to the right of the space bar. The symbol layers have ( ) in
# place of ; ' and , ; . : in place of , < . >.

# On the &123 key in every layout (hold, or press the right button for no delay): the symbols
# typed most often between words, among them those without a key on the letter rows.
QUICK_SYMBOLS = tuple("@'\"#%&*/+_")


# A longer hold on these opens a choice of related symbols, the corner character first (the default)
_HOLD = {"?": ("!", "/", "|", "\\")}


def _pair(text: str, width: float = 1.0, hold: tuple[str, ...] = ()) -> Key:
    """A symbol key: one character, or two (the second in the corner, typed with Shift, a hold or a right
    click). hold: the choice a longer hold opens, the corner character first."""
    return Key(f"c:{text[0]}", text[0], "char", text[0], width, alt=text[1:], hold=hold or _HOLD.get(text[0], ()))


def _sym(ch: str, width: float = 1.0) -> Key:
    """A key of the frame shared by the layers (- = ( ) , . ? '), with its Shift character."""
    return _pair(ch + _PAIRS.get(ch, ""), width)


def _punctuation(width: float = 1.0, letters: bool = False) -> list[Key]:
    """, . ? after m. On the letters , < . > as on a physical keyboard (; and : have their own key
    there), then ? with / under Shift (a question mark is typed far more often than a slash), a longer hold
    on ? offers / ! | \\; the symbol layers keep , ; . : ? ! beside their own < > /."""
    if letters:
        return [_pair(",<", width), _pair(".>", width), _pair("?/", width, hold=("/", "!", "|", "\\"))]
    return [_sym(ch, width) for ch in ",.?"]


def _special(key_id: str, label: str, kind: str, value: str, width: float, **extra) -> Key:
    return Key(key_id, label, kind, value, width, special=True, **extra)


def _bottom_row(layer: str, space: str = "", style: str = "") -> list[Key]:
    """Both sides of the space bar are 4.5 units, so it sits in the middle of the grid.
    space: the quiet label of the space bar (the dictionary language).
    style: in the code mode the naming-style key (a_b, aB...) takes the place of the smileys."""
    letters = layer == "letters"
    if style:   # code: git in place of voice typing, which is little use in code
        voice = _special("git", "Git", "gitpanel", "git", 1.0, tip="Polecenia git w panelu po prawej")
    else:
        voice = _special("voice", ICON_MICROPHONE, "shortcut", "win+h", 1.0, icon=True, svg="mic")  # Windows voice typing
    if style:   # the current style first: it is the default of the hold
        smileys = _special("style", style, "style", "style", 1.0, hold=(style, *[s for s in STYLE_CHOICES if s != style]),
                           tip="Składanie nazwy z kilku słów; przytrzymaj, żeby zmienić styl")
    else:
        # "smileys" opens whichever set (emoji or text emoticons) was used last
        smileys = _special("emoji", "", "layer", "letters" if layer in SMILEY_LAYERS else "smileys", 1.0, svg="smile",
                           tip="Emoji")
    return [   # Ctrl in the corner, where the hand looks for it on a physical keyboard
        _special("mod:ctrl", "Ctrl", "mod", "ctrl", 1.25),
        _special("mod:win", "Win", "mod", "win", 1.0),
        _special("layer", SYMBOLS_LABEL if letters else "ABC", "layer", "sym1" if letters else "letters", 1.25,
                 hold=QUICK_SYMBOLS if letters else ()),
        smileys,
        Key("space", space, "key", "space", 6.0),
        _special("mod:alt", "Alt", "mod", "alt", 1.25),
        _special("mod:fn", "Fn", "mod", "fn", 1.0),
        voice,
        _special("del", "Del", "key", "del", 1.25, repeat=True),
    ]


def function_row() -> list[list[Key]]:
    """F1-F12, shown in place of the suggestions while Fn is active."""
    return [[Key(f"f{n}", f"F{n}", "key", f"f{n}") for n in range(1, 13)]]


def _esc(width: float = 1.5) -> Key:
    return _special("esc", "Esc", "key", "esc", width)


def _backspace(width: float = 1.5) -> Key:
    return _special("back", ICON_BACKSPACE, "key", "back", width, icon=True, svg="delete", repeat=True)


def _enter(width: float = 2.0) -> Key:
    return _special("enter", ICON_ENTER, "key", "enter", width, icon=True, svg="corner-down-left")


def _top_row(chars: list[Key]) -> list[Key]:
    """Esc, 12 character keys, Backspace."""
    return [_esc(), *chars, _backspace()]


def _home_row(chars: list[Key]) -> list[Key]:
    """Tab, 11 character keys, Enter."""
    return [_special("tab", "Tab", "key", "tab", 2.0), *chars, _enter()]


def _third_row(left: Key, chars: list[Key], right: Key, letters: bool = False) -> list[Key]:
    """Two wide keys around 7 character keys and the three marks: no more than three keys after m."""
    return [left, *chars, *_punctuation(letters=letters), right]


def _t9_rows(polish: bool = False, space: str = "") -> list[list[Key]]:
    """A strict 3 x 3 grid of equal fields between equal side keys; the punctuation with the digit 1 takes
    the place of key 1, as on a phone.

    The grid is T9_UNITS wide instead of ROW_UNITS: the window narrows to match, so keys keep their size.
    """
    def field(digit: str) -> Key:
        # right click: the digit; hold: the digit by default, or one exact letter of the field
        letters = T9_KEYS[digit] + (T9_POLISH.get(digit, "") if polish else "")
        return Key(f"t9:{digit}", T9_KEYS[digit], "t9", digit, T9_FIELD, alt=digit, hold=(digit, *letters))

    def side(key_id: str, label: str, kind: str, value: str, **extra) -> Key:
        return _special(key_id, label, kind, value, T9_SIDE, **extra)

    # one key, as on a phone: a click types the full stop, quick clicks step through T9_MARKS (multi-tap),
    # a right click (or Alt) types the digit 1, a hold offers 1 first, then the marks (four narrow keys in the
    # field were too small to hit). Drawn as the letter fields: .,?! with 1 in the corner. 0 is on the space
    # bar under 8, as on a phone (_t9_bottom).
    marks = Key("t9:1", T9_MARKS, "marks", "1", T9_FIELD, alt="1", hold=("1", *T9_MARKS, ":"))
    bottom = _t9_bottom("letters", space)
    return [
        [side("esc", "Esc", "key", "esc"), marks, field("2"), field("3"),
                                                      side("back", ICON_BACKSPACE, "key", "back", icon=True, svg="delete", repeat=True)],
        [side("tab", "Tab", "key", "tab"), field("4"), field("5"), field("6"),
         side("enter", ICON_ENTER, "key", "enter", icon=True, svg="corner-down-left")],
        # "abc" switches between words worked out by the dictionary and plain multi-tap (abc abc abc -> c);
        # it is lit while multi-tap is on
        [side("shift", ICON_SHIFT, "mod", "shift", icon=True, svg="arrow-big-up"), field("7"), field("8"), field("9"),
         side("multitap", "abc", "tool", "multitap")],
        bottom,
    ]


def _t9_bottom(layer: str, space: str = "") -> list[Key]:
    """The bottom row of every T9 layer; only the layer key and the smiley key change their target."""
    letters = layer == "letters"
    bottom = [   # Ctrl in the corner, as in QWERTY
        _special("mod:ctrl", "Ctrl", "mod", "ctrl", 1.2),
        _special("mod:win", "Win", "mod", "win", 0.9),
        _special("layer", SYMBOLS_LABEL if letters else "ABC", "layer", "sym1" if letters else "letters", 0.9,
                 hold=QUICK_SYMBOLS if letters else ()),
        _special("emoji", "", "layer", "letters" if layer in SMILEY_LAYERS else "smileys", 0.9, svg="smile",
                 tip="Emoji"),
        # exactly under the middle column of fields; on the letters 0 as on a phone: right click, hold or Alt
        Key("space", space, "key", "space", T9_FIELD, alt="0" if letters else ""),
        _special("mod:alt", "Alt", "mod", "alt", 0.9),
        _special("mod:fn", "Fn", "mod", "fn", 0.9),
        _special("voice", ICON_MICROPHONE, "shortcut", "win+h", 0.9, icon=True, svg="mic"),
        _special("del", "Del", "key", "del", 1.2, repeat=True),
    ]
    assert abs(sum(k.width for k in bottom[:4]) - (T9_SIDE + T9_FIELD)) < 1e-9  # the space starts where field 8 does
    return bottom


# The other layers of T9 keep the narrow window: the frame of side keys and the bottom row stay, the
# middle (3 x T9_FIELD) holds a keypad of digits or pages of 6 x 3 symbols or smileys.
T9_DIGITS = ("123,", "456.", "7890")
# the first page starts with what the letters have no key for: quotes and brackets
T9_SYMBOL_PAGES = ("'\"()[]{}<>@#$%&*+=", "-_/\\|:;!?~^`€£„”–…", "°•×÷±§«»²³½≈≠≤≥√∞¼")
T9_PER_PAGE = 18
T9_PAGE_COLUMNS = 6


def t9_pages(layer: str) -> int:
    """How many pages a T9 layer has (the page key cycles through them)."""
    if layer == "sym2":
        return len(T9_SYMBOL_PAGES)
    if layer in SMILEY_LAYERS:
        count = sum(len(row.split()) for row in _SMILEYS[layer])
        return -(-count // T9_PER_PAGE)
    return 1


def _t9_page_rows(items: list[str], page: int, pages: int, right: Key) -> list[list[Key]]:
    """Three rows of T9_PAGE_COLUMNS keys between the side keys, the page key on the left; the last page
    is filled with empty places."""
    width = 3 * T9_FIELD / T9_PAGE_COLUMNS
    shown = items[page * T9_PER_PAGE:(page + 1) * T9_PER_PAGE]
    keys = [Key(f"c:{ch}", ch, "char", ch, width) for ch in shown]
    keys += [Key(f"empty:{i}", "", "none", "", width, enabled=False) for i in range(T9_PER_PAGE - len(keys))]
    page_key = (_special("page", f"{page + 1}/{pages}", "page", "next", T9_SIDE, tip="Następna strona") if pages > 1
                else Key("empty:page", "", "none", "", T9_SIDE, enabled=False))
    cols = T9_PAGE_COLUMNS
    return [
        [_special("esc", "Esc", "key", "esc", T9_SIDE)] + keys[:cols]
        + [_special("back", ICON_BACKSPACE, "key", "back", T9_SIDE, icon=True, svg="delete", repeat=True)],
        [_special("tab", "Tab", "key", "tab", T9_SIDE)] + keys[cols:2 * cols]
        + [_special("enter", ICON_ENTER, "key", "enter", T9_SIDE, icon=True, svg="corner-down-left")],
        [page_key] + keys[2 * cols:] + [right],
    ]


def _t9_layer_rows(layer: str, page: int, space: str) -> list[list[Key]]:
    """Digits, symbols and smileys in the width of the T9 grid."""
    if layer == "sym1":
        width = 3 * T9_FIELD / 4
        rows = [[_sym(ch, width) if ch in ",." else Key(f"c:{ch}", ch, "char", ch, width)
                 for ch in line] for line in T9_DIGITS]
        plus = Key("c:+", "+", "char", "+", T9_SIDE, hold=tuple("+-*/=%"))
        middle = [
            [_special("esc", "Esc", "key", "esc", T9_SIDE)] + rows[0]
            + [_special("back", ICON_BACKSPACE, "key", "back", T9_SIDE, icon=True, svg="delete", repeat=True)],
            [_special("tab", "Tab", "key", "tab", T9_SIDE)] + rows[1]
            + [_special("enter", ICON_ENTER, "key", "enter", T9_SIDE, icon=True, svg="corner-down-left")],
            [_special("layer2", "#+=", "layer", "sym2", T9_SIDE)] + rows[2] + [plus],
        ]
    elif layer == "sym2":
        pages = len(T9_SYMBOL_PAGES)
        page %= pages
        middle = _t9_page_rows(list("".join(T9_SYMBOL_PAGES)), page, pages,
                               _special("layer2", "123", "layer", "sym1", T9_SIDE))
    else:
        items = [s for row in _SMILEYS[layer] for s in row.split()]
        pages = t9_pages(layer)
        page %= pages
        other = "emoticons" if layer == "emoji" else "emoji"
        switch = _special("smileys", ":-)" if layer == "emoji" else EMOJI_LABEL, "layer", other, T9_SIDE)
        middle = _t9_page_rows(items, page, pages, switch)
    return middle + [_t9_bottom(layer, space)]


def t9_centers() -> dict[str, tuple[float, float]]:
    """Centre of every T9 field in key units, for the swipe decoder."""
    centers = {}
    for r, row in enumerate(_t9_rows()):
        x = 0.0
        for key in row:
            if key.kind == "t9":
                centers[key.value] = (x + key.width / 2, r + 0.5)
            x += key.width
    return centers


SPACE_LABELS = {"pl": "Polski", "en": "English", "pl+en": "Polski + English"}
SPACE_SHORT = {SPACE_LABELS[lang]: label.replace("+", " + ") for lang, label in LANGUAGE_LABELS.items()}


NUMBER_ROW_HEIGHT = 1.0   # the number row is as high as the letter rows (it was 0.7: too small to hit)
SHIFTED_DIGITS = dict(zip("1234567890", "!@#$%^&*()"))   # as on a physical keyboard


FULL_BACK = 2.0   # the full layout's Backspace: one row high, as wide as Enter's lower part under it


def number_row(back: Key) -> list[Key]:
    """The full layout's top row: Esc, the digits (as wide as the row leaves them), - =, and Backspace as
    wide as Enter's lower part. Shift, a hold or a right click types the symbol over the digit."""
    width = (ROW_UNITS - 1.5 - 2.0 - FULL_BACK) / 10
    digits = [Key(f"{NUMBER_KEY}{d}", d, "char", d, width, alt=s) for d, s in SHIFTED_DIGITS.items()]
    return [_esc(), *digits, _sym("-"), _sym("="), replace(back, width=FULL_BACK)]


def _full_layout(rows: list[list[Key]], layer: str) -> list[list[Key]]:
    """The compact rows turned into the full layout: the number row above, Tab up a row in place of Esc,
    Caps Lock in place of Tab, - = in the number row and [ ] after p; Enter two rows high at the end of the
    rows of q-p and a-l. The keys of the letters stay put."""
    top, home, *rest = rows
    # - _ went up beside = +: the brackets end the row of q-p, as on a physical keyboard
    middle = top[1:-1] if layer in SMILEY_LAYERS else [*top[1:11], _pair("[{"), _pair("]}")]
    between = Key("enter:above", "", "spacer", "", top[-1].width, enabled=False)
    first = [_special("tab", "Tab", "key", "tab", 1.5), *middle, between]
    second = [_special("caps", "Caps", "caps", "caps", 2.0, tip="Caps Lock: wielkie litery, znaki bez zmian"),
              *home[1:-1], replace(home[-1], up=1.0, top_width=top[-1].width)]
    # Enter is an upside-down L, as on a European keyboard: in the row of q-p only as wide as the place
    # after ], its full width in its own row, so every character key keeps the width of a letter
    # Shift by name: a double click on it turns Caps Lock on, the key beside the letters
    rest = [[replace(k, label="Shift", icon=False, svg="") if k.id == "shift" else k for k in row] for row in rest]
    return [number_row(top[-1]), first, second, *rest]


def key_rows(layer: str, polish: bool, t9: bool = False, language: str = "", code_symbols: str = "",
             style: str = "", space: str | None = None, word_backspace: bool = False,
             numbers: bool = False, page: int = 0, digits: bool = True, ster: bool = False) -> list[list[Key]]:
    """See _key_rows. word_backspace: a click on Backspace deletes a character, a hold deletes words.
    ster: the Ster key in the bottom row (see _with_ster).
    numbers: the full layout, with the number row above (not in T9 or the code mode, whose callers pass
    False); the top letters then lose their digits, so a hold on e or o gives ę and ó at once.
    digits: without the number row, a hold on the top letters offers their digits; False drops them
    there too (the digits are then on &123 only).
    page: in T9, the page of a symbol or smiley layer (see t9_pages)."""
    numbers = numbers and not t9 and not code_symbols
    if t9 and layer != "letters":
        rows = _t9_layer_rows(layer, page, SPACE_LABELS.get(language, "") if space is None else space)
    else:
        rows = _key_rows(layer, polish, t9, language, code_symbols, style, space, numbers)
    if numbers or not digits:
        rows = [[replace(k, extra="") if k.kind == "char" and k.extra.isdigit() else k for k in row] for row in rows]
    if numbers:
        rows = _full_layout(rows, layer)
    if word_backspace:
        rows = [[replace(k, repeat=False, hold_value="back_word") if k.id == "back" else k for k in row]
                for row in rows]
    # the space bar's language in short, for when it does not fit (T9's narrow space with the gesture hints)
    rows = [[replace(k, short=SPACE_SHORT.get(k.label, "")) if k.id == "space" else k for k in row] for row in rows]
    if ster:
        rows[-1] = _with_ster(rows[-1], t9)
    return rows


STER_TIP = "Ster: przytrzymaj i odchyl mysz, żeby przesuwać kursor w tekście albo przewijać stronę"


def ster_key(width: float = 1.0) -> Key:
    return _special("ster", "", "ster", "ster", width, tip=STER_TIP)


def _with_ster(bottom: list[Key], t9: bool) -> list[Key]:
    """The bottom row with Ster: in QWERTY right of the space bar, which gives up one unit; in T9, whose
    space bar is exactly under the middle fields, right of it in Alt's place, Alt in the place of Win
    (as wide)."""
    if t9:
        alt = next(k for k in bottom if k.id == "mod:alt")
        return [alt if k.id == "mod:win" else ster_key(k.width) if k.id == "mod:alt" else k for k in bottom]
    row = []
    for k in bottom:
        if k.id == "space":
            row += [replace(k, width=k.width - 1.0), ster_key()]
        else:
            row.append(k)
    return row


def _key_rows(layer: str, polish: bool, t9: bool = False, language: str = "", code_symbols: str = "",
              style: str = "", space: str | None = None, numbers: bool = False) -> list[list[Key]]:
    """t9: the letters layer is the T9 grid instead of QWERTY.
    language: dictionary mode, named on the space bar unless `space` names something else (the code language).
    code_symbols: in the code mode, 14 symbols of the language in a row above the letters (QWERTY only);
    holding one offers the operators that start with it (= gives == != <= ...).
    style: label of the naming-style key that replaces the smileys key in the code mode."""
    space = SPACE_LABELS.get(language, "") if space is None else space
    if layer == "letters" and t9:
        return _t9_rows(polish, space)
    if layer == "letters":
        left = _special("shift", ICON_SHIFT, "mod", "shift", 2.5, icon=True, svg="arrow-big-up")
        right = _special("shift", ICON_SHIFT, "mod", "shift", 2.5, icon=True, svg="arrow-big-up")
        rows = [
            # no digit row: the digits are alternatives of the top letters, as on a phone
            _top_row(_chars("qwertyuiop", polish, extra="1234567890") + [_sym("-"), _sym("=")]),
            # ; : and ' " after l, as on a physical keyboard; the brackets are on the symbol layers
            _home_row(_chars("asdfghjkl", polish) + [_pair(";:"), _sym("'")]),
            _third_row(left, _chars("zxcvbnm", polish), right, letters=True),
            _bottom_row(layer, space, style),
        ]
        if code_symbols:
            # ids of their own: "-", "=", ";" and "'" are also on the letter rows
            rows.insert(0, [Key(f"code:{ch}", ch, "char", ch, ROW_UNITS / len(code_symbols), hold=OPERATORS.get(ch, ()))
                            for ch in code_symbols])
        return rows
    if layer in SMILEY_LAYERS:
        first, second, third = ([Key(f"c:{e}", e, "char", e) for e in row.split()] for row in _SMILEYS[layer])
        other = "emoticons" if layer == "emoji" else "emoji"  # the switch shows what it leads to
        label = ":-)" if layer == "emoji" else EMOJI_LABEL
        return [
            _top_row(first),
            _home_row(second),
            [_special("smileys", label, "layer", other, 2.5)] + third + [_special("smileys", label, "layer", other, 2.5)],
            _bottom_row(layer, space),
        ]
    top, middle, bottom = _SYMBOLS[layer]
    if numbers and layer in _SYMBOLS_FULL:   # the digits are on the row above: none twice
        top = _SYMBOLS_FULL[layer]
    other = "sym2" if layer == "sym1" else "sym1"
    label = "#+=" if layer == "sym1" else "123"
    return [
        _top_row([_pair(s) for s in top] + [_sym("-"), _sym("=")]),
        _home_row([_pair(s) for s in middle] + [_sym("("), _sym(")")]),
        _third_row(_special("layer2", label, "layer", other, 2.5), [_pair(s) for s in bottom],
                   _special("layer2", label, "layer", other, 2.5)),
        _bottom_row(layer, space),
    ]


def code_language_row(current: str, languages: list[tuple[str, str]]) -> list[list[Key]]:
    """The choice of the code mode's language in the suggestion bar, the current one lit."""
    return [[Key(f"lang:{lid}", name, "codelang", lid, emphasis=lid == current) for lid, name in languages]]


GIT_PANEL_ROWS = 7


def git_rows(commands, per_row: int = 3) -> list[list[Key]]:
    """Git commands in the side panel (Fn in the code mode), as many per row as the panel is wide.
    A narrow panel takes more rows than GIT_PANEL_ROWS (lower buttons) rather than drop commands."""
    keys = [Key(f"git:{i}", label, "git", text, tip=_git_tip(text)) for i, (label, text) in enumerate(commands)]
    limit = max(GIT_PANEL_ROWS, -(-len(keys) // per_row)) if per_row < 3 else GIT_PANEL_ROWS
    rows = [keys[i:i + per_row] for i in range(0, len(keys), per_row)][:limit]
    return rows + [[Key(f"git:pad{r}", "", "spacer", enabled=False) for _ in range(per_row)]
                   for r in range(GIT_PANEL_ROWS - len(rows))]


def _git_tip(text: str) -> str:
    command = text.replace("{enter}", "").replace("{left}", "").strip()
    return f"{command} (wykonuje od razu)" if text.endswith("{enter}") else f"{command} (wpisuje, resztę dopisujesz)"


def letter_centers() -> dict[str, tuple[float, float]]:
    """Centre of every letter key in key units (x in key widths, y in rows), for the swipe decoder."""
    centers = {}
    for r, row in enumerate(key_rows("letters", polish=False)):
        x = (ROW_UNITS - sum(k.width for k in row)) / 2
        for key in row:
            if key.kind == "char" and len(key.value) == 1 and key.value.isalpha():
                centers[key.value] = (x + key.width / 2, r + 0.5)
            x += key.width
    return centers


TOOL_GAP = 0.45   # width of the space between groups of the tool strip


def _tool_gap(n: int) -> Key:
    return Key(f"gap:{n}", "", "spacer", width=TOOL_GAP, enabled=False)


CODE_LABEL = "</>"


def tool_row(autoclick: bool = False, minimize_to_tray: bool = False) -> list[list[Key]]:
    """The top strip: the menu (mode, language, toggles, settings) and the window buttons. With
    auto-click on, its pause key stays on the strip itself: it must be reachable without the menu."""
    minimize_tip = "Schowaj do zasobnika obok zegara" if minimize_to_tray else "Minimalizuj na pasek zadań"
    row = [   # all drawn from the strip's own icons (keygrid.UI_ICONS), so they come out the same size
        # pause auto-click; it answers a rest even while paused, or it could never be resumed without a click
        Key(AUTOCLICK_KEY, "", "tool", "autoclick", special=True, svg="ui:pointer",
            tip="Autoklik: świeci, gdy działa. Zatrzymaj się tu albo kliknij, żeby wstrzymać lub wznowić"),
        # private mode: one switch with the ⋯ menu's item; lit while on
        Key(PRIVATE_KEY, "", "tool", PRIVATE_KEY, special=True, svg="ui:incognito",
            tip="Tryb prywatny: bez podpowiedzi, poprawek, uczenia i podglądu, np. do hasła w programie, "
                "który nie oznacza pola hasła. Świeci, gdy włączony"),
        # diver mode: lit while on
        Key(DIVER_KEY, "", "tool", DIVER_KEY, special=True, svg="ui:diver",
            tip="Tryb nurka: gdy kursor zjedzie z klawiatury, chowa się ona w małą ikonkę; najechanie na nią "
                "albo klik ją wynurza. Świeci, gdy włączony"),
        Key(MENU_KEY, "", "tool", "menu", special=True, svg="ui:more",
            tip="Klawiatura, język, przełączniki i wszystkie ustawienia"),
        Key("minimize", "", "tool", "minimize", special=True, svg="ui:minimize", tip=minimize_tip),
        Key("hide", "", "tool", "hide", special=True, svg="ui:close", tip="Ukryj w zasobniku obok zegara"),
    ]
    return [[k for k in row if autoclick or k.id != AUTOCLICK_KEY]]


MENU_KEY = "menu"
PRIVATE_KEY = "private"
DIVER_KEY = "diver"
MENU_HEADER = 0.62        # height of a section title relative to an item row
MENU_HEADER_LATER = 0.84  # ... of a later one, with room above it to set it off from the choices before it
MENU_CHOICE = 0.92        # a row of choices (QWERTY T9 </>, PL EN PL+EN)
MENU_LINE = 0.34          # the line between the parts


def menu_rows(language: str, code_language: str, code_languages: list[tuple[str, str]],
              t9_available: bool, code_available: bool) -> tuple[list[list[Key]], list[float]]:
    """The ⋯ menu: the keyboard (when T9 or code may be chosen), the dictionary language (in code the
    programming language), the toggles and the full settings. Returns the rows and their heights.
    code_language: its id while in the code mode, else "". Every row is UNITS wide (buttons share it)."""
    units = 3

    def header(key_id: str, text: str) -> list[Key]:
        return [Key(key_id, text, "menu_title", width=units, enabled=False)]

    def line(n: int) -> list[Key]:
        return [Key(f"menu:line{n}", "", "menu_sep", width=units, enabled=False)]

    def share(keys: list[Key]) -> list[Key]:
        for key in keys:
            key.width = units / len(keys)
        return keys

    rows, heights = [], []
    if t9_available or code_available:
        modes = [Key("qwerty", "QWERTY", "tool", "qwerty")]   # no tooltips in the menu: the labels say it
        if t9_available:
            modes.append(Key("t9", "T9", "tool", "t9"))
        if code_available:
            modes.append(Key("code", CODE_LABEL, "tool", "code"))
        rows += [header("menu:h:mode", "Klawiatura"), share(modes)]
        heights += [MENU_HEADER, MENU_CHOICE]
    if code_language:
        rows.append(header("menu:h:lang", "Język programowania"))
        heights.append(MENU_HEADER_LATER if rows[:-1] else MENU_HEADER)
        keys = [Key(f"lang:{lid}", name, "codelang", lid) for lid, name in code_languages]
        for i in range(0, len(keys), units):   # a shorter last row keeps choices one unit wide
            rows.append(keys[i:i + units])
            heights.append(MENU_CHOICE)
    else:
        later = bool(rows)
        rows += [header("menu:h:lang", "Język słownika"),
                 share([Key(f"dict:{mode}", label, "tool", f"dict:{mode}") for mode, label in LANGUAGE_LABELS.items()])]
        heights += [MENU_HEADER_LATER if later else MENU_HEADER, MENU_CHOICE]
    rows.append(line(1))
    heights.append(MENU_LINE)
    # the private mode has its key on the strip itself: not here a second time
    for key_id, label, icon in (("lock", "Zablokuj rozmiar", "ui:m-lock"),
                                ("panel", "Panel skrótów", "ui:m-panel")):
        rows.append([Key(key_id, label, "tool", key_id, units, svg=icon)])
        heights.append(1.0)
    rows += [line(2), [Key("settings", "Wszystkie ustawienia", "tool", "settings", units, svg="ui:cog")]]
    heights += [MENU_LINE, 1.0]
    return rows, heights


MACRO_SHOWN = 5        # macros in the Fn panel: the ones run last; every one is on its key too
MACRO_HEAD = 0.45      # the panel's heading row, in rows
MACRO_LABEL_CHARS = 80


def macro_title(name: str, text: str) -> str:
    """What a macro is called on its button and its key: its name, or without one its text."""
    return name or " ".join(text.split())


def macro_rows(macros: dict[str, tuple[str, str]], recent: bool = False) -> tuple[list[list[Key]], list[float]]:
    """The side panel while Fn is active: a heading, then the first MACRO_SHOWN macros (the caller puts
    the ones run last first; recent: there is at least one), one button each, its key and its name.
    No scrolling: every macro also shows its name on its own key. Returns the rows and their heights."""
    head = Key("macro:head", "OSTATNIO UŻYTE" if recent else "MAKRA", "macro_head", enabled=False)
    if not macros:
        return [[head], [Key("macro:none", "Brak makr – dodaj w ustawieniach", "tool", "settings")]], [MACRO_HEAD, 1.0]
    rows = []
    for ch, (name, text) in list(macros.items())[:MACRO_SHOWN]:
        full = macro_title(name, text)
        rows.append([Key(f"macro:{ch}", f"{ch}{MACRO_SEPARATOR}{full[:MACRO_LABEL_CHARS]}", "macro", ch, emphasis=True,
                         tip=full if len(full) > 24 else "")])
    rows += [[Key(f"macro:pad{r}", "", "macro", enabled=False)] for r in range(len(rows), MACRO_SHOWN)]
    return [[head], *rows], [MACRO_HEAD] + [1.0] * MACRO_SHOWN


SHORTCUT_MIN_ROWS = 5   # a panel of fewer rows is filled up with empty ones to this many


def shortcut_rows(config: list) -> list[list[Key]]:
    """The user-configurable shortcut buttons: an icon with a tooltip, or a text label.
    Every row fills the panel's width, its buttons share it equally (a `width` in old files is ignored)."""
    rows = []
    most = max((len(row) for row in config if row), default=1)
    for r, row in enumerate(config):
        keys = []
        for c, item in enumerate(row):
            combo = str(item.get("keys", "")).lower().replace(" ", "")
            media = combo.startswith(("media_", "volume_"))
            # a held key repeats, but not one that toggles (play/pause, mute) or skips a whole track
            single = "+" not in combo and (not media or combo in ("volume_up", "volume_down"))
            text = str(item.get("text", combo))
            pressed = combo_label(combo)
            tip = text if media or pressed.lower() in text.lower() else f"{text} ({pressed})"
            name, glyph = str(item.get("icon", "")), ""
            svg = panel_icon(name)
            if not svg:
                try:
                    glyph = chr(int(name, 16)) if len(name) <= 6 else ""   # a Segoe code point, e.g. E8C8
                except ValueError:
                    pass   # no icon, or neither a file nor a code point: the text is the label
            keys.append(Key(f"s:{r}:{c}", glyph or ("" if svg else text), "shortcut", combo,
                            most / len(row), icon=bool(glyph), repeat=single, tip=tip, svg=svg))
        if keys:
            rows.append(keys)
    # a short panel has somewhat larger buttons than a full one, but not a whole panel's height
    rows += [[Key(f"s:pad{r}", "", "shortcut", width=most, enabled=False)]
             for r in range(len(rows), SHORTCUT_MIN_ROWS)]
    return rows


EMOJI_AFTER = 3   # emoji for the typed word come after this many word suggestions, still in view


def emoji_set() -> list[str]:
    """The emoji on the keyboard's own emoji layer: the most familiar ones."""
    return " ".join(_SMILEYS["emoji"]).split()


IMAGE = object()   # suggestion_row(paste=IMAGE): the clipboard holds an image and no text


def suggestion_row(items: list[str], auto: str | None, count: int = 5, add: str | None = None,
                   replacing: tuple = (), emoji: tuple = (), paste: object = None,
                   undo: str | None = None, to_end: bool = False) -> list[list[Key]]:
    """The flowing suggestion row: as many keys as there are suggestions, each as wide as its word.

    undo: the word as typed before the autocorrect just made; a button that brings it back comes first.
    add: a word that is in no dictionary; a button that adds it comes first.
    replacing: words that would replace the word just swiped; drawn quieter than next-word guesses.
    emoji: emoji for the word being typed (serce: ❤️); a click puts the emoji in place of the word.
    paste: the start of the clipboard text ("" when it must not be shown), or IMAGE; a button that
    pastes it comes first.
    to_end: the caret stands where a word was typed again; a button that takes it to the end comes first."""
    keys = [Key(f"sug:{i}", word, "suggestion", word, emphasis=word == auto, special=word in replacing)
            for i, word in enumerate(items[:count])]
    found = [Key(f"emoji:{i}", e, "emoji", e, tip="Wstaw emoji zamiast słowa") for i, e in enumerate(emoji)]
    keys[EMOJI_AFTER:EMOJI_AFTER] = found
    if add:   # first, where it is seen without scrolling; it only shows up for words in no dictionary
        keys.insert(0, Key("sug:add", f"+ {add}", "add_word", add, special=True))
    if undo:
        keys.insert(0, Key("sug:undo", f"↶ {undo}", "undo_correction", undo, special=True,
                           tip="Przywraca słowo tak, jak je wpisano, i dodaje je do słownika osobistego"))
    if paste is not None:   # the paste button and, right after it, one that puts it away unused
        keys[0:0] = [
            Key("sug:paste", "Wklej obraz", "paste", special=True, tip="Wkleja obraz ze schowka") if paste is IMAGE
            else Key("sug:paste", f"Wklej: „{paste}”" if paste else "Wklej", "paste", special=True,
                     tip="Wkleja sam tekst ze schowka, bez formatowania"),
            Key("sug:paste_off", "×", "paste_off", special=True, joined=True, tip="Chowa przycisk wklejania")]
    if to_end:
        keys.insert(0, Key("sug:end", "Na koniec", "edit_end", special=True,
                           tip="Kursor wraca na koniec tekstu"))
    return [keys]


# what can be done with text selected in another program, in the order shown
SELECTION_ACTIONS = {
    "copy": ("Kopiuj", "Kopiuje zaznaczenie (Ctrl+C)"),
    "cut": ("Wytnij", "Wycina zaznaczenie (Ctrl+X)"),
    "delete": ("Usuń", "Usuwa zaznaczenie (Delete)"),
    "wrap_paren": ("( )", "Bierze zaznaczenie w nawias"),
    "wrap_quote": ("„ ”", "Bierze zaznaczenie w cudzysłów"),
    "recase": ("Aa", "Zmienia wielkość liter po kolei: ala → Ala → ALA → ala; zaznaczenie zostaje"),
    "learn": ("+ {}", "Dodaje słowo do słownika osobistego"),
    "learn_all": ("+ {}", "Dodaje do słownika osobistego słowa z zaznaczenia, których nie zna: {}"),
    "block": ("Zablokuj „{}”", "Słowo przestaje być podpowiadane (przywrócisz je w ustawieniach)"),
    "unblock": ("Odblokuj „{}”", "Słowo znów będzie podpowiadane"),
}


# the selection actions drawn with an icon before their name, as on the website
SELECTION_ICONS = {"copy": "panel:copy", "cut": "panel:scissors", "delete": "panel:trash"}


SHOWN_MISSING = 12   # new words of a selection named in the tooltip of the button that adds them


def selection_row(actions: list[str], word: str = "", missing: list[str] = ()) -> list[list[Key]]:
    """Buttons for text selected in another program (the suggestion bar or the bubble over the selection).
    missing: the selection's words the dictionaries do not know (the learn_all button)."""
    keys = []
    for action in actions:
        label, tip = SELECTION_ACTIONS[action]
        if action == "learn_all":
            named = ", ".join(missing[:SHOWN_MISSING]) + (" …" if len(missing) > SHOWN_MISSING else "")
            label, tip = label.format(word_count(len(missing))), tip.format(named)
        else:
            label = label.format(word)
        keys.append(Key(f"sel:{action}", label, "selection", action, tip=tip, svg=SELECTION_ICONS.get(action, ""),
                        special=action in ("learn", "learn_all", "block", "unblock")))
    return [keys]


def smiley_row(favourites: list[str], recent: list[str]) -> list[list[Key]]:
    """The suggestion bar on the emoji and emoticon layers: pinned smileys (on a shared band), then recent ones."""
    tip = "Prawy klik: przypnij lub odepnij"
    keys = [Key(f"smiley:{i}", s, "smiley", s, special=True, tip=tip) for i, s in enumerate(favourites)]
    keys += [Key(f"smiley:{len(favourites) + i}", s, "smiley", s, tip=tip) for i, s in enumerate(recent)]
    if not keys:
        keys = [Key("smiley:none", "Tu pojawią się ostatnio użyte – prawy klik przypina ulubione", "suggestion",
                    enabled=False)]
    return [keys]


def edit_words_row(words: list[tuple[int, str]]) -> list[list[Key]]:
    """Editing a word typed earlier, first step (a tap on the text preview): the words of the line in
    reading order, a click picks one; the cross leaves."""
    keys = [Key("edit:close", "", "edit_close", svg="x", tip="Wróć do pisania")]
    keys += [Key(f"edit:word:{at}", word, "edit_word", str(at), tip="Popraw albo usuń to słowo")
             for at, word in words]
    return [keys]


def edit_word_row(word: str, choices: list[str]) -> list[list[Key]]:
    """Second step: what `word` can become, and deleting it; the arrow goes back to the words."""
    keys = [Key("edit:back", "", "edit_back", svg="arrow-left", tip="Inne słowo")]
    retype = Key("edit:retype", "Wpisz od nowa", "edit_retype", special=True,
                 tip="Usuwa słowo i zostawia kursor w jego miejscu: wpisz albo przeciągnij nowe, potem „Na koniec”")
    if not choices:   # nothing near it: typing it again is the way, so it comes first
        keys.append(retype)
    keys += [Key(f"edit:pick:{i}", choice, "edit_pick", choice, tip=f"„{word}” → „{choice}”")
             for i, choice in enumerate(choices)]
    if choices:
        keys.append(retype)
    keys.append(Key("edit:delete", f"Usuń „{word}”", "edit_delete", special=True, tip="Usuwa słowo z jedną spacją"))
    return [keys]


def edit_note_row(text: str) -> list[list[Key]]:
    """Why an edit was not made, with a button that goes back to typing."""
    return [[Key("edit:note", text, "edit_note", enabled=False), Key("edit:close", "OK", "edit_close")]]


def secret_row(password: bool = True, private: bool = False, voice: bool = False) -> list[list[Key]]:
    """The suggestion bar while a password field has the focus, a program excluded in the privacy settings
    is in front, or the private mode is on. voice: Windows voice typing is still open (it was before)."""
    where = "Pole hasła" if password else "Tryb prywatny" if private else "Program wykluczony"
    if voice and (password or private):
        return [[Key("sug:secret", f"{where} – pisanie głosem nadal otwarte, zamknij jego panel (X)", "suggestion",
                     enabled=False, emphasis=True)]]
    return [[Key("sug:secret", f"{where} – bez podpowiedzi i zapisywania słów", "suggestion", enabled=False)]]


def elevated_row() -> list[list[Key]]:
    """The suggestion bar while a program run as administrator is in front: Windows drops what is typed there."""
    return [[Key("sug:elevated", "Okno administratora – Windows nie pozwala tu pisać z klawiatury ekranowej",
                 "suggestion", enabled=False)]]
