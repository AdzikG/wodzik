"""TrayMenu: the tray icon's right-click menu, in the colours and font of the keyboard's theme."""

from __future__ import annotations

from typing import Callable

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from .. import winapi
from .settings_dialog import Colors
from .theme import TEXT_FONT, Theme


def style_sheet(c: Colors) -> str:
    """Opaque everywhere: Qt draws ClearType text only onto opaque pixels. No border of its own, Windows 11
    rounds the corners and draws the edge and the shadow."""
    return f"""
    QMenu {{ background: {c.bg.name()}; color: {c.text.name()}; border: none; padding: 5px;
             font-family: "{TEXT_FONT}", "Segoe UI"; font-size: 13px; }}
    QMenu::item {{ background: transparent; padding: 7px 24px 7px 18px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {c.on_fill.name()}; color: {c.text.name()}; }}
    QMenu::item:disabled {{ color: {c.dim.name()}; }}
    QMenu::separator {{ height: 1px; background: {c.border.name()}; margin: 4px 8px; }}
    QMenu::indicator {{ left: 8px; }}
    """


class TrayMenu(QMenu):
    """Restyled and its check marks refreshed each time it opens, so it follows the theme and the settings
    without listening to them."""

    def __init__(self, theme: Callable[[], Theme], private: Callable[[], bool], diver: Callable[[], bool]) -> None:
        super().__init__()
        self._theme, self._private, self._diver = theme, private, diver
        self.toggle_action = self.addAction("Pokaż / ukryj")
        self.settings_action = self.addAction("Ustawienia")
        self.addSeparator()
        self.private_action = self.addAction("Tryb prywatny")
        self.private_action.setCheckable(True)
        self.diver_action = self.addAction("Tryb nurka")
        self.diver_action.setCheckable(True)
        self.position_action = self.addAction("Przywróć położenie okna")
        self.addSeparator()
        self.version_action = QAction(self)
        self.version_action.setEnabled(False)
        self.addAction(self.version_action)
        self.log_action = self.addAction("Otwórz folder z dziennikiem")
        self.support_action = self.addAction("Wesprzyj Wodzika")
        self.addSeparator()
        self.quit_action = self.addAction("Zakończ")
        self.aboutToShow.connect(self._refresh)

    def set_version(self, text: str) -> None:
        self.version_action.setText(text)

    def _refresh(self) -> None:
        theme = self._theme()
        self.setStyleSheet(style_sheet(Colors(theme)))
        self.private_action.setChecked(self._private())
        self.diver_action.setChecked(self._diver())
        try:
            winapi.set_round_corners(int(self.winId()), theme.dark)
        except (OSError, AttributeError):
            pass   # before Windows 11: square corners
