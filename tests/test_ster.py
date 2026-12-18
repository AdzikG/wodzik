import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from wodzik.engine.ster import SCROLL, TEXT, WHEEL_STEP, Steer
from wodzik.ui import layouts
from wodzik.ui.keygrid import KeyGrid
from wodzik.ui.theme import build_theme

app = QApplication.instance() or QApplication([])


def run(steer: Steer, dx: float, dy: float, seconds: float, dt: float = 0.03) -> list:
    actions = []
    for _ in range(round(seconds / dt)):
        actions += steer.step(dx, dy, dt)
    return actions


def keys(actions) -> dict:
    counted = {}
    for a in actions:
        counted[a.keys] = counted.get(a.keys, 0) + a.count
    return counted


def test_the_dead_zone_moves_nothing():
    steer = Steer()
    steer.start(TEXT)
    assert run(steer, 0.2, -0.1, 1.0) == [] and not steer.moved
    steer.start(SCROLL)
    assert run(steer, 0.1, 0.25, 1.0) == []


def test_text_sideways_characters_then_words_then_one_jump():
    steer = Steer()
    steer.start(TEXT)
    chars = keys(run(steer, -0.6, 0.1, 1.0))
    assert list(chars) == [("left",)] and 2 <= chars[("left",)] <= 4      # the first at once, then 1.5-4 a second
    words = keys(run(steer, 1.5, 0.0, 1.0))
    assert list(words) == [("ctrl", "right")] and 2 <= words[("ctrl", "right")] <= 4
    jump = run(steer, 3.0, 0.0, 2.0)
    assert [a.keys for a in jump] == [("end",)]                            # once, however long it is held
    run(steer, 1.5, 0.0, 0.1)
    assert [a.keys for a in run(steer, 3.0, 0.0, 0.5)] == [("end",)]       # again after leaving zone 3
    assert steer.moved


def test_text_up_and_down_lines_then_pages_and_the_axis_locks():
    steer = Steer()
    steer.start(TEXT)
    lines = keys(run(steer, 0.3, 0.8, 1.0))                                # mostly down: no sideways step
    assert list(lines) == [("down",)] and lines[("down",)] >= 2
    fast = keys(run(steer, 0.0, -1.9, 1.0))
    assert list(fast) == [("up",)] and fast[("up",)] >= 4
    assert list(keys(run(steer, 0.0, 2.5, 1.0))) == [("pgdn",)]


def test_text_and_scroll_speeds_are_set_apart():
    def chars(speed: float) -> int:
        steer = Steer(text_speed=speed)
        steer.start(TEXT)
        return keys(run(steer, 0.9, 0.0, 2.0))[("right",)]

    def wheel(speed: float) -> int:
        steer = Steer(scroll_speed=speed)
        steer.start(SCROLL)
        return -sum(a.wheel for a in run(steer, 0.0, 1.5, 2.0))
    assert chars(2.0) >= 1.8 * chars(1.0) and chars(0.5) <= 0.6 * chars(1.0)
    assert wheel(2.0) >= 1.8 * wheel(1.0) and wheel(0.25) <= 0.35 * wheel(1.0)
    steer = Steer(text_speed=2.0)        # the text speed leaves scrolling alone
    steer.start(SCROLL)
    assert -sum(a.wheel for a in run(steer, 0.0, 1.5, 2.0)) == wheel(1.0)


def test_scrolling_goes_both_ways_smoothly_and_faster_further_out():
    steer = Steer()
    steer.start(SCROLL)
    slow = run(steer, 0.0, 0.5, 1.0)
    assert slow and all(not a.horizontal and a.wheel < 0 for a in slow)   # below the centre: the view goes down
    assert all(abs(a.wheel) >= WHEEL_STEP for a in slow)
    steer.start(SCROLL)
    fast = run(steer, 0.0, 1.8, 1.0)
    assert -sum(a.wheel for a in fast) > 4 * -sum(a.wheel for a in slow)
    steer.start(SCROLL)
    sideways = run(steer, -1.2, -0.5, 0.5)   # mostly left: only sideways, the bit of up scrolls nothing
    assert sideways and all(a.horizontal and a.wheel < 0 for a in sideways)


def test_moving_along_one_axis_the_other_needs_a_clear_move_to_take_over():
    steer = Steer()
    steer.start(TEXT)
    assert list(keys(run(steer, 0.6, 0.0, 0.3))) == [("right",)]
    assert list(keys(run(steer, 0.6, -0.9, 0.5))) == [("right",)]   # up now further than right: still sideways
    assert list(keys(run(steer, 0.4, -0.9, 0.5))) == [("up",)]      # twice as far up: lines
    assert steer.label(0.6, -0.9) == "↑ wiersze"
    run(steer, 0.0, 0.0, 0.1)                                         # back in the middle: the lock is gone
    assert list(keys(run(steer, 0.6, -0.5, 0.3))) == [("right",)]


def test_the_label_says_what_moves():
    steer = Steer()
    steer.start(TEXT)
    assert steer.label(0.1, 0) == "" and steer.label(-1.5, 0.2) == "← słowa" and steer.label(0, 2.5) == "↓ strony"
    steer.start(SCROLL)
    assert steer.label(0, 0) == "" and steer.label(0.2, -0.5) == "↑ wolno" and steer.label(0.2, -1.5) == "↑ szybciej"
    assert steer.label(-2.5, 0.3) == "← najszybciej"


# --- the key in the layouts --------------------------------------------------


def test_ster_sits_right_of_a_narrower_space_bar_and_takes_wins_place_in_t9():
    for layer in ("letters", "sym1", "emoji"):
        for numbers in (False, True):
            rows = layouts.key_rows(layer, polish=True, numbers=numbers, ster=True)
            bottom = [k.id for k in rows[-1]]
            assert bottom[bottom.index("space") + 1] == "ster"
            assert all(abs(sum(k.width for k in row) - layouts.ROW_UNITS) < 1e-9 for row in rows)
    plain = next(k for k in layouts.key_rows("letters", polish=True)[-1] if k.id == "space")
    assert plain.width == 6.0 and "ster" not in [k.id for k in layouts.key_rows("letters", polish=True)[-1]]
    for layer in ("letters", "sym1", "emoji"):
        t9 = layouts.key_rows(layer, polish=True, t9=True, ster=True)
        ids = [k.id for k in t9[-1]]
        assert ids[ids.index("space") + 1] == "ster" and ids[1] == "mod:alt" and "mod:win" not in ids
        assert abs(sum(k.width for k in t9[-1]) - layouts.T9_UNITS) < 1e-9


# --- the grid: held, rested on ---------------------------------------------


def mouse(kind, at, buttons=Qt.MouseButton.LeftButton):
    return QMouseEvent(kind, at, at, Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier)


@pytest.fixture
def grid():
    grid = KeyGrid(build_theme("dark"))
    grid.set_rows(layouts.key_rows("letters", polish=True, ster=True))
    grid.resize(860, 240)
    grid.grab()
    grid.events = []
    grid.activated.connect(lambda key, right: grid.events.append(("click", key.id)))
    grid.ster_started.connect(lambda rest: grid.events.append(("start", rest)))
    grid.ster_moved.connect(lambda dx, dy: grid.events.append(("move", round(dx, 2), round(dy, 2))))
    grid.ster_ended.connect(lambda: grid.events.append(("end",)))
    yield grid
    grid.stop_steering()
    grid.deleteLater()


def test_held_ster_reports_the_offset_in_key_widths_and_clicks_nothing(grid):
    at = grid.key_rect("ster").center()
    unit = grid._unit
    grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, at))
    away = QPointF(at.x() - 1.5 * unit, at.y() - 0.5 * unit)   # over other keys: none lights up
    grid.mouseMoveEvent(mouse(QEvent.Type.MouseMove, away))
    assert grid._hover is grid._ster_key and grid.steering
    grid.grab()   # draws the rings without failing
    grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, away, Qt.MouseButton.NoButton))
    assert grid.events == [("start", False), ("move", -1.5, -0.5), ("end",)]
    assert not grid.steering


def test_only_scrolling_makes_the_keyboard_see_through(grid):
    seen = []
    grid.see_through.connect(seen.append)
    at = grid.key_rect("ster").center()
    away = QPointF(at.x() - 1.5 * grid._unit, at.y())
    for scroll in (False, True):
        grid.ster_scroll = scroll
        grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, at))
        grid.mouseMoveEvent(mouse(QEvent.Type.MouseMove, away))
        grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, away, Qt.MouseButton.NoButton))
    assert seen == [False, False, True, False]


def test_a_rest_on_ster_steers_until_a_click_and_no_key_auto_clicks_meanwhile(grid):
    grid.dwell_ms = 800
    grid._still_at = None
    grid._hover = next(k for _, k in grid._cells if k.id == "ster")
    grid._hover_moved()
    assert grid._dwell.isActive()
    grid._on_dwell()
    assert grid.events == [("start", True)] and grid._ster_poll.isActive()
    grid._hover = next(k for _, k in grid._cells if k.id == "c:a")
    grid._dwell_arm()
    assert not grid._dwell.isActive()                    # steering: resting on a letter clicks nothing
    at = grid.key_rect("c:a").center()
    grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, at))   # a click ends it and clicks nothing
    grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, at, Qt.MouseButton.NoButton))
    assert grid.events == [("start", True), ("end",)] and KeyGrid._steering is None


def test_a_right_click_on_ster_is_a_click_for_the_hint(grid):
    at = grid.key_rect("ster").center()
    press = QMouseEvent(QEvent.Type.MouseButtonPress, at, at, Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
                        Qt.KeyboardModifier.NoModifier)
    grid.mousePressEvent(press)
    grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, at, Qt.MouseButton.NoButton))
    assert grid.events == [("click", "ster")]
