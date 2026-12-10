"""What the keyboard offers for text selected in another program, and the clipboard preview. No Qt here."""
import re
from typing import Callable

PREVIEW_CHARS = 24      # characters of the clipboard text shown on the paste button
_WORD = re.compile(r"\w+")
WORD_PUNCTUATION = ".,;:!?\"'()[]„”«»…"
# Programs whose text pattern always reports an empty selection, whatever is selected
BLIND_SELECTION_APPS = frozenset({"code.exe", "code - insiders.exe", "cursor.exe", "windsurf.exe"})
# the selection is retyped between the pair; one line only (an Enter would send a chat message, a Tab
# move the focus), not too long to type at once and without emoji outside the BMP: a long burst
# before one let the editor take the emoji ahead of letters sent before it (e2e, 2026-11-26)
WRAPS = {"wrap_paren": ("(", ")"), "wrap_quote": ("„", "”")}
WRAP_MAX = 500


def can_wrap(text: str) -> bool:
    """Whether a selected text can be retyped inside a pair (see WRAPS)."""
    return (bool(text.strip()) and len(text) <= WRAP_MAX
            and not any(ch in "\r\n\t\v\f" or ord(ch) > 0xFFFF for ch in text))


def wrapped(text: str, action: str) -> str:
    """The text inside the pair of a wrap action; spaces at its ends stay outside ("kot " -> "(kot) ")."""
    opening, closing = WRAPS[action]
    core = text.strip()
    start = text.index(core)
    return text[:start] + opening + core + closing + text[start + len(core):]


def next_case(text: str) -> str:
    """The "Aa" button on a selection (Shift on phones; on a PC Shift keeps Shift+Enter and the like):
    ala ma kota -> Ala ma kota -> ALA MA KOTA -> ala ma kota.
    Mixed case (iPhone, ala Ma) goes to the sentence form first. Text without letters stays."""
    lower = text.lower()
    i = next((n for n, ch in enumerate(lower) if ch.isalpha()), None)
    if i is None:
        return text
    sentence = lower[:i] + lower[i].upper() + lower[i + 1:]
    if text == sentence and sentence != text.upper():
        return text.upper()
    if text == text.upper() and text != lower:
        return lower
    return sentence


def _inside(point: tuple, rect: tuple, margin: float = 0) -> bool:
    x, y, w, h = rect
    return x - margin <= point[0] <= x + w + margin and y - margin <= point[1] <= y + h + margin


def made_here(selection, gesture: tuple, margin: float) -> bool:
    """Whether a selection can be the one the gesture made: gesture is (double click, where pressed,
    where released), in the physical pixels of the selection's rectangles. A drag or a double click
    elsewhere (a window moved, a title bar double-clicked) finds the selection left from before.
    A double click selects the word under it; a drag ends on the line of one end of the selection
    (its press or its release), though maybe beside the text. Without rectangles, the press must
    at least be on the control."""
    double, pressed, released = gesture
    if selection.rects:
        if double:
            return any(_inside(pressed, rect, margin) for rect in selection.rects)
        top = min(r[1] for r in selection.rects) - margin
        bottom = max(r[1] + r[3] for r in selection.rects) + margin
        return any(top <= p[1] <= bottom for p in (pressed, released))
    return selection.bounds is None or _inside(pressed, selection.bounds)


def actions_for(selection, accepts: Callable[[str], bool], known: Callable[[str], bool],
                blocked: Callable[[str], bool], blind: bool = False, wrap: bool = False,
                gesture: tuple | None = None, margin: float = 16) -> tuple[list[str], str]:
    """(actions, word) for a selection made by a drag or a double click; see layouts.SELECTION_ACTIONS.

    selection: a focusguard.Selection, None in a password field. accepts: the personal dictionary
    could record the word; known: it is suggested already; blocked: the user removed it.
    blind: the program reports no selection even when there is one (BLIND_SELECTION_APPS).
    An empty selection from a control that can tell is just a click: nothing is offered. Where it
    cannot tell (no text pattern, or blind), a drag in a text field has almost surely selected
    something: copy and cut work without knowing what, delete would remove a character if not.
    wrap: the wrap actions may be offered (not in code mode); they need the whole text, on one line.
    gesture, margin: see made_here; nothing is offered for a selection the gesture did not make.
    """
    if selection is None or (gesture and not made_here(selection, gesture, margin)):
        return [], ""
    text = selection.text.strip()
    if not text:
        unknown = not selection.readable or blind
        return (["copy", "cut"], "") if selection.editable and unknown else ([], "")
    actions = ["copy"] + (["cut", "delete"] if selection.editable else [])
    if wrap and selection.editable and can_wrap(selection.text):
        actions += list(WRAPS)
        if next_case(selection.text) != selection.text:
            actions.append("recase")
    word = text.strip(WORD_PUNCTUATION)
    if not word or any(ch.isspace() for ch in word) or not accepts(word):
        return actions, ""
    if blocked(word):
        actions.append("unblock")
    elif known(word):
        actions.append("block")
    else:
        actions.append("learn")
    return actions, word


def missing_words(text: str, accepts: Callable[[str], bool], known: Callable[[str], bool],
                  blocked: Callable[[str], bool]) -> list[str]:
    """Words of a selected text that the dictionaries do not know, in order of appearance, once each.
    A capitalised word that also appears in lowercase (the start of a sentence) is taken in lowercase."""
    words = _WORD.findall(text)
    lower = {w for w in words if w.islower()}
    found: dict[str, None] = {}
    for word in words:
        if word[:1].isupper() and word.lower() in lower:
            word = word.lower()
        if word in found or not accepts(word) or known(word) or blocked(word):
            continue
        found[word] = None
    return list(found)


def preview(text: str | None, chars: int = PREVIEW_CHARS) -> str:
    """The start of a clipboard text on one line ('' for none): the first line with text, spaces collapsed."""
    if not text:
        return ""
    line = next((" ".join(part.split()) for part in text.splitlines() if part.strip()), "")
    return line if len(line) <= chars else line[:chars - 1].rstrip() + "…"
