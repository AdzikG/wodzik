"""A small window over text selected in another program, with the actions for it."""
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from .. import winapi
from .keygrid import Key, KeyGrid
from .theme import Theme

PADDING = 4
GAP_TO_TEXT = 8     # between the bubble and the selected line
UNIT_PER_CHAR = 0.3    # key units per character of a label, on top of PADDING_UNITS
PADDING_UNITS = 0.9
ICON_UNITS = 0.6       # an icon before the label (keygrid.LEAD_ICON and its gap)


def to_logical(x: int, y: int) -> QPoint:
    """A point in physical screen pixels (UI Automation) as a Qt position. Qt keeps each screen's
    top left corner in physical pixels and scales from there by the screen's own ratio."""
    for screen in QGuiApplication.screens():
        g, ratio = screen.geometry(), screen.devicePixelRatio()
        if QRect(g.topLeft(), g.size() * ratio).contains(x, y):
            return QPoint(g.x() + round((x - g.x()) / ratio), g.y() + round((y - g.y()) / ratio))
    return QPoint(x, y)


class SelectionBubble(QWidget):
    activated = Signal(object, bool)   # Key, right mouse button

    def __init__(self, theme: Theme):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.theme = theme
        self.capture_hidden = False
        self.grid = KeyGrid(theme, self)
        self.grid.text_ratio = 0.44
        self.grid.activated.connect(self.activated)
        box = QHBoxLayout(self)
        box.setContentsMargins(PADDING, PADDING, PADDING, PADDING)
        box.addWidget(self.grid)

    def set_look(self, theme: Theme, gap: float, font_scale: float) -> None:
        self.theme = theme
        self.grid.set_look(theme, gap, font_scale)
        self.update()

    def show_at(self, rows: list[list[Key]], rects: list, height: int) -> None:
        """Show the buttons over the first line of the selection (below the last one if there is no
        room above), or next to the cursor when the program gave no position. rects: physical pixels."""
        keys = rows[0]
        for key in keys:   # as wide as the label: one unit is too narrow for "Zablokuj „słowo”"
            key.width = PADDING_UNITS + len(key.label) * UNIT_PER_CHAR + (ICON_UNITS if key.svg else 0)
        self.grid.set_rows(rows)
        unit = height * 1.0
        size = (round(sum(k.width for k in keys) * unit) + 2 * PADDING, height + 2 * PADDING)
        if rects:
            x, y, w, h = rects[0]
            top_left = to_logical(x, y)
            _, last_y, _, last_h = rects[-1]
            bottom = to_logical(x, last_y + last_h).y()
        else:
            top_left = QCursor.pos() + QPoint(0, -GAP_TO_TEXT)
            bottom = QCursor.pos().y() + 2 * GAP_TO_TEXT
        screen = QGuiApplication.screenAt(top_left) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        pos = QPoint(top_left.x(), top_left.y() - GAP_TO_TEXT - size[1])
        if pos.y() < area.top():
            pos.setY(bottom + GAP_TO_TEXT)
        pos.setX(max(area.left(), min(pos.x(), area.right() - size[0])))
        pos.setY(max(area.top(), min(pos.y(), area.bottom() - size[1])))
        self.setGeometry(QRect(pos, QPoint(pos.x() + size[0] - 1, pos.y() + size[1] - 1)))
        hwnd = int(self.winId())   # the native window exists from here on; it must never take the focus
        winapi.make_non_activating(hwnd)
        winapi.set_round_corners(hwnd, self.theme.dark)
        winapi.set_capture_hidden(hwnd, self.capture_hidden)
        self.show()

    def contains_cursor(self) -> bool:
        return self.isVisible() and self.frameGeometry().contains(QCursor.pos())

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*self.theme.tint, 245))
        p.drawRoundedRect(self.rect(), 8, 8)
