import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from wodzik.ui.keygrid import KeyGrid, word_count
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
    grid.space_gestures = True
    sent = []
    grid.activated.connect(lambda key, right: sent.append(key.id))
    return grid, sent


def drag(grid, dx, dy=0.0):
    start = grid.key_rect("space").center()
    end = QPointF(start.x() + dx, start.y() + dy)
    grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, start))
    grid.mouseMoveEvent(mouse(QEvent.Type.MouseMove, end))
    grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.NoButton))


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


def test_space_drags(grid):
    grid, sent = grid
    unit = grid.key_rect("c:q").width()
    drag(grid, -1.5 * unit)
    drag(grid, 1.5 * unit)
    drag(grid, 0.3 * unit)                  # a click that slid a little: still a space
    drag(grid, 1.5 * unit, -1.0 * grid.key_rect("c:q").height())   # mostly upwards: no gesture
    assert sent[:3] == ["back", "enter", "space"] and len(sent) == 3


def test_deleting_happens_during_the_drag(grid):
    grid, sent = grid
    values = []
    grid.activated.connect(lambda key, right: values.append(key.value))
    unit = grid._unit   # a key with its gap
    start = grid.key_rect("space").center()

    def move(dx):
        grid.mouseMoveEvent(mouse(QEvent.Type.MouseMove, QPointF(start.x() + dx * unit, start.y())))

    grid.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, start))
    move(-1.2)
    assert values == ["back"]                         # at once, the button still down
    move(-2.6)
    assert values == ["back", "back_word"]            # 1 + 1.5 keys: a word
    move(-1.2)
    move(-2.6)
    assert values == ["back", "back_word"]            # back and forth again: nothing twice
    move(-4.2)
    move(1.5)                                         # over to the Enter side after deleting
    grid.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, start, Qt.MouseButton.NoButton))
    assert values == ["back", "back_word", "back_word"]   # no Enter, no space


def test_word_counts():
    assert [word_count(n) for n in (1, 2, 5, 12, 22)] == ["1 słowo", "2 słowa", "5 słów", "12 słów", "22 słowa"]


def test_media_keys_are_extended_virtual_keys():
    from wodzik import winapi
    assert winapi.vk_of("media_play") == 0xB3 and winapi.vk_of("volume_up") == 0xAF
    assert all(vk in winapi._EXTENDED for vk in winapi.MEDIA_KEYS.values())


def test_space_gestures_off(grid):
    grid, sent = grid
    grid.space_gestures = False
    drag(grid, -0.5 * grid.key_rect("c:q").width())
    assert sent == ["space"]
