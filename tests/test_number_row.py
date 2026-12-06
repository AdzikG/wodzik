"""The number row: a lower row of digits above the letters, Shift symbols on it."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from wodzik.ui import layouts
from wodzik.ui.keygrid import KeyGrid
from wodzik.ui.theme import build_theme

app = QApplication.instance() or QApplication([])


def test_a_dimmed_key_stays_in_place_and_takes_no_hover_or_click():
    grid = KeyGrid(build_theme("graphite"))
    grid.set_rows(layouts.key_rows("letters", polish=True))
    grid.resize(1000, 280)
    grid.grab()
    centre = grid.key_rect("voice").center()
    assert grid._key_at(centre).id == "voice"
    grid.set_dimmed(frozenset({"voice"}))   # the microphone in a password field
    assert grid._key_at(centre) is None and grid.key_rect("voice") is not None
    grid.grab()   # draws without errors
    grid.deleteLater()


def test_the_row_comes_on_qwerty_layers_only():
    rows = layouts.key_rows("letters", polish=True, language="pl", numbers=True)
    assert rows[0][0].id == "esc" and rows[0][-1].id == "back" and rows[0][-1].down == 0
    assert [k.value for k in rows[0][1:-1]] == list("1234567890-=")
    assert [k.alt for k in rows[0][1:-1]] == list("!@#$%^&*()_+")
    assert abs(sum(k.width for k in rows[0]) - layouts.ROW_UNITS) < 1e-9
    top = {k.value: k for k in rows[1] if k.kind == "char"}
    assert top["e"].options == ("ę",) and top["q"].options == ()   # no digits under the letters any more
    assert len(layouts.key_rows("sym1", polish=True, numbers=True)) == 5
    assert len(layouts.key_rows("emoji", polish=True, numbers=True)) == 5
    assert len(layouts.key_rows("letters", polish=True, t9=True, numbers=True)) == 4
    assert len(layouts.key_rows("letters", polish=False, code_symbols="()[]{}:=.,'\"#_", numbers=True)) == 5   # the code row only


def test_the_digits_under_the_letters_can_be_left_out():
    top = {k.value: k for k in layouts.key_rows("letters", polish=True)[0] if k.kind == "char"}
    assert top["e"].options == ("3", "ę") and top["q"].options == ("1",)
    top = {k.value: k for k in layouts.key_rows("letters", polish=True, digits=False)[0] if k.kind == "char"}
    assert top["e"].options == ("ę",) and top["q"].options == ()   # a hold on e gives ę at once


def test_a_lower_row_keeps_swipe_rows_and_label_size():
    grid = KeyGrid(build_theme("dark"))
    grid.resize(700, 300)
    rows = layouts.key_rows("letters", polish=True, numbers=True)
    grid.set_rows(rows, heights=[layouts.NUMBER_ROW_HEIGHT, 1, 1, 1, 1])
    digit = next(r for r, k in grid._cells if k.value == "1")
    letter = next(r for r, k in grid._cells if k.value == "q")
    assert abs((digit.height() + grid.gap) / (letter.height() + grid.gap) - layouts.NUMBER_ROW_HEIGHT) < 0.01
    assert abs(grid._key_height() - letter.height()) < 0.01   # labels sized by a full row
    a = next(r for r, k in grid._cells if k.value == "a")
    assert abs(grid._in_rows(a.center().y()) - 2.5) < 0.05   # row 2 of the grid, its middle
    assert abs(grid._in_rows(digit.center().y()) - 0.5) < 0.1   # the gap below a key belongs to its row


def test_the_symbol_layers_have_no_digits_twice():
    for layer in ("sym1", "sym2"):
        rows = layouts.key_rows(layer, polish=True, numbers=True)
        below = [k.value for row in rows[1:] for k in row if k.kind == "char"]
        assert not any(v in "0123456789" for v in below)   # ² and ³ are digits to isdigit()
        ids = [k.id for row in rows for k in row if k.kind == "char"]
        assert len(ids) == len(set(ids))
    assert layouts.key_rows("sym1", polish=True)[0][1].value == "1"   # without the row: digits as before
