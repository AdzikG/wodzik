"""DiverIcon: the small floating icon the keyboard dives into in the diver mode."""
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .. import winapi
from .keygrid import icon_pixmap
from .theme import Theme

PAD = 3                # room around the circle for the ring of a rest
FRAME_MS = 16          # the ring and the rising bubbles while a rest is timed; nothing moves otherwise
BUBBLE_RISE = 2.2      # units of the 24-unit glyph the bubbles rise by over a full rest
GLYPH = 0.58           # the glyph's share of the circle's diameter


def _glyph(p: QPainter, box: QRectF, keyboard: QColor, bubbles: QColor, rise: float) -> None:
    """The diver sign (keygrid.DIVER_KEYBOARD and DIVER_BUBBLES) in `box`: the keyboard in one colour,
    the bubbles in another, lifted by `rise` units."""
    unit = box.width() / 24
    p.save()
    p.translate(box.topLeft())
    p.scale(unit, unit)
    pen = QPen(keyboard, 2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(3, 13, 18, 8), 2, 2)
    for x in (7, 10.3, 13.7, 17):
        p.drawPoint(QPointF(x, 15.8))
    p.drawLine(QPointF(8.5, 18.4), QPointF(15.5, 18.4))
    pen.setColor(bubbles)
    p.setPen(pen)
    for x, y, r in ((9, 8.5, 1.6), (15.5, 9, 2.1), (12.5, 4, 1.1)):
        p.drawEllipse(QPointF(x, y - rise), r, r)
    p.restore()


class DiverIcon(QWidget):
    """A round button over every window that never takes the focus. A rest on it for `return_ms` (the ring
    fills meanwhile) or a click asks for the keyboard back (`surface`); a drag moves it (`moved`, its new
    centre). It is translucent at rest and opaque under the cursor."""

    surface = Signal()
    moved = Signal(int, int)

    def __init__(self, theme: Theme):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Tryb nurka: najedź albo kliknij, żeby wynurzyć klawiaturę; przeciągnij, żeby przesunąć")
        self.theme = theme
        self.side = 40
        self.rest_opacity = 0.85
        self.return_ms = 500
        self.private = False
        self.capture_hidden = False
        self._rest = QTimer(self)
        self._rest.setSingleShot(True)
        self._rest.timeout.connect(self._rested)
        self._frames = QTimer(self)
        self._frames.timeout.connect(self.update)
        self._rest_from = 0.0
        self._press: QPoint | None = None   # global position of a left press, until it becomes a drag or a click
        self._grab: QPoint | None = None    # offset of the cursor in the window while dragging
        self._hovered = False
        self._apply_size()

    # --- look -----------------------------------------------------------------

    def set_look(self, theme: Theme, side: int, rest_opacity: float, return_ms: int, private: bool) -> None:
        centre = self.centre()
        self.theme, self.rest_opacity, self.return_ms, self.private = theme, rest_opacity, return_ms, private
        if side != self.side:
            self.side = side
            self._apply_size()
            if self.isVisible():
                self.place(centre)   # a new size keeps the icon's centre where it was
        if not self._hovered:
            self.setWindowOpacity(rest_opacity)
        self.update()

    def _apply_size(self) -> None:
        self.setFixedSize(self.side + 2 * PAD, self.side + 2 * PAD)

    def centre(self) -> QPoint:
        """The middle as place() counts it (QRect.center() rounds the other way for even sizes)."""
        return QPoint(self.x() + self.width() // 2, self.y() + self.height() // 2)

    def place(self, centre: QPoint) -> None:
        """Put the icon's centre at `centre` (global), kept whole on the screen there."""
        screen = QGuiApplication.screenAt(centre) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = max(area.left(), min(centre.x() - self.width() // 2, area.right() + 1 - self.width()))
        y = max(area.top(), min(centre.y() - self.height() // 2, area.bottom() + 1 - self.height()))
        self.move(x, y)

    def show_at(self, centre: QPoint) -> None:
        self.place(centre)
        hwnd = int(self.winId())   # the native window exists from here on; it must never take the focus
        winapi.make_non_activating(hwnd)
        winapi.set_round_corners(hwnd, self.theme.dark, system=False)   # a circle: no system frame around it
        winapi.set_capture_hidden(hwnd, self.capture_hidden)
        self._hovered = False
        self.setWindowOpacity(self.rest_opacity)
        self.show()
        if self.geometry().contains(QCursor.pos()):
            self._start_rest()   # the window appears under the cursor: no enter event comes

    def contains_cursor(self) -> bool:
        return self.isVisible() and self.frameGeometry().contains(QCursor.pos())

    def hideEvent(self, event) -> None:
        self._stop_rest()
        self._press = self._grab = None

    # --- rest, click and drag ----------------------------------------------------

    def _start_rest(self) -> None:
        self._hovered = True
        self.setWindowOpacity(1.0)
        if self.return_ms <= 0:
            self.surface.emit()
            return
        self._rest_from = time.monotonic()
        self._rest.start(self.return_ms)
        self._frames.start(FRAME_MS)

    def _stop_rest(self) -> None:
        self._rest.stop()
        self._frames.stop()
        self.update()

    def _rested(self) -> None:
        self._frames.stop()
        if self._press is None:   # held down, it may become a drag
            self.surface.emit()

    def _share(self) -> float:
        """How much of the rest has passed, 0 to 1."""
        if not self._rest.isActive():
            return 0.0
        return min(1.0, (time.monotonic() - self._rest_from) * 1000 / max(1, self.return_ms))

    def enterEvent(self, event) -> None:
        if self._press is None:
            self._start_rest()

    def leaveEvent(self, event) -> None:
        if self._grab is not None:
            return   # dragged quickly, the cursor may run ahead of the window
        self._hovered = False
        self._stop_rest()
        self.setWindowOpacity(self.rest_opacity)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint()
            self._stop_rest()   # a press is a click or the start of a drag, not a rest

    def mouseMoveEvent(self, event) -> None:
        if self._press is None:
            return
        at = event.globalPosition().toPoint()
        if self._grab is None:
            if max(abs(at.x() - self._press.x()), abs(at.y() - self._press.y())) < winapi.ClickWatcher.DRAG_DIPS:
                return
            self._grab = self._press - self.pos()
        self.move(at - self._grab)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        dragged = self._grab is not None
        self._press = self._grab = None
        if dragged:
            self.place(self.centre())   # dropped half off the screen: back onto it
            self.moved.emit(self.centre().x(), self.centre().y())
            if self.contains_cursor():
                self._start_rest()
        else:
            self.surface.emit()

    # --- painting ---------------------------------------------------------------

    def paintEvent(self, event) -> None:
        theme = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        circle = QRectF(PAD, PAD, self.side, self.side)
        share = self._share()
        fill = QColor(theme.on_fill) if self._hovered and theme.on_fill is not None else QColor(*theme.tint)
        fill.setAlpha(255)
        edge = QColor(theme.border) if theme.border is not None else QColor(theme.text)
        if theme.border is None:
            edge.setAlphaF(0.16)
        p.setPen(QPen(edge, 1))
        p.setBrush(fill)
        p.drawEllipse(circle.adjusted(0.5, 0.5, -0.5, -0.5))
        glyph = self.side * GLYPH
        box = QRectF(circle.center().x() - glyph / 2, circle.center().y() - glyph / 2, glyph, glyph)
        _glyph(p, box, theme.text, theme.accent, BUBBLE_RISE * share)
        if share > 0:   # the ring of a rest, clockwise from the top
            ring = QPen(theme.accent, 2.5)
            ring.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(ring)
            p.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath()
            arc = circle.adjusted(1.25, 1.25, -1.25, -1.25)
            path.arcMoveTo(arc, 90)
            path.arcTo(arc, 90, -360 * share)
            p.drawPath(path)
        if self.private:   # the private mode's sign in a small accent disc at the bottom right
            badge = self.side * 0.42
            disc = QRectF(self.width() - badge, self.height() - badge, badge, badge)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.accent)
            p.drawEllipse(disc)
            pix = icon_pixmap("ui:incognito", disc.width() * 0.66, theme.accent_text, self.devicePixelRatioF())
            side = disc.width() * 0.66
            p.drawPixmap(QRectF(disc.center().x() - side / 2, disc.center().y() - side / 2, side, side), pix,
                         QRectF(pix.rect()))
