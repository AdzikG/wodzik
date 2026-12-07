"""Auto-click: a key clicks itself when the cursor rests on it (KeyGrid dwell), driven without waiting."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from wodzik.engine.composer import Composer
from wodzik.engine.keyboard import LOCKED, ONCE, KeyboardLogic
from wodzik.output import BufferOutput
from wodzik.ui import layouts
from wodzik.ui.keygrid import Key, KeyGrid
from wodzik.ui.theme import build_theme

app = QApplication.instance() or QApplication([])


@pytest.fixture
def grid():
    grid = KeyGrid(build_theme("dark"))
    grid.resize(700, 300)
    grid.set_rows(layouts.key_rows("letters", polish=True))
    grid.dwell_ms = 800
    clicks = []
    grid.activated.connect(lambda key, right: clicks.append((key.kind, key.value, right)))
    grid.clicks = clicks
    yield grid
    grid.deleteLater()


def key(grid, key_id):
    return next(k for _, k in grid._cells if k.id == key_id)


def rest(grid, key_id, moved=True):
    """The cursor moves onto the key and stays: the timer is armed, then it runs out.
    moved=False: the keys changed under a cursor that did not move (offscreen the cursor never moves)."""
    if moved:
        grid._still_at = None
    grid._hover = key(grid, key_id)
    grid._hover_moved()
    armed = grid._dwell.isActive()
    if armed:
        grid._on_dwell()
    return armed


def leave(grid):
    grid._hover = None
    grid._hover_moved()


def test_a_rest_clicks_once_until_the_cursor_leaves(grid):
    assert rest(grid, "c:a") and grid.clicks == [("char", "a", False)]
    assert not grid._dwell.isActive()        # no second click while the cursor stays
    assert not rest(grid, "c:a")             # moved within the key: still the same key
    leave(grid)
    assert rest(grid, "c:a") and len(grid.clicks) == 2


def test_rows_rebuilt_under_a_resting_cursor_click_nothing_more(grid):
    rest(grid, "c:a")
    grid.set_rows(layouts.key_rows("letters", polish=True))   # the suggestion bar is rebuilt after every key
    assert not rest(grid, "c:a")


def test_a_second_rest_on_a_modifier_locks_it(grid):
    rest(grid, "mod:ctrl")
    assert grid._dwell.isActive()            # resting on goes on counting
    grid._on_dwell()
    assert grid.clicks == [("mod", "ctrl", False), ("lock", "ctrl", False)]


def test_backspace_repeats_while_the_cursor_rests(grid):
    rest(grid, "back")
    assert grid._dwell.isActive() and grid._dwell_wait == 400
    grid._on_dwell()
    assert [c[1] for c in grid.clicks] == ["back", "back"]


def test_backspace_stops_repeating_after_its_limit(grid):
    from wodzik.ui.keygrid import DWELL_REPEAT_MAX
    rest(grid, "back")
    while grid._dwell.isActive():
        grid._on_dwell()
    assert len(grid.clicks) == DWELL_REPEAT_MAX + 1   # the first click and its repeats, then the cursor must leave


def test_keys_appearing_under_a_still_cursor_wait_for_it_to_move(grid):
    grid.set_rows(layouts.key_rows("letters", polish=True))   # a window shown or rebuilt under the cursor
    assert not rest(grid, "c:k", moved=False) and grid.clicks == []
    assert rest(grid, "c:k") and grid.clicks == [("char", "k", False)]


def test_keys_that_act_outside_the_text_wait_twice_as_long():
    bar = KeyGrid(build_theme("dark"))
    bar.resize(700, 300)
    bar.set_rows([[Key("sc", "Alt+F4", "shortcut", "alt+f4"), Key("g", "push", "git", "git push")]])
    bar.dwell_ms = 800
    for key_id in ("sc", "g"):
        rest(bar, key_id, moved=True)
        assert bar._dwell_wait == 1600
        leave(bar)
    bar.deleteLater()


@pytest.mark.parametrize("word_backspace", [False, True])
def test_backspace_resting_on_deletes_characters_or_words_as_chosen(grid, word_backspace):
    grid.set_rows(layouts.key_rows("letters", polish=True, word_backspace=word_backspace))
    rest(grid, "back")
    grid._on_dwell()
    assert [c[1] for c in grid.clicks] == ["back", "back"]   # characters by default, whatever a hold does
    leave(grid)
    grid.clicks.clear()
    grid.dwell_back_words = True
    rest(grid, "back")
    grid._on_dwell()
    grid._on_dwell()
    assert [c[1] for c in grid.clicks] == ["back", "back_word", "back_word"]


def test_the_same_key_again_after_a_longer_rest_when_chosen(grid):
    grid.dwell_repeat = True
    rest(grid, "c:n")
    assert grid._dwell.isActive() and grid._dwell_wait == 1600
    leave(grid)
    rest(grid, "enter")                      # not Enter, settings, modes or suggestions: they click once
    assert not grid._dwell.isActive()


def test_a_paused_grid_answers_only_its_pause_key(grid):
    grid.dwell_paused = True
    assert not rest(grid, "c:a")
    tools = KeyGrid(build_theme("dark"))
    tools.resize(700, 30)
    tools.set_rows(layouts.tool_row(autoclick=True))
    tools.dwell_ms, tools.dwell_paused = 800, True
    assert rest(tools, "autoclick")
    tools.deleteLater()


def test_a_rest_picks_in_the_top_strip_menu():
    from wodzik.ui.menu import ToolMenu
    menu = ToolMenu(build_theme("dark"))
    rows, heights = layouts.menu_rows("pl", "", [], t9_available=True, code_available=False)
    menu.grid.resize(300, 280)
    menu.grid.set_rows(rows, heights=heights)
    menu.grid.dwell_ms = 800
    assert rest(menu.grid, "dict:en") and rest(menu.grid, "settings")
    title = menu.grid.key_rect("menu:h:lang")
    assert menu.grid._key_at(title.center()) is None   # a section title is no button: the cursor finds none
    menu.deleteLater()


def test_off_and_pressed_buttons_click_nothing(grid):
    grid.dwell_ms = 0
    assert not rest(grid, "c:a")
    grid.dwell_ms = 800
    grid._pressed = key(grid, "c:b")         # a button held down: a plain click or a swipe is under way
    assert not rest(grid, "c:a")


def test_lock_from_a_second_rest():
    out = BufferOutput()
    logic = KeyboardLogic(out, Composer(out, None))
    logic.toggle_mod("shift")
    assert logic.mods["shift"] == ONCE
    logic.toggle_mod("shift", lock=True)
    assert logic.mods["shift"] == LOCKED


def test_a_swipe_by_resting_starts_on_a_letter_and_ends_with_a_rest(grid):
    swiped = []
    grid.swiped.connect(swiped.append)
    grid.dwell_swipe = grid.swipe_enabled = True
    assert rest(grid, "c:d") and grid._tracing and grid.clicks == []   # no letter typed: the path starts
    for letter in "om":
        centre = grid.key_rect(f"c:{letter}").center()
        for step in range(1, 6):   # the cursor goes there, then trembles a little
            grid._trace_move(centre + type(centre)(step % 2, 0))
    assert grid._dwell.isActive()   # resting at m: the rest that ends the path is being timed
    grid._on_dwell()
    assert not grid._tracing and len(swiped) == 1
    points = swiped[0]
    d, m = (grid.key_rect(f"c:{ch}").center() for ch in "dm")
    assert abs(points[0][0] - d.x() / grid._unit) < 0.1 and abs(points[-1][0] - m.x() / grid._unit) < 0.1
    assert abs(points[-1][1] - 2.5) < 0.1   # row 2 of the grid (z ... m), its middle


def test_a_rest_without_moving_types_the_letter_and_leaving_drops_the_path(grid):
    grid.dwell_swipe = grid.swipe_enabled = True
    rest(grid, "c:w")
    grid._on_dwell()            # rested again without moving: just the letter
    assert grid.clicks == [("char", "w", False)] and not grid._tracing
    leave(grid)
    rest(grid, "c:k")
    grid._trace_move(grid.key_rect("c:o").center())
    grid.leaveEvent(None)       # out of the keyboard: nothing is typed
    assert not grid._tracing and grid.clicks == [("char", "w", False)]


def test_the_suggestion_bar_scrolls_from_its_arrows():
    from PySide6.QtCore import QPointF
    bar = KeyGrid(build_theme("dark"))
    bar.resize(300, 30)
    bar.set_rows(layouts.suggestion_row([f"słowo{i}" for i in range(15)], None, 15), flow=True)
    assert bar._arrows() == (False, True)            # only where words are hidden
    right = QPointF(295, 15)
    assert bar._arrow_at(right) == 1 and bar._key_at(right) is None
    bar._set_arrow(1)
    bar._arrow_since -= 1                            # rested past the delay
    bar._arrow_scroll()
    assert bar._scroll > 0 and bar._arrows()[0]      # moved; the left arrow came
    bar._scroll_to(bar._content)                     # at the end the right arrow goes, and stops scrolling
    bar._arrow_scroll()
    assert bar._arrows() == (True, False) and bar._arrow == 0
    bar.deleteLater()


def test_a_rest_on_the_text_preview_opens_the_words_to_edit(tmp_path):
    from wodzik.settings import Settings
    from wodzik.ui.window import KeyboardWindow
    window = KeyboardWindow(Settings(tmp_path / "settings.yaml"))
    window.resize(860, 300)
    handle = window.handle
    handle.set_preview("ala ma kota")
    handle.set_editable(True)
    window.grab()                                   # lays out and paints: the text and its pencil
    assert not handle._click_area.isEmpty()
    clicks = []
    handle.clicked.connect(lambda: clicks.append(True))
    on_text = handle._click_area.center()
    handle._point_at(on_text)                       # auto-click off: nothing timed
    assert not handle._dwell.isActive()
    handle.dwell_ms = 800
    handle._point_at(on_text)
    assert handle._dwell.isActive()
    handle._on_dwell()
    assert clicks == [True]
    handle._point_at(on_text)                       # still on it: not again until the cursor leaves
    assert not handle._dwell.isActive()
    handle._point_at(QPointF(5, 5))                 # the logo: off the text
    handle._point_at(on_text)
    assert handle._dwell.isActive()
    handle.dwell_paused = True
    handle._point_at(on_text)
    assert not handle._dwell.isActive()
    handle.set_preview("")                           # no text, no pencil: nothing to rest on
    window.grab()
    assert handle._click_area.isEmpty()


def test_t9_space_bar_types_0_on_a_hold():
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QMouseEvent
    grid = KeyGrid(build_theme("dark"))
    grid.resize(500, 300)
    grid.set_rows(layouts.key_rows("letters", polish=True, t9=True))
    clicks = []
    grid.activated.connect(lambda k, right: clicks.append((k.value, right)))
    centre = QPointF(grid.key_rect("space").center())

    def mouse(kind, pos):
        button = Qt.MouseButton.LeftButton
        buttons = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease else button
        event = QMouseEvent(kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)
        {QEvent.Type.MouseButtonPress: grid.mousePressEvent,
         QEvent.Type.MouseButtonRelease: grid.mouseReleaseEvent}[kind](event)

    mouse(QEvent.Type.MouseButtonPress, centre)   # a click: a space
    mouse(QEvent.Type.MouseButtonRelease, centre)
    assert clicks == [("space", False)]
    clicks.clear()
    mouse(QEvent.Type.MouseButtonPress, centre)   # held: the 0, as a right click, and nothing on release
    grid._on_hold()
    mouse(QEvent.Type.MouseButtonRelease, centre)
    assert clicks == [("space", True)]
    grid.deleteLater()
