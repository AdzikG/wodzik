"""The menu of the top strip's ⋯ button: keyboard mode, language, toggles and the full settings.

A frameless window that never takes the focus (like the selection bubble), so the program typed into
keeps it; its buttons are a KeyGrid, so hover, tooltips and auto-click work as on the keys."""
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .. import winapi
from .keygrid import MENU_W, Key, KeyGrid, _mix, menu_colors, menu_geometry
from .paint import paint_cap
from .theme import Theme

PADDING = 8
UNITS = 3            # key units of a menu row; a row of 3 choices has buttons 1 unit wide
UNIT_PER_ROW = 2.55  # width of a unit relative to an item row's height (the design: 290 px for 36 px rows)
GAP = 4              # between the strip and the menu
KEY_GAP = 4.0        # between the menu's buttons, whatever the keyboard's key gap is
DESIGN_ROW = 36      # keycap themes: the row height at which the menu is the design's 300 px
RING = 1             # keycap themes: the card's 1 px outline (CSS: box-shadow 0 0 0 1px) around the design's box


class ToolMenu(QWidget):
    activated = Signal(object, bool)   # Key, right mouse button

    def __init__(self, theme: Theme):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.theme = theme
        self.capture_hidden = False
        self.grid = KeyGrid(theme, self)
        self.grid.menu_style = True
        self.grid.activated.connect(self.activated)
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
        self._box.addWidget(self.grid)

    def set_look(self, theme: Theme, gap: float, font_scale: float) -> None:
        self.theme = theme
        self.grid.set_look(theme, KEY_GAP, font_scale)
        self.update()

    def show_under(self, rows: list[list[Key]], heights: list[float], states: dict[str, str],
                   anchor: QRect, row_height: int) -> None:
        """Show the rows under `anchor` (the ⋯ button, global), right edges aligned, over the keyboard;
        at the bottom of the screen it moves up as far as it must. row_height: px of a full row (a
        header row is lower)."""
        self.grid.set_states(states)
        if self.theme.tactile:   # the design's menu, scaled with the keyboard's rows
            inner = round(MENU_W * row_height / DESIGN_ROW)
            _, inner_h = menu_geometry(rows, inner / MENU_W)
            self._box.setContentsMargins(RING, RING, RING, RING)
            width, height = inner + 2 * RING, round(inner_h) + 2 * RING
        else:
            self._box.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
            width = round(UNITS * UNIT_PER_ROW * row_height) + 2 * PADDING
            height = round(sum(heights) * row_height) + 2 * PADDING
        self.grid.set_rows(rows, heights=heights)
        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = max(area.left(), min(anchor.right() - width + 1, area.right() - width + 1))
        y = max(area.top(), min(anchor.bottom() + GAP, area.bottom() - height + 1))
        self.setGeometry(QRect(QPoint(x, y), QPoint(x + width - 1, y + height - 1)))
        hwnd = int(self.winId())   # the native window exists from here on; it must never take the focus
        winapi.make_non_activating(hwnd)
        winapi.set_round_corners(hwnd, self.theme.dark)
        winapi.set_capture_hidden(hwnd, self.capture_hidden)
        self.show()
        self.raise_()

    def set_states(self, states: dict[str, str]) -> None:
        self.grid.set_states(states)

    def contains_cursor(self) -> bool:
        return self.isVisible() and self.frameGeometry().contains(QCursor.pos())

    def paintEvent(self, event) -> None:
        """The card: a little lighter than the window in a dark theme, nearly white in a light one, with
        a thin border (the design's #2b3038 on #1e2228, #f8fafc with #c9d0dc; keycap themes: #1b1f26
        with #2b3038, so the recesses and the raised keys in it read as on the keyboard)."""
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if t.tactile:   # the design's .menu: radius 14, a 1 px ring, a faint light line along the top inside
            c = menu_colors(t)
            outer = QRectF(self.rect())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c["border"])
            p.drawRoundedRect(outer, 14 + RING, 14 + RING)
            paint_cap(p, outer.adjusted(RING, RING, -RING, -RING), 14, c["card"], None, 0, c["card_hi"])
            return
        lift = 0.025 if t.tactile else 0.06
        card = _mix(t.tint, t.text, lift) if t.dark else _mix(t.tint, QColor(255, 255, 255), 0.75)
        p.setPen(QPen(_mix(t.tint, t.text, (0.1 if t.tactile else 0.16) if t.dark else 0.12), 1))
        p.setBrush(card)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
