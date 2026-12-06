"""KeyTip: the tooltip of a key or a settings control, drawn as a small card in the colours of the ⋯ menu
(or of the settings window) instead of the system's tooltip. A frameless window that never takes the
focus; one is shared by the key grids and the settings window."""
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .. import winapi
from .theme import Theme, mix, text_font

PAD_X, PAD_Y = 10, 6
MAX_W = 340          # longer tips wrap
GAP = 6              # between the key and the card
RADIUS = 8
HIDE_MS = 10000      # as the system's tooltip, it goes by itself


class KeyTip(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._text = ""
        self._theme: Theme | None = None
        self._colors = (QColor(), QColor(), QColor())
        self._font = text_font()
        self._font.setPointSizeF(9.5)
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.timeout.connect(self.hide)

    def show_at(self, theme: Theme, text: str, key: QRect, capture_hidden: bool,
                colors: tuple[QColor, QColor, QColor] | None = None) -> None:
        """Show `text` under the key (`key`: its global rectangle), centred on it; above it when the screen
        ends below, and kept on the screen sideways."""
        self._theme, self._text = theme, text
        self._colors = colors or card_colors(theme)
        metrics = QFontMetricsF(self._font)
        box = metrics.boundingRect(QRectF(0, 0, MAX_W, 1000), Qt.TextFlag.TextWordWrap, text)
        width, height = int(box.width()) + 2 * PAD_X + 2, int(box.height()) + 2 * PAD_Y + 1
        screen = QGuiApplication.screenAt(key.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = key.center().x() - width // 2
        x = max(area.left(), min(x, area.right() - width + 1))
        y = key.bottom() + GAP
        if y + height > area.bottom():
            y = key.top() - GAP - height
        self.setGeometry(x, max(area.top(), y), width, height)
        hwnd = int(self.winId())
        winapi.make_non_activating(hwnd)
        winapi.set_round_corners(hwnd, theme.dark)
        winapi.set_capture_hidden(hwnd, capture_hidden)
        self.update()
        self.show()
        self.raise_()
        self._hide.start(HIDE_MS)

    def paintEvent(self, event) -> None:
        if self._theme is None:
            return
        card, border, ink = self._colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(border, 1))
        p.setBrush(card)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        # the text on an opaque image of the card's colour: in a translucent window Qt draws text in grey
        # levels only (see KeyGrid._menu_text)
        inner = QRect(PAD_X - 2, PAD_Y - 2, self.width() - 2 * PAD_X + 4, self.height() - 2 * PAD_Y + 4)
        ratio = self.devicePixelRatioF()
        image = QImage(round(inner.width() * ratio), round(inner.height() * ratio), QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(ratio)
        image.fill(QColor(card.red(), card.green(), card.blue()))
        q = QPainter(image)
        q.setFont(self._font)
        q.setPen(ink)
        q.drawText(QRectF(2, 2, inner.width() - 4, inner.height() - 4),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, self._text)
        q.end()
        p.drawImage(QPointF(inner.topLeft()), image)


def card_colors(theme: Theme) -> tuple[QColor, QColor, QColor]:
    """(card, border, text): the ⋯ menu's card for a keycap theme, a card a little off the window's
    background for the others, white on black with a white border in high contrast."""
    if theme.border is not None:
        return QColor(*theme.tint), QColor(theme.border), QColor(theme.text)
    if theme.tactile:
        from .keygrid import menu_colors
        c = menu_colors(theme)
        return QColor(c["card"]), QColor(c["border"]), QColor(c["text"])
    text = theme.text.getRgb()[:3]
    card = mix(theme.tint, text, 0.06) if theme.dark else mix(theme.tint, (255, 255, 255), 0.75)
    return card, mix(theme.tint, text, 0.16 if theme.dark else 0.12), QColor(theme.text)


_tip: KeyTip | None = None


def show_tip(theme: Theme, text: str, key: QRect, capture_hidden: bool = False,
             colors: tuple[QColor, QColor, QColor] | None = None) -> None:
    """colors: (card, border, text) instead of the theme's, e.g. the settings window's own."""
    global _tip
    if _tip is None:
        _tip = KeyTip()
    _tip.show_at(theme, text, key, capture_hidden, colors)


def hide_tip() -> None:
    if _tip is not None and _tip.isVisible():
        _tip._hide.stop()
        _tip.hide()
