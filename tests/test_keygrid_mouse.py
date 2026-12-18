"""KeyGrid under the mouse: a hold, the space bar (no gestures since 2026-12-07); word counts, media keys."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from wodzik.ui.keygrid import HOLD_FASTEST_MS, HOLD_REPEAT_MS, KeyGrid, word_count
from wodzik.ui.layouts import key_rows
from wodzik.ui.theme import build_theme

app = QApplication.instance() or QApplication([])


def mouse(kind, at, buttons=Qt.MouseButton.LeftButton):
    return QMouseEvent(kind, at, at, Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier)


@pytest.fixture
def grid():
    grid = KeyGrid(build_theme("light"))
    grid.set_rows(key_rows("letters", polish=True))
    grid.resize(860, 240)
    grid.grab()   # lays the keys out
    sent = []
    grid.activated.connect(lambda key, right: sent.append(key.id))
    return grid, sent


def drag(grid, dx, dy=0.0):
    start = grid.key_rect("space").center()
    end = QPointF(start.x() + dx, start.y() + dy)
    grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, start))
    grid.mouseMoveEvent(mouse(QEvent.Type.MouseMove, end))
    grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.NoButton))


def test_a_click_tells_where_in_its_key_it_fell(grid):
    grid, _ = grid
    grid.set_rows(key_rows("letters", polish=True, t9=True))
    grid.grab()
    rect = grid.key_rect("t9:5")
    grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, QPointF(rect.center().x(), rect.bottom() - 1)))
    x, y = grid.click_at
    assert abs(x) < 0.02 and 0.4 < y <= 0.5
    grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, grid.key_rect("space").center()))
    assert grid.click_at is None


def test_hold_on_shift_locks_it(grid):
    grid, _ = grid
    kinds = []
    grid.activated.connect(lambda key, right: kinds.append(key.kind))
    at = grid.key_rect("shift").center()
    grid.mouseMoveEvent(mouse(QEvent.Type.MouseMove, at, Qt.MouseButton.NoButton))
    grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, at))
    assert grid._hold.isActive()
    grid._on_hold()
    grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, at, Qt.MouseButton.NoButton))
    assert kinds == ["mod_lock"]                       # the release adds no click


def test_held_backspace_deletes_words_faster_and_faster(grid):
    grid, _ = grid
    grid.set_rows(key_rows("letters", polish=True, word_backspace=True))
    grid.grab()
    values = []
    grid.activated.connect(lambda key, right: values.append(key.value))
    at = grid.key_rect("back").center()

    def hold(words):
        grid.mouseMoveEvent(mouse(QEvent.Type.MouseMove, at, Qt.MouseButton.NoButton))
        grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, at))
        grid._on_hold()
        waits = [grid._repeat.interval()]
        for _ in range(words - 1):
            grid._on_repeat()
            waits.append(grid._repeat.interval())
        grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, at, Qt.MouseButton.NoButton))
        assert not grid._repeat.isActive()
        return waits

    waits = hold(15)
    assert values == ["back_word"] * 15
    assert waits[:4] == [HOLD_REPEAT_MS] * 4 and waits[4] < HOLD_REPEAT_MS
    assert waits == sorted(waits, reverse=True) and waits[-1] == HOLD_FASTEST_MS
    assert hold(1) == [HOLD_REPEAT_MS]                  # the next hold begins slowly again


def test_a_drag_along_the_space_bar_is_a_space_not_a_gesture(grid):
    grid, sent = grid
    drag(grid, -1.5 * grid.key_rect("c:q").width())     # once Backspace, now still on the bar: a space
    drag(grid, 1.5 * grid.key_rect("c:q").width())      # once Enter
    assert sent == ["space", "space"]


def test_word_counts():
    assert [word_count(n) for n in (1, 2, 5, 12, 22)] == ["1 słowo", "2 słowa", "5 słów", "12 słów", "22 słowa"]


def test_media_keys_are_extended_virtual_keys():
    from wodzik import winapi
    assert winapi.vk_of("media_play") == 0xB3 and winapi.vk_of("volume_up") == 0xAF
    assert all(vk in winapi._EXTENDED for vk in winapi.MEDIA_KEYS.values())
