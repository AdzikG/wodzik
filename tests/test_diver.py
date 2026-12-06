"""The diver mode: when the keyboard dives into its icon, the icon itself, its settings and the controller's part."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication, QComboBox, QLabel

from wodzik.app import Controller
from wodzik.diver import Diver
from wodzik.engine.gestures import GestureLog
from wodzik.engine.personal import PersonalDictionary
from wodzik.settings import Settings
from wodzik.ui.diver_icon import PAD, DiverIcon
from wodzik.ui.settings_dialog import SettingsDialog, Switch
from wodzik.ui.theme import build_theme
from wodzik.ui.window import KeyboardWindow

app = QApplication.instance() or QApplication([])


# --- when it dives ---------------------------------------------------------------------------------------

def test_it_waits_the_longer_delay_until_the_cursor_has_been_on_the_keyboard():
    d = Diver()
    assert not d.step(0.0, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)   # shown under a cursor in the document
    assert not d.step(3.9, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)   # time to reach it
    assert d.step(4.0, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)       # not used: it dives
    d.reset()
    assert not d.step(0.0, near=False, blocked=False, delay_s=5.0, unseen_s=4.0)
    assert not d.step(4.5, near=False, blocked=False, delay_s=5.0, unseen_s=4.0)   # never shorter than the delay
    assert d.step(5.0, near=False, blocked=False, delay_s=5.0, unseen_s=4.0)


def test_once_the_cursor_was_on_it_the_normal_delay_counts():
    d = Diver()
    assert not d.step(0.0, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)
    assert not d.step(3.0, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)
    assert not d.step(6.0, near=True, blocked=False, delay_s=0.8, unseen_s=4.0)
    assert not d.step(6.1, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)   # away from 6.1
    assert not d.step(6.8, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)
    assert d.step(6.9, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)


def test_coming_back_or_something_going_on_starts_the_delay_again():
    d = Diver()
    d.step(0.0, near=True, blocked=False, delay_s=0.8, unseen_s=4.0)
    d.step(1.0, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)
    d.step(1.5, near=True, blocked=False, delay_s=0.8, unseen_s=4.0)          # brushed back by the edge
    assert not d.step(2.0, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)
    assert not d.step(2.5, near=False, blocked=True, delay_s=0.8, unseen_s=4.0)   # the menu is open
    assert not d.step(2.6, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)
    assert d.step(3.5, near=False, blocked=False, delay_s=0.8, unseen_s=4.0)


def test_without_a_delay_it_dives_on_the_first_look_away_and_a_reset_disarms_it():
    d = Diver()
    d.step(0.0, near=True, blocked=False, delay_s=0.0, unseen_s=4.0)
    assert d.step(0.1, near=False, blocked=False, delay_s=0.0, unseen_s=4.0)
    d.reset()
    assert not d.armed and not d.step(0.2, near=False, blocked=False, delay_s=0.0, unseen_s=4.0)


# --- settings ----------------------------------------------------------------------------------------------

def test_the_mode_is_off_by_default_and_the_icon_place_stays_on_this_computer(tmp_path):
    s = Settings(tmp_path / "s.yaml")
    assert s.get("diver.enabled") is False and s.get("diver.icon_size") == 40 and s.get("diver.icon_opacity") == 0.85
    assert s.get("diver.icon_place") == "right"
    s.set("diver.icon_x", 500)
    s.set("diver.icon_y", 300)
    exported = s.export_data()
    assert "icon_x" not in exported["diver"] and "icon_y" not in exported["diver"]
    other = Settings(tmp_path / "o.yaml")
    changes = dict(other.import_changes({"diver": {"enabled": True, "icon_x": 1, "icon_y": 2, "icon_size": 200,
                                                   "icon_place": "left"}}))
    # no position from another screen, no size out of its range
    assert changes == {"diver.enabled": True, "diver.icon_place": "left"}


def test_values_out_of_their_range_in_the_file_go_back_to_the_defaults(tmp_path):
    path = tmp_path / "s.yaml"
    path.write_text("diver:\n  delay_ms: -5\n  return_ms: 99999\n  icon_opacity: 0.0\n  enabled: true\n"
                    "  icon_place: top\n", encoding="utf-8")
    s = Settings(path)
    assert s.get("diver.icon_place") == "right"
    assert (s.get("diver.delay_ms"), s.get("diver.return_ms"), s.get("diver.icon_opacity")) == (1500, 500, 0.85)
    assert s.get("diver.enabled") is True


# --- the settings page --------------------------------------------------------------------------------------

@pytest.fixture
def dialog(tmp_path):
    settings = Settings(tmp_path / "s.yaml")
    dialog = SettingsDialog(settings, KeyboardWindow(settings), PersonalDictionary(), GestureLog())
    yield dialog
    dialog.deleteLater()


def test_the_diver_page_follows_its_switch_and_the_icon_place(dialog):
    titles = [dialog.nav.item(i).text() for i in range(dialog.nav.count())]
    assert titles.index("Tryb nurka") == titles.index("Wygląd") + 1
    page = dialog.pages.widget(titles.index("Tryb nurka"))

    def row(title):
        return next(l for l in page.findChildren(QLabel) if l.objectName() == "itemTitle" and l.text() == title).parentWidget()

    assert not row("Zanurza się po").isEnabled() and not row("Wielkość").isEnabled()
    dialog.settings.set("diver.enabled", True)
    assert row("Zanurza się po").isEnabled() and row("Po najechaniu na ikonkę").isEnabled()
    switch = next(s for s in page.findChildren(Switch) if s.isChecked())   # set from the strip key: it follows
    dialog.settings.set("diver.enabled", False)
    assert not switch.isChecked()
    dialog.settings.set("diver.enabled", True)
    assert switch.isChecked()
    place = next(c for c in page.findChildren(QComboBox) if c.findData("custom") >= 0)
    assert place.currentData() == "right"
    place.setCurrentIndex(place.findData("below"))
    assert dialog.settings.get("diver.icon_place") == "below"
    dialog.settings.set("diver.icon_place", "custom")   # the icon dragged: the list follows
    assert place.currentData() == "custom"
    previews = []
    dialog.icon_preview.connect(lambda: previews.append(1))
    dialog.eventFilter(dialog._icon_card, QEvent(QEvent.Type.Enter))
    assert previews == [1]


# --- the icon ---------------------------------------------------------------------------------------------

def mouse(kind, local: QPoint, icon: DiverIcon, buttons=Qt.MouseButton.LeftButton):
    return QMouseEvent(kind, QPointF(local), QPointF(icon.mapToGlobal(local)), Qt.MouseButton.LeftButton,
                       buttons, Qt.KeyboardModifier.NoModifier)


@pytest.fixture
def icon():
    icon = DiverIcon(build_theme("graphite"))
    icon.set_look(build_theme("graphite"), 40, 0.85, 300, False)
    area = QGuiApplication.primaryScreen().availableGeometry()
    icon.show_at(area.center())
    yield icon
    icon.hide()
    icon.deleteLater()


def test_a_click_on_the_icon_brings_the_keyboard_back(icon):
    seen = []
    icon.surface.connect(lambda: seen.append("up"))
    at = QPoint(icon.width() // 2, icon.height() // 2)
    icon.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, at, icon))
    icon.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, at, icon, Qt.MouseButton.NoButton))
    assert seen == ["up"]


def test_a_drag_moves_the_icon_and_says_where_without_bringing_the_keyboard(icon):
    seen, moved = [], []
    icon.surface.connect(lambda: seen.append("up"))
    icon.moved.connect(lambda x, y: moved.append((x, y)))
    start = icon.centre()
    at = QPoint(icon.width() // 2, icon.height() // 2)
    icon.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, at, icon))
    far = at + QPoint(60, 40)
    icon.mouseMoveEvent(mouse(QEvent.Type.MouseMove, far, icon))
    icon.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, far, icon, Qt.MouseButton.NoButton))
    assert seen == [] and moved == [(icon.centre().x(), icon.centre().y())]
    assert icon.centre() == start + QPoint(60, 40)


def test_a_small_wobble_while_pressing_is_still_a_click(icon):
    seen = []
    icon.surface.connect(lambda: seen.append("up"))
    at = QPoint(icon.width() // 2, icon.height() // 2)
    icon.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, at, icon))
    icon.mouseMoveEvent(mouse(QEvent.Type.MouseMove, at + QPoint(3, 2), icon))
    icon.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, at + QPoint(3, 2), icon, Qt.MouseButton.NoButton))
    assert seen == ["up"]


def test_a_rest_brings_the_keyboard_back_after_its_time_and_leaving_cancels_it(icon):
    seen = []
    icon.surface.connect(lambda: seen.append("up"))
    icon._start_rest()
    assert icon.windowOpacity() == 1.0 and icon._rest.isActive() and icon._rest.interval() == 300
    icon.leaveEvent(None)
    assert not icon._rest.isActive() and abs(icon.windowOpacity() - 0.85) < 0.01
    icon._start_rest()
    icon._rested()
    assert seen == ["up"]
    icon.return_ms = 0
    icon._start_rest()   # 0: at once
    assert seen == ["up", "up"]


def test_a_new_size_keeps_the_icon_centre_and_it_stays_on_the_screen(icon):
    centre = icon.centre()
    icon.set_look(build_theme("sand"), 64, 0.5, 300, True)
    assert icon.width() == 64 + 2 * PAD and abs(icon.centre().x() - centre.x()) <= 1
    area = QGuiApplication.primaryScreen().availableGeometry()
    icon.place(QPoint(area.right() + 500, area.bottom() + 500))
    assert area.contains(icon.geometry())
    icon.grab()   # paints with the private mode's sign without trouble


def test_the_icon_stands_above_the_keyboard_or_below_it_at_the_top_of_the_screen(tmp_path):
    window = KeyboardWindow(Settings(tmp_path / "s.yaml"))
    area = QGuiApplication.primaryScreen().availableGeometry()
    window.move(area.left() + 100, area.bottom() - window.height() - 50)
    above = window.icon_anchor(40)
    assert above.y() < window.frameGeometry().top() and above.x() < window.frameGeometry().right()
    window.move(area.left() + 100, area.top())
    below = window.icon_anchor(40)
    assert below.y() > window.frameGeometry().bottom()
    window.deleteLater()


def test_the_icon_places_by_either_corner_or_below_the_keyboard(tmp_path):
    window = KeyboardWindow(Settings(tmp_path / "s.yaml"))
    area = QGuiApplication.primaryScreen().availableGeometry()
    window.move(area.left() + 100, area.top() + 200)
    g = window.frameGeometry()
    assert window.icon_anchor(40, "left").x() < g.left() + 40 < window.icon_anchor(40, "right").x()
    assert window.icon_anchor(40, "below").y() > g.bottom() and window.icon_anchor(40, "left").y() < g.top()
    window.deleteLater()


def test_a_dragged_icon_stays_on_its_place_on_the_screen_when_the_keyboard_moves(tmp_path):
    settings = Settings(tmp_path / "s.yaml")
    window = KeyboardWindow(settings)
    area = QGuiApplication.primaryScreen().availableGeometry()
    window.move(area.left() + 100, area.top() + 200)
    s = SimpleNamespace(settings=settings, window=window)
    Controller._diver_icon_moved(s, area.left() + 30, area.top() + 40)
    assert settings.get("diver.icon_place") == "custom"
    window.move(area.left() + 300, area.top() + 250)
    assert Controller._diver_icon_centre(s) == QPoint(area.left() + 30, area.top() + 40)
    settings.set("diver.icon_place", "right")   # by the keyboard: it follows it
    assert Controller._diver_icon_centre(s) == window.icon_anchor(40, "right")
    window.deleteLater()


# --- the controller's part ----------------------------------------------------------------------------------

class Stub(SimpleNamespace):
    _on_focus_seen = Controller._on_focus_seen
    toggle_visible = Controller.toggle_visible


def focus_stub(**settings) -> Stub:
    values = {"window.auto_show": False, "diver.enabled": True, **settings}
    s = Stub(_focus_from_outside=True, _focus_moved=False, _letters_by_hand=False, _dived=True, surfaced=0,
             settings=SimpleNamespace(get=lambda key: values.get(key, False)))
    s._update_terminal = lambda: None
    s._digits_for_field = lambda *a, **k: None
    s._surface = lambda: setattr(s, "surfaced", s.surfaced + 1)
    return s


def test_a_click_into_a_text_field_brings_the_keyboard_up_with_auto_show():
    s = focus_stub(**{"window.auto_show": True})
    s._on_focus_seen(True, False)
    assert s.surfaced == 1
    s = focus_stub(**{"window.auto_show": True})
    s._on_focus_seen(False, False)    # a click on something else: it stays under water
    assert s.surfaced == 0
    s = focus_stub()                  # without auto show only the icon and the hotkey bring it up
    s._on_focus_seen(True, False)
    assert s.surfaced == 0


def test_auto_show_never_hides_or_dives_the_keyboard_on_a_click_elsewhere():
    for diver in (True, False):
        s = focus_stub(**{"window.auto_show": True, "diver.enabled": diver})
        s._dived = False
        s._taskbar = SimpleNamespace(isVisible=lambda: False)
        s.window = SimpleNamespace(isVisible=lambda: True)
        s.dived = s.hidden = 0
        s._dive = lambda: setattr(s, "dived", s.dived + 1)
        s._hide_window = lambda: setattr(s, "hidden", s.hidden + 1)
        s._on_focus_seen(False, False)
        assert (s.dived, s.hidden) == (0, 0)


def test_auto_show_brings_back_a_keyboard_closed_with_x_or_minimised():
    s = focus_stub(**{"window.auto_show": True})
    s._dived = False
    s._taskbar = SimpleNamespace(isVisible=lambda: True)   # minimised to the taskbar
    s.window = SimpleNamespace(isVisible=lambda: False)
    s.shown = 0
    s.show = lambda: setattr(s, "shown", s.shown + 1)
    s.refresh = lambda: None
    s._on_focus_seen(True, False)
    assert s.shown == 1


def test_the_hotkey_and_the_tray_bring_a_dived_keyboard_up_instead_of_hiding_it():
    s = focus_stub()
    s.toggle_visible()
    assert s.surfaced == 1
