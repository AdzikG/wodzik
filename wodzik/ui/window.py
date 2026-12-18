"""The floating keyboard window: never takes focus, always on top, blurred background."""
import re
import time
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QImage, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QHBoxLayout, QProgressBar, QVBoxLayout, QWidget

from .. import winapi
from ..engine.textutil import trailing_word
from ..settings import APP_NAME, BASE_SIZE, Settings
from .keygrid import STER_KEYS_SHOWN, KeyGrid, icon_pixmap, paint_tray
from .theme import Theme, build_theme, text_font

APP_ICON = Path(__file__).resolve().parent / "app-icon.svg"
MARGIN = 7           # resize border around the content
MIN_SIZE = (460, 190)
# T9 with the shortcut panel no smaller than this: below it the narrow keys of its bottom row (&123, Ctrl,
# the language on the space bar) and the panel got too cramped to read
MIN_SIZE_T9 = (540, 220)
# How far an edge may stretch the keyboard from the shape of BASE_SIZE (width to height of the full layout,
# without extra key rows): flat wide keys keep small labels, tall narrow ones squeeze them. A corner
# scales both sides and keeps the shape.
ASPECT_RANGE = (0.8, 1.25)
PANEL_GAP = 12       # space between the keys and the shortcut panel
PANEL_TRAY_PAD = 4   # keycap themes: the panel's tray reaches this far around its buttons
PANEL_EDGE = 2       # ... of which the buttons keep this much inside the panel, so the tray stays off the window's edge
WINDOW_RADIUS = 14.0   # keycap themes: corners of the window, drawn by Wodzik (Windows draws 8 px)
TOP_HEIGHT = 26      # px; the top strip keeps its size however the window is resized (22 until 2026-11-22; 28 took room from the keys)
TOOL_UNIT = 1.15     # width of one tool-strip key unit relative to the strip height
KEYS_SHARE = 77     # percent of the body width taken by the keys in the full layout; the rest is shortcuts
PANEL_BASE_COLUMNS = 3   # the full layout's panel is this many buttons wide; another width scales its share
HOTKEY_ID = 1
PREVIEW_CHARS = 120   # of the last line typed, before cutting to the strip's width
STRIP_TEXT = 0.62     # height of the text preview relative to the strip
DWELL_FRAME_MS = 33   # auto-click's progress line under the text preview, redrawn this often while timed
CLICK_SLOP = 4        # pixels a press may move and still be a click on the strip, not a drag
EDIT_ICON = "w-pencil"   # the icon after the text preview when its words can be edited
_PART_END = re.compile(r"[.?!…,;:]+\s+(?=\S)")   # the end of a sentence or clause another one has begun after


def current_sentence(text: str) -> str:
    """The part of the sentence being typed: from the last full stop, question or exclamation mark,
    comma, semicolon or colon that has the next word after it, on the last line. Just after the mark
    the finished part is kept, so its last word can still be checked; 3.5, 3,5 or onet.pl have no
    space after the mark and split nothing."""
    line = text.rsplit("\n", 1)[-1].rstrip()
    ends = list(_PART_END.finditer(line))
    return line[ends[-1].end():] if ends else line
BASE_KEY_ROWS = 4    # rows of the letter layout; the code mode adds one
KEYS_STRETCH = 86    # the keys' share of the height under the suggestion bar's 14, for BASE_KEY_ROWS rows

_EDGE_CURSORS = {
    frozenset("l"): Qt.CursorShape.SizeHorCursor, frozenset("r"): Qt.CursorShape.SizeHorCursor,
    frozenset("t"): Qt.CursorShape.SizeVerCursor, frozenset("b"): Qt.CursorShape.SizeVerCursor,
    frozenset("lt"): Qt.CursorShape.SizeFDiagCursor, frozenset("rb"): Qt.CursorShape.SizeFDiagCursor,
    frozenset("rt"): Qt.CursorShape.SizeBDiagCursor, frozenset("lb"): Qt.CursorShape.SizeBDiagCursor,
}


LOGO_COLOURS = ("#e2e9f2", "#485ccc", "#1b2436")   # in app-icon.svg: plate, W trail, slider knob (Mist)


def themed_logo(theme: Theme) -> str:
    """The app logo with the theme's colours: the plate in the window's own colour (opaque; the key
    colours of the dark themes are translucent white), the W trail in the accent, the knob in the text
    colour. The Mist theme gives the file's own look, a dark theme a dark logo."""
    svg = APP_ICON.read_text(encoding="utf-8")
    for old, new in zip(LOGO_COLOURS, (QColor(*theme.tint[:3]), theme.accent, theme.text)):
        svg = svg.replace(old, QColor(new).name())
    return svg


def resize_rect(rect: QRect, edges: frozenset, delta: QPoint, factor: float, extra: int,
                least: tuple[int, int] = MIN_SIZE) -> QRect:
    """The window after its `edges` ("l", "r", "t", "b") were dragged by `delta` from `rect`. A corner scales
    the keyboard in both directions, by the side moved more, so the keys keep their shape; a side alone
    stretches it within ASPECT_RANGE of the default shape. `factor`: the window's width relative to the
    full layout (T9, the panel: _width_factor); `extra`: pixels of key rows added to its height (code
    mode, the number row), which do not count for the shape. The opposite edges stay where they are."""
    width, height = rect.width(), rect.height()
    core = max(1, height - extra)
    dx = delta.x() if "r" in edges else -delta.x() if "l" in edges else 0
    dy = delta.y() if "b" in edges else -delta.y() if "t" in edges else 0
    least_w, least_core = least[0], max(1, least[1] - extra)
    if edges & {"l", "r"} and edges & {"t", "b"}:
        by_width, by_height = (width + dx) / width, (core + dy) / core
        scale = by_width if abs(by_width - 1) >= abs(by_height - 1) else by_height
        scale = max(scale, least_w / width, least_core / core)
        new_w, new_core = round(width * scale), round(core * scale)
    else:
        shape = BASE_SIZE[0] / BASE_SIZE[1]
        low, high = ASPECT_RANGE
        new_w, new_core = max(least_w, width + dx), max(least_core, core + dy)
        if dx:
            new_w = max(least_w, round(min(max(new_w, shape * low * new_core * factor), shape * high * new_core * factor)))
        if dy:
            full = new_w / factor
            new_core = max(least_core, round(min(max(new_core, full / (shape * high)), full / (shape * low))))
    new_h = new_core + extra
    left = rect.right() + 1 - new_w if "l" in edges else rect.left()
    top = rect.bottom() + 1 - new_h if "t" in edges else rect.top()
    return QRect(left, top, new_w, new_h)


class DragHandle(QWidget):
    """Title strip; dragging it moves the window, a click on the text preview opens the words to edit."""
    clicked = Signal()   # a click that did not move the window, on the text preview and its pencil

    def __init__(self, window: "KeyboardWindow"):
        super().__init__(window)
        self._window = window
        self._grab: QPoint | None = None
        self._pressed_at: QPoint | None = None   # where a press started, to tell a click from a drag
        self.editable = False   # the words shown can be edited: a pencil after them, a click opens them
        self._click_area = QRectF()   # the text preview and its pencil while they can be clicked
        # auto-click (set by the controller as for the key grids): a rest on the text opens the editing
        self.dwell_ms = 0
        self.dwell_paused = False
        self._dwell = QTimer(self)
        self._dwell.setSingleShot(True)
        self._dwell.timeout.connect(self._on_dwell)
        self._dwell_frames = QTimer(self)   # repaints the progress line, only while a rest is timed
        self._dwell_frames.timeout.connect(self.update)
        self._dwell_since = 0.0
        self._dwell_spent = False   # clicked by a rest: the cursor must leave the text before the next
        self._icon_cache: tuple[int, QPixmap] | None = None   # (device pixels, rendered app icon)
        self._preview = ""   # the end of the text typed, shown after the logo (set_preview)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setMouseTracking(True)   # the cursor becomes a hand over the words that can be clicked

    def _icon(self, side: int) -> QPixmap:
        """The app logo at the start of the strip in the theme's colours (themed_logo), rendered once per size and
        theme; SVG rendering is too slow per paint."""
        ratio = self.devicePixelRatioF()
        pixels = round(side * ratio)
        theme = self._window.theme
        key = (pixels, tuple(theme.tint), theme.accent.name(), theme.text.name())
        if self._icon_cache is None or self._icon_cache[0] != key:
            pix = QPixmap(pixels, pixels)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            QSvgRenderer(QByteArray(themed_logo(theme).encode("utf-8"))).render(painter)
            painter.end()
            pix.setDevicePixelRatio(ratio)
            self._icon_cache = (key, pix)
        return self._icon_cache[1]

    def set_preview(self, text: str) -> None:
        """Show the end of the text typed after the logo ("" clears it): a check that a swipe or a
        suggestion gave the word meant, when the keyboard covers the field, and the words a click
        offers to edit. It stays while the keyboard knows the text: a click elsewhere clears it."""
        line = current_sentence(text)[-PREVIEW_CHARS:]
        if line != self._preview:
            self._preview = line
            self.update()

    def _pencil(self, side: float) -> QPixmap:
        return icon_pixmap(EDIT_ICON, side, self._window.theme.accent, self.devicePixelRatioF())

    def set_editable(self, editable: bool) -> None:
        if editable != self.editable:
            self.editable = editable
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._grab = event.globalPosition().toPoint() - self._window.pos()
            self._pressed_at = event.globalPosition().toPoint()

    def _follow_cursor(self) -> None:
        if self.underMouse():   # the text came or went under a cursor at rest
            self._point_at(QPointF(self.mapFromGlobal(QCursor.pos())))

    def _point_at(self, pos: QPointF | None) -> None:
        """A hand over the words that open the editing, the move cursor elsewhere on the strip; with
        auto-click a rest there is timed."""
        over = pos is not None and self._click_area.contains(pos)
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.SizeAllCursor)
        if not over:
            self._dwell_spent = False
        if over and self.dwell_ms and not self.dwell_paused and not self._dwell_spent and self._grab is None:
            if not self._dwell.isActive():
                self._dwell_since = time.monotonic()
                self._dwell.start(self.dwell_ms)
                self._dwell_frames.start(DWELL_FRAME_MS)
        elif self._dwell.isActive():
            self._stop_dwell()

    def _stop_dwell(self) -> None:
        self._dwell.stop()
        self._dwell_frames.stop()
        self.update()

    def _on_dwell(self) -> None:
        self._dwell_frames.stop()
        self._dwell_spent = True
        self.update()
        self.clicked.emit()

    def leaveEvent(self, event) -> None:
        self._dwell_spent = False
        if self._dwell.isActive():
            self._stop_dwell()

    @property
    def dragging(self) -> bool:
        """The left button is down on the strip: the window is being moved, or may be."""
        return self._grab is not None

    def mouseMoveEvent(self, event) -> None:
        if self._grab is None:
            self._point_at(event.position())
            return
        if self._pressed_at is not None and (event.globalPosition().toPoint() - self._pressed_at).manhattanLength() <= CLICK_SLOP:
            return   # not a drag yet: a click must not nudge the window
        self._pressed_at = None
        self._window.move(event.globalPosition().toPoint() - self._grab)

    def mouseReleaseEvent(self, event) -> None:
        if self._grab is None:
            return
        self._grab = None
        if self._pressed_at is not None:   # it never became a drag
            self._pressed_at = None
            if self._click_area.contains(event.position()):
                self.clicked.emit()
            return
        self._window.geometry_changed.emit()

    def paintEvent(self, event) -> None:
        theme = self._window.theme
        p = QPainter(self)
        if self._window._see_through:   # Ster steers: the whole keyboard fades
            p.setOpacity(STER_KEYS_SHOWN)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = max(12, round(self.height() * 0.85))   # the design: a 22 px logo in the strip
        p.drawPixmap(4, (self.height() - side) // 2, self._icon(side))
        # the text preview's size; "Wielkość napisów" scales it with the keys
        font = text_font()
        scale = float(self._window.settings.get("appearance.font_scale"))
        font.setPixelSize(max(12, round(self.height() * STRIP_TEXT * scale)))
        p.setFont(font)
        p.setPen(theme.text_dim)
        area = self.rect().adjusted(4 + side + 6, 0, 0, 0)
        # the words shown can be edited: a pencil in the accent right after them says a click opens them;
        # it goes with the text
        pencil = font.pixelSize() * 0.8
        room = pencil + font.pixelSize() * 0.5 if self.editable else 0.0
        top = (self.height() - pencil) / 2
        self._click_area = QRectF()
        if self._preview:
            end = self._paint_preview(p, font, QRectF(area.adjusted(0, 0, -6, 0)).adjusted(0, 0, -room, 0))
            if self.editable:
                at = end + font.pixelSize() * 0.45
                p.drawPixmap(QPointF(at, top), self._pencil(pencil))
                self._click_area = QRectF(area.left(), 0, at + pencil + 4 - area.left(), self.height())
                if self._dwell.isActive():   # auto-click's countdown: an accent line fills under the text
                    done = min(1.0, (time.monotonic() - self._dwell_since) * 1000 / max(1, self.dwell_ms))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(theme.accent)
                    width = self._click_area.width() * done
                    p.drawRoundedRect(QRectF(area.left(), self.height() - 3, width, 2), 1, 1)
            self._follow_cursor()
            return
        self._follow_cursor()
        # no title (the logo says whose it is): a short bar in the middle of the free space, like the
        # handle of a sheet, hints that the strip can be dragged
        if area.width() < 44 + 16:
            return
        grip = QColor(theme.text)
        grip.setAlphaF(0.28)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grip)
        cx, cy = (area.left() + self.width()) / 2, self.height() / 2
        p.drawRoundedRect(QRectF(cx - 22, cy - 2, 44, 4), 2, 2)

    def _paint_preview(self, p: QPainter, font: QFont, area: QRectF) -> float:
        """The text before the last word, cut from the left to fit, then the last word in the accent colour.
        Returns where the text ends (x)."""
        theme = self._window.theme
        word = trailing_word(self._preview) or self._preview[-1:]
        head = self._preview[:len(self._preview) - len(word)]
        metrics = QFontMetricsF(font)
        word = metrics.elidedText(word, Qt.TextElideMode.ElideLeft, area.width())
        word_width = metrics.horizontalAdvance(word)
        head = metrics.elidedText(head, Qt.TextElideMode.ElideLeft, max(0.0, area.width() - word_width))
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        p.setPen(theme.text_dim)
        p.drawText(area, align, head)
        p.setPen(theme.accent)
        p.drawText(area.adjusted(metrics.horizontalAdvance(head), 0, 0, 0), align, word)
        return area.left() + metrics.horizontalAdvance(head) + word_width


class BusyOverlay(QWidget):
    """Covers the keys while the keyboard is not ready: shows why and swallows every click.

    The moving part is a stock QProgressBar in busy mode. Qt animates and paints it entirely
    in C++, and because the bar is opaque nothing painted in Python lies in its repaint path.
    That matters: the loading it reports runs in a Python thread that holds the interpreter
    lock for long stretches, and an animation drawn from Python would stall with it.
    """

    def __init__(self, window: "KeyboardWindow"):
        super().__init__(window)
        self._window = window
        self.text = ""
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 0)   # busy indicator
        self.bar.setTextVisible(False)
        self.bar.setAutoFillBackground(True)
        self.bar.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.hide()

    def start(self, text: str) -> None:
        self.text = text
        theme = self._window.theme
        palette = self.bar.palette()
        for role, color in ((QPalette.ColorRole.Window, QColor(*theme.tint)), (QPalette.ColorRole.Base, QColor(*theme.tint)),
                            (QPalette.ColorRole.Highlight, theme.accent)):
            palette.setColor(role, color)
        self.bar.setPalette(palette)
        self.show()
        self.raise_()

    def stop(self) -> None:
        self.hide()

    def resizeEvent(self, event) -> None:
        width, height = min(220, round(self.width() * 0.4)), 8
        self.bar.setGeometry((self.width() - width) // 2, self.height() // 2 + 14, width, height)

    def paintEvent(self, event) -> None:   # static: painted once, not per animation frame
        theme = self._window.theme
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(*theme.tint, 215))
        font = text_font()
        font.setPixelSize(max(11, round(self.height() * 0.075)))
        p.setFont(font)
        p.setPen(theme.text)
        p.drawText(self.rect().adjusted(0, 0, 0, -self.height() // 2 - 6),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, self.text)

    # every mouse event ends here, so nothing underneath can be pressed
    def mousePressEvent(self, event) -> None:
        event.accept()

    mouseReleaseEvent = mouseMoveEvent = mouseDoubleClickEvent = mousePressEvent


class TaskbarButton(QWidget):
    """A minimised, off-screen stand-in that gives the minimised keyboard a taskbar button.

    The keyboard itself is a non-activating tool window, which Windows never puts on the taskbar.
    Restoring this stand-in (a click on its button) emits `restored`; closing it emits `closed`.
    """
    restored = Signal()
    closed = Signal()

    def __init__(self, icon):
        super().__init__(None, Qt.WindowType.Window)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icon)
        self.setGeometry(-32000, -32000, 1, 1)
        self._preview = QImage()
        # the stand-in is 1 px off screen, so the taskbar preview is a picture of the keyboard instead
        winapi.use_custom_thumbnail(int(self.winId()))

    def set_preview(self, image: QImage) -> None:
        """The picture shown when the cursor rests on the taskbar button; a null image shows none."""
        self._preview = image
        winapi.invalidate_thumbnail(int(self.winId()))

    def nativeEvent(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == winapi.WM_DWMSENDICONICTHUMBNAIL:
                self._send_thumbnail((msg.lParam >> 16) & 0xFFFF, msg.lParam & 0xFFFF)
                return True, 0
        return False, 0

    def _send_thumbnail(self, max_width: int, max_height: int) -> None:
        if self._preview.isNull() or max_width <= 0 or max_height <= 0:
            return
        image = self._preview.scaled(max_width, max_height, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
        image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        winapi.set_thumbnail(int(self.winId()), image.width(), image.height(), bytes(image.constBits()))

    def changeEvent(self, event) -> None:
        if (event.type() == QEvent.Type.WindowStateChange and self.isVisible()
                and not self.windowState() & Qt.WindowState.WindowMinimized):
            QTimer.singleShot(0, self.restored.emit)   # after Windows has finished restoring it
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        event.ignore()
        self.closed.emit()


class SterOverlay(QWidget):
    """Ster's indicator over the whole window, so it can be larger than the key grid (the grid would clip
    it). Mouse events pass through to the widgets under it."""

    def __init__(self, keys: KeyGrid, parent: QWidget):
        super().__init__(parent)
        self._keys = keys
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        keys.ster_overlay = self

    def paintEvent(self, event) -> None:
        keys = self._keys
        if not keys._ster_veiled() or not keys.isVisible():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        at = self.mapFromGlobal(keys.mapToGlobal(QPoint(0, 0)))   # a sibling: mapTo needs a parent
        p.translate(at.x(), at.y())
        keys._paint_ster(p)


class KeyboardWindow(QWidget):
    geometry_changed = Signal()   # the user finished moving or resizing
    moving = Signal()             # moved or resized, also while a drag goes on (the ⋯ menu closes)
    hotkey_pressed = Signal()

    def __init__(self, settings: Settings):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.settings = settings
        self.theme: Theme = build_theme(settings.get("appearance.theme"))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(*MIN_SIZE)
        self.setMouseTracking(True)
        self._resize_edges: frozenset | None = None
        self.resize_locked = False   # the lock button on the top strip: edges do not resize
        self._resize_origin: tuple[QPoint, QRect] | None = None
        self._hotkey_ok = False
        self.capture_hidden = False

        self.handle = DragHandle(self)
        self.tools = KeyGrid(self.theme, self)
        self.suggestions = KeyGrid(self.theme, self)
        self.keys = KeyGrid(self.theme, self)
        self._see_through = False   # Ster steers: no ground under the keys, the program behind shows
        self.keys.see_through.connect(self._set_see_through)
        self.shortcuts = KeyGrid(self.theme, self)
        self.tools.text_ratio = 0.48
        self.tools.flat_tools = True
        self.suggestions.text_ratio = 0.44
        self.shortcuts.text_ratio = 0.46

        top = QHBoxLayout()
        top.addWidget(self.handle, 1)
        top.addWidget(self.tools)
        left = QVBoxLayout()
        left.addWidget(self.suggestions, 14)   # 40 px of a 340 px window, as in the design
        left.addWidget(self.keys, KEYS_STRETCH)
        body = QHBoxLayout()
        # stretches in thirds of a percent: the panel's share is exact for any number of columns
        body.addLayout(left, KEYS_SHARE * PANEL_BASE_COLUMNS)
        body.addSpacing(PANEL_GAP)   # the shortcut panel stands apart from the keys
        body.addWidget(self.shortcuts, (100 - KEYS_SHARE) * PANEL_BASE_COLUMNS)
        self._body = body
        self._panel = True       # the shortcut panel is shown
        self._columns = PANEL_BASE_COLUMNS   # its width in buttons (appearance.panel_columns)
        self._keys_ratio = 1.0   # width of the key area relative to the full layout (T9 is narrower)
        # (full-layout width, height) the user chose, while T9's minimum holds the window bigger than that:
        # back on QWERTY the window returns to it instead of keeping T9's size
        self._chosen: tuple[float, int] | None = None
        self._key_rows = BASE_KEY_ROWS   # rows of the key grid the window is sized for
        self._grown = 0                  # pixels added for the rows beyond BASE_KEY_ROWS
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        self.handle.setFixedHeight(TOP_HEIGHT)
        self.tools.setFixedHeight(TOP_HEIGHT)
        self._root.addLayout(top, 0)
        self._root.addLayout(body, 1)
        self._boxes = (top, left, body, self._root)
        self.ster_overlay = SterOverlay(self.keys, self)   # over everything; follows the window's size
        self.busy = BusyOverlay(self)   # over the keys and the panel; the top strip stays usable

        self._restore_geometry()
        self.apply_appearance()

    # --- appearance ---------------------------------------------------------

    def apply_appearance(self) -> None:
        get = self.settings.get
        self.theme = build_theme(get("appearance.theme"))
        gap = float(get("appearance.key_gap"))
        scale = float(get("appearance.font_scale"))
        for box in self._boxes:
            box.setSpacing(round(gap))
        tactile = self.theme.tactile
        if tactile:   # the design: 8 px between the suggestions and the keys
            self._boxes[1].setSpacing(round(gap) + 2)
        # keycap themes: the shortcut panel lies in a tray drawn around it, so its buttons keep their full size
        self.shortcuts.in_tray = tactile
        self.shortcuts.inset = PANEL_EDGE if tactile else 0.0
        self.shortcuts.set_quiet(True)   # the panel stays behind the keyboard: named keys' shade, faint icons
        self._body.itemAt(1).changeSize(self._panel_gap() if self._panel else 0, 0)
        self._body.invalidate()
        for grid in (self.tools, self.suggestions, self.keys, self.shortcuts):
            grid.set_look(self.theme, gap, scale)
        self.keys.set_solid_ground(self._solid_ground())
        self.keys.set_letter_hints(bool(get("appearance.letter_hints")))
        self.keys.set_shift_accent(bool(get("appearance.shift_accent")))
        self.fit_tools()
        self._apply_window_effects()
        self.update()
        self.handle.update()

    def _panel_gap(self) -> int:
        """Spacer between the keys and the shortcut panel (the box adds its spacing on both sides)."""
        # keycaps: 10 px from the keys to the tray with the default spacing, the tray reaching PANEL_TRAY_PAD out
        return 4 + PANEL_TRAY_PAD - PANEL_EDGE if self.theme.tactile else PANEL_GAP

    def _background_alpha(self) -> float:
        return 1.0 if self.theme.opaque else float(self.settings.get("appearance.opacity"))

    def _solid_ground(self) -> bool:
        """The window's background is opaque under the keys: no blur, full opacity."""
        return not getattr(self, "_blurred", self._blur_enabled()) and self._background_alpha() >= 1.0

    def _blur_enabled(self) -> bool:
        return bool(self.settings.get("appearance.blur")) and not self.theme.opaque

    def _apply_window_effects(self) -> None:
        if not self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            return
        hwnd = int(self.winId())
        winapi.make_non_activating(hwnd)
        blurred = False
        if self._blur_enabled():
            blurred = winapi.set_acrylic(hwnd, self.theme.tint, self._background_alpha())
        if not blurred:
            winapi.set_acrylic(hwnd, None)
        self._blurred = blurred
        self.keys.set_solid_ground(self._solid_ground())
        # keycap themes draw their own 14 px corners (the design). The blur covers the window's whole
        # rectangle and ignores a window region (the window is layered), so with it Windows rounds them (8 px).
        winapi.set_round_corners(hwnd, self.theme.dark, system=not self._own_corners())
        self.update()
        self.apply_capture()

    def apply_capture(self) -> None:
        """Keep the keyboard, and the suggestions on it, out of screenshots and screen sharing if asked."""
        if self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            winapi.set_capture_hidden(int(self.winId()), self.capture_hidden)

    def snapshot(self) -> QImage:
        """The keyboard as it looks now, on its opaque theme colour (the blur exists only on screen)."""
        image = QImage(self.size() * self.devicePixelRatioF(), QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(self.devicePixelRatioF())
        image.fill(QColor(*self.theme.tint))
        p = QPainter(image)
        p.drawPixmap(0, 0, self.grab())
        p.end()
        return image

    def _own_corners(self) -> bool:
        return self.theme.tactile and not getattr(self, "_blurred", False)

    def _set_see_through(self, on: bool) -> None:
        """While Ster steers the whole keyboard fades: no ground, every part drawn faint, so its rings
        and arrows stand out and the program behind shows."""
        self._see_through = on
        for grid in self.findChildren(KeyGrid):
            grid.faded = on
            grid.update()
        self.update()

    def paintEvent(self, event) -> None:
        # With blur the tint comes from the compositor; alpha 1 keeps the area clickable.
        alpha = 1 if getattr(self, "_blurred", False) else round(self._background_alpha() * 255)
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        if self._own_corners():   # transparent corners around a rounded plate
            p.fillRect(self.rect(), Qt.GlobalColor.transparent)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(*self.theme.tint, alpha))
            p.drawRoundedRect(QRectF(self.rect()), WINDOW_RADIUS, WINDOW_RADIUS)
        else:
            p.fillRect(self.rect(), QColor(*self.theme.tint, alpha))
        if self._see_through:   # alpha 1: the cursor steering by rest stays over this window
            p.fillRect(self.rect(), QColor(*self.theme.tint, 1))
            return
        if self._panel:   # a quiet plate under the shortcut panel sets it apart from the keyboard
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.theme.tactile:   # keycap themes: a recess, like the one under the suggestions
                pad = PANEL_TRAY_PAD - PANEL_EDGE
                paint_tray(p, QRectF(self.shortcuts.geometry()).adjusted(-pad, -pad, pad, pad), self.theme, 14)
                return
            pad = PANEL_GAP // 2
            p.setPen(Qt.PenStyle.NoPen)
            plate = QColor(self.theme.text)
            plate.setAlpha(16)
            p.setBrush(plate)
            p.drawRoundedRect(self.shortcuts.geometry().adjusted(-pad, -pad, pad, pad), 9, 9)

    def showEvent(self, event) -> None:
        self._apply_window_effects()
        self.register_hotkey()

    def resizeEvent(self, event) -> None:
        self.fit_tools()
        self._place_busy()
        self.ster_overlay.setGeometry(self.rect())
        self.ster_overlay.raise_()
        self.moving.emit()

    def moveEvent(self, event) -> None:
        self.moving.emit()

    def fit_tools(self) -> None:
        """Give the tool strip the width its buttons need: one key unit is a little wider than the
        strip is tall, so icons are square-ish and long labels (QWERTY, PL+EN) fit."""
        wanted = self.tools.row_units() * TOP_HEIGHT * TOOL_UNIT
        # the buttons come first; the drag strip keeps at least room for the app icon
        # and drops the grip when the window is narrow (T9 without the panel)
        room = self.width() - 2 * MARGIN - self._boxes[0].spacing() - TOP_HEIGHT
        self.tools.setFixedWidth(round(max(120.0, min(wanted, room))))

    def _place_busy(self) -> None:
        top = self.suggestions.geometry().top()
        if top <= 0:   # not laid out yet
            top = round(self.height() * 0.13)
        self.busy.setGeometry(MARGIN, top, self.width() - 2 * MARGIN, self.height() - top - MARGIN)

    def set_busy(self, text: str | None) -> None:
        """Show the loading overlay with `text`, or remove it with None."""
        if text is None:
            self.busy.stop()
        else:
            self._place_busy()
            self.busy.start(text)

    # --- geometry -----------------------------------------------------------

    def _restore_geometry(self) -> None:
        w, h = self.settings.get("window.w"), self.settings.get("window.h")
        self.resize(max(MIN_SIZE[0], int(w)), max(MIN_SIZE[1], int(h)))
        x, y = self.settings.get("window.x"), self.settings.get("window.y")
        screen = QGuiApplication.primaryScreen().availableGeometry()
        if x is not None and y is not None:
            target = QRect(int(x), int(y), self.width(), self.height())
            if any(s.availableGeometry().intersects(target) for s in QGuiApplication.screens()):
                self.move(target.topLeft())
                return
        # first run, or the remembered monitor is gone: bottom centre of the primary screen
        self.move(screen.center().x() - self.width() // 2, screen.bottom() - self.height() - 24)

    def _width_factor(self, keys_ratio: float, panel: bool | None = None, columns: int | None = None) -> float:
        """Window width relative to the full layout (QWERTY keys plus a panel of PANEL_BASE_COLUMNS) for a
        key area that is `keys_ratio` as wide, with or without the shortcut panel of `columns` buttons."""
        panel = self._panel if panel is None else panel
        columns = self._columns if columns is None else columns
        return (KEYS_SHARE * keys_ratio + ((100 - KEYS_SHARE) * columns / PANEL_BASE_COLUMNS if panel else 0)) / 100

    def set_shape(self, ratio: float, panel: bool, keep_left: bool = False, columns: int | None = None) -> None:
        """Narrow or widen the window so that keys keep their size when the grid has fewer columns
        (T9), the shortcut panel is hidden, or it is narrower or wider (columns: buttons in a row).

        The panel keeps the width of its buttons; the window stays centred where it was, or keeps its left
        edge (keep_left: a layer switch in T9, so the layer key stays under the cursor). It never leaves the screen.
        """
        columns = self._columns if columns is None else columns
        if abs(ratio - self._keys_ratio) < 1e-6 and panel == self._panel and columns == self._columns:
            return
        full, height = self._chosen or (self.width() / self._width_factor(self._keys_ratio), self.height())
        self._keys_ratio, self._panel, self._columns = ratio, panel, columns
        self._body.setStretch(0, round(KEYS_SHARE * PANEL_BASE_COLUMNS * ratio))
        self._body.setStretch(2, (100 - KEYS_SHARE) * columns)
        self.shortcuts.setVisible(panel)
        self._body.itemAt(1).changeSize(self._panel_gap() if panel else 0, 0)   # the gap goes with the panel
        self._body.invalidate()
        width, new_h = self._fit(full, height)
        x = self.x() if keep_left else self.x() + (self.width() - width) // 2
        screen = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        x = max(screen.left(), min(x, screen.right() + 1 - width))
        y = max(screen.top(), self.y() + self.height() - new_h)   # the bottom edge stays where it was
        self.setGeometry(x, y, width, new_h)

    def _min_size(self) -> tuple[int, int]:
        """The smallest window for the current mode: T9 keeps its keys as big as in a T9 window of
        MIN_SIZE_T9 with the panel of the base width, also without the panel or with a wider one."""
        if self._keys_ratio >= 1:
            return MIN_SIZE
        full = MIN_SIZE_T9[0] / self._width_factor(self._keys_ratio, panel=True, columns=PANEL_BASE_COLUMNS)
        return max(MIN_SIZE[0], round(full * self._width_factor(self._keys_ratio))), MIN_SIZE_T9[1]

    def _fit(self, full: float, height: int) -> tuple[int, int]:
        """Window size for a full-layout width and a height in the current mode, no smaller than its
        minimum; when the minimum grew it, the size asked for is kept in _chosen for the way back."""
        least_w, least_h = self._min_size()
        self.setMinimumSize(least_w, least_h)
        natural = round(full * self._width_factor(self._keys_ratio))
        self._chosen = (full, height) if natural < least_w or height < least_h else None
        return max(least_w, natural), max(least_h, height)

    def apply_stored_size(self) -> None:
        """Take the size from the settings (after an import), in the shape of the current mode."""
        w, h = self.settings.get("window.w"), self.settings.get("window.h")
        width, height = self._fit(int(w), int(h) + self._extra_height())
        self.resize(width, height)

    def scale_percent(self) -> int:
        """The keyboard's size against the default (BASE_SIZE), by the width of the full layout."""
        return round(self.width() / self._width_factor(self._keys_ratio) / BASE_SIZE[0] * 100)

    def set_scale(self, percent: float) -> None:
        """The keyboard at `percent` of its default size and in its default shape, in the shape of the
        current mode; its bottom centre stays where it was, on the screen."""
        bottom, centre = self.geometry().bottom(), self.geometry().center().x()
        self.settings.set("window.w", round(BASE_SIZE[0] * percent / 100))
        self.settings.set("window.h", round(BASE_SIZE[1] * percent / 100))
        self.apply_stored_size()
        screen = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        x = max(screen.left(), min(centre - self.width() // 2, screen.right() + 1 - self.width()))
        y = max(screen.top(), min(bottom + 1 - self.height(), screen.bottom() + 1 - self.height()))
        self.move(x, y)
        self.store_geometry()

    def set_key_rows(self, rows: float) -> None:
        """Grow or shrink the window by key rows (the code mode's symbol row, 0.7 for the lower number row),
        so the keys keep their height. The bottom edge stays where it is: the new row appears above the letters."""
        if rows == self._key_rows:
            return
        if rows == BASE_KEY_ROWS:   # back exactly by what was added, so no pixel drifts away
            delta, self._grown = -self._grown, 0
        else:
            # before the first show the layout has not placed the keys yet: their height was a default,
            # and the full layout came up with its keys squeezed, until a trip to T9 and back grew it right
            self._root.activate()
            delta = round(self.keys.height() / self._key_rows * (rows - self._key_rows)) if self.keys.height() > 0 else 0
            self._grown += delta
        # the suggestion bar keeps its height: the keys' share grows with their rows
        self._boxes[1].setStretch(1, round(KEYS_STRETCH * rows / BASE_KEY_ROWS))
        self._key_rows = rows
        screen = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        y = max(screen.top(), self.y() - delta)
        self.setGeometry(self.x(), y, self.width(), max(self._min_size()[1], self.height() + delta))

    def _extra_height(self) -> int:
        """Pixels the window is taller than its stored size because of extra key rows."""
        return self._grown

    def reset_position(self) -> None:
        """Bottom centre of the primary screen, where the first start puts it; at the default size if the
        keyboard is larger than that screen."""
        screen = QGuiApplication.primaryScreen().availableGeometry()
        if self.width() > screen.width() or self.height() > screen.height():
            self.set_scale(100)
        self.move(screen.center().x() - self.width() // 2, screen.bottom() - self.height() - 24)
        self.store_geometry()

    def store_geometry(self) -> None:
        # the stored width is that of the full layout, whatever mode the window is in now,
        # and the height and top edge those without the code mode's symbol row
        full = round(self.width() / self._width_factor(self._keys_ratio))
        extra = self._extra_height()
        height = self.height() - extra
        if self._chosen:   # held bigger by T9's minimum: the size chosen is the one kept
            full, height = round(self._chosen[0]), self._chosen[1] - extra
        for key, value in (("x", self.x()), ("y", self.y() + extra), ("w", full), ("h", height)):
            self.settings.set(f"window.{key}", value)

    def _edges_at(self, pos: QPoint) -> frozenset:
        if self.resize_locked:
            return frozenset()
        grip = MARGIN + 3
        edges = ""
        if pos.x() < grip:
            edges += "l"
        elif pos.x() >= self.width() - grip:
            edges += "r"
        if pos.y() < grip:
            edges += "t"
        elif pos.y() >= self.height() - grip:
            edges += "b"
        return frozenset(edges)

    def mousePressEvent(self, event) -> None:
        edges = self._edges_at(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and edges:
            self._resize_edges = edges
            self._resize_origin = (event.globalPosition().toPoint(), self.geometry())

    def mouseMoveEvent(self, event) -> None:
        if self._resize_edges is None:
            edges = self._edges_at(event.position().toPoint())
            self.setCursor(_EDGE_CURSORS.get(edges, Qt.CursorShape.ArrowCursor))
            return
        start, rect = self._resize_origin
        self._chosen = None   # the user sizes the window now
        self.setGeometry(resize_rect(rect, self._resize_edges, event.globalPosition().toPoint() - start,
                                     self._width_factor(self._keys_ratio), self._extra_height(), self._min_size()))

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_edges is not None:
            self._resize_edges = self._resize_origin = None
            self.geometry_changed.emit()

    def contains_cursor(self) -> bool:
        return self.isVisible() and self.frameGeometry().contains(QCursor.pos())

    def near_cursor(self, margin: int) -> bool:
        """The cursor is on the window or within `margin` pixels of its edge."""
        return (self.isVisible()
                and self.frameGeometry().adjusted(-margin, -margin, margin, margin).contains(QCursor.pos()))

    def in_use(self) -> bool:
        """A key is held, a swipe goes on, or the window is being moved or resized."""
        return (self._resize_edges is not None or self.handle.dragging
                or any(grid.busy for grid in (self.tools, self.suggestions, self.keys, self.shortcuts)))

    def icon_anchor(self, side: int, place: str = "right") -> QPoint:
        """Where the diver icon (`side` px across) stands by the keyboard: just above its top right corner
        ("right") or top left one ("left"), or below its right corner ("below"); on the other side when there
        is no room. Outside the window, so the keyboard comes out beside the cursor resting on the icon and
        not under it."""
        g = self.frameGeometry()
        half, gap = side // 2, 8
        area = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        x = g.left() + half + 6 if place == "left" else g.right() - half - 6
        above = QPoint(x, g.top() - gap - half) if g.top() - gap - side >= area.top() else None
        below = QPoint(x, g.bottom() + gap + half) if g.bottom() + gap + side <= area.bottom() else None
        first, second = (below, above) if place == "below" else (above, below)
        return first or second or QPoint(x, g.top() + half)   # the keyboard fills the screen's height: on its corner

    # --- global hotkey ------------------------------------------------------

    def release_hotkey(self) -> None:
        """Let go of the show/hide shortcut for a while (the settings wait for a new one to be pressed)."""
        winapi.unregister_hotkey(int(self.winId()), HOTKEY_ID)

    def register_hotkey(self) -> bool:
        hwnd = int(self.winId())
        winapi.unregister_hotkey(hwnd, HOTKEY_ID)
        self._hotkey_ok = winapi.register_hotkey(hwnd, HOTKEY_ID, str(self.settings.get("hotkey") or ""))
        return self._hotkey_ok

    def nativeEvent(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == winapi.WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.hotkey_pressed.emit()
                return True, 0
        return False, 0
