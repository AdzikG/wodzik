"""Resizing the keyboard: a corner keeps the shape, a side stretches it only within ASPECT_RANGE; the size
in the settings and its reset. Offscreen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication, QPushButton

from wodzik.settings import BASE_SIZE, Settings
from wodzik.ui.window import ASPECT_RANGE, MIN_SIZE, KeyboardWindow, resize_rect

app = QApplication.instance() or QApplication([])
BASE = QRect(100, 500, *BASE_SIZE)   # 860 x 300, the default shape


def drag(edges, dx, dy, rect=BASE, factor=1.0, extra=0):
    return resize_rect(rect, frozenset(edges), QPoint(dx, dy), factor, extra)


def test_a_corner_scales_both_sides_by_the_one_moved_more():
    assert drag("rb", 86, 0).size().toTuple() == (946, 330)       # 10 % wider: 10 % higher too
    assert drag("rb", 5, 60).size().toTuple() == (1032, 360)      # 20 % higher: 20 % wider
    moved = drag("lt", -86, 0)                                    # the opposite corner stays put
    assert (moved.right(), moved.bottom()) == (BASE.right(), BASE.bottom())


def test_a_side_stretches_only_within_the_range():
    low, high = ASPECT_RANGE
    assert drag("r", 500, 0).width() == round(BASE_SIZE[0] * high)                     # no wider than that
    assert drag("r", 40, 0).width() == 900                                              # within it: free
    assert drag("b", 0, 300).height() == round(BASE_SIZE[0] / (BASE_SIZE[0] / BASE_SIZE[1] * low))
    left = drag("l", -500, 0)
    assert left.right() == BASE.right() and left.width() == round(BASE_SIZE[0] * high)


def test_the_shape_counts_the_layout_not_its_extra_rows():
    # T9 without the panel is narrower (factor), the code mode's row adds height (extra): the same shape
    rect = QRect(0, 0, round(860 * 0.6), 300 + 50)
    stretched = drag("r", 800, 0, rect, factor=0.6, extra=50)
    assert stretched.width() == round(860 * ASPECT_RANGE[1] * 0.6)
    scaled = drag("rb", 0, 30, rect, factor=0.6, extra=50)
    assert scaled.height() == 330 + 50                           # the extra rows do not grow with it


def test_never_below_the_minimum():
    small = drag("rb", -2000, -2000)
    assert small.width() >= MIN_SIZE[0] and small.height() >= MIN_SIZE[1]


def test_the_size_in_the_settings_and_its_reset(tmp_path):
    from wodzik.engine.gestures import GestureLog
    from wodzik.engine.personal import PersonalDictionary
    from wodzik.ui.settings_dialog import SettingsDialog
    settings = Settings(tmp_path / "settings.yaml")
    window = KeyboardWindow(settings)
    window.resize(1200, 300)                                     # stretched by hand earlier
    window.set_scale(120)
    assert window.scale_percent() == 120 and window.height() == round(BASE_SIZE[1] * 1.2)
    dialog = SettingsDialog(settings, window, PersonalDictionary(), GestureLog())
    reset = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Przywróć")
    reset.click()
    assert window.size().toTuple() == BASE_SIZE and (settings.get("window.w"), settings.get("window.h")) == BASE_SIZE


def test_the_size_in_the_settings_follows_a_resize_by_hand(tmp_path):
    from PySide6.QtWidgets import QLineEdit, QSlider
    from wodzik.engine.gestures import GestureLog
    from wodzik.engine.personal import PersonalDictionary
    from wodzik.ui.settings_dialog import SettingsDialog
    settings = Settings(tmp_path / "settings.yaml")
    window = KeyboardWindow(settings)
    window.resize(*BASE_SIZE)
    dialog = SettingsDialog(settings, window, PersonalDictionary(), GestureLog())
    slider = next(s for s in dialog.findChildren(QSlider) if s.value() == 100 and s.maximum() == 220)
    window.resize(round(BASE_SIZE[0] * 0.8), round(BASE_SIZE[1] * 0.8))   # the corner dragged inwards
    window.geometry_changed.emit()
    assert slider.value() == 80 and slider.parent().findChild(QLineEdit).text() == "80%"
    assert window.width() == round(BASE_SIZE[0] * 0.8)   # following the window does not resize it again


def test_t9_has_a_larger_minimum_and_the_way_back_keeps_the_size_chosen(tmp_path):
    from wodzik.ui import layouts
    from wodzik.ui.window import MIN_SIZE_T9
    settings = Settings(tmp_path / "settings.yaml")
    window = KeyboardWindow(settings)
    window.resize(*MIN_SIZE)                                   # QWERTY as small as it goes
    t9 = layouts.T9_UNITS / layouts.ROW_UNITS
    window.set_shape(t9, True)
    assert window.size().toTuple() == MIN_SIZE_T9
    window.store_geometry()                                    # T9 held it bigger: the QWERTY size is what is kept
    assert (settings.get("window.w"), settings.get("window.h")) == MIN_SIZE
    window.set_shape(1.0, True)
    assert window.size().toTuple() == MIN_SIZE
    window.set_shape(t9, False)                                # without the panel: keys as big, the window narrower
    assert MIN_SIZE[0] <= window.width() < MIN_SIZE_T9[0] and window.height() == MIN_SIZE_T9[1]
    window.deleteLater()
