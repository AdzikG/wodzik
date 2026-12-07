"""The settings pages for the shortcut panel and the macros, driven without a visible window."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox, QPushButton, QTableWidget

from wodzik.engine.gestures import GestureLog
from wodzik.engine.personal import PersonalDictionary
from wodzik.settings import SHORTCUTS, Settings
from wodzik.shortcut_edit import group_rows
from wodzik.ui.keygrid import KeyGrid
from wodzik.ui.settings_dialog import SettingsDialog
from wodzik.ui.window import KeyboardWindow

app = QApplication.instance() or QApplication([])


@pytest.fixture
def dialog(tmp_path):
    settings = Settings(tmp_path / "s.yaml")
    dialog = SettingsDialog(settings, KeyboardWindow(settings), PersonalDictionary(), GestureLog())
    yield dialog
    dialog.deleteLater()


def page(dialog, title):
    for row in range(dialog.nav.count()):
        if dialog.nav.item(row).text() == title:
            return dialog.pages.widget(row)
    raise LookupError(title)


def buttons(widget):
    return {b.text(): b for b in widget.findChildren(QPushButton)}


def select(widget, r, c):
    grid = widget.findChild(KeyGrid)
    key = next(k for row in grid._rows for k in row if k.id == f"s:{r}:{c}")
    grid.activated.emit(key, False)


def names(rows):
    return [[item["text"] for item in row] for row in rows]


def test_an_edit_goes_to_the_active_group_and_the_keyboard(dialog):
    settings, shortcuts = dialog.settings, page(dialog, "Panel skrótów")
    heard = []
    settings.subscribe(heard.append)
    select(shortcuts, 0, 0)                       # Cofnij
    buttons(shortcuts)["→"].click()
    assert names(settings.get("shortcuts"))[0] == ["Ponów", "Cofnij", "Zapisz"]
    assert group_rows(settings.get("shortcut_groups"), settings.get("shortcut_group")) == settings.get("shortcuts")
    assert "shortcuts" in heard                   # the keyboard rebuilds its panel on this key
    buttons(shortcuts)["Usuń"].click()            # Cofnij, still selected after the move
    assert names(settings.get("shortcuts"))[0] == ["Ponów", "Zapisz"]


def test_a_full_row_and_a_full_panel_disable_adding(dialog):
    shortcuts = page(dialog, "Panel skrótów")
    b = buttons(shortcuts)
    assert not b["Dodaj w nowym rzędzie"].isEnabled()   # the default panel has the 7 rows allowed
    select(shortcuts, 3, 0)                              # a row of two
    assert b["Dodaj w tym rzędzie"].isEnabled()


def test_groups_new_duplicate_rename_delete(dialog, monkeypatch):
    settings, shortcuts = dialog.settings, page(dialog, "Panel skrótów")
    b = buttons(shortcuts)
    answers = iter(["Multimedia", "Kopia", "Edycja"])
    monkeypatch.setattr(dialog, "_ask_text", lambda *a, **k: next(answers))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    b["Nowa…"].click()                                   # an empty group, now on the keyboard
    assert settings.get("shortcut_group") == "Multimedia" and settings.get("shortcuts") == []
    which = shortcuts.findChild(QComboBox, "groups")
    which.setCurrentText("Podstawowa")                   # back: the keyboard shows its panel again
    assert settings.get("shortcuts") == SHORTCUTS
    b["Duplikuj…"].click()
    assert settings.get("shortcut_group") == "Kopia" and settings.get("shortcuts") == SHORTCUTS
    b["Zmień nazwę…"].click()
    assert [g["name"] for g in settings.get("shortcut_groups")] == ["Podstawowa", "Multimedia", "Edycja"]
    assert settings.get("shortcut_group") == "Edycja" and which.currentText() == "Edycja"
    b["Usuń grupę"].click()
    assert [g["name"] for g in settings.get("shortcut_groups")] == ["Podstawowa", "Multimedia"]
    assert settings.get("shortcut_group") == "Podstawowa" and settings.get("shortcuts") == SHORTCUTS


def test_fewer_buttons_in_a_row_split_the_rows_or_say_what_to_remove(dialog, monkeypatch):
    settings, shortcuts = dialog.settings, page(dialog, "Panel skrótów")
    told = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: told.append(a[2])))
    from wodzik.shortcut_edit import group_columns
    columns = shortcuts.findChild(QComboBox, "columns")
    which = shortcuts.findChild(QComboBox, "groups")
    assert columns.currentText() == "3"
    columns.setCurrentText("2")    # the default panel: 19 buttons in 7 rows of up to 3, 12 rows of up to 2
    assert told and "Podstawowa" in told[0] and columns.currentText() == "3"
    assert settings.get("shortcuts") == SHORTCUTS
    small = [row[:1] for row in SHORTCUTS[:3]] + [SHORTCUTS[3]]   # rows of 1, 1, 1 and 2
    settings.set("shortcut_groups", settings.get("shortcut_groups") + [{"name": "Mała", "rows": small}])
    which.clear()
    which.addItems(["Podstawowa", "Mała"])
    which.setCurrentText("Mała")   # a small group: its width is its own, the full default group does not matter
    columns.setCurrentText("1")
    groups = settings.get("shortcut_groups")
    assert group_columns(groups, "Mała") == 1 and group_columns(groups, "Podstawowa") == 3
    assert len(settings.get("shortcuts")) == 5 and all(len(row) == 1 for row in settings.get("shortcuts"))
    assert groups[0]["rows"] == SHORTCUTS   # the other group is untouched
    which.setCurrentText("Podstawowa")
    assert columns.currentText() == "3"


def test_a_group_name_cannot_repeat(dialog, monkeypatch):
    settings = dialog.settings
    monkeypatch.setattr(dialog, "_ask_text", lambda *a, **k: "Podstawowa")
    told = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: told.append(a[2])))
    buttons(page(dialog, "Panel skrótów"))["Nowa…"].click()
    assert len(settings.get("shortcut_groups")) == 1 and told


def test_the_last_group_cannot_be_deleted(dialog):
    assert not buttons(page(dialog, "Panel skrótów"))["Usuń grupę"].isEnabled()


def test_macro_order_arrows(tmp_path):
    settings = Settings(tmp_path / "s.yaml")
    settings.set("macros", {"a": {"name": "A", "text": "1"}, "b": {"name": "B", "text": "2"},
                            "c": {"name": "C", "text": "3"}})
    dialog = SettingsDialog(settings, KeyboardWindow(settings), PersonalDictionary(), GestureLog())
    table = page(dialog, "Makra").findChild(QTableWidget)
    buttons(table.cellWidget(0, 3))["↓"].click()
    assert list(settings.get("macros")) == ["b", "a", "c"]
    buttons(table.cellWidget(2, 3))["↑"].click()
    assert list(settings.get("macros")) == ["b", "c", "a"]
    buttons(table.cellWidget(0, 3))["↑"].click()        # already first: nothing moves
    assert list(settings.get("macros")) == ["b", "c", "a"]
    dialog.deleteLater()


def test_characters_without_a_space_before_them_are_cleaned_and_stored(dialog):
    from PySide6.QtWidgets import QLineEdit
    field = next(f for f in page(dialog, "Podpowiedzi").findChildren(QLineEdit) if f.placeholderText() == "np. /)]}")
    assert field.text() == "/)]}"
    field.setText("/ a1 -/@")
    field.editingFinished.emit()
    assert dialog.settings.get("prediction.no_space_before") == "/-@" and field.text() == "/-@"


def test_settings_that_depend_on_another_are_greyed_out_with_it(dialog):
    from PySide6.QtWidgets import QLabel

    def row(title):
        label = next(l for l in dialog.findChildren(QLabel) if l.objectName() == "itemTitle" and l.text() == title)
        return label.parentWidget()

    settings = dialog.settings
    assert not row("Czas zatrzymania").isEnabled() and not row("Ten sam klawisz bez zjeżdżania").isEnabled()
    settings.set("accessibility.autoclick", True)
    assert row("Czas zatrzymania").isEnabled() and row("Ten sam klawisz bez zjeżdżania").isEnabled()
    settings.set("typing.number_row", True)
    assert not row("Cyfry w polach liczbowych").isEnabled()
    settings.set("typing.swipe", False)
    assert not row("Ślad ruchu").isEnabled() and not row("Nagrywaj gesty swipe").isEnabled()
    settings.set("prediction.auto_space", False)
    assert not row("Znaki bez spacji przed sobą").isEnabled()


def test_a_theme_tile_picks_the_theme_and_follows_it(dialog):
    from wodzik.ui.settings_dialog import ThemeTile
    tiles = {t.name: t for t in page(dialog, "Wygląd").findChildren(ThemeTile)}
    assert tiles["mist"].isChecked()
    tiles["graphite"].click()
    assert dialog.settings.get("appearance.theme") == "graphite"
    dialog.settings.set("appearance.theme", "forest")   # changed elsewhere: the tiles follow
    assert tiles["forest"].isChecked() and not tiles["graphite"].isChecked()


def test_the_top_strip_menu_lays_its_choices_in_recesses():
    from wodzik.ui import layouts
    from wodzik.ui.menu import ToolMenu
    from wodzik.ui.theme import build_theme
    from PySide6.QtCore import QRect
    rows, heights = layouts.menu_rows("pl", "", [], t9_available=True, code_available=True)
    menu = ToolMenu(build_theme("graphite"))
    menu.show_under(rows, heights, {"qwerty": "on", "dict:pl": "on"}, QRect(800, 100, 30, 26), 36)
    menu.grid.grab()
    trays = menu.grid._bands()
    assert len(trays) == 2                       # the keyboard and the language rows, not the items
    # the design at a 36 px row: a 300 x 352 box (and its 1 px ring), recesses 280 x 38, choices 88 x 30;
    # one item less since the private mode moved to the strip (2026-11-25): 38 px lower
    assert (menu.width(), menu.height()) == (302, 316)
    assert trays[0] == QRectF(10, 37, 280, 38) and trays[1] == QRectF(10, 108, 280, 38)
    cells = {k.id: r for r, k in menu.grid._cells}
    assert cells["qwerty"] == QRectF(14, 41, 88, 30) and cells["code"] == QRectF(198, 41, 88, 30)
    assert cells["lock"] == QRectF(10, 167, 280, 38) and cells["settings"] == QRectF(10, 264, 280, 41)
    menu.hide()
    menu.deleteLater()


def test_the_menu_switch_slides_when_its_setting_changes():
    from wodzik.ui import layouts
    from wodzik.ui.menu import ToolMenu
    from wodzik.ui.theme import build_theme
    from PySide6.QtCore import QRect
    rows, heights = layouts.menu_rows("pl", "", [], t9_available=False, code_available=False)
    menu = ToolMenu(build_theme("graphite"))
    menu.show_under(rows, heights, {"dict:pl": "on"}, QRect(800, 100, 30, 26), 36)
    tw = menu.grid._menu_tw
    assert tw.value(("panel", "left")) == 0.0 and not tw.busy("panel")   # shown in its state, no slide
    menu.set_states({"dict:pl": "on", "panel": "on"})
    assert tw.busy("panel") and tw.target(("panel", "left")) == 1.0
    assert any(k.id == "panel" for _, k in menu.grid._live_cells())     # drawn afresh while it moves
    menu.hide()
    menu.deleteLater()


def test_the_show_hide_shortcut_is_pressed_not_typed(dialog):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    from wodzik.ui.settings_dialog import HotkeyEdit
    edit = page(dialog, "Ogólne").findChild(HotkeyEdit)
    assert edit._caps() == ["Ctrl", "Alt", "K"]
    edit._wait(True)
    assert edit.waiting
    mods = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    edit.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Shift, mods))   # a modifier alone: still waiting
    assert edit.waiting
    edit.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F9, mods))
    assert not edit.waiting and dialog.settings.get("hotkey") == "ctrl+shift+f9"
    assert edit._caps() == ["Ctrl", "Shift", "F9"]
    edit._wait(True)
    edit.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert not edit.waiting and dialog.settings.get("hotkey") == "ctrl+shift+f9"   # Esc gives up


def test_tooltips_of_the_settings_show_in_wodziks_card(dialog):
    from PySide6.QtCore import QEvent, QPoint
    from PySide6.QtGui import QHelpEvent
    from PySide6.QtWidgets import QToolTip, QWidget
    from wodzik.ui import tip
    dialog.show()
    widget = next(w for w in dialog.findChildren(QWidget) if w.toolTip())
    event = QHelpEvent(QEvent.Type.ToolTip, QPoint(2, 2), widget.mapToGlobal(QPoint(2, 2)))
    QApplication.sendEvent(widget, event)
    assert tip._tip is not None and tip._tip.isVisible() and tip._tip._text == widget.toolTip()
    assert not QToolTip.isVisible()
    dialog.hide()
    assert not tip._tip.isVisible()


def test_the_support_button_only_opens_the_browser(dialog, monkeypatch):
    opened = []
    monkeypatch.setattr("os.startfile", opened.append)
    buttons(page(dialog, "Ogólne"))["Postaw kawę"].click()
    assert opened == ["https://buycoffee.to/wodzik"]


def test_a_removed_option_is_dropped_from_a_loaded_file(tmp_path):
    path = tmp_path / "s.yaml"
    path.write_text("typing:\n  space_gestures: true\n  swipe: false\n", encoding="utf-8")
    settings = Settings(path)
    assert "space_gestures" not in settings.data["typing"] and settings.get("typing.swipe") is False
