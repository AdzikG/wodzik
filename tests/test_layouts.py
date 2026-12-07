"""The compact and the full QWERTY layout: their frame, symbol keys of two characters, Shift and Caps Lock."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from wodzik.engine.composer import Composer
from wodzik.engine.keyboard import KeyboardLogic
from wodzik.engine.predictor import Predictor
from wodzik.output import BufferOutput
from wodzik.ui import layouts
from wodzik.ui.keygrid import KeyGrid, shift_symbol
from wodzik.ui.theme import build_theme

app = QApplication.instance() or QApplication([])
LAYERS = ("letters", "sym1", "sym2", "emoji", "emoticons")


def _x(rows, key_id):
    """Left edge of a key in key units."""
    for row in rows:
        x = 0.0
        for key in row:
            if key.id == key_id:
                return x
            x += key.width
    raise KeyError(key_id)


def test_every_row_is_as_wide_and_ids_are_unique_in_both_layouts():
    for numbers in (False, True):
        for layer in LAYERS:
            rows = layouts.key_rows(layer, polish=True, numbers=numbers)
            for row in rows:
                assert abs(sum(k.width for k in row) - layouts.ROW_UNITS) < 1e-9, (layer, numbers, row)
            ids = [k.id for row in rows for k in row if k.kind == "char"]
            assert len(ids) == len(set(ids)), (layer, numbers)


def test_the_right_edge_and_the_corner():
    for numbers in (False, True):
        rows = layouts.key_rows("letters", polish=True, numbers=numbers)
        right = [row[-1].id for row in rows]
        assert right[-4:] == ["back" if not numbers else "enter:above", "enter", "shift", "del"]
        assert rows[-1][0].id == "mod:ctrl"   # Ctrl in the bottom left corner
    full = layouts.key_rows("letters", polish=True, numbers=True, word_backspace=True)
    back = full[0][-1]   # one row high, as wide as Enter's lower part
    assert back.id == "back" and back.down == 0 and back.hold_value == "back_word"
    enter = full[2][-1]   # an upside-down L: two rows high, narrower in the row of q-p
    assert enter.id == "enter" and enter.up == 1 and enter.top_width == full[1][-1].width < enter.width == back.width
    assert full[2][0].id == "caps"
    # a physical keyboard: - = after the digits, [ ] after p, ; ' after l, , . / after m
    pairs = [[(k.value, k.alt) for k in row if k.kind == "char"] for row in full]
    assert pairs[0][-2:] == [("-", "_"), ("=", "+")]
    assert pairs[1][-2:] == [("[", "{"), ("]", "}")]
    assert pairs[2][-2:] == [(";", ":"), ("'", '"')]
    assert pairs[3][-3:] == [(",", "<"), (".", ">"), ("?", "/")]
    sym = layouts.key_rows("sym1", polish=True, numbers=True)   # the symbol layers keep ( )
    assert [k.value for k in sym[1][-3:-1]] == ["[", "]"] and [k.value for k in sym[2][-3:-1]] == ["(", ")"]
    assert {k.label for k in full[3] if k.id == "shift"} == {"Shift"}
    for layer in ("letters", "sym1", "sym2", "emoji"):   # every character key as wide as a letter, the digits
        for row in layouts.key_rows(layer, polish=True, numbers=True):   # a bit narrower
            for key in row:
                if key.kind == "char":
                    assert abs(key.width - (0.95 if key.id.startswith(layouts.NUMBER_KEY) else 1.0)) < 1e-9, key
        ids = [k.id for row in layouts.key_rows(layer, polish=True, numbers=True) for k in row if k.kind == "char"]
        assert len(ids) == len(set(ids)), layer


def test_enter_spans_two_rows_under_backspace():
    from PySide6.QtCore import QPointF
    grid = KeyGrid(build_theme("graphite"))
    grid.set_rows(layouts.key_rows("letters", polish=True, numbers=True),
                  heights=[layouts.NUMBER_ROW_HEIGHT, 1, 1, 1, 1])
    grid.resize(1000, 300)
    grid.grab()
    back, enter, p, a, one = (grid.key_rect(i) for i in ("back", "enter", "c:p", "c:a", layouts.NUMBER_KEY + "1"))
    assert back.top() == one.top() and back.bottom() == one.bottom() < p.top()   # one row high
    assert enter.top() == p.top() and enter.bottom() == a.bottom() and abs(back.right() - enter.right()) < 0.01
    assert abs(back.left() - enter.left()) <= 1   # one column with Enter's lower part
    assert grid._key_at(QPointF(enter.right() - 3, p.center().y())).id == "enter"
    # left of the part that rises the key above has the point, below it Enter
    assert grid._key_at(QPointF(enter.left() + 3, p.bottom() - 3)).id == "c:]"
    assert grid._key_at(QPointF(enter.left() + 3, a.center().y())).id == "enter"
    grid.deleteLater()


def test_no_more_than_three_keys_after_m_and_two_characters_a_key():
    rows = layouts.key_rows("letters", polish=True)
    third = [k.value for k in rows[2]]
    assert third[third.index("m") + 1:-1] == [",", ".", "?"]
    for layer in ("letters", "sym1", "sym2"):
        for row in layouts.key_rows(layer, polish=True):
            for key in row:
                if key.kind == "char" and not key.value.isalpha():
                    assert len(key.alt) <= 1, key   # one character in the corner
                    assert len(key.options) <= 1 or (layer, key.value) in {("letters", "?"), ("sym1", "?"),
                                                                           ("sym2", "?")}, key
    keys = {k.value: k for row in rows for k in row}
    assert keys["?"].options == ("/", "!", "|", "\\")   # a longer hold: / by default, ! | \ to pick
    assert (keys[";"].alt, keys["'"].alt, keys["-"].alt, keys["="].alt) == (":", '"', "_", "+")
    assert (keys[","].alt, keys["."].alt, keys["?"].alt) == ("<", ">", "/")
    sym = {k.value: k for row in layouts.key_rows("sym1", polish=True) for k in row}
    assert (sym["("].alt, sym[")"].alt, sym[","].alt, sym["."].alt, sym["?"].alt) == ("[", "]", ";", ":", "!")
    assert (sym["+"].alt, sym["<"].alt, sym[">"].alt, sym['"'].alt) == ("±", "≤", "≥", "„")
    assert "'" not in sym and "|" in sym


def test_the_letters_keep_their_place_in_both_layouts():
    compact = layouts.key_rows("letters", polish=True)
    full = layouts.key_rows("letters", polish=True, numbers=True)
    for ch in "qaz":
        assert _x(compact, f"c:{ch}") == _x(full, f"c:{ch}")
    assert layouts.letter_centers()["q"] == (2.0, 0.5)   # as before the 15th column


def test_the_number_row_widens_its_digits_and_alt_draws():
    row = layouts.key_rows("letters", polish=True, numbers=True)[0]
    assert next(k for k in row if k.value == "=").width == 1.0
    assert abs(next(k for k in row if k.value == "1").width - 0.95) < 1e-9   # narrower: room for Backspace
    grid = KeyGrid(build_theme("graphite"))
    grid.set_rows(layouts.key_rows("letters", polish=True))
    grid.resize(900, 280)
    grid.set_states({"mod:alt": "on"}, alt_mode=True)   # ó alone, keys without a letter greyed
    grid.grab()
    grid.deleteLater()


def test_the_full_layout_draws():
    grid = KeyGrid(build_theme("graphite"))
    grid.set_rows(layouts.key_rows("letters", polish=True, numbers=True),
                  heights=[layouts.NUMBER_ROW_HEIGHT, 1, 1, 1, 1])
    grid.resize(560, 200)   # low number keys: the hint goes beside the digit
    grid.set_states({"shift": "on"}, uppercase=True, shift_symbols=True)
    grid.grab()
    grid.deleteLater()


def test_shift_types_the_corner_character_of_symbol_keys_only():
    keys = {k.value: k for row in layouts.key_rows("letters", polish=True) for k in row if k.kind == "char"}
    assert shift_symbol(keys[";"]) and shift_symbol(keys[","])
    assert not shift_symbol(keys["e"]) and not shift_symbol(keys["q"])   # ę and the digit are Alt's and the hold's
    # one key in place of key 1, as on a phone: .,?! drawn as a letter field, 1 on a right click and first on a hold
    first = layouts.key_rows("letters", polish=True, t9=True)[0]
    mark = next(k for k in first if k.kind == "marks")
    assert (mark.id, mark.label, mark.alt) == ("t9:1", ".,?!", "1") and not shift_symbol(mark)
    assert mark.options[0] == "1" and {".", ",", "?", "!"} <= set(mark.options) and "0" not in mark.options
    # 0 under 8, on the space bar, as on a phone; the digit layer has its own 0
    space = next(k for k in layouts.key_rows("letters", polish=True, t9=True)[-1] if k.id == "space")
    assert space.alt == "0" and space.options == ("0",)
    assert not any(k.alt for row in layouts.key_rows("sym1", polish=True, t9=True) for k in row if k.id == "space")
    assert not any(k.kind == "char" for k in first)
    assert "1" not in layouts.t9_centers()   # no swipe reads it as a letter field


def test_caps_lock_capitals_letters_only():
    out = BufferOutput()
    logic = KeyboardLogic(out, Composer(Predictor.__new__(Predictor), out))
    logic.toggle_caps()
    assert logic.uppercase and logic._capital() and logic.mods["shift"] == 0
    logic.toggle_caps()
    assert not logic.caps


def test_caps_lock_swipes_a_word_in_capitals():
    out = BufferOutput()
    logic = KeyboardLogic(out, Composer(Predictor.__new__(Predictor), out))
    logic.toggle_caps()
    assert logic.swipe_cased(["wyraz", "wyrazy"]) == ["WYRAZ", "WYRAZY"]


def test_a_double_click_on_shift_turns_caps_lock_on_in_the_full_layout():
    out = BufferOutput()
    logic = KeyboardLogic(out, Composer(Predictor.__new__(Predictor), out))
    logic.composer.cap_pending = False
    logic.shift_caps = True
    logic.toggle_mod("shift")
    logic.toggle_mod("shift")
    assert logic.caps and logic.mods["shift"] == 0
    logic.toggle_mod("shift")   # a click ends it
    assert not logic.caps and logic.mods["shift"] == 0
    logic.shift_caps = False    # the compact layout: Shift locks
    logic.toggle_mod("shift")
    logic.toggle_mod("shift")
    assert not logic.caps and logic.mods["shift"] != 0
