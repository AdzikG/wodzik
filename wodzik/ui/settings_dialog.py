"""Settings window. Every control writes straight to Settings, so changes apply live.

Laid out like the Windows 11 settings: a navigation list on the left, one page per topic on the right,
settings grouped on cards. Colours follow the keyboard's theme and change with it.
"""
import copy
import html
import json
import math
import os
import sys
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QByteArray, QEvent, QEventLoop, QMetaObject, QPoint, QPointF, QRect, QRectF, QSize, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap,
                           QStandardItem, QStandardItemModel)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QMessageBox, QPushButton, QScrollArea, QSlider, QStackedWidget, QStyle,
                               QStyledItemDelegate, QStyleFactory, QStyleOptionSlider, QTableView, QTableWidget,
                               QApplication, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import __version__, autostart, winapi
from ..shortcut_edit import (CATALOG, MAX_PER_ROW, MAX_ROWS, add, can_add, combo_label, group_columns, group_rows,
                             move, reflow, remove, with_rows)
from .. import backup
from ..engine.code import LANGUAGES as CODE_LANGUAGES
from ..engine.code_names import CodeNames
from ..engine.gestures import MAX_GESTURES, GestureLog
from ..engine.macros import entries
from ..engine.personal import MIN_USES, PersonalDictionary, learnable
from ..engine.textutil import START
from ..settings import APP_NAME, SHORTCUTS, SUPPORT_URL, Settings
from .window import PANEL_TRAY_PAD
from .keygrid import KeyGrid, icon_file, icon_pixmap, panel_icon, solid
from .layouts import shortcut_rows
from .paint import EASE_OUT, Tweens, blend, inset_shadow, paint_cap, paint_recess, paint_toggle
from .theme import DESIGN, ICON_FONT, TEXT_FONT, Theme, build_theme, mix, text_font
from .tip import hide_tip, show_tip

MACRO_KEYS = "abcdefghijklmnopqrstuvwxyz1234567890,.?-'"  # keys that can follow Fn
CONTROL_WIDTH = 250   # px; text fields on the right of a row (a slider with its value: 180 + 12 + 58)
COMBO_WIDTH = 220     # px; a list of choices on the right of a row
CHEVRON = (Path(__file__).resolve().parent / "chevron-down.svg").as_posix()   # style sheets want forward slashes

# navigation: page builder, title, icon (keygrid.UI_ICONS)
PAGES = (("_general_page", "Ogólne", "ui:cog"), ("_appearance_page", "Wygląd", "ui:palette"),
         ("_diver_page", "Tryb nurka", "ui:m-diver"), ("_typing_page", "Pisanie", "ui:keyboard"), ("_prediction_page", "Podpowiedzi", "ui:bulb"),
         ("_accessibility_page", "Dostępność", "ui:access"),
         ("_personal_page", "Słownik", "ui:book"), ("_privacy_page", "Prywatność", "ui:shield"),
         ("_shortcuts_page", "Panel skrótów", "ui:grid"), ("_macros_page", "Makra", "ui:zap"))
# the themes offered as tiles: (name, label); Wodzik's own first, then the ones that follow Windows
THEMES = (("graphite", "Graphite"), ("midnight", "Midnight"), ("forest", "Forest"), ("sand", "Sand"),
          ("mist", "Mist"), ("system", "Jak Windows"), ("light", "Jasny"), ("dark", "Ciemny"),
          ("contrast", "Kontrast"))
THEME_TIPS = {"graphite": "ciemny, turkus", "midnight": "granat, fiolet", "forest": "ciemna zieleń, bursztyn",
              "sand": "jasny, terakota", "mist": "jasny, indygo", "system": "jasny albo ciemny, jak system",
              "light": "jasny, kolor akcentu Windows", "dark": "ciemny, kolor akcentu Windows",
              "contrast": "wysoki kontrast"}
# The design (canvas "Ustawienia A: Klawisz"): sizes in px and transitions in seconds
NAV_KEY, NAV_GAP, NAV_EDGE = 36, 3, 3   # a navigation row, the space under it, the open page's edge (and margin)
SIDEBAR, SIDE_GAP, WINDOW_PAD = 212, 14, 12
CAP_H, CAP_EDGE, CAP_RADIUS, CAP_PAD = 32, 3, 9, 14
HOVER_S, EDGE_S, PRESS_S = 0.15, 0.18, 0.04   # background (ease); edge and press (ease-out); pressing down
SWITCH_S = 0.2
# Qt places Inter's lines 1 px off the browser: centred text (painted controls) comes out 1 px higher,
# a label's top line 1 px lower; these move them where the design has them
TEXT_NUDGE = 1
# unhinted, as the keyboard: vertical hinting came a little closer to the browser's stems by the numbers,
# but snapping them to the pixel grid made the letters look less smooth
HINTING = QFont.HintingPreference.PreferNoHinting
LABEL_NUDGE = -1
TITLE_NUDGE = -1   # a setting's 13 px name, as the labels
# keys a custom shortcut can end with: (stored name, shown name)
SHORTCUT_KEYS = ([(ch, ch.upper()) for ch in "abcdefghijklmnopqrstuvwxyz0123456789"]
                 + [(f"f{n}", f"F{n}") for n in range(1, 13)]
                 + [("enter", "Enter"), ("tab", "Tab"), ("esc", "Esc"), ("space", "Spacja"), ("back", "Backspace"),
                    ("del", "Delete"), ("ins", "Insert"), ("home", "Home"), ("end", "End"), ("pgup", "PgUp"),
                    ("pgdn", "PgDn"), ("left", "←"), ("right", "→"), ("up", "↑"), ("down", "↓")]
                 + [(ch, ch) for ch in ",.-=;/[]'"])
# the global show/hide shortcut: modifiers as stored and shown, keys Qt reports by name
HOTKEY_MODS = (("ctrl", "Ctrl"), ("alt", "Alt"), ("shift", "Shift"), ("win", "Win"))
QT_KEY_NAMES = {key.value: name for key, name in (
    (Qt.Key.Key_Return, "enter"), (Qt.Key.Key_Enter, "enter"), (Qt.Key.Key_Tab, "tab"), (Qt.Key.Key_Space, "space"),
    (Qt.Key.Key_Backspace, "back"), (Qt.Key.Key_Delete, "del"), (Qt.Key.Key_Insert, "ins"), (Qt.Key.Key_Home, "home"),
    (Qt.Key.Key_End, "end"), (Qt.Key.Key_PageUp, "pgup"), (Qt.Key.Key_PageDown, "pgdn"), (Qt.Key.Key_Left, "left"),
    (Qt.Key.Key_Right, "right"), (Qt.Key.Key_Up, "up"), (Qt.Key.Key_Down, "down"))}
LOGO = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M3 7l4 12 5-9 5 9 4-12" fill="none" '
        'stroke="{accent}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="20.5" cy="4" r="2.2" fill="{text}"/></svg>')



def _over(base: tuple[int, int, int], layer: QColor) -> QColor:
    """A translucent theme colour flattened onto the window background."""
    a = layer.alphaF()
    return QColor(*(round(c * (1 - a) + l * a) for c, l in zip(base, (layer.red(), layer.green(), layer.blue()))))


def _with_alpha(color: QColor, alpha: float) -> QColor:
    out = QColor(color)
    out.setAlphaF(alpha)
    return out


def _white(alpha: float) -> QColor:
    return _with_alpha(QColor(255, 255, 255), alpha)


class Colors:
    """The dialog's colours: the design's for Wodzik's own themes; for the others derived from the keyboard
    theme the same way (its keycaps for buttons, its recess for the navigation, fields and sliders)."""

    def __init__(self, theme: Theme):
        tint = theme.tint
        self.dark = theme.dark
        self.contrast = theme.border is not None
        self.bg = QColor(*tint)
        self.text = QColor(theme.text)
        self.dim = _over(tint, theme.text_dim)              # the design's "muted"
        self.soft = _over(tint, _with_alpha(theme.text, 0.82))
        self.accent = QColor(theme.accent)
        self.on_accent = QColor(theme.accent_text)
        self.key = solid(tint, theme.key)                       # a button: a keycap
        self.key_hover = solid(tint, theme.key_hover)
        self.edge = theme.edge or self.key.darker(150 if theme.dark else 125)
        self.edge_hover = theme.edge_hover or mix(tint, self.accent.getRgb(), 0.5)
        self.highlight = theme.highlight or _white(0.08 if theme.dark else 0.7)   # the light line on a key
        self.highlight2 = _white(0.04 if theme.dark else 0.7)                     # ... on a card
        self.on_fill = theme.on_fill or _over(tint, _with_alpha(self.accent, 0.22))
        self.on_edge = theme.on_edge or _over(tint, _with_alpha(self.accent, 0.5))
        self.tray = theme.tray or (mix(tint, (0, 0, 0), 0.25) if theme.dark else mix(tint, theme.text.getRgb(), 0.06))
        self.card = mix(tint, self.key.getRgb(), 0.35 if theme.dark else 0.55)
        self.sep = mix(self.card.getRgb(), self.key.getRgb(), 0.45 if theme.dark else 0.6)
        self.nav_hover = mix(self.tray.getRgb(), theme.text.getRgb(), 0.05)
        # the recess's inner shadow: (dy, blur, colour), CSS inset 0 dy blur colour
        self.shadow = (2, 5, QColor(0, 0, 0, 115)) if theme.dark else (1, 3, QColor(0, 0, 0, 41))
        design = DESIGN.get(theme.name)
        if design is not None:
            for name in ("bg", "tray", "card", "key", "key_hover", "edge", "edge_hover", "text", "soft", "accent",
                         "on_fill", "on_edge", "sep", "nav_hover"):
                setattr(self, name, QColor(design[name]))
            self.dim = QColor(design["muted"])
            self.highlight, self.highlight2 = _white(design["hi"]), _white(design["hi2"])
            dy, blur, shade = design["shadow"]
            r, g, b, a = shade if isinstance(shade, tuple) else (0, 0, 0, shade)
            self.shadow = (dy, blur, QColor(r, g, b, round(a * 255)))
        self.hover = mix(self.card.getRgb(), self.key.getRgb(), 0.6)
        self.field = self.tray
        self.border = theme.border or self.sep
        self.card_border = theme.border or self.card   # no line around a card, but in high contrast
        self.danger = QColor(255, 153, 164) if theme.dark else QColor(196, 43, 28)


def _colors_of(widget: QWidget) -> "Colors | None":
    """The colours of the settings window a widget is in, also inside a small window it opened."""
    window = widget.window()
    while window is not None and getattr(window, "colors", None) is None:
        parent = window.parentWidget()
        window = parent.window() if parent is not None else None
    return getattr(window, "colors", None)


def _font(px: int, weight: QFont.Weight = QFont.Weight.Normal, spacing: float = 0.0) -> QFont:
    font = text_font()
    font.setHintingPreference(HINTING)
    font.setPixelSize(px)
    font.setWeight(weight)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def _ratio(p: QPainter) -> float:
    return p.device().devicePixelRatioF() if p.device() is not None else 1.0


def _in_table(widget: QWidget) -> bool:
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QTableWidget):
            return True
        parent = parent.parentWidget()
    return False


class Recess(QWidget):
    """A plain widget painted as the keyboard's recess; its children lie in it (the navigation)."""

    def __init__(self, radius: float = 12.0) -> None:
        super().__init__()
        self.radius = radius

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is not None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            paint_recess(p, QRectF(self.rect()), self.radius, c.tray, c.shadow)


class Card(QFrame):
    """Rows of settings on a rounded panel a little lighter than the window, a faint light line on its top
    (CSS: inset 0 1px 0)."""

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        paint_cap(p, rect, 12, c.card, None, 0, c.highlight2)
        if c.contrast:
            p.setPen(QPen(c.card_border, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 11.5, 11.5)


class Logo(QWidget):
    """The program's mark in the theme's colours: the W in the accent, the dot in the text colour."""

    def sizeHint(self) -> QSize:
        return QSize(22, 22)

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        svg = LOGO.format(accent=c.accent.name(), text=c.text.name())
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, 22, 22))


class NavDelegate(QStyledItemDelegate):
    """A page in the navigation: an icon and its name in the recess; the open one a raised key with the
    icon in the accent, a faint tile under the cursor. Hover and choice fade as in the design."""

    def __init__(self, view: QListWidget) -> None:
        super().__init__(view)
        self.view = view
        self.tweens = Tweens(view.viewport().update, view)

    def sizeHint(self, option, index) -> QSize:
        selected = self.view.currentRow() == index.row()
        return QSize(option.rect.width(), NAV_KEY + NAV_GAP + (NAV_EDGE if selected else 0))

    def paint(self, p: QPainter, option, index) -> None:
        c = _colors_of(self.view)
        if c is None:
            return
        row = index.row()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver) and self.view.isEnabled()
        self.tweens.go(("hover", row), 1.0 if hovered else 0.0, HOVER_S)
        self.tweens.go(("sel", row), 1.0 if selected else 0.0, HOVER_S)
        self.tweens.go(("edge", row), 1.0 if selected else 0.0, EDGE_S, EASE_OUT)
        hover, sel, edge = (self.tweens.value((k, row)) for k in ("hover", "sel", "edge"))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        face = QRectF(option.rect.left(), option.rect.top(), option.rect.width(), NAV_KEY)
        ground = blend(_with_alpha(c.nav_hover, 0), c.nav_hover, hover)
        fill = blend(ground, c.key, sel)
        paint_cap(p, face, 9, fill, _with_alpha(c.edge, c.edge.alphaF() * edge), NAV_EDGE * edge,
                  _with_alpha(c.highlight, c.highlight.alphaF() * edge), edge)
        side = 17
        icon = index.data(Qt.ItemDataRole.UserRole)
        if icon:
            p.drawPixmap(QPointF(face.left() + 10, face.center().y() - side / 2),
                         icon_pixmap(icon, side, blend(c.dim, c.accent, sel), _ratio(p)))
        p.setFont(_font(12, QFont.Weight.DemiBold if selected else QFont.Weight.Normal))
        p.setPen(blend(c.soft, c.text, max(hover, sel)))
        p.drawText(face.adjusted(10 + side + 10, TEXT_NUDGE, -6, TEXT_NUDGE),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   index.data(Qt.ItemDataRole.DisplayRole))
        p.restore()


class CapButton(QPushButton):
    """A button as a key of the keyboard: a face on a 3 px edge with a light line along its top; under the
    cursor lighter with an accent-tinted edge, pressed the face slides down onto the edge (the design's
    .cap and its transitions). objectName "primary" lights it in the accent, "danger" colours its text."""

    def __init__(self, text: str = "", icon: str = "") -> None:
        super().__init__(text)
        self.icon_name = icon
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.tweens = Tweens(self.update, self)

    def _compact(self) -> bool:
        return _in_table(self)

    def sizeHint(self) -> QSize:
        width = QFontMetricsF(_font(12, QFont.Weight.Medium)).horizontalAdvance(self.text())
        if self.icon_name:
            width += 15 + (8 if self.text() else 0)
        pad = 8 if self._compact() else CAP_PAD
        return QSize(int(width + 2 * pad + 0.999), 30 if self._compact() else CAP_H + CAP_EDGE)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_key_button(p, self, c, self.text(), self.icon_name)


def paint_key_button(p: QPainter, w: QAbstractButton | QComboBox, c: Colors, text: str, icon: str = "",
                     chevron: bool = False) -> None:
    """The design's .cap in `w`: the face over its edge, the hover and press transitions, the label (an
    icon before it, or a chevron at the right end for a list of choices)."""
    compact = _in_table(w)
    edge_px = 2 if compact else CAP_EDGE
    rect = QRectF(w.rect()).adjusted(3, 3, -3, -3) if compact else QRectF(w.rect())
    face = QRectF(rect.left(), rect.top(), rect.width(), rect.height() - edge_px)
    enabled = w.isEnabled()
    role = w.objectName()
    hovered = enabled and w.underMouse()
    down = enabled and (w.isDown() if isinstance(w, QAbstractButton) else bool(getattr(w, "pressed", False)))
    t = w.tweens
    t.go("hover", 1.0 if hovered else 0.0, HOVER_S)
    t.go("edge", 1.0 if hovered else 0.0, EDGE_S, EASE_OUT)
    t.go("down", 1.0 if down else 0.0, PRESS_S if down else EDGE_S, EASE_OUT)
    hover, edge_hover, sink = t.value("hover"), t.value("edge"), t.value("down")
    if not enabled:
        fill, edge, ink, light = c.card, c.sep, c.dim, None
    elif role == "primary":   # .cap.on: stays lit under the cursor
        fill, edge, ink, light = c.on_fill, c.on_edge, c.accent, c.highlight
    else:
        fill = blend(c.key, c.key_hover, hover)
        edge = blend(c.edge, c.edge_hover, edge_hover)
        ink = c.danger if role == "danger" else c.text
        light = c.highlight
    face.translate(0, edge_px * sink)
    paint_cap(p, face, CAP_RADIUS, fill, edge, edge_px * (1 - sink),
              None if light is None else _with_alpha(light, light.alphaF() * (1 - sink)))
    if sink > 0:
        inset_shadow(p, face, CAP_RADIUS, 2, 5, QColor(0, 0, 0, round(77 * sink)))
    if c.contrast:
        p.setPen(QPen(c.border, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(face.adjusted(0.5, 0.5, -0.5, -0.5), CAP_RADIUS, CAP_RADIUS)
    font = _font(12, QFont.Weight.DemiBold if role == "primary" and enabled else QFont.Weight.Medium)
    p.setFont(font)
    p.setPen(ink)
    pad = 8 if compact else CAP_PAD
    face = face.translated(0, TEXT_NUDGE)   # the label only; the face is painted
    if chevron:
        p.drawText(face.adjusted(pad, 0, -pad - 22, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, face.width() - 2 * pad - 22))
        p.drawPixmap(QPointF(face.right() - pad - 14, face.center().y() - 7),
                     icon_pixmap("ui:chevron-down", 14, ink, _ratio(p)))
        return
    width = QFontMetricsF(font).horizontalAdvance(text)
    if icon:
        width += 15 + (8 if text else 0)
    x = face.center().x() - width / 2
    if icon:
        p.drawPixmap(QPointF(round(x), face.center().y() - 7.5), icon_pixmap(icon, 15, ink, _ratio(p)))
        x += 15 + 8
    p.drawText(QRectF(x, face.top(), face.right() - x, face.height()),
               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)


class CapCombo(QComboBox):
    """A list of choices as a key (the design's .cap.sel-box): the chosen text and a chevron on a keycap."""

    def __init__(self) -> None:
        super().__init__()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.tweens = Tweens(self.update, self)
        self.pressed = False

    def sizeHint(self) -> QSize:
        size = super().sizeHint()
        return QSize(size.width(), 30 if _in_table(self) else CAP_H + CAP_EDGE)

    def minimumSizeHint(self) -> QSize:
        size = super().minimumSizeHint()
        return QSize(size.width(), self.sizeHint().height())

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        self.pressed = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self.pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def hidePopup(self) -> None:
        super().hidePopup()
        self.pressed = False
        self.update()

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is None:
            super().paintEvent(event)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_key_button(p, self, c, self.currentText(), chevron=True)


class Field(QLineEdit):
    """A text field lying in the keyboard's recess (the design's .val): the recess with its inner shadow,
    an accent line along its bottom while typing."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is not None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self.rect())
            radius = 4 if _in_table(self) else 8
            paint_recess(p, rect, radius, c.tray, c.shadow)
            if self.hasFocus() and not self.isReadOnly():
                path = QPainterPath()
                path.addRoundedRect(rect, radius, radius)
                p.setClipPath(path)
                p.fillRect(QRectF(rect.left(), rect.bottom() - 2, rect.width(), 2), c.accent)
            elif c.contrast:
                p.setPen(QPen(c.border, 1))
                p.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
            p.end()
        super().paintEvent(event)


class KnobSlider(QSlider):
    """A slider in a recess with the logo's knob: a ring in the accent around a dot in the text colour.
    The groove is 180 px with KNOB px on each side, where the knob stands out at the ends (as in the design)."""
    KNOB = 10

    def __init__(self, orientation=Qt.Orientation.Horizontal) -> None:
        super().__init__(orientation)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(180 + 2 * self.KNOB, 24)

    def _x(self) -> float:
        span = self.maximum() - self.minimum()
        share = (self.value() - self.minimum()) / span if span else 0.0
        return self.KNOB + share * (self.width() - 2 * self.KNOB)

    def _value_at(self, x: float) -> int:
        share = (x - self.KNOB) / max(1.0, self.width() - 2 * self.KNOB)
        return round(self.minimum() + max(0.0, min(1.0, share)) * (self.maximum() - self.minimum()))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self.setValue(self._value_at(event.position().x()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self.isSliderDown():
            self.setValue(self._value_at(event.position().x()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self.isSliderDown():
            self.setSliderDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is None:
            super().paintEvent(event)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)
        groove = QRectF(self.KNOB, round(self.height() / 2) - 3, self.width() - 2 * self.KNOB, 6)
        paint_recess(p, groove, 3, c.tray, c.shadow)
        x = self._x()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c.accent)
        if x > groove.left():
            p.drawRoundedRect(QRectF(groove.left(), groove.top(), x - groove.left(), groove.height()), 3, 3)
        knob = QRectF(x - 10, groove.top() - 7, 20, 20)   # border 2 inside the 20 px box
        p.setBrush(c.bg)
        p.drawEllipse(knob)
        p.setBrush(c.accent)
        ring = QPainterPath()
        ring.addEllipse(knob)
        hole = QPainterPath()
        hole.addEllipse(knob.adjusted(2, 2, -2, -2))
        p.drawPath(ring.subtracted(hole))
        p.setBrush(c.text)
        p.drawEllipse(QRectF(x - 3, knob.center().y() - 3, 6, 6))


class ThemeTile(QAbstractButton):
    """A theme to pick: a sample of its window with three small keys (at rest, with the accent edge,
    active), its name under it; the chosen one ringed in the accent (the design's .th)."""
    SAMPLE = 54

    def __init__(self, name: str, label: str) -> None:
        super().__init__()
        self.name = name
        self.setText(label)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setToolTip(f"{label}: {THEME_TIPS.get(name, '')}")
        self._sample: Colors | None = None
        self.tweens = Tweens(self.update, self)

    def sizeHint(self) -> QSize:
        return QSize(120, self.SAMPLE + 7 + 14 + 2)

    def minimumSizeHint(self) -> QSize:
        return QSize(64, self.SAMPLE + 7 + 14 + 2)

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is None:
            return
        if self._sample is None:
            self._sample = Colors(build_theme(self.name))
        s = self._sample
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(2, 2, self.width() - 4, self.SAMPLE)   # 2 px for the ring around it
        self.tweens.go("ring", 1.0 if self.isChecked() else 0.0, HOVER_S)
        self.tweens.go("hover", 1.0 if self.underMouse() else 0.0, HOVER_S)
        chosen, hover = self.tweens.value("ring"), self.tweens.value("hover")
        # the ring: box-shadow 0 0 0 1px sep, 1px muted under the cursor, 2px accent when chosen
        width = 1 + chosen
        ring = blend(blend(c.sep, c.dim, hover), c.accent, chosen)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ring)
        p.drawRoundedRect(box.adjusted(-width, -width, width, width), 10 + width, 10 + width)
        p.setBrush(s.bg)
        p.drawRoundedRect(box, 10, 10)
        w, h, gap = 20.0, 18.0, 5.0
        x = box.center().x() - (3 * w + 2 * gap) / 2
        top = box.center().y() - (h + 2) / 2
        for fill, edge in ((s.key, s.edge), (s.key, s.accent), (s.on_fill, s.on_edge)):
            paint_cap(p, QRectF(x, top, w, h), 5, fill, edge, 2, None)
            x += w + gap
        p.setFont(_font(11, QFont.Weight.DemiBold if self.isChecked() else QFont.Weight.Normal))
        p.setPen(c.text if self.isChecked() else c.soft)
        p.drawText(QRectF(0, box.bottom() + 7, self.width(), 14),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, self.text())


class DescLabel(QLabel):
    """A setting's explanation, with the design's looser lines (16 px for 11 px letters), which a style
    sheet cannot give a QLabel. text() returns the plain text."""

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self.setObjectName("desc")
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt name)
        self._plain = text
        body = html.escape(text).replace("\n", "<br>")
        super().setText(f'<div style="line-height: 16px">{body}</div>' if text else "")

    def text(self) -> str:
        return self._plain


class Switch(QAbstractButton):
    """An on/off toggle in place of a check box (the design's .tg): a recessed track and a keycap knob
    carrying the logo's dot, which slides over in 0.2 s while the colours fade."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)   # the ring shows only when reached with Tab
        self.tweens = Tweens(self.update, self)
        self.toggled.connect(self._slide)

    def sizeHint(self) -> QSize:
        return QSize(44, 24)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def setChecked(self, on: bool) -> None:  # noqa: N802 (Qt name)
        """Set from the settings (no click): no slide."""
        super().setChecked(on)
        for key in ("left", "color"):
            self.tweens.set(key, 1.0 if on else 0.0)
        self.update()

    def _slide(self, on: bool) -> None:
        self.tweens.go("left", 1.0 if on else 0.0, SWITCH_S, EASE_OUT)
        self.tweens.go("color", 1.0 if on else 0.0, SWITCH_S)

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():   # the setting does not apply now (it depends on another one)
            p.setOpacity(0.35)
        paint_toggle(p, QRectF(0, 0, 44, 24), self.isChecked(), self.tweens.value("left"),
                     self.tweens.value("color"), c.tray, c.on_fill, c.shadow, c.key, c.edge, c.highlight,
                     c.accent, c.on_edge, c.dim, c.bg, knob=18, pad=3, dot=6, edge_px=2)
        if self.hasFocus():
            p.setPen(QPen(c.accent, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(0.5, 0.5, 43, 23), 11.5, 11.5)


class HotkeyEdit(QWidget):
    """The global shortcut shown as small keycaps (Ctrl + Alt + K, the design's .kc); a click waits for a
    new combination, pressed on the real keyboard or on Wodzik's, Esc gives up. `changed` gets e.g.
    'ctrl+alt+k'. While waiting the old shortcut is released, so it can be pressed again."""
    changed = Signal(str)

    def __init__(self, combo: str, release: Callable[[], None] | None = None,
                 restore: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.combo = combo
        self.waiting = False
        self._release, self._restore = release, restore
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setToolTip("Kliknij i naciśnij nowy skrót; Esc anuluje")

    def _caps(self) -> list[str]:
        if self.waiting:
            return ["Naciśnij skrót…"]
        parts = [part for part in self.combo.lower().split("+") if part]
        names = dict(HOTKEY_MODS) | dict(SHORTCUT_KEYS)
        return [names.get(part, part.upper()) for part in parts] or ["brak"]

    def _layout(self) -> list[tuple[str, QRectF]]:
        """(text, rect) of each cap and plus sign, right-aligned like the design's row."""
        cap_font, plus_font = QFontMetricsF(_font(11, QFont.Weight.DemiBold)), QFontMetricsF(_font(11))
        items, x = [], 0.0
        for i, text in enumerate(self._caps()):
            if i:
                w = plus_font.horizontalAdvance("+")
                items.append(("+", QRectF(x + 5, 0, w, 24)))
                x += w + 10
            w = max(26.0, cap_font.horizontalAdvance(text) + 14)
            items.append((text, QRectF(x, 0, w, 24)))
            x += w
        shift = self.width() - x
        return [(text, rect.translated(shift, 0)) for text, rect in items]

    def sizeHint(self) -> QSize:
        items = self._layout()
        width = items[-1][1].right() - items[0][1].left() if items else 26
        return QSize(int(width + 0.999), 26)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event) -> None:
        c = _colors_of(self)
        if c is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for text, rect in self._layout():
            if text == "+" and not self.waiting:
                p.setFont(_font(11))
                p.setPen(c.dim)
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "+")
                continue
            fill, edge, ink = (c.on_fill, c.on_edge, c.accent) if self.waiting else (c.key, c.edge, c.text)
            paint_cap(p, rect, 6, fill, edge, 2, c.highlight)
            p.setFont(_font(11, QFont.Weight.DemiBold))
            p.setPen(ink)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _wait(self, on: bool) -> None:
        if on == self.waiting:
            return
        self.waiting = on
        callback = self._release if on else self._restore
        if callback is not None:
            callback()
        self.updateGeometry()
        self.update()

    def mousePressEvent(self, event) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._wait(not self.waiting)

    def focusOutEvent(self, event) -> None:
        self._wait(False)
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:
        if not self.waiting:
            super().keyPressEvent(event)
            return
        key = int(event.key())
        if key == Qt.Key.Key_Escape.value:
            self._wait(False)
            return
        mods = event.modifiers()
        held = [name for name, flag in (("ctrl", Qt.KeyboardModifier.ControlModifier),
                                        ("alt", Qt.KeyboardModifier.AltModifier),
                                        ("shift", Qt.KeyboardModifier.ShiftModifier),
                                        ("win", Qt.KeyboardModifier.MetaModifier)) if mods & flag]
        if Qt.Key.Key_A.value <= key <= Qt.Key.Key_Z.value or Qt.Key.Key_0.value <= key <= Qt.Key.Key_9.value:
            name = chr(key).lower()
        elif Qt.Key.Key_F1.value <= key <= Qt.Key.Key_F12.value:
            name = f"f{key - Qt.Key.Key_F1.value + 1}"
        else:
            name = QT_KEY_NAMES.get(key, "")
        if not name or not held:   # a modifier alone so far, or a key no shortcut can end with
            return
        self.combo = "+".join(held + [name])
        self._wait(False)
        self.changed.emit(self.combo)


class SettingsDialog(QDialog):
    icon_preview = Signal()   # the cursor came onto the diver icon's settings: show the icon by the keyboard
    secret_typing = Signal(bool)   # a password field of this dialog is open: nothing may be learned or suggested

    def __init__(self, settings: Settings, window, personal: PersonalDictionary | None = None,
                 gestures: GestureLog | None = None, code_names: CodeNames | None = None):
        """code_names: the names learned in code mode, exported, imported and deleted with the rest."""
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint)
        self.settings = settings
        self.code_names = code_names if code_names is not None else CodeNames(None)
        self.personal = personal if personal is not None else PersonalDictionary()
        self.gestures = gestures if gestures is not None else GestureLog()
        self.keyboard = window
        self.setWindowTitle(f"{APP_NAME} – ustawienia")
        self.setStyle(QStyleFactory.create("Fusion"))   # draws every control from the palette and style sheet
        font = self.font()
        font.setHintingPreference(HINTING)
        self.setFont(font)
        self.resize(980, 680)
        self.setMinimumSize(700, 480)

        self.colors = Colors(window.theme)   # read by the controls as they paint (_colors_of)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setMouseTracking(True)
        self.nav.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nav.setSpacing(0)
        self._nav_delegate = NavDelegate(self.nav)
        self.nav.setItemDelegate(self._nav_delegate)
        self.pages = QStackedWidget()
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.currentRowChanged.connect(lambda _: self.nav.doItemsLayout())   # the open page is 3 px taller

        name = QLabel("Ustawienia")
        name.setObjectName("brand")
        name.setContentsMargins(0, 2 * TEXT_NUDGE, 0, 0)
        brand = QWidget()
        brand.setFixedHeight(40)
        line = QHBoxLayout(brand)
        line.setContentsMargins(8, 0, 8, 0)
        line.setSpacing(9)
        logo = Logo()
        logo.setFixedSize(22, 22)
        line.addWidget(logo)
        line.addWidget(name, 1)
        version = QLabel(f"{APP_NAME} {__version__}")
        version.setObjectName("path")
        version.setContentsMargins(10, 0, 10, 2)
        version.setFixedHeight(16)
        version.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._recess = Recess()
        inside = QVBoxLayout(self._recess)
        inside.setContentsMargins(7, 8, 7, 8)
        inside.addWidget(self.nav)
        sidebar = QWidget()
        sidebar.setFixedWidth(SIDEBAR)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(10)
        side.addWidget(brand)
        side.addWidget(self._recess, 1)
        side.addWidget(version)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(WINDOW_PAD, WINDOW_PAD, WINDOW_PAD, WINDOW_PAD)
        layout.setSpacing(SIDE_GAP)
        layout.addWidget(sidebar)
        layout.addWidget(self.pages, 1)

        self._build_pages()
        self.nav.setCurrentRow(0)
        self._restyle()
        settings.subscribe(self._on_setting)

    # --- pages ----------------------------------------------------------------

    def _when(self, row: QWidget, test, *keys: str) -> QWidget:
        """A setting that only means something when `test(get)` holds (`get` reads the settings): its row is
        greyed out otherwise, and follows changes of `keys`."""
        self._dependent.append((row, test, keys))
        row.setEnabled(bool(test(self.settings.get)))
        return row

    def _build_pages(self) -> None:
        self._dependent: list[tuple[QWidget, object, tuple[str, ...]]] = []
        self._followers: list[tuple[tuple[str, ...], object]] = []   # controls redrawn when a key changes elsewhere
        self._icon_card: QWidget | None = None   # entering it previews the diver icon
        current = max(0, self.nav.currentRow())
        self.nav.clear()
        while self.pages.count():
            page = self.pages.widget(0)
            self.pages.removeWidget(page)
            page.deleteLater()
        for builder, title, icon in PAGES:
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, icon)
            self.nav.addItem(item)
            self.pages.addWidget(self._page(title, getattr(self, builder)()))
        self.nav.setCurrentRow(current)

    def _rebuild(self) -> None:
        """Every control again from the settings, e.g. after an import."""
        self._build_pages()
        self._restyle()

    @staticmethod
    def _page(title: str, content: QWidget) -> QWidget:
        heading = QLabel(title)
        heading.setObjectName("pageTitle")
        heading.setFixedHeight(30)
        inner = QWidget()
        inner.setObjectName("pageBody")
        box = QVBoxLayout(inner)
        # the design: the page 6 px below the window's padding, its title 6 px lower, 14 px above the first card;
        # 10 px on the right hold the scroll bar when the page is longer than the window
        box.setContentsMargins(4, 12, 10, WINDOW_PAD)
        box.setSpacing(14)
        box.addWidget(heading)
        box.addWidget(content, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        scroll.verticalScrollBar().rangeChanged.connect(
            lambda _, high: box.setContentsMargins(4, 12, 0 if high > 0 else 10, WINDOW_PAD))
        return scroll

    @staticmethod
    def _column(*items) -> QWidget:
        """Cards and section captions one under another; a string becomes a caption (the design's .sec:
        capitals spaced 0.08 em, 18 px above, 8 px below)."""
        column = QWidget()
        box = QVBoxLayout(column)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        previous = None
        for item in items:
            if isinstance(item, str):
                caption = QLabel(item.upper())
                caption.setObjectName("section")
                caption.setFont(_font(11, QFont.Weight.DemiBold, 0.88))
                caption.setFixedHeight(14)
                caption.setContentsMargins(4, 0, 4, 0)
                box.addSpacing(18)
                box.addWidget(caption)
                box.addSpacing(8)
            else:
                if previous is not None and not isinstance(previous, str):
                    box.addSpacing(12)
                box.addWidget(item, 1 if item.property("grow") else 0)
            previous = item
        box.addStretch(0 if any(isinstance(i, QWidget) and i.property("grow") for i in items) else 1)
        return column

    @staticmethod
    def _card(*rows: QWidget, grow: bool = False) -> QFrame:
        """Rows on one rounded panel, separated by thin lines."""
        card = Card()
        card.setObjectName("card")
        card.setProperty("grow", grow)
        box = QVBoxLayout(card)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        for i, row in enumerate(rows):
            if i:
                line = QFrame()
                line.setObjectName("sep")
                line.setFixedHeight(1)
                box.addWidget(line)
            box.addWidget(row, 1 if row.property("grow") else 0)
        return card

    @staticmethod
    def _item(title: str, description: str = "", control: QWidget | None = None) -> QWidget:
        """One setting: its name and an explanation on the left, the control on the right, both centred
        in a row at least 36 px high inside 12 px of padding (the design's .row)."""
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(16)
        box.addStrut(36)
        texts = QWidget()
        lines = QVBoxLayout(texts)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(2)
        name = QLabel(title)
        name.setObjectName("itemTitle")
        name.setWordWrap(True)
        name.setContentsMargins(0, TITLE_NUDGE, 0, -TITLE_NUDGE)
        lines.addWidget(name)
        if description:
            lines.addWidget(SettingsDialog._desc(description))
        box.addWidget(texts, 1, Qt.AlignmentFlag.AlignVCenter)
        if control is not None:
            # a slider's knob stands out past its groove: the control starts that much earlier
            box.setSpacing(16 - int(control.property("overhang") or 0))
            box.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        return row

    @staticmethod
    def _join(*widgets: QWidget) -> QWidget:
        """Widgets one under another as a single card row (no line between them)."""
        row = QWidget()
        box = QVBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        for widget in widgets:
            box.addWidget(widget)
        return row

    @staticmethod
    def _block(*widgets: QWidget, grow: bool = False) -> QWidget:
        """Widgets stacked inside a card row: lists, tables, rows of buttons."""
        block = QWidget()
        block.setProperty("grow", grow)
        box = QVBoxLayout(block)
        box.setContentsMargins(16, 12, 16, 12)
        box.setSpacing(8)
        for widget in widgets:
            box.addWidget(widget, 1 if widget.property("grow") else 0)
        return block

    @staticmethod
    def _desc(text: str) -> QLabel:
        label = DescLabel(text)
        label.setWordWrap(True)
        label.setContentsMargins(0, LABEL_NUDGE, 0, -LABEL_NUDGE)
        return label

    @staticmethod
    def _row(*widgets: QWidget, stretch: bool = False) -> QWidget:
        row = QWidget()
        box = QHBoxLayout(row)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        for widget in widgets:
            box.addWidget(widget)
        if stretch:
            box.addStretch(1)
        return row

    @staticmethod
    def _button(text: str, role: str = "", icon: str = "") -> QPushButton:
        button = CapButton(text, icon)
        if role:
            button.setObjectName(role)   # primary | danger
        return button

    # --- controls bound to a settings key ------------------------------------

    def _numeric(self, low: int, high: int, value: int, suffix: str, on_change) -> QWidget:
        """A slider with a number field next to it: drag, or type the exact value and press Enter."""
        # A plain line edit rather than QSpinBox: with a style sheet, Fusion leaves a spin box's text 1 px wide.
        slider = KnobSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setValue(value)
        number = Field()
        number.setObjectName("number")
        number.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        digits = number.font()
        digits.setFeature(QFont.Tag("tnum"), 1)   # tabular figures, as the design (font-variant-numeric)
        number.setFont(digits)
        # one width for every field, so the sliders line up: four digits and " ms" fit (padding 16, frame 2,
        # Qt's own margins about 8)
        widest = QFontMetricsF(digits).horizontalAdvance("0000 ms")
        number.setFixedSize(max(58, math.ceil(widest) + 28), 30)
        number.setToolTip(f"Wpisz wartość od {low} do {high} i naciśnij Enter")

        def show(current: int) -> None:
            number.setText(f"{current}{suffix}")

        def typed() -> None:
            digits = "".join(ch for ch in number.text() if ch.isdigit())
            if digits:
                slider.setValue(max(low, min(high, int(digits))))   # out of range: the nearest limit
            show(slider.value())   # also puts back the unit, or the old value after nonsense

        show(value)
        slider.valueChanged.connect(show)
        slider.valueChanged.connect(on_change)
        number.editingFinished.connect(typed)   # Enter or leaving the field, not every digit
        row = self._row(slider, number)
        row.layout().setSpacing(12 - KnobSlider.KNOB)
        row.setProperty("overhang", KnobSlider.KNOB)   # the knob stands out on the left at the minimum
        row.setFixedWidth(slider.width() + 12 - KnobSlider.KNOB + number.width())
        return row

    def _slider(self, key: str, low: float, high: float, percent: bool = True, unit: str = "px") -> QWidget:
        factor = 100 if percent else 1
        return self._numeric(round(low * factor), round(high * factor), round(float(self.settings.get(key)) * factor),
                             "%" if percent else f" {unit}",
                             lambda value: self.settings.set(key, value / factor if percent else value))

    def _table(self, headers: list[str], numeric: set[int], placeholder: str, stretch: set[int] = frozenset({0}),
               sort: tuple[int, Qt.SortOrder] = (0, Qt.SortOrder.AscendingOrder)):
        """A sortable table with a search field above it; holds thousands of rows without slowing down.
        Returns (search field, view, model); rows go into the model, the view shows them filtered."""
        model = QStandardItemModel(0, len(headers))
        model.setHorizontalHeaderLabels(headers)
        proxy = QSortFilterProxyModel()
        proxy.setSourceModel(model)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        proxy.setFilterKeyColumn(-1)   # a match in any column
        view = QTableView()
        view.setModel(proxy)
        view.setSortingEnabled(True)
        view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        view.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        view.setShowGrid(False)
        view.setWordWrap(False)
        view.verticalHeader().setVisible(False)
        view.verticalHeader().setDefaultSectionSize(30)
        view.horizontalHeader().setHighlightSections(False)
        view.horizontalHeader().setSortIndicator(*sort)
        view.setMinimumHeight(260)
        view.setProperty("grow", True)
        view.numeric, view.stretch = numeric, stretch
        self._columns(view)
        search = Field()
        search.setPlaceholderText(placeholder)
        search.setClearButtonEnabled(True)
        search.textChanged.connect(proxy.setFilterFixedString)
        return search, view, model

    @staticmethod
    def _columns(view) -> None:
        """Text columns share the free width, the others are as wide as their content."""
        header = view.horizontalHeader()
        for column in range(header.count()):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch if column in view.stretch
                                        else QHeaderView.ResizeMode.ResizeToContents)

    @staticmethod
    def _fill(view, model, rows: list[tuple]) -> None:
        """Replace the rows; the first cell of each keeps `key` (the last tuple item) for removal."""
        sort_column, order = view.horizontalHeader().sortIndicatorSection(), view.horizontalHeader().sortIndicatorOrder()
        view.setSortingEnabled(False)
        proxy = view.model()
        proxy.setSourceModel(None)   # detached, the view does not follow each new row: 10x faster
        model.removeRows(0, model.rowCount())
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        for *cells, key in rows:
            items = []
            for column, value in enumerate(cells):
                item = QStandardItem()
                item.setData(value, Qt.ItemDataRole.DisplayRole)   # numbers stay numbers: 10 sorts after 9
                if column in view.numeric:
                    item.setTextAlignment(right)
                items.append(item)
            items[0].setData(key, Qt.ItemDataRole.UserRole)
            model.appendRow(items)
        proxy.setSourceModel(model)
        SettingsDialog._columns(view)   # reattaching the model resets the column modes
        view.setSortingEnabled(True)
        view.sortByColumn(sort_column, order)

    @staticmethod
    def _selected(view) -> list:
        """Keys of the selected rows, whatever the sorting and filtering."""
        proxy = view.model()
        return [proxy.mapToSource(index).data(Qt.ItemDataRole.UserRole)
                for index in view.selectionModel().selectedRows(0)]

    def _switch(self, key: str) -> Switch:
        switch = Switch()
        switch.setChecked(bool(self.settings.get(key)))
        switch.toggled.connect(lambda on: self.settings.set(key, on))

        def follow() -> None:   # changed from the keyboard (a strip key, the menu): slide over like a click
            on = bool(self.settings.get(key))
            if switch.isChecked() != on:
                QAbstractButton.setChecked(switch, on)

        self._followers.append(((key,), follow))
        return switch

    def _combo(self, key: str, options: list[tuple[str, str]]) -> QComboBox:
        combo = CapCombo()
        for value, text in options:
            combo.addItem(text, value)
        combo.setCurrentIndex(max(0, combo.findData(self.settings.get(key))))
        combo.currentIndexChanged.connect(lambda _: self.settings.set(key, combo.currentData()))

        def follow() -> None:   # changed elsewhere (e.g. the diver icon dragged): show the new choice
            index = combo.findData(self.settings.get(key))
            if index >= 0 and index != combo.currentIndex():
                combo.setCurrentIndex(index)

        self._followers.append(((key,), follow))
        return self._fixed(combo, COMBO_WIDTH)

    @staticmethod
    def _fixed(widget: QWidget, width: int = CONTROL_WIDTH) -> QWidget:
        widget.setFixedWidth(width)
        return widget

    # --- page contents ----------------------------------------------------------

    def _appearance_page(self) -> QWidget:
        size = self._numeric(55, 220, self.keyboard.scale_percent(), "%", self.keyboard.set_scale)
        slider, number = size.findChild(QSlider), size.findChild(QLineEdit)

        def follow_window() -> None:   # resized by its corner or edge: the slider shows the new size
            slider.blockSignals(True)
            slider.setValue(self.keyboard.scale_percent())
            slider.blockSignals(False)
            number.setText(f"{slider.value()}%")
        self.sync_size = follow_window
        self.keyboard.geometry_changed.connect(follow_window)
        reset = self._button("Przywróć")
        reset.clicked.connect(lambda: (slider.setValue(100), self.keyboard.set_scale(100)))
        tiles = QWidget()
        grid = QGridLayout(tiles)
        # the design's grid: 4 px below the title, 10 px apart, 16 px of padding; each tile keeps 2 px around
        # its sample for the ring
        grid.setContentsMargins(14, 2, 14, 15)   # 15: the browser's labels are 13.3 px, the block 94.3
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        current = self.settings.get("appearance.theme")
        for i, (name, label) in enumerate(THEMES):
            tile = ThemeTile(name, label)
            tile.setChecked(name == current)
            tile.clicked.connect(lambda _=False, n=name: self.settings.set("appearance.theme", n))
            grid.addWidget(tile, i // 5, i % 5)
        self._theme_tiles = tiles.findChildren(ThemeTile)
        theme_item = self._item("Motyw", "Kolory klawiatury i tego okna")
        theme_item.layout().setContentsMargins(16, 12, 16, 6)
        return self._column(
            self._card(
                self._join(theme_item, tiles),
                self._item("Rozmiar", "Wielkość całej klawiatury; róg okna zmienia ją z zachowaniem proporcji", size),
                self._item("Domyślny rozmiar", "Rozmiar i proporcje jak po instalacji", reset)),
            "Tło",
            self._card(
                self._item("Rozmycie tła", "Efekt Acrylic: to, co pod klawiaturą, jest rozmyte",
                           self._switch("appearance.blur")),
                self._item("Krycie tła", "", self._slider("appearance.opacity", 0.2, 1.0)),
                self._item("Krycie okna, gdy kursor jest poza nim", "Mniejsza wartość odsłania tekst pod klawiaturą",
                           self._slider("appearance.idle_opacity", 0.25, 1.0))),
            "Klawisze",
            self._card(
                self._item("Podgląd tekstu", "Górny pasek pokazuje bieżący fragment zdania (od ostatniego . , ? ! ; :) wpisywany przez klawiaturę, z "
                           "ostatnim słowem w kolorze, do kliknięcia gdzie indziej: widać, czy swipe trafił, gdy "
                           "klawiatura zasłania pole, a klik w tekst pozwala poprawić słowo. Nie w polu hasła.",
                           self._switch("appearance.text_preview")),
                self._item("Wielkość napisów", "", self._slider("appearance.font_scale", 0.7, 1.5)),
                self._item("Odstępy między klawiszami", "", self._slider("appearance.key_gap", 1, 14, percent=False))))

    def _general_page(self) -> QWidget:
        """What concerns the whole program rather than typing: starting it, finding its files."""
        hotkey = HotkeyEdit(str(self.settings.get("hotkey")), self.keyboard.release_hotkey,
                            self.keyboard.register_hotkey)
        works = "Działa w każdym programie. Kliknij i naciśnij nowy skrót."
        hotkey_item = self._item("Skrót pokaż/ukryj", works, hotkey)
        status = hotkey_item.findChild(QLabel, "desc")

        def apply_hotkey(combo: str) -> None:
            self.settings.set("hotkey", combo)
            ok = self.keyboard.register_hotkey()
            status.setText(works if ok else "Skrót zajęty przez inny program albo niepoprawny; kliknij i spróbuj innego")
            status.setProperty("error", not ok)
            status.style().polish(status)

        hotkey.changed.connect(apply_hotkey)

        # not a settings key: the Run entry in the registry is the setting (see autostart.py)
        start = Switch()
        start.setChecked(autostart.enabled())
        start_item = self._item("Uruchamiaj z systemem Windows", "Klawiatura startuje po zalogowaniu", start)
        start_status = start_item.findChild(QLabel, "desc")

        def toggle_start(on: bool) -> None:
            ok = autostart.set_enabled(on)
            start_status.setText("Klawiatura startuje po zalogowaniu" if ok else "Windows nie pozwolił zmienić autostartu")
            start_status.setProperty("error", not ok)
            start_status.style().polish(start_status)
            if not ok:
                start.blockSignals(True)
                start.setChecked(autostart.enabled())
                start.blockSignals(False)

        start.toggled.connect(toggle_start)
        self._autostart = start

        data_dir = self.settings.path.parent
        shown = str(data_dir)
        appdata = os.environ.get("APPDATA", "")
        if appdata and shown.lower().startswith(appdata.lower()):
            shown = "%APPDATA%" + shown[len(appdata):]
        open_data = self._button("Otwórz folder", icon="ui:folder")
        open_data.clicked.connect(lambda: _open_folder(data_dir))
        open_licenses = self._button("Pokaż licencje")
        open_licenses.clicked.connect(lambda: _open_folder(_licenses_dir()))
        open_licenses.setEnabled(_licenses_dir().is_dir())
        support = self._button("Postaw kawę")
        support.clicked.connect(lambda: os.startfile(SUPPORT_URL))   # the default browser
        auto_show = self._item("Pokazuj przy polu tekstowym", "Klawiatura wysuwa się po kliknięciu w pole do pisania; "
                               "sama się nie chowa. Wysuwa się też po X i minimalizacji. "
                               "W trybie nurka wynurza się z ikonki.",
                               self._switch("window.auto_show"))
        minimize = self._item("Przycisk minimalizacji", "Co robi przycisk _ na górnym pasku klawiatury",
                              self._combo("window.minimize", [("taskbar", "Na pasek zadań"),
                                                              ("tray", "Do zasobnika obok zegara")]))
        return self._column(
            self._card(start_item, auto_show, minimize, hotkey_item),
            "Dane",
            self._card(self._item("Folder z danymi", f"{shown}: ustawienia, słownik osobisty, makra i nagrane "
                                  "gesty, zaszyfrowane dla Twojego konta Windows", open_data)),
            "O programie",
            self._card(self._item(f"{APP_NAME} {__version__}", "Klawiatura ekranowa obsługiwana myszką. "
                                  "Działa bez internetu; nic nie jest wysyłane poza komputer. Wolne "
                                  "oprogramowanie na licencji GNU GPL 3.", open_licenses),
                       self._item("Wesprzyj Wodzika", "Dobrowolnie; wszystkie funkcje są za darmo. Otwiera "
                                  "buycoffee.to w przeglądarce.", support)))

    def _typing_page(self) -> QWidget:
        return self._column(
            self._card(
                self._item("Język", "Słownik podpowiedzi i autokorekty", self._combo("typing.language", [
                    ("pl", "Polski"), ("en", "Angielski"), ("pl+en", "Polski i angielski")]))),
            "Tryby",
            self._card(
                self._item("T9", "Przycisk T9 na górnym pasku przełącza na klawiaturę z 9 polami, jak w telefonie",
                           self._switch("typing.t9_available")),
                self._item("Tryb programowania", "Przycisk </> na górnym pasku: słownik języka programowania, rząd "
                           "jego symboli nad literami, bez autokorekty i wielkich liter",
                           self._switch("typing.code_available"))),
            "Programowanie",
            self._card(
                self._when(self._item("Język programowania", "Komentarze i tekst w cudzysłowie dostają podpowiedzi "
                                      "po polsku", self._combo("typing.code_language",
                                                               [(lid, lang.name) for lid, lang in CODE_LANGUAGES.items()])),
                           lambda get: get("typing.code_available"), "typing.code_available"),
                self._block(self._desc(
                    "Klawisz a_b (w miejscu emotek) składa kilka słów w jedną nazwę: get user name → get_user_name. "
                    "Spacja zaczyna kolejny człon, symbol, Enter albo druga spacja kończą nazwę. Przytrzymaj a_b, "
                    "żeby wybrać styl: a_b, aB, Ab, A_B, a-b. Fn pokazuje w panelu polecenia git."))),
            "Swipe",
            self._card(
                self._item("Pisanie przeciągnięciem", "Przeciągnięcie po literach z wciśniętym przyciskiem "
                           "wpisuje całe słowo", self._switch("typing.swipe")),
                self._when(self._item("Ślad ruchu", "Linia za kursorem podczas swipe'a",
                                      self._switch("typing.swipe_trail")),
                           lambda get: get("typing.swipe"), "typing.swipe"),
                self._when(self._item("Podgląd słowa", "Pasek pokazuje słowo już podczas swipe'a. Puszczenie "
                                      "przycisku na słowie w pasku wpisuje właśnie je.",
                                      self._switch("typing.swipe_preview")),
                           lambda get: get("typing.swipe"), "typing.swipe")),
            "Klawisze",
            self._card(
                self._item("Układ pełny", "Jak klawiatura fizyczna: osobny rząd cyfr z Esc i =, "
                           "Backspace nad Enterem na dwa rzędy, Tab nad Caps Lock (dwuklik w Shift też go "
                           "włącza). Shift, przytrzymanie albo prawy "
                           "klik wpisuje znak nad cyfrą (! @ # $ % ^ & * ( )), a przytrzymanie e i o od razu daje "
                           "ę i ó. Wyłączony: układ zwarty, cyfry pod q–p. Tylko QWERTY: nie w T9 ani w trybie "
                           "programowania.",
                           self._switch("typing.number_row")),
                self._when(self._item("Cyfry pod przytrzymaniem", "Przytrzymanie q–p daje cyfry 1–0 (cyfra "
                                      "w lewym rogu klawisza). Wyłączone: cyfry tylko na &123, a przytrzymanie "
                                      "e i o od razu daje ę i ó.",
                                      self._switch("typing.hold_digits")),
                           lambda get: not get("typing.number_row"), "typing.number_row"),
                self._item("Polskie litery na klawiszach", "Ą, ę, ó i reszta w rogach liter. Wyłączone: rogi "
                           "liter są puste, a polskie litery dalej daje przytrzymanie, prawy klik i Alt.",
                           self._switch("appearance.letter_hints")),
                self._item("Znaki z Shiftem w kolorze", "Znak nad cyfrą lub symbolem (! @ _ : …) w kolorze "
                           "akcentu motywu, żeby odróżniał się od reszty.",
                           self._switch("appearance.shift_accent")),
                self._when(self._item("Cyfry w polach liczbowych", "W polu tylko na liczby klawiatura sama "
                                      "przechodzi na &123 (cyfry w górnym rzędzie) i wraca do liter po wyjściu z "
                                      "niego. Działa w polach, które Windows zna jako liczbowe, i w polach nazwanych "
                                      "jak liczba (telefon, PESEL, kod SMS, kod pocztowy, PIN, numer karty, kwota). "
                                      "Niepotrzebne przy rzędzie cyfr.",
                                      self._switch("typing.auto_digits")),
                           lambda get: not get("typing.number_row"), "typing.number_row"),
                self._item("Litery po liczbie", "Na &123 spacja po cyfrze wraca do liter, jak w telefonie: "
                           "„2 kawy” bez przełączania. Nie w polu liczbowym, gdzie spacja dzieli grupy cyfr.",
                           self._switch("typing.letters_after_digits")),
                self._item("Emotki", "Co pokazuje klawisz z buźką po uruchomieniu. Klawisz :-) na emotkach "
                           "przełącza na drugi zestaw, a do końca sesji klawisz pamięta ostatnio użyty.",
                           self._combo("typing.smileys", [("emoji", "Emoji (kolorowe)"),
                                                          ("emoticons", "Emotki tekstowe :-)")])),
                self._item("Backspace kasuje słowa", "Kliknięcie kasuje jeden znak (także zaraz po swipe), "
                           "przytrzymanie kasuje całe słowa po kolei. Wyłączone: przytrzymanie powtarza kasowanie "
                           "znaków, a kliknięcie zaraz po swipe cofa całe słowo.",
                           self._switch("typing.word_backspace"))),
            "Ster",
            self._card(
                self._item("Klawisz Ster", "Gałka za spacją (w T9 w miejscu Alt, Alt idzie w miejsce Win). Przytrzymaj ją i odsuń mysz: "
                           "w polu tekstowym przesuwa kursor (w bok po znakach, dalej po słowach, na końcu na początek "
                           "albo koniec wiersza; w górę i w dół po wierszach i stronach), w arkuszu po komórkach, "
                           "a gdzie indziej przewija okno, w które ostatnio kliknięto. Z Shiftem zaznacza. "
                           "Z autoklikiem wystarczy zatrzymać na niej kursor. Wyłączony: spacja wraca do pełnej "
                           "szerokości.",
                           self._switch("typing.ster")),
                self._when(self._item("Szybkość w tekście", "Jak szybko Ster przesuwa kursor po znakach, "
                                      "słowach, wierszach i stronach. Mniej: wolniej i dokładniej.",
                                      self._slider("typing.ster_text_speed", 0.25, 2.0)),
                           lambda get: get("typing.ster"), "typing.ster"),
                self._when(self._item("Szybkość przewijania", "Jak szybko Ster przewija okno poza polem "
                                      "tekstowym. Mniej: wolniej i dokładniej.",
                                      self._slider("typing.ster_scroll_speed", 0.25, 2.0)),
                           lambda get: get("typing.ster"), "typing.ster")),
            "Zaznaczenie i schowek",
            self._card(
                self._item("Akcje zaznaczenia", "Po zaznaczeniu tekstu w innym programie (przeciągnięciem albo "
                           "podwójnym kliknięciem): Kopiuj, Wytnij, Usuń, a dla jednego słowa dodanie do słownika "
                           "albo zablokowanie. Działa w przeglądarkach, Notatniku i polach Windows; w VS Code "
                           "i Eksploratorze tylko Kopiuj i Wytnij.",
                           self._combo("selection.place", [("bar", "W pasku podpowiedzi"),
                                                           ("bubble", "W dymku przy zaznaczeniu"),
                                                           ("off", "Wyłączone")])),
                self._item("Podgląd schowka", "Przez 30 sekund po skopiowaniu pasek "
                           "pokazuje „Wklej: …” z początkiem tekstu; wkleja sam tekst, bez formatowania. "
                           "Skopiowany obraz daje „Wklej obraz”. "
                           "Tekstu z Chrome i VS Code nie pokazuje (oznaczają go jak hasła), a skopiowane "
                           "w wykluczonym programie pomija.",
                           self._switch("selection.clipboard_preview"))))

    def _no_space_field(self) -> QLineEdit:
        """The characters that take the automatic space away: typed in as they are, letters, digits and
        spaces dropped, each one once."""
        field = self._fixed(Field(str(self.settings.get("prediction.no_space_before"))))
        field.setPlaceholderText("np. /)]}")

        def apply() -> None:
            chars = "".join(dict.fromkeys(ch for ch in field.text() if not ch.isalnum() and not ch.isspace()))
            field.setText(chars)
            if chars != self.settings.get("prediction.no_space_before"):
                self.settings.set("prediction.no_space_before", chars)

        field.editingFinished.connect(apply)
        return field

    def _diver_page(self) -> QWidget:
        def when_on(row: QWidget) -> QWidget:
            return self._when(row, lambda get: get("diver.enabled"), "diver.enabled")

        icon_card = self._card(
            when_on(self._item("Wielkość", "", self._slider("diver.icon_size", 32, 128, percent=False))),
            when_on(self._item("Krycie", "Pod kursorem zawsze pełne", self._slider("diver.icon_opacity", 0.3, 1.0))),
            when_on(self._item("Miejsce", "Przy rogu albo pod klawiaturą idzie za nią, gdy ją przesuwasz. Przeciągnięta "
                               "zostaje na ekranie tam, gdzie ją puścisz. Kursor na tych ustawieniach pokazuje ją "
                               "na chwilę.",
                               self._combo("diver.icon_place", [("right", "Nad prawym rogiem"),
                                                                ("left", "Nad lewym rogiem"),
                                                                ("below", "Pod klawiaturą"),
                                                                ("custom", "Tam, gdzie ją przeciągnę")]))))
        self._icon_card = icon_card
        return self._column(
            self._card(
                self._item("Tryb nurka", "Gdy kursor zjedzie z klawiatury, zanurza się ona w małą ikonkę i odsłania "
                           "tekst pod spodem. Najechanie na ikonkę albo klik w nią wynurza klawiaturę w tym samym "
                           "miejscu, z tym, co było wpisane. Włączysz go też klawiszem z bąbelkami na górnym pasku.",
                           self._switch("diver.enabled"))),
            "Zanurzanie",
            self._card(
                when_on(self._item("Zanurza się po", "Tyle kursor musi być poza klawiaturą, gdy już na niej był; "
                                   "menu ⋯, wciśnięty klawisz albo swipe ją zatrzymują.",
                                   self._slider("diver.delay_ms", 0, 3000, percent=False, unit="ms"))),
                when_on(self._item("Gdy kursor do niej nie dotarł", "Klawiatura pokazana klikiem w pole tekstowe "
                                   "albo skrótem czeka dłużej, aż do niej dojedziesz; nieużyta zanurza się po tym "
                                   "czasie.",
                                   self._slider("diver.unseen_ms", 1000, 8000, percent=False, unit="ms")))),
            "Wynurzanie",
            self._card(
                when_on(self._item("Po najechaniu na ikonkę", "Tyle kursor musi stać na ikonce, pierścień pokazuje, "
                                   "ile zostało; 0 – od razu. Klik w ikonkę i Ctrl+Alt+K wynurzają zawsze od razu, "
                                   "a klik w pole tekstowe, gdy w Ogólne jest włączone „Pokazuj przy polu "
                                   "tekstowym”.",
                                   self._slider("diver.return_ms", 0, 1000, percent=False, unit="ms")))),
            "Ikonka",
            icon_card)

    def _accessibility_page(self) -> QWidget:
        return self._column(
            "Autoklik",
            self._card(
                self._item("Klik po zatrzymaniu kursora", "Klawisz klika się sam, gdy kursor zatrzyma się na nim "
                           "przez ustawiony czas; pasek na dole klawisza pokazuje, ile zostało. Ten sam klawisz "
                           "klika znów po zjechaniu z niego. Backspace, strzałki i Del powtarzają przy dalszym "
                           "postoju, a drugi postój na Shift, Ctrl, Alt lub Win blokuje klawisz. Strzałka kursora "
                           "na górnym pasku świeci, gdy autoklik działa; postój na niej go wstrzymuje i wznawia. "
                           "Zwykłe kliknięcia i swipe "
                           "działają dalej; gesty na spacji są wyłączone.",
                           self._switch("accessibility.autoclick")),
                self._when(self._item("Czas zatrzymania", "Jak długo kursor musi stać na klawiszu",
                                      self._slider("accessibility.dwell_ms", 300, 2000, percent=False, unit="ms")),
                           lambda get: get("accessibility.autoclick"), "accessibility.autoclick"),
                self._when(self._item("Ten sam klawisz bez zjeżdżania", "Dwa razy dłuższy postój klika ponownie "
                                      "literę, cyfrę albo spację: podwójne litery bez ruszania kursorem. Inne "
                                      "klawisze (ustawienia, tryby, Enter, podpowiedzi) klikają raz.",
                                      self._switch("accessibility.dwell_repeat")),
                           lambda get: get("accessibility.autoclick"), "accessibility.autoclick"),
                self._when(self._item("Swipe zatrzymaniem", "Postój na pierwszej literze zaczyna ślad, potem "
                                      "prowadzisz kursor po kolejnych literach bez klikania, a postój na ostatniej "
                                      "wpisuje całe słowo. Krótkie zawahania po drodze nie przerywają śladu. Postój "
                                      "bez ruchu wpisuje samą literę, wyjechanie poza klawiaturę anuluje ślad. "
                                      "Pozostałe klawisze klikają się zatrzymaniem jak zwykle.",
                                      self._switch("accessibility.dwell_swipe")),
                           lambda get: get("accessibility.autoclick") and get("typing.swipe"),
                           "accessibility.autoclick", "typing.swipe"),
                self._when(self._item("Backspace przy dalszym postoju", "Pierwszy postój kasuje jeden znak, "
                                      "kolejne, co pół czasu zatrzymania, znaki albo całe słowa",
                                      self._combo("accessibility.dwell_backspace", [("char", "Kasuje znaki"),
                                                                                    ("word", "Kasuje słowa")])),
                           lambda get: get("accessibility.autoclick"), "accessibility.autoclick")),
            "Przytrzymanie",
            self._card(
                self._item("Czas przytrzymania", "Przytrzymanie albo prawy klik wpisuje drugi znak klawisza "
                           "(a → ą, x → ź). Podwójne kliknięcie Shift, Ctrl, Alt lub Win blokuje klawisz.",
                           self._slider("typing.hold_ms", 150, 1000, percent=False, unit="ms"))),
            self._desc("Większe klawisze i napisy oraz motyw o wysokim kontraście ustawisz w zakładce Wygląd."))

    def _prediction_page(self) -> QWidget:
        return self._column(self._card(
            self._item("Autokorekta po spacji", "Uzupełnia polskie znaki i wielkie litery (pozno → późno), "
                       "także z sensu zdania (wiem, ze → wiem, że)",
                       self._switch("prediction.autocorrect")),
            self._item("Spacja po podpowiedzi", "Po wybraniu słowa z paska albo swipe'ie od razu wstawia spację. "
                       "Wyłączona: następny swipe, liczba i jednoliterowe słowo (z, w, i) po swipe'ie same "
                       "dostają spację przed sobą",
                       self._switch("prediction.auto_space")),
            self._when(self._item("Znaki bez spacji przed sobą", "Wpisane zaraz po słowie ze swipe'a albo z paska "
                                  "zabierają wstawioną spację: test / → test/. Kropka, przecinek, ? ! : ; i tak "
                                  "przyklejają się do słowa i zostawiają spację za sobą. Działa przy spacji po "
                                  "podpowiedzi.", self._no_space_field()),
                       lambda get: get("prediction.auto_space"), "prediction.auto_space"),
            self._item("Wielka litera na początku zdania", "", self._switch("prediction.auto_capitalize")),
            self._item("Dwie spacje to kropka", "Druga spacja zaraz po słowie zamienia się w kropkę ze spacją, "
                       "jak w telefonie. Nie w trybie programowania, terminalu ani polu hasła",
                       self._switch("prediction.double_space_period")),
            self._item("Następne słowo", "Po spacji pasek podpowiada, co zwykle pada dalej",
                       self._switch("prediction.next_word")),
            self._item("Emoji do wpisanego słowa", "serce, kot, brawo: pasek pokazuje pasujące emoji, a kliknięcie "
                       "wstawia je w miejsce słowa", self._switch("prediction.emoji")),
            self._item("Słowa spoza słownika ze swipe'a", "Gdy żadne słowo ze słownika nie pasuje do ruchu, pasek "
                       "pokazuje na końcu litery odczytane z samego ruchu, bez polskich znaków. Nie są wpisywane "
                       "same; wybrane trafiają do słownika. Trafiają mniej więcej co trzeci raz.",
                       self._switch("prediction.spell_swipes"))))

    def _personal_page(self) -> QWidget:
        search, words, model = self._table(["Słowo", "Użycia", "Stan"], {1}, "Szukaj słowa")
        count = self._desc("")
        blocked = QListWidget()
        blocked.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        blocked.setFixedHeight(96)

        def reload() -> None:
            entries = self.personal.entries()
            self._fill(words, model, [(word, uses, "podpowiadane" if uses >= MIN_USES else "czeka na drugie użycie",
                                       word) for word, uses in entries])
            waiting = sum(1 for _, uses in entries if uses < MIN_USES)
            count.setText(f"{len(entries)} słów, w tym {waiting} czeka na drugie użycie. "
                          "Kliknij nagłówek kolumny, żeby posortować.")
            blocked.clear()
            blocked.addItems(sorted(self.personal.blocked))

        self._reload_personal = reload
        new_word = Field()
        new_word.setPlaceholderText("Nowe słowo")

        def add() -> None:
            word = new_word.text().strip()
            if learnable(word):
                self.personal.learn(word, confirmed=True)
                new_word.clear()
                reload()

        def remove() -> None:
            for word in self._selected(words):
                self.personal.forget(word)
            reload()

        def restore() -> None:
            for item in blocked.selectedItems():
                self.personal.unblock(item.text())
            reload()

        add_button, remove_button = self._button("Dodaj", "primary"), self._button("Usuń zaznaczone")
        restore_button = self._button("Przywróć zaznaczone")
        add_button.clicked.connect(add)
        new_word.returnPressed.connect(add)
        remove_button.clicked.connect(remove)
        restore_button.clicked.connect(restore)
        reload()
        return self._column(
            self._desc("Słowo spoza słownika zapisuje się po pierwszym wpisaniu, a podpowiadane jest od drugiego. "
                       "Dodane tutaj działa od razu, także w swipe'ie. W polach haseł i w wykluczonych programach "
                       "nic się nie zapisuje."),
            self._card(self._block(self._row(new_word, add_button), self._row(search, remove_button), words, count,
                                   grow=True), grow=True),
            "Usunięte z podpowiedzi",
            self._card(self._block(self._desc("Słowa usunięte prawym kliknięciem na podpowiedzi."), blocked,
                                   self._row(restore_button, stretch=True))))

    def _privacy_page(self) -> QWidget:
        learn = self._switch("prediction.learn")
        record = self._switch("privacy.record_gestures")
        recorded = QLabel()
        recorded.setObjectName("value")
        forget_gestures = self._button("Usuń nagrane gesty")

        def clear_gestures() -> None:
            self.gestures.clear()
            recorded.setText("0 gestów")

        forget_gestures.clicked.connect(clear_gestures)

        apps = QListWidget()
        apps.setFixedHeight(104)
        new_app = Field()
        new_app.setPlaceholderText("np. keepass.exe")

        def show_apps() -> None:
            apps.clear()
            apps.addItems([str(name) for name in self.settings.get("privacy.excluded_apps")])

        def add_app() -> None:
            name = new_app.text().strip().lower()
            current = list(self.settings.get("privacy.excluded_apps"))
            if name and name not in current:
                self.settings.set("privacy.excluded_apps", current + [name])
            new_app.clear()
            show_apps()

        def remove_app() -> None:
            gone = {item.text() for item in apps.selectedItems()}
            self.settings.set("privacy.excluded_apps",
                              [n for n in self.settings.get("privacy.excluded_apps") if n not in gone])
            show_apps()

        add_app_button, remove_app_button = self._button("Dodaj", "primary"), self._button("Usuń zaznaczony")
        add_app_button.clicked.connect(add_app)
        new_app.returnPressed.connect(add_app)
        remove_app_button.clicked.connect(remove_app)

        summary = self._desc("")
        pair_search, history, pair_model = self._table(
            ["Poprzednie słowo", "Następne słowo", "Ile razy"], {2}, "Szukaj w parach", stretch={0, 1},
            sort=(2, Qt.SortOrder.DescendingOrder))

        def reload() -> None:
            learn.blockSignals(True)   # the pause key on the keyboard may have changed it
            learn.setChecked(bool(self.settings.get("prediction.learn")))
            learn.blockSignals(False)
            learn.update()
            show_apps()
            recorded.setText(f"{self.gestures.count} gestów")
            summary.setText(f"Zapamiętane: {len(self.personal.uses)} słów własnych, {self.personal.pair_count()} "
                            "par słów. Para jest używana w podpowiedziach od drugiego wpisania; zapisywane są tylko "
                            "słowa ze słowników.")
            start = "(początek zdania)"
            self._fill(history, pair_model, [(start if previous == START else previous, word, uses, (previous, word))
                                             for previous, word, uses in self.personal.pair_entries(limit=None)])

        def remove_pairs() -> None:
            for pair in self._selected(history):
                self.personal.forget_pair(*pair)
            reload()

        def confirmed(question: str) -> bool:
            return QMessageBox.question(self, APP_NAME, question) == QMessageBox.StandardButton.Yes

        def clear_history() -> None:
            if confirmed("Usunąć całą historię par słów?"):
                self.personal.clear_pairs()
                reload()

        def clear_all() -> None:
            if confirmed("Usunąć słownik osobisty, całą historię, nawyki ręki, nazwy z trybu kodu i nagrane gesty? "
                         "Tego nie da się cofnąć."):
                self.personal.clear()
                self.gestures.clear()
                self.code_names.clear()
                reload()
                self._reload_personal()

        def export_data() -> None:
            password = self._ask_password(new=True)
            if password is None:
                return
            path, _ = QFileDialog.getSaveFileName(self, f"Eksport danych {APP_NAME}", "wodzik-dane.json", "JSON (*.json)")
            if not path:
                return
            data = {**self.personal.export_data(), "settings": self.settings.export_data(),
                    "code": self.code_names.export_data()}
            try:
                if password:
                    data = self._in_background(lambda: backup.lock(data, password))
                Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(self, APP_NAME, f"Nie udało się zapisać pliku: {exc}")
                return
            if password:
                QMessageBox.information(self, APP_NAME, "Zapisano plik zabezpieczony hasłem. Bez hasła nie da się "
                                        "go odczytać ani wczytać, także w Wodziku.")
            else:
                QMessageBox.information(self, APP_NAME, "Zapisano. Plik nie jest zaszyfrowany: są w nim twoje "
                                        "słowa i historia par słów, więc trzymaj go jak prywatny dokument.")

        def import_data() -> None:
            path, _ = QFileDialog.getOpenFileName(self, f"Import danych {APP_NAME}", "", "JSON (*.json)")
            if not path:
                return
            # nothing is taken over before the user has seen what the file holds
            try:
                if Path(path).stat().st_size > MAX_IMPORT_BYTES:   # an export of everything is a few MB
                    raise ValueError("plik jest za duży jak na dane Wodzika")
                data = json.loads(Path(path).read_text(encoding="utf-8"))
                while backup.is_locked(data):
                    password = self._ask_password(new=False)
                    if password is None:
                        return
                    try:
                        data = self._in_background(lambda: backup.unlock(data, password))
                    except backup.BadPassword:
                        QMessageBox.warning(self, APP_NAME, "Złe hasło albo plik został zmieniony.")
                if not isinstance(data, dict):
                    raise ValueError("to nie jest plik danych Wodzika")
                # a file from an older version holds only the personal dictionary
                settings = data.get("settings") if isinstance(data.get("settings"), dict) else None
                changes = self.settings.import_changes(settings) if settings is not None else []
                personal = PersonalDictionary.clean_import(data)   # what will be taken, not what the file claims
                code = CodeNames.clean_import(data.get("code"))
            except RecursionError:   # nested thousands deep: no export looks like that
                QMessageBox.warning(self, APP_NAME, "Nie udało się wczytać pliku: to nie jest plik danych Wodzika")
                return
            except (OSError, ValueError, AttributeError, TypeError) as exc:
                QMessageBox.warning(self, APP_NAME, f"Nie udało się wczytać pliku: {exc}")
                return
            if not confirmed(import_summary({**personal, "settings": settings, "code": code}, changes,
                                            self.settings.get("privacy.excluded_apps"))):
                return
            try:
                self.personal.import_data(personal)
                self.code_names.import_data(code)
                changed = self.settings.import_data(settings) if changes else []
            except (ValueError, AttributeError, TypeError) as exc:
                QMessageBox.warning(self, APP_NAME, f"Nie udało się wczytać pliku: {exc}")
                return
            reload()
            self._reload_personal()
            if "hotkey" in changed:
                self.keyboard.register_hotkey()
            if "window.w" in changed or "window.h" in changed:
                self.keyboard.apply_stored_size()
            if changed:
                self._rebuild()   # the controls show the imported values
            QMessageBox.information(self, APP_NAME, "Dane wczytane.")

        pair_button, history_button = self._button("Usuń zaznaczone pary"), self._button("Wyczyść historię")
        all_button = self._button("Usuń wszystkie moje dane", "danger")
        export_button, import_button = self._button("Eksportuj do pliku…", "primary"), self._button("Importuj z pliku…")
        for button, slot in ((pair_button, remove_pairs), (history_button, clear_history), (all_button, clear_all),
                             (export_button, export_data), (import_button, import_data)):
            button.clicked.connect(slot)
        self._reload_privacy = reload
        reload()
        return self._column(
            self._card(
                self._item("Ucz się moich słów", "Zapamiętuje nowe słowa i to, co po czym piszesz", learn),
                self._item("Ukryj na zrzutach ekranu", "Klawiatura nie pojawia się na zrzutach, nagraniach ani "
                           "przy udostępnianiu ekranu", self._switch("privacy.hide_from_capture")),
                self._when(self._item("Nagrywaj gesty swipe", "Do strojenia rozpoznawania: ślad gestu, odczytane "
                                      f"słowa, poprzednie słowo. Zaszyfrowane, najwyżej {MAX_GESTURES}; nie w polach "
                                      "haseł i wykluczonych programach. Wstrzymane razem z uczeniem.", record),
                           lambda get: get("prediction.learn") and get("typing.swipe"), "prediction.learn", "typing.swipe"),
                self._block(self._row(recorded, forget_gestures, stretch=True))),
            "Wykluczone programy",
            self._card(self._block(
                self._desc("W tych programach nic nie jest podpowiadane, poprawiane ani zapisywane (nazwa pliku .exe)."),
                apps, self._row(new_app, add_app_button, remove_app_button))),
            "Historia par słów",
            self._card(self._block(summary, self._row(pair_search, pair_button, history_button), history)),
            "Przeniesienie i usuwanie danych",
            self._card(
                self._block(
                    self._desc("Dane leżą obok pliku ustawień, zaszyfrowane dla Twojego konta Windows; nic nie jest "
                               "wysyłane poza komputer. Eksport zapisuje słownik, historię i ustawienia zwykłym "
                               "tekstem w jednym pliku, do przeniesienia na inny komputer; makr w nim nie ma, "
                               "przepisz je ręcznie. Import najpierw pokazuje, co jest w pliku. Po imporcie "
                               "usuń ten plik."),
                    self._row(export_button, import_button, stretch=True)),
                self._item("Usuń wszystkie moje dane", "Słownik osobisty, historia par i nagrane gesty. "
                           "Tego nie da się cofnąć.", all_button)))

    def _shortcuts_page(self) -> QWidget:
        """The shortcut panel: a preview to pick a button in, moves for it, the catalog and own shortcuts."""
        theme = self.keyboard.theme
        preview = KeyGrid(theme)
        preview.text_ratio = 0.46
        if theme.tactile:   # in its tray, as on the keyboard
            preview.inset, preview.in_tray, preview.own_tray = PANEL_TRAY_PAD, True, True
        preview.set_look(theme, float(self.settings.get("appearance.key_gap")),
                         float(self.settings.get("appearance.font_scale")))
        chosen = self._desc("")
        state = {"pos": None}   # (row, column) of the selected button

        def per_row() -> int:
            return group_columns(self.settings.get("shortcut_groups"), self.settings.get("shortcut_group"))

        # the buttons as large as on the keyboard: its panel's height and the width of one of its columns
        panel_now = self.keyboard.shortcuts
        shown_columns = getattr(self.keyboard, "_columns", 3) or 3
        if panel_now.isVisible() and panel_now.width() > 40 and panel_now.height() > 80:
            column_w, panel_h = panel_now.width() / shown_columns, panel_now.height()
        else:   # the panel is hidden: the size of the default keyboard's
            column_w, panel_h = PREVIEW_COLUMN, PREVIEW_HEIGHT

        def size_preview() -> None:   # as wide as that group's panel on the keyboard
            preview.setFixedSize(round(column_w * per_row()), round(panel_h))

        size_preview()

        def panel() -> list:
            return self.settings.get("shortcuts") or []

        def show(pos) -> None:
            config = panel()
            if pos is not None and not (pos[0] < len(config) and pos[1] < len(config[pos[0]])):
                pos = None
            state["pos"] = pos
            preview.set_rows(shortcut_rows(config))
            preview.set_states({f"s:{pos[0]}:{pos[1]}": "on"} if pos else {})
            if pos:
                item = config[pos[0]][pos[1]]
                text, keys = str(item.get("text") or item.get("keys")), combo_label(str(item.get("keys", "")))
                chosen.setText(f"Wybrany: {text}" + ("" if keys.lower() in text.lower() else f" ({keys})"))
            else:
                chosen.setText("Kliknij przycisk w podglądzie, żeby go przesunąć albo usunąć.")
            for button in (left, right, up, down, delete):
                button.setEnabled(pos is not None)
            here.setEnabled(can_add(config, pos, new_row=False, per_row=per_row()))
            below.setEnabled(can_add(config, pos, new_row=True, per_row=per_row()))

        def change(result) -> None:
            """A new panel for the active group: stored in the group and shown on the keyboard."""
            config, pos = result
            groups, active = self.settings.get("shortcut_groups"), self.settings.get("shortcut_group")
            self.settings.set("shortcut_groups", with_rows(groups, active, config))
            self.settings.set("shortcuts", config)   # a new list: an in-place change would not be noticed
            show(pos)

        # --- groups: named panels, the chosen one is on the keyboard ---
        which = CapCombo()
        which.setObjectName("groups")
        which.setCursor(Qt.CursorShape.PointingHandCursor)
        which.setMinimumWidth(200)

        def names() -> list[str]:
            return [g["name"] for g in self.settings.get("shortcut_groups")]

        def fill_groups() -> None:
            which.blockSignals(True)
            which.clear()
            which.addItems(names())
            which.setCurrentText(self.settings.get("shortcut_group"))
            which.blockSignals(False)
            drop.setEnabled(len(names()) > 1)

        def activate(name: str) -> None:
            self.settings.set("shortcut_group", name)
            self.settings.set("shortcuts", group_rows(self.settings.get("shortcut_groups"), name))
            fill_groups()
            columns.blockSignals(True)
            columns.setCurrentText(str(per_row()))   # each group has its own width
            columns.blockSignals(False)
            size_preview()
            show(None)

        def ask_name(title: str, start: str = "") -> str | None:
            name = (self._ask_text(title, "Nazwa grupy:", start) or "").strip()
            if not name:
                return None
            if name in names() and name != start:
                QMessageBox.information(self, APP_NAME, f"Grupa „{name}” już jest.")
                return None
            return name

        def new_group(copy_rows: bool) -> None:
            active = self.settings.get("shortcut_group")
            name = ask_name("Nowa grupa", f"{active} – kopia" if copy_rows else "")
            if name:
                groups = self.settings.get("shortcut_groups")
                rows = group_rows(groups, active) if copy_rows else []
                group = {"name": name, "rows": rows}
                if copy_rows:
                    group["columns"] = group_columns(groups, active)
                self.settings.set("shortcut_groups", groups + [group])
                activate(name)

        def rename_group() -> None:
            active = self.settings.get("shortcut_group")
            name = ask_name("Zmień nazwę grupy", active)
            if name and name != active:
                self.settings.set("shortcut_groups", [{**g, "name": name if g["name"] == active else g["name"]}
                                                      for g in self.settings.get("shortcut_groups")])
                self.settings.set("shortcut_group", name)
                fill_groups()

        def drop_group() -> None:
            active = self.settings.get("shortcut_group")
            if len(names()) > 1 and QMessageBox.question(self, APP_NAME, f"Usunąć grupę „{active}” z jej przyciskami?") \
                    == QMessageBox.StandardButton.Yes:
                rest = [g for g in self.settings.get("shortcut_groups") if g["name"] != active]
                self.settings.set("shortcut_groups", rest)
                activate(rest[0]["name"])

        which.currentTextChanged.connect(lambda name: name and activate(name))
        new, twin, rename, drop = (self._button(t) for t in ("Nowa…", "Duplikuj…", "Zmień nazwę…", "Usuń grupę"))
        new.clicked.connect(lambda: new_group(False))
        twin.clicked.connect(lambda: new_group(True))
        rename.clicked.connect(rename_group)
        drop.clicked.connect(drop_group)
        new.setToolTip("Pusta grupa: przyciski dodasz z katalogu")
        twin.setToolTip("Nowa grupa z przyciskami obecnej")

        def pick(key, _right) -> None:
            if key.id.startswith("s:"):
                _, r, c = key.id.split(":")
                show((int(r), int(c)))

        preview.activated.connect(pick)
        left, right, up, down = (self._button(t) for t in ("←", "→", "↑", "↓"))
        for button, way, tip in ((left, "left", "W lewo"), (right, "right", "W prawo"),
                                 (up, "up", "Do rzędu wyżej"), (down, "down", "Do rzędu niżej")):
            button.setFixedWidth(44)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, way=way: change(move(panel(), state["pos"], way, per_row())))
        delete = self._button("Usuń", "danger")
        delete.clicked.connect(lambda: change(remove(panel(), state["pos"])))

        def catalog_menu(new_row: bool) -> QMenu:
            menu = QMenu(self)
            color = Colors(self.keyboard.theme).text
            for group, items in CATALOG:
                sub = menu.addMenu(group)
                for item in items:
                    action = sub.addAction(_shortcut_icon(item, color),
                                           f"{item['text']}  ({combo_label(item['keys'])})")
                    action.triggered.connect(lambda _=False, item=item: change(add(panel(), state["pos"], item, new_row)))
            menu.addSeparator()
            menu.addAction("Własny skrót…").triggered.connect(lambda: own(new_row))
            return menu

        def own(new_row: bool) -> None:
            item = self._ask_shortcut()
            if item:
                change(add(panel(), state["pos"], item, new_row))

        here = self._button("Dodaj w tym rzędzie", "primary")
        below = self._button("Dodaj w nowym rzędzie")
        here.clicked.connect(lambda: catalog_menu(False).exec(here.mapToGlobal(here.rect().bottomLeft())))
        below.clicked.connect(lambda: catalog_menu(True).exec(below.mapToGlobal(below.rect().bottomLeft())))
        restore = self._button("Przywróć domyślne")

        def restore_defaults() -> None:
            if QMessageBox.question(self, APP_NAME, "Przywrócić w tej grupie domyślny układ przycisków? Obecny zniknie.") \
                    != QMessageBox.StandardButton.Yes:
                return
            rows = reflow(copy.deepcopy(SHORTCUTS), per_row())
            if rows is None:
                QMessageBox.information(self, APP_NAME, f"Domyślny układ nie mieści się w {MAX_ROWS} rzędach po "
                                        f"{per_row()} {_buttons(per_row())}. Ustaw szerszy panel i spróbuj jeszcze raz.")
                return
            change((rows, None))

        restore.clicked.connect(restore_defaults)

        # --- width: buttons in a row, which also sets how wide the panel and the keyboard are ---
        columns = CapCombo()
        columns.setObjectName("columns")
        columns.setCursor(Qt.CursorShape.PointingHandCursor)
        columns.addItems([str(n) for n in range(1, MAX_PER_ROW + 1)])
        columns.setCurrentText(str(per_row()))

        def set_columns(text: str) -> None:
            """The width of the group being edited; only its rows are split, the other groups keep theirs."""
            n = int(text)
            if n == per_row():
                return
            groups, active = self.settings.get("shortcut_groups"), self.settings.get("shortcut_group")
            rows = reflow(group_rows(groups, active), n)
            if rows is None:   # the user decides which buttons go: nothing is dropped here
                QMessageBox.information(
                    self, APP_NAME, f"Grupa „{active}” nie zmieści się w {MAX_ROWS} rzędach po {n} "
                                    f"{_buttons(n)}. Usuń z niej część przycisków i spróbuj jeszcze raz.")
                columns.blockSignals(True)
                columns.setCurrentText(str(per_row()))
                columns.blockSignals(False)
                return
            self.settings.set("shortcut_groups", with_rows(groups, active, rows, columns=n))
            self.settings.set("shortcuts", rows)
            size_preview()
            show(None)

        columns.currentTextChanged.connect(set_columns)
        controls = QWidget()
        box = QVBoxLayout(controls)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        box.addWidget(chosen)
        box.addWidget(self._row(left, right, up, down, delete, stretch=True))
        box.addSpacing(8)
        box.addWidget(self._row(here, stretch=True))
        box.addWidget(self._row(below, stretch=True))
        box.addStretch(1)
        box.addWidget(self._row(restore, stretch=True))
        editor = QWidget()
        line = QHBoxLayout(editor)
        line.setContentsMargins(16, 16, 16, 16)
        line.setSpacing(20)
        line.addWidget(preview, 0, Qt.AlignmentFlag.AlignTop)
        line.addWidget(controls, 1)
        fill_groups()
        show(None)
        return self._column(
            self._desc(f"Przyciski panelu po prawej stronie klawiatury. Każdy rząd wypełnia szerokość panelu; "
                       f"najwyżej {MAX_ROWS} rzędów. Zmiany widać od razu."),
            self._card(self._item("Grupa na klawiaturze", "Każda grupa ma własny układ przycisków; "
                                  "klawiatura pokazuje wybraną, a edytor poniżej zmienia ją", self._fixed(which)),
                       self._block(self._row(new, twin, rename, drop, stretch=True)),
                       self._item("Przycisków w rzędzie", "W tej grupie. Węższy panel to węższa klawiatura; "
                                  "dłuższe rzędy przechodzą do następnych", self._fixed(columns))),
            self._card(editor))

    def _small_dialog(self, title: str) -> QDialog:
        """A window over the settings that blocks only them: the keyboard, a window of this program too,
        stays usable for typing into it. Its controls take the settings' colours (_colors_of)."""
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        return dialog

    def _ask_text(self, title: str, label: str, start: str = "") -> str | None:
        """One line of text, None if cancelled. Not QInputDialog.getText: that blocks the keyboard too."""
        ask = QInputDialog(self)
        ask.setWindowTitle(title)
        ask.setLabelText(label)
        ask.setTextValue(start)
        ask.setWindowModality(Qt.WindowModality.WindowModal)
        return ask.textValue() if ask.exec() == QDialog.DialogCode.Accepted else None

    def _ask_password(self, new: bool) -> str | None:
        """The password of an export file. new: for a file being written, typed twice, with the choice to
        save it without one (returns ""). None: cancelled. Nothing is learned or suggested meanwhile."""
        dialog = self._small_dialog("Hasło do pliku" if new else "Plik zabezpieczony hasłem")
        first, second = Field(), Field()
        for field in (first, second):
            field.setEchoMode(QLineEdit.EchoMode.Password)
        problem = DescLabel()
        ok = self._button("Zapisz z hasłem" if new else "Wczytaj", "primary")
        plain, cancel = self._button("Bez hasła"), self._button("Anuluj")
        chosen: list[str] = []

        def update() -> None:
            issue = password_problem(first.text(), second.text()) if new else ("" if first.text() else " ")
            problem.setText(issue.strip())
            ok.setEnabled(not issue)

        def accept(password: str) -> None:
            chosen.append(password)
            dialog.accept()

        for field in (first, second):
            field.textChanged.connect(update)
        ok.clicked.connect(lambda: accept(first.text()))
        plain.clicked.connect(lambda: accept(""))
        cancel.clicked.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        if new:
            layout.addWidget(self._desc("Plik z hasłem można wczytać tylko po jego podaniu. Hasła nie da się "
                                        "odzyskać, ale dane zostają też tutaj, na tym komputerze."))
            layout.addWidget(QLabel(f"Hasło (co najmniej {backup.MIN_PASSWORD} znaków)"))
            layout.addWidget(first)
            layout.addWidget(QLabel("Powtórz hasło"))
            layout.addWidget(second)
            layout.addWidget(problem)
            layout.addWidget(self._row(ok, plain, cancel, stretch=True))
        else:
            layout.addWidget(QLabel("Hasło podane przy eksporcie"))
            layout.addWidget(first)
            layout.addWidget(self._row(ok, cancel, stretch=True))
        update()
        first.setFocus()
        self.secret_typing.emit(True)
        try:
            dialog.exec()
        finally:
            self.secret_typing.emit(False)
        return chosen[0] if chosen else None

    def _in_background(self, work: Callable[[], object]):
        """The result of `work` (the slow key derivation of an export password), run on another thread
        while this dialog waits disabled; its exception is raised here."""
        outcome: dict[str, object] = {}
        loop = QEventLoop()

        def run() -> None:
            try:
                outcome["value"] = work()
            except Exception as exc:   # raised again on the UI thread
                outcome["error"] = exc
            QMetaObject.invokeMethod(loop, "quit", Qt.ConnectionType.QueuedConnection)

        self.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            threading.Thread(target=run, name="wodzik-backup", daemon=True).start()
            loop.exec()
        finally:
            QApplication.restoreOverrideCursor()
            self.setEnabled(True)
        if "error" in outcome:
            raise outcome["error"]
        return outcome["value"]

    def _ask_shortcut(self) -> dict | None:
        """A custom shortcut: a description, modifiers and one key, all picked from lists."""
        dialog = self._small_dialog("Własny skrót")
        name = Field()
        name.setPlaceholderText("Opis, np. Nowy folder")
        mods = {m: QCheckBox(label) for m, label in (("ctrl", "Ctrl"), ("shift", "Shift"), ("alt", "Alt"),
                                                      ("win", "Win"))}
        key = CapCombo()
        key.setMaxVisibleItems(12)
        for value, label in SHORTCUT_KEYS:
            key.addItem(label, value)
        result = DescLabel()
        ok, cancel = self._button("Dodaj", "primary"), self._button("Anuluj")

        def combo() -> str:
            return "+".join([m for m, box in mods.items() if box.isChecked()] + [key.currentData()])

        def update() -> None:
            result.setText(f"Skrót: {combo_label(combo())}")

        for box in mods.values():
            box.toggled.connect(update)
        key.currentIndexChanged.connect(update)
        update()
        ok.clicked.connect(dialog.accept)
        cancel.clicked.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(QLabel("Opis (pokazywany w dymku; bez ikony też na przycisku)"))
        layout.addWidget(name)
        layout.addWidget(QLabel("Klawisze"))
        layout.addWidget(self._row(*mods.values(), key, stretch=True))
        layout.addWidget(result)
        layout.addWidget(self._row(ok, cancel, stretch=True))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        keys = combo()
        return {"text": name.text().strip() or combo_label(keys), "keys": keys}

    def _macros_page(self) -> QWidget:
        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Skrót", "Nazwa", "Tekst makra", ""])
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setHighlightSections(False)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(40)
        table.setShowGrid(False)
        table.setColumnWidth(0, 110)
        table.setColumnWidth(1, 140)
        table.setColumnWidth(3, 160)
        table.setMinimumHeight(220)
        table.setProperty("grow", True)

        # which set the table edits: the text mode's macros or the code mode's own
        section = ["code_macros" if self.settings.get("typing.profile") == "code" else "macros"]

        def keys_in_use() -> list[str]:
            return [table.cellWidget(row, 0).currentData() for row in range(table.rowCount())]

        def store() -> None:
            macros = {}
            for row, key in enumerate(keys_in_use()):
                name, macro = (table.item(row, c).text() if table.item(row, c) else "" for c in (1, 2))
                if macro:  # the same shortcut twice: the upper row wins
                    macros.setdefault(key, {"name": name.strip(), "text": macro})
            self.settings.set(section[0], macros)

        def rows() -> list[tuple[str, str, str]]:
            """(key, name, text) of every row as shown, empty ones too."""
            return [(key, *(table.item(row, c).text() if table.item(row, c) else "" for c in (1, 2)))
                    for row, key in enumerate(keys_in_use())]

        def add_row(key: str, name: str = "", macro: str = "") -> None:
            row = table.rowCount()
            table.insertRow(row)
            combo = CapCombo()  # the shortcut is picked, never typed: it is always Fn + one key
            combo.setMaxVisibleItems(12)   # 41 keys would fill the screen; the rest scrolls
            for ch in MACRO_KEYS + (key if key not in MACRO_KEYS else ""):
                combo.addItem(f"Fn + {ch}", ch)
            combo.setCurrentIndex(combo.findData(key))
            combo.currentIndexChanged.connect(lambda _: store())
            buttons = QWidget()
            line = QHBoxLayout(buttons)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(4)
            up, down, delete = self._button("↑"), self._button("↓"), self._button("Usuń")
            up.setToolTip("Wyżej: wcześniej w panelu makr")
            down.setToolTip("Niżej: dalej w panelu makr")
            for small in (up, down):
                small.setFixedWidth(34)

            def here() -> int:
                """This row now: rows above may have been removed or moved since it was made."""
                return next(r for r in range(table.rowCount()) if table.cellWidget(r, 3) is buttons)

            def remove() -> None:
                table.removeRow(here())
                store()

            def move(step: int) -> None:
                order, row = rows(), here()
                if 0 <= row + step < len(order):
                    order[row], order[row + step] = order[row + step], order[row]
                    fill(order)
                    store()

            delete.clicked.connect(remove)
            up.clicked.connect(lambda: move(-1))
            down.clicked.connect(lambda: move(1))
            for button in (up, down, delete):
                line.addWidget(button)
            table.setCellWidget(row, 0, combo)
            table.setItem(row, 1, QTableWidgetItem(name))
            table.setItem(row, 2, QTableWidgetItem(macro))
            table.setCellWidget(row, 3, buttons)

        def fill(order) -> None:
            table.blockSignals(True)   # filling the table is not an edit to store
            table.setRowCount(0)
            for key, name, macro in order:
                add_row(key, name, macro)
            table.blockSignals(False)

        def load() -> None:
            fill([(key, name, macro) for key, (name, macro) in entries(self.settings.get(section[0])).items()])

        load()
        table.itemChanged.connect(lambda _: store())
        which = CapCombo()
        which.setCursor(Qt.CursorShape.PointingHandCursor)
        which.addItem("Tekst", "macros")
        which.addItem("Programowanie", "code_macros")
        which.setCurrentIndex(which.findData(section[0]))

        def switch_set() -> None:
            section[0] = which.currentData()
            load()

        which.currentIndexChanged.connect(lambda _: switch_set())

        def add() -> None:
            used = keys_in_use()
            add_row(next((ch for ch in MACRO_KEYS if ch not in used), MACRO_KEYS[0]))
            table.editItem(table.item(table.rowCount() - 1, 1))

        add_button = self._button("Dodaj makro", "primary")
        add_button.clicked.connect(add)
        syntax = QLabel("{enter}  {tab}  {shift+tab}  {esc}  {back}  {del}\n"
                        "{ctrl+a}  {left}  {home}  {f5}\n"
                        "{tab 3}      powtarza klawisz trzy razy\n"
                        "{pause 300}  czeka 300 ms\n"
                        "{{  }}       zwykłe klamry\n\n"
                        "Przykład:\n"
                        "Dzień dobry,{enter}{enter}Z poważaniem{enter}Jan Kowalski")
        syntax.setWordWrap(True)
        syntax.setObjectName("code")
        syntax.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return self._column(
            self._desc("Kliknij Fn na klawiaturze, a potem wybrany klawisz – wpisze się tekst makra. Po kliknięciu "
                       "Fn panel po prawej pokazuje listę makr z nazwami; można je też kliknąć tam."),
            self._card(self._item("Zestaw makr", "Tryb programowania ma pod Fn własne makra",
                                  self._fixed(which))),
            self._card(self._block(table, self._row(add_button, stretch=True), grow=True), grow=True),
            "Klawisze w tekście makra",
            self._card(self._block(syntax)))

    # --- look -----------------------------------------------------------------

    def _on_setting(self, key: str) -> None:
        for row, test, keys in self._dependent:
            if key in keys:
                row.setEnabled(bool(test(self.settings.get)))
        for keys, follow in self._followers:
            if key in keys:
                follow()
        if key == "appearance.theme":
            current = self.settings.get("appearance.theme")
            for tile in self._theme_tiles:
                tile.setChecked(tile.name == current)
            self._restyle()   # the keyboard has applied the new theme already: it subscribed first

    def _restyle(self) -> None:
        c = Colors(self.keyboard.theme)
        self.colors = c
        palette = QPalette()
        for role, color in ((QPalette.ColorRole.Window, c.bg), (QPalette.ColorRole.WindowText, c.text),
                            (QPalette.ColorRole.Base, c.field), (QPalette.ColorRole.AlternateBase, c.card),
                            (QPalette.ColorRole.Text, c.text), (QPalette.ColorRole.Button, c.field),
                            (QPalette.ColorRole.ButtonText, c.text), (QPalette.ColorRole.Highlight, c.accent),
                            (QPalette.ColorRole.HighlightedText, c.on_accent), (QPalette.ColorRole.PlaceholderText, c.dim),
                            (QPalette.ColorRole.ToolTipBase, c.card), (QPalette.ColorRole.ToolTipText, c.text)):
            palette.setColor(role, color)
        palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, c.dim)
        palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, c.dim)
        self.setPalette(palette)
        self.setStyleSheet(_style_sheet(c))
        self.colors = c
        for widget in self.findChildren(QWidget):   # the painted controls read self.colors
            widget.update()
        if self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            winapi.set_title_bar(int(self.winId()), c.dark, c.bg.getRgb()[:3], c.text.getRgb()[:3])

    def showEvent(self, event) -> None:
        self._reload_personal()  # words learned while the window was closed
        self._reload_privacy()
        self._autostart.blockSignals(True)   # the installer may have changed it
        self._autostart.setChecked(autostart.enabled())
        self._autostart.blockSignals(False)
        super().showEvent(event)
        winapi.set_title_bar(int(self.winId()), self.keyboard.theme.dark, self.keyboard.theme.tint,
                             QColor(self.keyboard.theme.text).getRgb()[:3])
        QApplication.instance().installEventFilter(self)   # the tooltips, only while the window is open

    def hideEvent(self, event) -> None:
        QApplication.instance().removeEventFilter(self)
        hide_tip()
        super().hideEvent(event)

    def eventFilter(self, obj, event) -> bool:
        """Tooltips of this window's controls in Wodzik's card (ui/tip.py) instead of the system's."""
        kind = event.type()
        if kind == QEvent.Type.ToolTip:
            if isinstance(obj, QWidget) and obj.toolTip() and obj.window() is self:
                c = self.colors
                show_tip(self.keyboard.theme, obj.toolTip(), QRect(obj.mapToGlobal(QPoint(0, 0)), obj.size()),
                         colors=(c.card, c.border, c.text))
                return True
        elif kind in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel, QEvent.Type.KeyPress):
            hide_tip()
        elif kind == QEvent.Type.Enter and obj is self._icon_card:
            self.icon_preview.emit()
        return False


MAX_LISTED_BUTTONS = 30   # panel buttons spelled out before an import
MAX_IMPORT_BYTES = 50 * 1024 * 1024   # an import file larger than this is refused unread


def password_problem(password: str, repeated: str) -> str:
    """Why a new export password cannot be used yet; "" if it can."""
    if len(password) < backup.MIN_PASSWORD:
        return f"Hasło jest za krótkie: ma {len(password)} z {backup.MIN_PASSWORD} znaków."
    if password != repeated:
        return "Hasła się różnią."
    return ""


def import_summary(data: dict, changes: list[tuple[str, object]], excluded: list[str]) -> str:
    """What an import file would bring, for the question asked before anything is taken over. The panel
    buttons are spelled out with what they really send, so a button called "Zapisz" that sends Alt+F4
    shows up as such. excluded: the programs excluded now."""
    def count(value) -> int:
        return len(value) if isinstance(value, (dict, list)) else 0

    pairs = data.get("pairs")
    pair_count = sum(count(after) for after in pairs.values()) if isinstance(pairs, dict) else 0
    lines = ["Plik zawiera:",
             f"• słownik osobisty: {count(data.get('words'))} słów, {pair_count} par słów, "
             f"{count(data.get('blocked'))} zablokowanych podpowiedzi (dopisywane do obecnych, nic nie jest usuwane)"]
    code = data.get("code") if isinstance(data.get("code"), dict) else {}
    named = [f"{CODE_LANGUAGES[lang].name}: {count(names.get('words'))}" for lang, names in code.items()
             if lang in CODE_LANGUAGES and isinstance(names, dict)]
    if named:
        lines.append("• nazwy z trybu kodu: " + ", ".join(named) + " (dopisywane do obecnych)")
    changed = dict(changes)
    apps = changed.pop("privacy.excluded_apps", None)
    if apps:
        lines.append("• programy do wykluczenia: " + ", ".join(a for a in apps if a not in excluded))
    rows = []
    groups = changed.pop("shortcut_groups", None)
    for group in groups or []:
        rows += group.get("rows", [])
    if "shortcuts" in changed:
        rows = rows or changed["shortcuts"]
        changed.pop("shortcuts")
    changed.pop("shortcut_group", None)
    buttons = [f"{b.get('text') or b.get('icon') or '?'} → {combo_label(b['keys'])}" for row in rows for b in row]
    if buttons:
        more = len(buttons) - MAX_LISTED_BUTTONS
        lines.append("• panel skrótów: " + ", ".join(buttons[:MAX_LISTED_BUTTONS]) + (f" i {more} innych" if more > 0 else ""))
    if changed:
        lines.append(f"• inne ustawienia do zmiany: {len(changed)} (wygląd, pisanie, podpowiedzi, okno)")
    settings = data.get("settings")
    if isinstance(settings, dict) and any(settings.get(section) for section in ("macros", "code_macros")):
        lines.append("• makra: nie są wczytywane, bo makro może wysłać dowolne klawisze; przepisz je ręcznie "
                     "(Ustawienia → Makra)")
    lines.append("\nWczytać?")
    return "\n".join(lines)


def _licenses_dir() -> Path:
    """licenses/ next to Wodzik.exe in the installed program, in the project folder when run from source."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "licenses"
    return Path(__file__).resolve().parent.parent.parent / "licenses"


def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os.startfile(path)   # Explorer; a local folder, nothing leaves the computer


PREVIEW_COLUMN, PREVIEW_HEIGHT = 230 / 3, 290   # the preview's column and height when the panel is hidden, px


def _buttons(n: int) -> str:
    """'po 1 przycisku', 'po 3 przyciski'."""
    return "przycisku" if n == 1 else "przyciski"


def _shortcut_icon(item: dict, color: QColor) -> QIcon:
    """The icon of a catalog shortcut for a menu: as the panel draws it (panel_icon) or its Segoe glyph, in
    the text colour."""
    name = str(item.get("icon", ""))
    path = icon_file(panel_icon(name))
    if path:
        pix = QPixmap(48, 48)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(QByteArray(path.read_bytes().replace(b"currentColor", color.name().encode()))).render(
            p, QRectF(6, 6, 36, 36))
        p.end()
        return QIcon(pix)
    try:
        return _glyph_icon(chr(int(name, 16)), color)
    except (ValueError, OverflowError):
        return QIcon()


def _glyph_icon(glyph: str, color: QColor) -> QIcon:
    """A Segoe Fluent Icons glyph as an icon, sharp on high-DPI screens."""
    pix = QPixmap(48, 48)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    font = QFont(ICON_FONT)
    font.setPixelSize(36)
    p.setFont(font)
    p.setPen(color)
    p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
    p.end()
    return QIcon(pix)


def _style_sheet(c: Colors) -> str:
    def h(color: QColor) -> str:
        return color.name()

    selection = _over(c.field.getRgb()[:3], _with_alpha(c.accent, 0.28))
    return f"""
    QDialog {{ background: {h(c.bg)}; }}
    QWidget {{ font-family: "{TEXT_FONT}", "Segoe UI"; font-size: 12px; color: {h(c.text)}; }}
    QScrollArea, #pageBody, QStackedWidget {{ background: {h(c.bg)}; border: none; }}
    QLabel {{ background: transparent; }}
    #brand {{ font-size: 14px; font-weight: 700; }}
    #path {{ color: {h(c.dim)}; font-size: 11px; }}
    #pageTitle {{ font-family: "{TEXT_FONT}", "Segoe UI"; font-size: 25px; font-weight: 700; }}
    #section {{ font-size: 11px; font-weight: 600; color: {h(c.dim)}; }}
    #itemTitle {{ font-size: 13px; font-weight: 600; }}   /* the design: 500; 600 reads as heavy as the browser draws 500 */
    #desc {{ color: {h(c.dim)}; font-size: 11px; }}
    #itemTitle:disabled, #desc:disabled {{ color: {h(c.dim)}; }}
    #desc[error="true"] {{ color: {h(c.danger)}; }}
    #value {{ color: {h(c.dim)}; }}
    #code {{ font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px; color: {h(c.text)}; }}
    #card > QWidget {{ background: transparent; }}
    #card > QFrame#sep {{ background: {h(c.sep)}; }}
    #sep {{ background: {h(c.sep)}; border: none; }}

    QListWidget#nav {{ background: transparent; border: none; outline: none; padding: 0; }}
    QListWidget#nav::item {{ background: transparent; border: none; }}

    /* buttons and lists of choices are keys: a face on a 3 px edge, a light line along the top; pressed,
       the face slides down onto the edge */
    /* buttons, lists of choices and text fields paint themselves (CapButton, CapCombo, Field) */
    QComboBox {{ combobox-popup: 0; selection-background-color: {h(c.accent)}; selection-color: {h(c.on_accent)}; }}
    QComboBox QAbstractItemView {{ background: {h(c.card)}; border: 1px solid {h(c.sep)}; outline: none;
                                   selection-background-color: {h(c.on_fill)}; selection-color: {h(c.accent)};
                                   padding: 4px; }}
    QLineEdit {{ background: transparent; border: none; padding: 0 10px; min-height: 30px;
                 selection-background-color: {h(c.accent)}; selection-color: {h(c.on_accent)}; }}
    QTableWidget QLineEdit {{ padding: 0 6px; min-height: 20px; }}
    QLineEdit#number {{ padding: 0 6px 0 10px; }}   /* Qt keeps 2-3 px of its own inside the field */
    QLineEdit:disabled {{ color: {h(c.dim)}; }}

    QListWidget, QTableWidget, QTableView {{ background: {h(c.tray)}; border: 1px solid {h(c.tray)}; border-radius: 8px;
                                 outline: none; padding: 2px; }}
    QListWidget::item {{ padding: 5px 8px; border-radius: 4px; }}
    QListWidget::item:hover, QTableWidget::item:hover, QTableView::item:hover {{ background: {h(c.hover)}; }}
    QListWidget::item:selected, QTableWidget::item:selected, QTableView::item:selected {{
        background: {h(selection)}; color: {h(c.text)}; }}
    QTableWidget::item, QTableView::item {{ padding: 4px 6px; }}
    QHeaderView::section {{ background: {h(c.card)}; color: {h(c.dim)}; border: none;
                            border-bottom: 1px solid {h(c.border)}; padding: 6px 8px; font-weight: 600; }}
    QTableCornerButton::section {{ background: {h(c.card)}; border: none; }}

    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {h(c.dim)}; border-radius: 3px; min-height: 30px; margin: 0 2px; }}
    QScrollBar::handle:vertical:hover {{ margin: 0; border-radius: 4px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {h(c.dim)}; border-radius: 3px; min-width: 30px; margin: 2px 0; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none;
        border: none; width: 0; height: 0; }}

    QMessageBox {{ background: {h(c.bg)}; }}
    QToolTip {{ background: {h(c.card)}; color: {h(c.text)}; border: 1px solid {h(c.border)}; padding: 4px 8px; }}
    """
