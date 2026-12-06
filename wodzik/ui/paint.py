"""Drawing shared by the settings window and the ... menu, made to match the design (CSS) to the pixel:
inset shadows as the browser blurs them, keycaps with their edge and light line, CSS easing curves and
a small animator for the transitions."""
import time
from typing import Callable

import numpy as np
from PySide6.QtCore import QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath

FRAME_MS = 16


def cubic_bezier(x1: float, y1: float, x2: float, y2: float) -> Callable[[float], float]:
    """A CSS timing function: progress in time (0-1) -> progress of the value."""
    def curve(x: float) -> float:
        x = max(0.0, min(1.0, x))
        low, high = 0.0, 1.0
        for _ in range(20):
            s = (low + high) / 2
            if 3 * (1 - s) ** 2 * s * x1 + 3 * (1 - s) * s * s * x2 + s ** 3 < x:
                low = s
            else:
                high = s
        s = (low + high) / 2
        return 3 * (1 - s) ** 2 * s * y1 + 3 * (1 - s) * s * s * y2 + s ** 3
    return curve


EASE = cubic_bezier(0.25, 0.1, 0.25, 1.0)    # CSS "ease", the default of a transition
EASE_OUT = cubic_bezier(0.0, 0.0, 0.58, 1.0)


def blend(a: QColor, b: QColor, amount: float) -> QColor:
    """`amount` of the way from `a` to `b`, alpha included."""
    if amount <= 0:
        return QColor(a)
    if amount >= 1:
        return QColor(b)
    return QColor(*(round(x + (y - x) * amount) for x, y in zip(a.getRgb(), b.getRgb())))


def rgba(color: QColor, alpha: float) -> QColor:
    out = QColor(color)
    out.setAlphaF(max(0.0, min(1.0, alpha)))
    return out


class Tweens:
    """Values easing towards targets (CSS transitions): `go` starts one, `value` reads it now. While any
    moves, `repaint` is called every frame; then the timer stops, so nothing runs at rest."""

    def __init__(self, repaint: Callable[[], None], owner: QObject) -> None:
        """owner: the widget the values belong to; the frame timer lives and dies with it."""
        self._repaint = repaint
        self._moving: dict = {}    # key: (from, to, since, seconds, curve)
        self._at: dict = {}        # key: settled value
        self._timer = QTimer(owner)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

    def value(self, key, default: float = 0.0) -> float:
        entry = self._moving.get(key)
        if entry is None:
            return self._at.get(key, default)
        start, to, since, seconds, curve = entry
        x = (time.monotonic() - since) / seconds if seconds > 0 else 1.0
        return start + (to - start) * curve(x)

    def busy(self, owner) -> bool:
        """Whether a value of `owner` (keys are (owner, name) pairs) is still moving."""
        return any(isinstance(key, tuple) and key[0] == owner for key in self._moving)

    def target(self, key, default: float = 0.0) -> float:
        entry = self._moving.get(key)
        return entry[1] if entry is not None else self._at.get(key, default)

    def go(self, key, to: float, seconds: float, curve=EASE, default: float = 0.0) -> None:
        """Move `key` to `to`; nothing happens when it is already going there. The first value of a key
        is taken at once: a control appears in its state, it does not fade into it."""
        if key not in self._at and key not in self._moving:
            self._at[key] = to
            return
        if self.target(key, default) == to:
            return
        start = self.value(key, default)
        if seconds <= 0:
            self._moving.pop(key, None)
            self._at[key] = to
            self._repaint()
            return
        self._moving[key] = (start, to, time.monotonic(), seconds, curve)
        if not self._timer.isActive():
            self._timer.start(FRAME_MS)
        self._repaint()

    def set(self, key, value: float) -> None:
        """Jump without a transition (the first look of a control)."""
        self._moving.pop(key, None)
        self._at[key] = value

    def _tick(self) -> None:
        now = time.monotonic()
        for key, (_, to, since, seconds, _) in list(self._moving.items()):
            if now - since >= seconds:
                del self._moving[key]
                self._at[key] = to
        self._repaint()
        if not self._moving:
            self._timer.stop()


# --- shadows ---------------------------------------------------------------------------------------------

_INSETS: dict[tuple, QImage] = {}


def _gauss(a: np.ndarray, sigma: float) -> np.ndarray:
    """Separable Gaussian blur of a 2D array (edges extended)."""
    if sigma <= 0:
        return a
    r = max(1, int(np.ceil(sigma * 3)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-(x * x) / (2 * sigma * sigma))
    k /= k.sum()
    out = a
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        src = np.pad(out, pad, mode="edge")
        acc = np.zeros_like(out)
        n = out.shape[axis]
        for i, w in enumerate(k):
            acc += w * (src[i:i + n, :] if axis == 0 else src[:, i:i + n])
        out = acc
    return out


def _rounded_mask(w: int, h: int, x: float, y: float, rw: float, rh: float, radius: float) -> np.ndarray:
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255))
    p.drawRoundedRect(QRectF(x, y, rw, rh), radius, radius)
    p.end()
    data = np.frombuffer(img.constBits(), dtype=np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w, 3]
    return data.astype(np.float32) / 255.0


def inset_shadow(p: QPainter, rect: QRectF, radius: float, dy: float, blur: float, color: QColor) -> None:
    """CSS `box-shadow: inset 0 <dy> <blur> <color>` on a rounded rect: the outside of the box, moved down
    by dy and blurred (Gaussian, standard deviation blur / 2), seen through the box."""
    ratio = p.device().devicePixelRatioF() if p.device() is not None else 1.0
    w, h = max(1, round(rect.width() * ratio)), max(1, round(rect.height() * ratio))
    key = (w, h, round(radius * ratio, 2), dy, blur, color.rgba(), ratio)
    image = _INSETS.get(key)
    if image is None:
        pad = int(np.ceil(blur * ratio * 1.5 + abs(dy) * ratio)) + 2
        hole = _rounded_mask(w + 2 * pad, h + 2 * pad, pad, pad + dy * ratio, w, h, radius * ratio)
        shade = _gauss(1.0 - hole, blur / 2 * ratio)[pad:pad + h, pad:pad + w]
        shade *= _rounded_mask(w, h, 0, 0, w, h, radius * ratio)   # seen through the box only
        alpha = np.clip(shade * color.alphaF(), 0, 1)
        argb = np.empty((h, w, 4), dtype=np.uint8)   # premultiplied BGRA
        argb[..., 0] = np.round(alpha * color.blue())
        argb[..., 1] = np.round(alpha * color.green())
        argb[..., 2] = np.round(alpha * color.red())
        argb[..., 3] = np.round(alpha * 255)
        image = QImage(argb.tobytes(), w, h, 4 * w, QImage.Format.Format_ARGB32_Premultiplied).copy()
        image.setDevicePixelRatio(ratio)
        if len(_INSETS) > 400:
            _INSETS.clear()
        _INSETS[key] = image
    p.drawImage(rect.topLeft(), image)


def paint_recess(p: QPainter, rect: QRectF, radius: float, fill: QColor, shadow: tuple) -> None:
    """A recess (the suggestion tray's look): a fill with an inset shadow; shadow is (dy, blur, colour)."""
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fill)
    p.drawRoundedRect(rect, radius, radius)
    if shadow is not None:
        inset_shadow(p, rect, radius, *shadow)
    p.restore()


def paint_toggle(p: QPainter, track: QRectF, on: bool, left: float, color: float, tray: QColor, on_fill: QColor,
                 shadow: tuple, cap: QColor, edge: QColor, light: QColor | None, accent: QColor, on_edge: QColor,
                 dim: QColor, ground: QColor, knob: float, pad: float, dot: float, edge_px: float) -> None:
    """An on/off switch (the design's .tg): a recessed track, a keycap knob with the logo's dot. left: how
    far the knob has slid (0 off, 1 on, eased); color: how far the colours have faded towards on. The knob's
    edge and light line change at once, as in the design (box-shadow is not among its transitions)."""
    r = track.height() / 2
    paint_recess(p, track, r, blend(tray, on_fill, color), shadow)
    x = track.left() + pad + left * (track.width() - 2 * pad - knob)
    face = QRectF(x, track.top() + pad, knob, knob)
    paint_cap(p, face, knob / 2, blend(cap, accent, color), on_edge if on else edge, edge_px,
              None if on else light)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(blend(dim, ground, color))
    p.drawEllipse(QRectF(face.center().x() - dot / 2, face.center().y() - dot / 2, dot, dot))
    p.restore()


def paint_cap(p: QPainter, face: QRectF, radius: float, fill: QColor, edge: QColor | None, edge_px: float,
              light: QColor | None, light_px: float = 1.0) -> None:
    """A keycap as the design's CSS draws it: `box-shadow: 0 <edge_px> 0 <edge>, inset 0 <light_px> 0
    <light>` on a face of `fill`: the edge is the face's shape lowered under it, the light the top crescent
    of the face that the face lowered by light_px does not cover."""
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    body = QPainterPath()
    body.addRoundedRect(face, radius, radius)
    if edge is not None and edge_px > 0 and edge.alpha():
        under = QPainterPath()
        under.addRoundedRect(face.translated(0, edge_px), radius, radius)
        p.setBrush(edge)
        p.drawPath(under.subtracted(body))
    p.setBrush(fill)
    p.drawPath(body)
    if light is not None and light_px > 0 and light.alpha():
        lowered = QPainterPath()
        lowered.addRoundedRect(face.translated(0, light_px), radius, radius)
        p.setBrush(light)
        p.drawPath(body.subtracted(lowered))
    p.restore()
