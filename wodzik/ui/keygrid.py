"""A grid of keys painted by one widget; used for the letters, suggestions and shortcuts."""
import math
import re
import time
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPainterPathStroker, QPen, QPixmap, QPolygonF, QRegion, QTransform)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from ..engine.swipe import thin
from .paint import EASE, EASE_OUT, Tweens, blend, inset_shadow, paint_cap, paint_recess, paint_toggle
from .theme import DESIGN, ICON_FONT, Theme, mix, text_font
from .tip import hide_tip, show_tip

REPEAT_DELAY_MS = 450
REPEAT_INTERVAL_MS = 70
HOLD_REPEAT_MS = 300   # a key with a hold value (Backspace deleting words) repeats it this often while held
HOLD_STEADY = 4        # ... so many times at this pace, slow enough to let go in time
HOLD_FASTER = 0.87     # ... then each wait is this part of the one before
HOLD_FASTEST_MS = 130  # ... and never shorter than this
TIP_DELAY_MS = 550
ICON_DIR = Path(__file__).resolve().parent / "icons"   # Lucide SVG files, see icons/LICENSE.txt
PANEL_ICON_DIR = ICON_DIR / "panel"   # Phosphor Bold: the shortcut panel and the bar's arrows, see panel/LICENSE.txt
PANEL = "panel:"                      # the prefix of an icon name drawn from PANEL_ICON_DIR
_ICONS: dict[tuple, QPixmap] = {}   # rendered icons by (name, pixels, colour)
_ICON_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_GLYPH_CODE = re.compile(r"[0-9A-F]{4}")   # a Segoe Fluent Icons code, as the panel's catalog stores


def hold_wait(count: int) -> int:
    """Milliseconds from the hold value sent for the `count`-th time to the next one: steady at first, then faster."""
    return max(HOLD_FASTEST_MS, round(HOLD_REPEAT_MS * HOLD_FASTER ** max(0, count - HOLD_STEADY)))


def icon_file(name) -> Path | None:
    """The file of an icon name ("panel:" names from the panel's set), None if there is none. Names come
    from the settings file, which an import fills: only plain names are looked up, as "//server/share/x"
    would become a network path (and Windows would offer the account's password hash to that server) and
    "../x" a file elsewhere."""
    folder = ICON_DIR
    if isinstance(name, str) and name.startswith(PANEL):
        folder, name = PANEL_ICON_DIR, name[len(PANEL):]
    if isinstance(name, str) and len(name) <= 40 and _ICON_NAME.fullmatch(name):
        path = folder / f"{name}.svg"
        if path.is_file():
            return path
    return None


def panel_icon(name) -> str:
    """The icon the shortcut panel draws for a shortcut's icon name: its Phosphor version where there is
    one (Lucide names and Segoe Fluent Icons codes such as "E710" both have one), else the file itself;
    "" for none."""
    own = str(name).lower() if _GLYPH_CODE.fullmatch(str(name)) else str(name)
    if icon_file(PANEL + own):
        return PANEL + own
    return str(name) if icon_file(name) else ""


# The top strip's and its menu's icons, drawn for Wodzik (not Lucide files): one 24-unit box and one
# stroke, so ⋯, — and × come out the same size. Key.svg names them with the "ui:" prefix.
_STROKE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
           'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{}</svg>')
_STROKE18 = _STROKE.replace('stroke-width="2"', 'stroke-width="1.8"')
# Lucide hat-glasses (ISC, as ui/icons): the private mode, as incognito in browsers
_INCOGNITO = ('<path d="M14 18a2 2 0 0 0-4 0"/>'
              '<path d="m19 11-2.11-6.657a2 2 0 0 0-2.752-1.148l-1.276.61A2 2 0 0 1 12 4H8.5a2 2 0 0 0-1.925 1.456L5 11"/>'
              '<path d="M2 11h20"/><circle cx="17" cy="18" r="3"/><circle cx="7" cy="18" r="3"/>')
# The diver mode, in the style of the keys' icons (tools/build_icons.py): a solid keyboard on the bottom,
# square bubbles rising from it; ui/diver_icon.py paints the same shapes in two colours. Rounded rectangles
# as (x, y, width, height, radius); the first of the keyboard is its body, the rest are holes in it.
DIVER_KEYBOARD = ((1.6, 12.4, 20.8, 10.4, 2.6), *((x - 0.95, 14.95, 1.9, 1.9, 0.38) for x in (5.6, 9.87, 14.13, 18.4)),
                  (7.2, 18.6, 9.6, 1.8, 0.8))
DIVER_BUBBLES = tuple((x - h, y - h, 2 * h, 2 * h, h * 0.4)
                      for x, y, h in ((7, 8.8, 1.6), (15.8, 8.2, 1.9), (11.4, 4.6, 1.4), (16.2, 2.2, 1.1)))


def _rounded_path(x: float, y: float, w: float, h: float, r: float) -> str:
    """A rounded rectangle as SVG path data."""
    return (f"M{x + r:g} {y:g}h{w - 2 * r:g}a{r:g} {r:g} 0 0 1 {r:g} {r:g}v{h - 2 * r:g}a{r:g} {r:g} 0 0 1 {-r:g} {r:g}"
            f"h{2 * r - w:g}a{r:g} {r:g} 0 0 1 {-r:g} {-r:g}v{2 * r - h:g}a{r:g} {r:g} 0 0 1 {r:g} {-r:g}z")


_DIVER = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor"><path fill-rule="evenodd" d="'
          + "".join(_rounded_path(*part) for part in DIVER_KEYBOARD + DIVER_BUBBLES) + '"/></svg>')
UI_ICONS = {
    "ui:more": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor">'
               '<circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>',
    "ui:minimize": _STROKE.format('<path d="M5 12h14"/>'),
    "ui:close": _STROKE.format('<path d="M6 6l12 12M18 6 6 18"/>'),
    "ui:pause": _STROKE.format('<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" '
                               'height="16" rx="1"/>'),
    "ui:lock": _STROKE.format('<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>'),
    "ui:panel": _STROKE.format('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>'),
    "ui:incognito": _STROKE.format(_INCOGNITO),   # the private mode
    "ui:diver": _DIVER,   # the diver mode, on the strip
    "ui:m-diver": _DIVER,   # ... in the settings window
    # a cog with six teeth and a hole: what Windows and most programs use for settings
    "ui:settings": _STROKE.format(
        '<path d="M10.3 2.6a1.7 1.7 0 0 1 3.4 0l.2 1.1a1.7 1.7 0 0 0 2.4 1l1-.5a1.7 1.7 0 0 1 2.3 2.4l-.6 1a1.7 '
        '1.7 0 0 0 1 2.4l1.1.2a1.7 1.7 0 0 1 0 3.4l-1.1.2a1.7 1.7 0 0 0-1 2.4l.6 1a1.7 1.7 0 0 1-2.3 2.4l-1-.6a1.7 '
        '1.7 0 0 0-2.4 1l-.2 1.1a1.7 1.7 0 0 1-3.4 0l-.2-1.1a1.7 1.7 0 0 0-2.4-1l-1 .6a1.7 1.7 0 0 1-2.3-2.4l.6-1a1.7 '
        '1.7 0 0 0-1-2.4L2.6 13.7a1.7 1.7 0 0 1 0-3.4l1.1-.2a1.7 1.7 0 0 0 1-2.4l-.6-1a1.7 1.7 0 0 1 2.3-2.4l1 .5a1.7 '
        '1.7 0 0 0 2.4-1z"/><circle cx="12" cy="12" r="3"/>'),
    "ui:check": _STROKE.format('<path d="m5 12 5 5 9-10"/>'),
    "ui:pointer": _STROKE.format('<path d="M5 3l14 7-6 2-2 6z"/><path d="m13 13 6 6"/>'),
    "ui:chevron": _STROKE.format('<path d="m9 6 6 6-6 6"/>'),
    "ui:chevron-down": _STROKE.format('<path d="M6 9l6 6 6-6"/>'),
    # the settings window and the ⋯ menu of a keycap theme: the design's icons, drawn 1.8 wide
    "ui:cog": _STROKE18.format('<path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>'),
    "ui:folder": _STROKE18.format('<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),
    "ui:m-pause": _STROKE18.format('<path d="M9 5v14M15 5v14"/>'),
    "ui:m-lock": _STROKE18.format('<path d="M6 11h12a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-8a1 1 0 0 1 '
                                  '1-1z"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>'),
    "ui:m-panel": _STROKE18.format('<path d="M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 '
                                   '1-1z"/><path d="M15 4v16"/>'),
    "ui:m-chevron": _STROKE.format('<path d="M9 6l6 6-6 6"/>'),
    # the settings window's pages
    "ui:palette": _STROKE18.format('<path d="M12 22a10 10 0 1 1 10-10c0 2.8-2.2 4-4 4h-2a2 2 0 0 0-1.5 3.3A1.6 1.6 0 0 '
                                 '1 12 22z"/><path d="M7.5 10.5h.01M10.5 7h.01M15 7.5h.01M17 11h.01"/>'),
    "ui:keyboard": _STROKE18.format('<rect x="2" y="6" width="20" height="12" rx="2"/>'
                                  '<path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"/>'),
    "ui:bulb": _STROKE18.format('<path d="M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.3 1 2.3h6c0-1 .4-1.8 1-2.3A7 7 '
                              '0 0 0 12 2z"/>'),
    "ui:access": _STROKE18.format('<circle cx="12" cy="4" r="1.5"/><path d="m5 8 7 1 7-1M12 9v5M9 21l3-7 3 7"/>'),
    "ui:book": _STROKE18.format('<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/>'
                              '<path d="M4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5"/>'),
    "ui:shield": _STROKE18.format('<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>'),
    "ui:grid": _STROKE18.format('<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" '
                              'rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" '
                              'height="7" rx="1"/>'),
    "ui:zap": _STROKE18.format('<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>'),
}
MENU_ITEM_UNITS = 2.99   # a menu key this wide is a full-width item (icon, label, check); narrower, a choice
MENU_TRAY_RADIUS = 10.0  # keycap themes: the recess under a row of choices in the ⋯ menu
MENU_CHIP_RADIUS = 7.0
# The ⋯ menu of a keycap theme as the design draws it (canvas "Menu A"), in px at a 36 px row; the menu
# scales with the keyboard's rows
MENU_W = 300.0
MENU_PAD_X, MENU_PAD_TOP, MENU_PAD_BOTTOM = 10.0, 8.0, 12.0
MENU_TITLE_TEXT, MENU_TITLE_BELOW = 14.0, 7.0   # a section title's line and the space under it
MENU_TITLE_ABOVE = (8.0, 12.0)                   # above the first title, above a later one
MENU_SEG, MENU_SEG_PAD, MENU_CHOICE_H = 38.0, 4.0, 30.0   # the recess of a row of choices, its padding, a choice
MENU_LINE = 21.0                                # a line between the parts, with 10 px either side
MENU_ITEM = 38.0                                # a toggle row and "Wszystkie ustawienia"
MENU_CAP_EDGE = 3.0
MENU_TEXT_NUDGE = -0.5   # px at a 36 px row: where Qt's unhinted Inter lands against the browser's lines
# the design's transitions, s
MENU_CHOICE_S, MENU_CHOICE_PRESS_S = 0.12, 0.07
MENU_HOVER_S, MENU_EDGE_S, MENU_PRESS_S, MENU_SWITCH_S = 0.15, 0.18, 0.04, 0.2
# Graphite's menu colours as the design has them; the other own themes derive theirs in the same proportions
_MENU_GRAPHITE = dict(card="#1b1f26", border="#2b3038", head="#7f8a99", ink="#aeb8c6", choice_hover="#1c2129",
                      sel_edge="#0b0d11", item_hover="#232831")
_MENU_COLORS: dict[str, dict] = {}


def menu_colors(theme: Theme) -> dict:
    """The ⋯ menu's colours for a keycap theme: QColors, and (dy, blur, colour) of its two inner shadows."""
    name = theme.name if theme.name in DESIGN else "graphite"
    colors = _MENU_COLORS.get(name)
    if colors is None:
        design = DESIGN[name]
        d = {k: QColor(v) for k, v in design.items() if isinstance(v, str)}
        rgb = {k: v.getRgb()[:3] for k, v in d.items()}
        card = mix(rgb["bg"], rgb["key"], 0.2)
        colors = dict(d, card=card, border=mix(rgb["bg"], rgb["key"], 0.88),
                      head=mix(card.getRgb()[:3], rgb["muted"], 0.89), ink=mix(card.getRgb()[:3], rgb["soft"], 0.86),
                      choice_hover=mix(rgb["tray"], rgb["key"], 0.41), sel_edge=mix(rgb["tray"], (0, 0, 0), 0.35),
                      item_hover=mix(card.getRgb()[:3], rgb["key"], 0.46))
        if name == "graphite":
            colors.update({k: QColor(v) for k, v in _MENU_GRAPHITE.items()})
        colors["hi"] = QColor(255, 255, 255, round(255 * design["hi"]))
        colors["hi_hover"] = QColor(255, 255, 255, round(255 * min(1.0, design["hi"] + (0.03 if theme.dark else 0))))
        colors["card_hi"] = QColor(255, 255, 255, round(255 * (0.05 if theme.dark else 0.7)))
        dy, blur, shade = design["shadow"]
        r, g, b, a = shade if isinstance(shade, tuple) else (0, 0, 0, shade)
        colors["tray_shadow"] = (dy, blur, QColor(r, g, b, round(a * 255)))
        # the switches' track: inset 0 1px 3px rgba(0,0,0,.6) in a dark theme
        colors["track_shadow"] = (1, 3, QColor(0, 0, 0, 153) if theme.dark else QColor(r, g, b, round(a * 255)))
        _MENU_COLORS[name] = colors
    return colors


def menu_row_kind(row: list) -> str:
    first = row[0]
    if first.kind == "menu_title":
        return "title"
    if first.kind == "menu_sep":
        return "line"
    if len(row) > 1 or first.width < MENU_ITEM_UNITS:
        return "choice"
    return "settings" if first.id == "settings" else "item"


def menu_geometry(rows: list, scale: float) -> tuple[list, float]:
    """The cells of the ⋯ menu of a keycap theme and its height, laid out as the design's CSS at `scale`
    (1 at a 36 px row). A choice's cell is its key in the recess; a toggle's the whole row; the settings
    key's includes its 3 px edge."""
    s = scale
    x0, width, y = MENU_PAD_X * s, (MENU_W - 2 * MENU_PAD_X) * s, MENU_PAD_TOP * s
    cells, previous = [], None
    for row in rows:
        kind = menu_row_kind(row)
        if kind == "title":
            height = (MENU_TITLE_ABOVE[previous is not None] + MENU_TITLE_TEXT + MENU_TITLE_BELOW) * s
            cells.append((QRectF(x0, y, width, height), row[0]))
        elif kind == "choice":
            if previous == "choice":
                y += MENU_SEG_PAD * s
            pad, n = MENU_SEG_PAD * s, len(row)
            w = (width - 2 * pad - pad * (n - 1)) / n
            for i, key in enumerate(row):
                cells.append((QRectF(x0 + pad + i * (w + pad), y + pad, w, MENU_CHOICE_H * s), key))
            height = MENU_SEG * s
        elif kind == "line":
            height = MENU_LINE * s
            cells.append((QRectF(x0, y, width, height), row[0]))
        else:
            height = MENU_ITEM * s
            edge = MENU_CAP_EDGE * s if kind == "settings" else 0.0
            cells.append((QRectF(x0, y, width, height + edge), row[0]))
        y += height
        previous = kind
    return cells, y + MENU_PAD_BOTTOM * s


def _mix(tint: tuple, color: QColor, amount: float) -> QColor:
    """The window colour `tint` moved `amount` of the way towards `color` (opaque)."""
    base = QColor(*tint[:3])
    return QColor(round(base.red() + (color.red() - base.red()) * amount),
                  round(base.green() + (color.green() - base.green()) * amount),
                  round(base.blue() + (color.blue() - base.blue()) * amount))
DRAG_START_PX = 8         # a flowing row pressed and moved this far sideways scrolls instead of clicking
# Arrows at the ends of a flowing row that does not fit (the suggestion bar): resting the cursor on one scrolls
# the row that way, a click moves it by most of its width. They show only where more words are hidden.
ARROW_WIDTH = 1.0         # of the row's height
ARROW_MARGIN = 0.05       # keycap themes: the arrow's key this far inside its square (36 px of a 40 px bar)
ARROW_ICON = 0.6          # ... its caret (Phosphor Bold), of the key's face
ARROW_DELAY_S = 0.15      # passing over an arrow scrolls nothing
ARROW_STEP = 0.12         # pixels per frame, of the row's height: about two words a second
ARROW_FRAME_MS = 16
ICON_CHEVRONS = ("", "")   # Segoe Fluent Icons: left, right
DWELL_FRAME_MS = 33           # auto-click: the progress bar on the key under the cursor grows this often
DWELL_REPEAT_MIN_MS = 200     # Backspace, arrows, Del repeat while the cursor rests: half the time, not less than this
DWELL_REPEAT_MAX = 25         # ... at most this many times; a cursor left on Backspace must not empty the document
DWELL_MOVE_PX = 4             # a rest counts only after the cursor really moved since the keys appeared or changed
ACTION_KINDS = ("shortcut", "macro", "git", "selection", "edit_pick", "edit_delete", "edit_retype", "edit_end")   # act outside the text: a rest twice as long
AUTOCLICK_KEY = "autoclick"   # the key that pauses auto-click; it answers a rest even while paused
TRACE_REST_UNITS = 0.3        # a swipe by resting ends when the cursor stays this close (key widths) for dwell_ms
TRACE_SHOW_MS = 250           # ... and its countdown shows only after the cursor has stood still this long
STER_SQUARES = ((7.8, 1.35), (11.1, 0.95))   # on the Ster key: distance from the knob's centre and half a side, of 24
STER_POLL_MS = 30         # Ster steered by rest: the cursor is read this often
STER_LEAVE_UNITS = 1.5    # ... and steering ends this far (key widths) past the last ring
STER_CELL = 0.4         # text: one step of the cross above the knob, in key widths
STER_HUD_RADIUS = 0.75  # scrolling: the disc with arrows above the knob, in key widths
STER_HUD_SCALE = 2.0    # ... both drawn up to this much larger where the window has room (too small, 2026-12-11)
STER_KEYS_SHOWN = 0.18  # while it steers, the keys are drawn this opaque (the window is see-through there)         # while it steers, the keys fade under this much of the window's colour
STER_IDLE_S = 4.0        # ... or when the cursor stays in the dead zone this long from the start
SWIPE_START_UNITS = 0.45  # a drag this long (in key widths) that leaves the pressed key is a swipe
SYMBOL_START_UNITS = 1.5  # a swipe may start on a symbol key pressed this close (key widths) to a letter's centre
SWIPE_PREVIEW_MS = 100    # while a swipe goes on, its path so far is sent this often (swipe_moved)
# The swipe trail is a ribbon: one smooth outline in a single colour, wider where the cursor went slowly,
# narrowing to nothing over the points the cursor passed TRAIL_FADE_S ago. Where the cursor stops, or once
# the button is up, the tail draws itself in towards the head.
TRAIL_FADE_S = 0.6        # the tail's length in time
TRAIL_FRAME_MS = 16       # about 60 frames a second while a swipe is drawn
COMET_WIDTH = 0.105       # the head's width, of a key's height (6 px on a 57 px key)
COMET_SLOW, COMET_FAST = 1.65, 0.7   # how wide it is, of that width, at rest and at full speed
COMET_SPEED = 275.0       # full speed: this many of its widths per second
COMET_EVEN_S = 0.04       # the width follows a change of speed over about this time
COMET_STEP_PX = 3.0       # points closer than this to the previous one are left out before smoothing
# The head carries the logo's slider knob (app-icon.svg: trail 3.4 wide, knob r 3.7, ring 1.4), in half head widths
KNOB_SIZE = 2.2           # the dot's radius
KNOB_RING = 0.8           # the window-coloured ring around it
WORD_TEXT = 0.76          # suggestion text size, relative to a key's letter size
WORD_PILL_INSET = 0.14    # a hovered or emphasised suggestion is a pill this much shorter than the bar, per side
NUMBER_KEY = "num:"   # id prefix of the keys of the number row
MACRO_SEPARATOR = "   "   # a macro button's label: its key, this, its name (drawn apart, _paint_macro)
MACRO_TEXT = 0.72
BORDER_PX = 1.5           # the accent outline of a keycap (a macro, a shortcut, the alternative in front)
MACRO_KEY_TEXT = 0.5     # Fn: a macro's name on its key, relative to a key's letter size (as shortcut names)
MACRO_KEY_MIN = 0.6       # ... a long word shrinks it at most to this part, then it is broken or cut
BREAK_MIN, BREAK_REST = 8, 3   # a word is broken over two lines only from this length, leaving this many letters         # a macro's name, relative to a key's letter size
WORD_KINDS = ("suggestion", "add_word", "undo_correction", "smiley", "edit_word", "edit_pick")
SMILEY_TEXT = 1.25        # emoji in the bar: colour glyphs look small at text size
CLOSE_RED = QColor(196, 43, 28)   # the close button under the cursor, as in Windows title bars
CAP_EDGE = 0.053          # keycap edge height, of a key's height (3 px on a 57 px key), 2 to 4 px
CAP_RADIUS = 0.17         # keycap corner radius, of a key's height, at most 10 px
TRAY_RADIUS = 10.0        # corners of the recess under the suggestions
ROW_GAP = 0.67            # keycaps: space between rows, of the space between keys
CAP_TEXT = 0.91           # keycaps: letters this much smaller (21 px on a 57 px key, as in the design)
CAP_HINT_ALPHA = 0.55     # keycaps: the small characters in the corners (0.4 in Regular was too faint)
HINT_SIZE = 0.52          # the small characters in the corners, of the letters' size
HINT_INSET = (2, 4)       # keycaps: ... px from the top and from the side of the face (the design had 4, 8)
HINT_WEIGHT = QFont.Weight.Medium   # ... their weight: Inter's small sizes look thin in Regular
SYMBOL_SHADE = 0.3        # digit and symbol keys: this far from the key shade to the named keys' one
SYMBOL_SHADE_LIGHT = 0.55  # ... in a light theme, where the letters cannot get lighter
LETTER_LIFT = 0.8         # dark themes: letter keys this far from the key shade to the hover one
LETTER_HOVER = 0.07       # ... and under the cursor this far beyond the hover shade toward the text colour
SHIFT_ACCENT_ALPHA = 0.85   # set_shift_accent: the Shift characters in the accent, at rest
SYMBOL_SIZE = 0.84        # the symbols of keys with a Shift character, of the letters' size
DIGIT_SIZE = 0.76         # digits, of the letters' size
STACK_TOP = 0.14          # such a key: the Shift character's top, of the key's height from its top
STACK_BOTTOM = 0.19       # ... the key's own character's baseline, from its bottom
HOVER_GROW = 1.2          # keycaps: a letter under the cursor this much larger
HOVER_S = 0.18            # keycaps: the hover fades in and out this long (the design's transition)
SPRING_S = 0.18           # keycaps: a released key comes back up this long, easing out
ANIM_FRAME_MS = 33        # frames of those animations; the timer runs only while one is under way
CAP_NAME_ALPHA = 0.8      # keycaps: names of function keys (Esc, Ctrl), quieter than letters
CAP_SPACE_ALPHA = 0.45    # keycaps: the dictionary name on the space bar
DIMMED_ALPHA = 0.25       # keycaps: a key not available here (set_dimmed), fainter than the corner hints
TRAY_WORD = 0.4           # words in the tray: text size of the bar's height (16 px on 40 px)
TRAY_WORD_PAD = 0.325     # ... padding on each side of a word, of the bar's height (13 px)
TRAY_WORD_GAP = 0.1       # ... space between words (4 px)
TRAY_WORD_ALPHA = 0.82    # ... their colour, brighter under the cursor


def _blend(a: QColor, b: QColor, amount: float) -> QColor:
    """`amount` of the way from `a` to `b`, alpha included."""
    if amount <= 0:
        return a
    if amount >= 1:
        return b
    return QColor(*(round(x + (y - x) * amount) for x, y in zip(a.getRgb(), b.getRgb())))


def _ease_out(x: float) -> float:
    """CSS ease-out, cubic-bezier(0, 0, 0.58, 1): the design's transitions, gentler than a cubic."""
    x = max(0.0, min(1.0, x))
    low, high = 0.0, 1.0
    for _ in range(18):   # find the curve parameter whose x is `x`
        s = (low + high) / 2
        if 1.74 * (1 - s) * s * s + s ** 3 < x:
            low = s
        else:
            high = s
    s = (low + high) / 2
    return 3 * (1 - s) * s * s + s ** 3


def _key_path(rect: QRectF, radius: float, notch: tuple[float, float] | None = None) -> QPainterPath:
    """A key's outline: a rounded rect, or an L when `notch` (width, height) cuts out its top left corner."""
    path = QPainterPath()
    if not notch:
        path.addRoundedRect(rect, radius, radius)
        return path
    w, h = notch
    path.addRoundedRect(QRectF(rect.left() + w, rect.top(), rect.width() - w, rect.height()), radius, radius)
    low = QPainterPath()
    low.addRoundedRect(rect.adjusted(0, h, 0, 0), radius, radius)
    path = path.united(low)
    # the inner corner rounded too: a square in the notch's corner less a circle leaves a concave fillet
    r = min(radius, w, h)
    if r > 0:
        x, y = rect.left() + w, rect.top() + h
        fillet = QPainterPath()
        fillet.addRect(QRectF(x - r, y - r, r, r))
        hole = QPainterPath()
        hole.addEllipse(QPointF(x - r, y - r), r, r)
        path = path.united(fillet.subtracted(hole))
    return path


def paint_tray(p: QPainter, rect: QRectF, theme: Theme, radius: float) -> None:
    """A recess (the suggestion bar, the shortcut panel): a darker plate with a soft shadow along its top."""
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(theme.tray)
    p.drawRoundedRect(rect, radius, radius)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    shade = QLinearGradient(0, rect.top(), 0, rect.top() + 6)
    shade.setColorAt(0.0, QColor(0, 0, 0, 105 if theme.dark else 28))
    shade.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 6), shade)
    p.restore()


def solid(tint: tuple, color: QColor) -> QColor:
    """A translucent theme colour made opaque over the window colour `tint`."""
    return _mix(tint, QColor(color.red(), color.green(), color.blue()), color.alphaF())


def word_count(n: int) -> str:
    """'1 słowo', '3 słowa', '5 słów', '22 słowa'."""
    if n == 1:
        return "1 słowo"
    few = n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14)
    return f"{n} {'słowa' if few else 'słów'}"


LEAD_ICON = 0.42    # an icon before a label (actions on selected text), of the key's height
PANEL_ICON = 0.64   # the shortcut panel's icons, of a button's height (keycap themes)


def icon_pixmap(name: str, side: float, color: QColor, ratio: float) -> QPixmap:
    """An icon file rendered at `side` pixels in the given colour for a screen of device pixel `ratio`;
    kept, since rendering SVG is slow."""
    wanted = (name, round(side * ratio), color.rgba())
    icon = _ICONS.get(wanted)
    if icon is None:
        icon = QPixmap(wanted[1], wanted[1])
        icon.fill(Qt.GlobalColor.transparent)
        path = icon_file(name)
        try:
            source = UI_ICONS[name].encode() if name in UI_ICONS else path.read_bytes() if path else b""
            drawing = source.replace(b"currentColor", color.name().encode())
        except OSError:
            drawing = b""
        painter = QPainter(icon)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(color.alphaF())
        QSvgRenderer(QByteArray(drawing)).render(painter)
        painter.end()
        icon.setDevicePixelRatio(ratio)
        _ICONS[wanted] = icon
    return icon


def _two_lines(text: str, room: float, width) -> list[str]:
    """`text` in at most two lines of `room` (width: text -> its width): words fill a line while they
    fit; a word wider than a line is broken where it reaches the edge (Pozdro / wienia). Whatever does
    not fit in two lines stays in the second, for the caller to cut with an ellipsis."""
    lines: list[str] = []
    for word in text.split():
        if lines and width(f"{lines[-1]} {word}") <= room:
            lines[-1] += " " + word
            continue
        if len(lines) == 2:
            lines[-1] += " " + word
            continue
        if width(word) > room and not lines and len(word) >= BREAK_MIN:
            # a long word only, and never leaving fewer than BREAK_REST letters for the second line
            cut = max((i for i in range(1, len(word) - BREAK_REST + 1) if width(word[:i]) <= room), default=0)
            if cut >= BREAK_REST:
                lines.append(word[:cut])
                word = word[cut:]
        lines.append(word)
    return lines


def shift_symbol(key: "Key") -> bool:
    """The key types its corner character with Shift: a symbol key (( gives [, 1 on the number row !),
    not a letter, whose corner holds a Polish letter or a digit."""
    return key.kind == "char" and bool(key.alt) and not key.alt.isalnum()


@dataclass
class Key:
    id: str
    label: str
    kind: str = "char"      # char | key | mod | layer | suggestion | shortcut | tool
    value: str = ""
    width: float = 1.0
    alt: str = ""           # alternative character: right click, hold, or Alt + key; hint in the top right corner
    extra: str = ""         # one more alternative (a digit): hold or right click only; hint in the top left corner
    tip: str = ""           # tooltip shown when the cursor rests on the key
    svg: str = ""           # name of an icon file in ui/icons drawn instead of the label
    hold: tuple = ()        # what a hold offers, if not just (extra, alt): a T9 field lists its digit and letters
    icon: bool = False      # label is a Segoe Fluent Icons glyph
    repeat: bool = False    # fires on press and repeats while held
    special: bool = False   # drawn in the quieter "function key" colour
    enabled: bool = True
    emphasis: bool = False  # accent-coloured label
    hold_value: str = ""    # sent instead of `value` once the key is held, then repeated (Backspace: a word)
    short: str = ""         # a shorter label for when the label does not fit (the space bar: PL + EN)
    joined: bool = False    # in a flowing row: part of the key before it (the × of the paste button), narrow
    down: float = 0.0       # reaches this share of the next row down, where a disabled spacer keeps its place
    up: float = 0.0         # ... and this share of the row above (two keys can split a spacer's place)
    top_width: float = 0.0  # with `up`: only this much of the key's right side rises (an L-shaped Enter)
    @property
    def options(self) -> tuple:
        """What a hold on the key offers, the default first; with several a choice opens under the key.

        The digit comes before the letter: digits have no other quick way in, Polish letters have
        the right click and Alt.
        """
        return self.hold or tuple(ch for ch in (self.extra, self.alt) if ch)



def leads(key: "Key") -> bool:
    """An icon drawn before the label: the actions on selected text (copy, cut, delete)."""
    return bool(key.svg and key.label and not key.icon and key.kind == "selection")

class KeyGrid(QWidget):
    activated = Signal(object, bool)  # Key, right mouse button
    swiped = Signal(object)           # [(x, y), ...] of a drag over the letters, in key units
    swipe_moved = Signal(object)      # the same of the swipe still under way (preview_swipe), [] once it is dropped
    chosen = Signal(object, str)      # Key, the alternative picked from the popup of a held key
    # Ster (the knob key): steering began (True: by a rest), the cursor's offset from where it began in key
    # widths (x right, y down), steering ended
    ster_started = Signal(bool)
    ster_moved = Signal(float, float)
    ster_ended = Signal()
    see_through = Signal(bool)        # the keys fade while Ster steers: the window clears its ground under them
    _steering: "KeyGrid | None" = None   # the grid steering by rest: no other grid auto-clicks meanwhile

    def __init__(self, theme: Theme, parent: QWidget | None = None):
        super().__init__(parent)
        self.theme = theme
        self.gap = 5.0
        self.font_scale = 1.0
        self.text_ratio = 0.40          # label height relative to key height
        self.flat_tools = False         # tool buttons drawn flat in groups, like a title bar (the top strip)
        self.inset = 0.0                # keys kept this far from the edges (the settings' panel preview)
        self.in_tray = False            # keycap themes: the keys lie in a tray (the shortcut panel)
        self.own_tray = False           # keycap themes: the grid draws the tray it lies in (the settings preview)
        self.menu_style = False         # keys drawn as the ⋯ menu's titles, lines, choices and items (ToolMenu)
        self._menu_tw = Tweens(self.update, self)   # the menu's transitions (keycap themes)
        # the window's background under the keys is opaque (no blur, full opacity): the keys are painted in
        # opaque colours that look the same, so their labels get ClearType (Qt draws text on a translucent
        # colour in grey levels only: thinner and more ragged than in the design)
        self.solid_ground = False
        self.uppercase = False
        self.alt_mode = False
        self.macro_keys: dict[str, str] | None = None   # Fn: character -> name of its macro
        self.shortcut_labels: dict[str, str] | None = None
        self.shift_symbols = False
        self.letter_hints = True   # Polish letters in the corners of the letter keys (set_letter_hints)
        self.shift_accent = False  # the Shift characters over the symbols in the accent (set_shift_accent)
        self.quiet = False         # keys in the named keys' shade, faint icons (set_quiet)
        self.states: dict[str, str] = {}  # key id -> "on" | "locked"
        self.dimmed: frozenset[str] = frozenset()   # key ids drawn quiet and not clickable (set_dimmed)
        self.tap_mark: tuple[str, int] | None = None   # multi-tap: (key id, index of the letter typed last)
        self._rows: list[list[Key]] = []
        self._heights: list[float] = []  # of each row, in rows; see set_rows
        self._tops: list[float] = []     # where each row starts, in pixels
        self._flow = False              # see set_rows
        self._seams: dict[int, str] = {}   # id(key) -> the side ("left", "right") joined to a neighbour
        self._scroll = 0.0              # flowing row: how far it is scrolled to the left, in pixels
        self._content = 0.0             # flowing row: width of all its keys
        self._drag: tuple | None = None  # (x at press, scroll at press, whether it turned into a drag)
        self._arrow = 0                 # flowing row: -1 or 1 while the cursor is on that arrow, else 0
        self._arrow_since = 0.0
        self._arrow_timer = QTimer(self)
        self._arrow_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._arrow_timer.timeout.connect(self._arrow_scroll)
        self._cells: list[tuple[QRectF, Key]] = []
        self._hit: list[tuple] = []     # (left, top, right, bottom, key) of every enabled key, gaps included
        # id(key): (width, height) in px of the top left corner an L-shaped key leaves out; the key above
        # comes first in _hit, so a point there finds that key
        self._notches: dict[int, tuple[float, float]] = {}
        # keycap animations: a hover fading to `to` from `start` since `since`; a released key springing up
        self._glows: dict[int, tuple[Key, float, float, float]] = {}   # id(key): (key, since, start, to)
        self._springs: dict[int, tuple[Key, float]] = {}               # id(key): (key, released at)
        self._anim = QTimer(self)
        self._anim.setTimerType(Qt.TimerType.PreciseTimer)
        self._anim.timeout.connect(self._anim_tick)
        self._painting_base = False
        self._hover: Key | None = None
        self._pressed: Key | None = None
        self._pressed_right = False
        self._repeat = QTimer(self)
        self._repeat.timeout.connect(self._on_repeat)
        self._hold_count = 0   # times the hold value was sent since the key went down
        self.hold_ms = 400              # holding a key this long types its alternative character
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.timeout.connect(self._on_hold)
        self._hold_fired = False
        self.swipe_enabled = False      # dragging over letter keys emits `swiped` instead of a click
        self.show_trail = True
        self._trail: list | None = None  # cursor positions since the press, while it can become a swipe
        self._trail_times: list[float] = []  # when each trail point was recorded, for the fade
        self._swiping = False
        self.preview_swipe = False      # swipe_moved is emitted while a swipe with the button down goes on
        # where in its key the last click fell, from the centre in widths and heights of the key; None: not known
        self.click_at: tuple[float, float] | None = None
        self.swipe_times: list[float] | None = None   # when each point of the path just sent by `swiped` was drawn
        self.drop_target = None         # called with (global position, released) while a swipe is above the grid;
        #                                 True on release: it took the swipe, `swiped` is not emitted
        self._preview = QTimer(self)
        self._preview.timeout.connect(self._preview_tick)
        self._popup: tuple | None = None   # (key, its alternatives, their cells) while a choice is open
        self._popup_choice: int | None = None
        self._fade = QTimer(self)        # animation frames of a swipe: the trail grows and fades
        # a coarse timer on Windows fires anywhere from 31 to 47 ms apart, which shows as stutter
        self._fade.setTimerType(Qt.TimerType.PreciseTimer)
        self._fade.timeout.connect(self._trail_tick)
        self._trail_from = 0             # first trail point that has not faded out yet
        self._trail_area = QRectF()      # where the trail was painted in the last frame
        # the comet of a swipe just released: (points, times); it draws itself in towards its head and is gone
        self._ghost: tuple[list, list] | None = None
        self._base: QPixmap | None = None            # all keys in their resting look, see _base_layer
        self._widths: dict[tuple, float] = {}        # measured label widths
        self._unit = self._row_h = 0.0
        self._tip = QTimer(self)         # shows the tooltip of the key the cursor rests on
        self._tip.setSingleShot(True)
        self._tip.timeout.connect(self._show_tip)
        # Auto-click: a key clicks itself when the cursor rests on it for dwell_ms (0: off)
        self.dwell_ms = 0
        self.dwell_paused = False       # only the auto-click key itself answers a rest
        self.dwell_repeat = False       # the same key again after a rest twice as long, without leaving it
        self.dwell_back_words = False   # Backspace resting on deletes words after the first character, not characters
        self.dwell_swipe = False        # letters: a rest starts a swipe, the cursor goes over the letters, a rest ends it
        self._tracing = False           # a swipe by resting is under way
        self._trace_key: Key | None = None   # the letter it started on
        self._trace_anchor = QPointF()  # where the cursor is resting now; moving away from it starts a new rest
        self._trace_rest = 0            # index in the trail where that rest began
        self._dwell = QTimer(self)
        self._dwell.setSingleShot(True)
        self._dwell.timeout.connect(self._on_dwell)
        self._dwell_frames = QTimer(self)   # repaints the progress bar of the resting key only
        self._dwell_frames.timeout.connect(lambda: self._update_keys(self._dwell_key))
        self._dwell_key: Key | None = None
        self._dwell_from = 0.0          # time.monotonic() the current rest began
        self._dwell_wait = 0            # ms it lasts
        self._dwell_count = 0           # clicks made by this rest so far
        self._dwell_spent = ""          # id of the key clicked last: no new rest counts until the cursor leaves it
        # global cursor position when the keys appeared or changed; until the cursor moves away from it, no rest
        # counts (Windows sends a mouse move when a window appears under a cursor that did not move)
        self._still_at: QPoint | None = None
        # Ster: the knob key. While it steers, the rings of its zones are drawn around where it began.
        self.ster_label = ""            # what moves now, shown while it steers
        self.ster_zones = (0.3, 1.0, 2.0)   # radii of the rings in key widths (engine/ster.py, Steer.zones)
        self.ster_axis = ""             # "x" or "y": the axis Ster moves along (Steer.axis), lit in its indicator
        self.faded = False             # drawn faint: Ster steers somewhere in the window (see_through)
        self.ster_scroll = False       # it scrolls (arrows around the centre) rather than moves the caret (rings)
        # a see-through widget over the whole window that draws Ster's indicator (larger than this grid
        # has room for); None: the grid draws it itself
        self.ster_overlay: QWidget | None = None
        self._ster_key: Key | None = None
        self._ster_from: QPointF | None = None   # where steering began (the press or the rest)
        self._ster_at = QPointF()
        self._ster_rest = False         # steered by a rest (auto-click), not by a held button
        self._ster_out = False          # the cursor has left the dead zone
        self._ster_since = 0.0          # when the cursor came into the dead zone, or steering began
        self._ster_area = QRectF()
        self._ster_veil_shown = False
        self._ster_held = False         # held for hold_ms without moving: the indicator shows all the same
        self.ster_showed = False        # the steering just ended had its indicator up
        self._ster_hold = QTimer(self)
        self._ster_hold.setSingleShot(True)
        self._ster_hold.timeout.connect(self._ster_held_long)
        self._ster_poll = QTimer(self)  # steering by rest: no button holds the mouse, the cursor is read
        self._ster_poll.timeout.connect(self._ster_tick)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)

    # --- keycap animations --------------------------------------------------
    # _hover and _pressed are properties: wherever the key under the cursor or the pressed key changes,
    # its animation starts (only for keycaps; other grids switch at once).

    @property
    def busy(self) -> bool:
        """A key is held down, a swipe goes on or a key's alternatives are open: the user is at the keys."""
        return self._pressed is not None or self._swiping or self._popup is not None

    def rest_again(self) -> None:
        """The grid came out under a cursor at rest (the diver mode): no auto-click before the cursor moves,
        or the rest that brought it out would click the key it lands on."""
        self._dwell_stop()
        self._still_at = QCursor.pos()

    @property
    def _hover(self) -> Key | None:
        return self.__dict__.get("_hover_key")

    @_hover.setter
    def _hover(self, key: Key | None) -> None:
        old = self.__dict__.get("_hover_key")
        if key is not old and self.__dict__.get("_menu_tw") is not None and self._menu_caps():
            for k, to in ((old, 0.0), (key, 1.0)):
                if k is not None:
                    kind = self._menu_kind(k)
                    seconds = MENU_HOVER_S if kind == "settings" else MENU_CHOICE_S
                    self._menu_tw.go((k.id, "hover"), to, seconds, EASE)
                    if kind == "settings":
                        self._menu_tw.go((k.id, "edge"), to, MENU_EDGE_S, EASE_OUT)
        if key is not old and self.__dict__.get("_anim") is not None and self._animated():
            now = time.monotonic()
            for k, to in ((old, 0.0), (key, 1.0)):
                if k is not None:
                    self._glows[id(k)] = (k, now, self._glow(k, now), to)
            self._anim.start(ANIM_FRAME_MS)
        self.__dict__["_hover_key"] = key

    @property
    def _pressed(self) -> Key | None:
        return self.__dict__.get("_pressed_key")

    @_pressed.setter
    def _pressed(self, key: Key | None) -> None:
        old = self.__dict__.get("_pressed_key")
        if key is not old and self.__dict__.get("_menu_tw") is not None and self._menu_caps():
            for k, to in ((old, 0.0), (key, 1.0)):
                if k is not None:
                    if self._menu_kind(k) == "settings":
                        seconds = MENU_PRESS_S if to else MENU_EDGE_S
                    else:
                        seconds = MENU_CHOICE_PRESS_S
                    self._menu_tw.go((k.id, "down"), to, seconds, EASE_OUT)
        if key is not old and self.__dict__.get("_anim") is not None and self._animated():
            if old is not None:
                self._springs[id(old)] = (old, time.monotonic())
                self._anim.start(ANIM_FRAME_MS)
            if key is not None:
                self._springs.pop(id(key), None)
        self.__dict__["_pressed_key"] = key

    def _glow(self, key: Key, now: float | None = None) -> float:
        """How much of the hover look `key` has now, 0 to 1."""
        if self._painting_base:
            return 0.0
        entry = self._glows.get(id(key))
        if entry is None:
            return 1.0 if key is self._hover else 0.0
        _, since, start, to = entry
        x = ((time.monotonic() if now is None else now) - since) / HOVER_S
        return start + (to - start) * _ease_out(x)

    def _sink(self, key: Key) -> float:
        """How far `key` is pressed down now: 1 while pressed, easing back to 0 once released."""
        if self._painting_base:
            return 0.0
        if key is self._pressed and not self._swiping:
            return 1.0
        entry = self._springs.get(id(key))
        return 0.0 if entry is None else 1 - _ease_out((time.monotonic() - entry[1]) / SPRING_S)

    def _anim_tick(self) -> None:
        now = time.monotonic()
        keys = [entry[0] for entry in self._glows.values()] + [entry[0] for entry in self._springs.values()]
        for key_id, (_, since, _, _) in list(self._glows.items()):
            if now - since >= HOVER_S:
                del self._glows[key_id]
        for key_id, (_, since) in list(self._springs.items()):
            if now - since >= SPRING_S:
                del self._springs[key_id]
        self._update_keys(*keys)   # the finished ones once more, in their final look
        if not self._glows and not self._springs:
            self._anim.stop()

    def set_rows(self, rows: list[list[Key]], flow: bool = False, heights: list[float] | None = None) -> None:
        """flow: one row whose keys are as wide as their labels and that scrolls sideways when
        it does not fit (the suggestion bar); otherwise a grid of equal units.
        heights: of each row, in rows (the number row is lower: 0.7); all 1 by default."""
        self._rows = rows
        self._heights = list(heights) if heights else [1.0] * len(rows)
        self._set_arrow(0)
        self._flow = flow
        self._scroll = 0.0
        self._drag = None
        self._hover = self._pressed = None
        self._glows.clear()   # the keys they animate are gone
        self._springs.clear()
        self._anim.stop()
        self._trail, self._swiping, self._ghost = None, False, None
        self._popup = None
        self._fade.stop()
        self._repeat.stop()
        self._hold.stop()
        self._trace_cancel()
        self._dwell_stop()   # the key under a resting cursor is another one now; _dwell_spent keeps its id
        self._still_at = QCursor.pos()   # nor does a rest count on it before the cursor moves
        self._layout()
        self.update()

    def set_states(self, states: dict[str, str], uppercase: bool = False, alt_mode: bool = False,
                   macro_keys: dict[str, str] | None = None, shortcut_labels: dict[str, str] | None = None,
                   shift_symbols: bool = False) -> None:
        """alt_mode: keys show (and will type) their alternative character.
        macro_keys: Fn is active; character -> name of the macro it runs, shown on the key; other
        character keys do nothing.
        shortcut_labels: Ctrl or Win is held; key value -> name of the shortcut it makes (c: Kopiuj).
        shift_symbols: Shift is on: symbol keys show the character it types then (! [ _), their own small."""
        new = (states, uppercase, alt_mode, macro_keys, shortcut_labels, shift_symbols)
        if new != (self.states, self.uppercase, self.alt_mode, self.macro_keys, self.shortcut_labels,
                   self.shift_symbols):
            (self.states, self.uppercase, self.alt_mode, self.macro_keys, self.shortcut_labels,
             self.shift_symbols) = new
            if self._menu_caps():   # a choice lights up, a switch slides over
                for _, key in self._cells:
                    to = 1.0 if states.get(key.id) else 0.0
                    item = self._menu_kind(key) == "item"
                    self._menu_tw.go((key.id, "on"), to, MENU_SWITCH_S if item else MENU_CHOICE_S, EASE)
                    if item:
                        self._menu_tw.go((key.id, "left"), to, MENU_SWITCH_S, EASE_OUT)
            self._base = None
            self.update()

    def set_dimmed(self, ids: frozenset[str]) -> None:
        """Keys that stay in place, drawn with a quiet label, and do nothing (the microphone in a password
        field)."""
        if ids != self.dimmed:
            self.dimmed = ids
            if self._hover is not None and self._hover.id in ids:
                self._hover = None
            self._base = None
            self.update()

    def set_tap_mark(self, mark: tuple[str, int] | None) -> None:
        """Multi-tap: the letter just typed is lit on its key while another press would change it,
        so it can be followed in a password field, which shows dots."""
        if mark != self.tap_mark:
            self.tap_mark = mark
            self._base = None
            self.update()

    def set_solid_ground(self, solid: bool) -> None:
        if solid != self.solid_ground:
            self.solid_ground = solid
            self._base = None
            self.update()

    def set_letter_hints(self, shown: bool) -> None:
        """Whether a letter key shows its Polish letter (ą on a) in the corner; Alt, a hold and a right
        click give it either way."""
        if shown != self.letter_hints:
            self.letter_hints = shown
            self._base = None
            self.update()

    def set_quiet(self, quiet: bool) -> None:
        """Keys in the named keys' shade with faint icons: the shortcut panel kept in the background of
        the keyboard."""
        if quiet != self.quiet:
            self.quiet = quiet
            self._base = None
            self.update()

    def set_shift_accent(self, on: bool) -> None:
        """Whether the Shift characters drawn over the symbols take the theme's accent colour."""
        if on != self.shift_accent:
            self.shift_accent = on
            self._base = None
            self.update()

    def set_look(self, theme: Theme, gap: float, font_scale: float) -> None:
        self.theme, self.gap, self.font_scale = theme, gap, font_scale
        self._widths.clear()
        self._layout()
        self.update()

    def row_units(self) -> float:
        """Width of the widest row, in key units."""
        return max((sum(k.width for k in row) for row in self._rows), default=0.0)

    def key_rect(self, key_id: str) -> QRectF | None:
        return next((rect for rect, key in self._cells if key.id == key_id), None)

    # --- geometry -----------------------------------------------------------

    def resizeEvent(self, event) -> None:
        self._layout()

    def _layout(self) -> None:
        self._cells = []
        self._base = None
        if not self._rows:
            return
        gap = self.gap
        if self._flow:
            self._layout_flow()
            return
        if self._menu_caps():
            self._layout_menu()
            return
        gap_x, gap_y = self._gaps()
        inset = self.inset
        self._notches = {}
        widest = max(sum(k.width for k in row) for row in self._rows)
        unit = (self.width() - 2 * inset + gap_x) / widest
        row_h = (self.height() - 2 * inset + gap_y) / sum(self._heights)   # a full row; a lower one is a share of it
        self._unit, self._row_h = unit, row_h
        self._tops, top = [], inset
        # key edges on whole pixels and whole-pixel gaps: rounded one by one (a keycap's face is), the gaps
        # between rows came out a pixel wider in some places than in others
        gx, gy = round(gap_x), round(gap_y)
        for r, (row, height) in enumerate(zip(self._rows, self._heights)):
            self._tops.append(top)
            x = inset + (widest - sum(k.width for k in row)) * unit / 2  # centre shorter rows
            below = self._heights[r + 1] if r + 1 < len(self._heights) else 0.0
            above = self._heights[r - 1] if r else 0.0
            for key in row:
                w = key.width * unit
                rise = row_h * above * key.up
                left, right = round(x), round(x + w) - gx
                upper, lower = round(top - rise), round(top + row_h * (height + below * key.down)) - gy
                self._cells.append((QRectF(left, upper, right - left, lower - upper), key))
                if rise and key.top_width:   # the part left of the rising one is cut out (the key above has it)
                    self._notches[id(key)] = (round(x + (key.width - key.top_width) * unit) - left,
                                              round(top) - upper)
                x += w
            top += row_h * height
        half = max(gap_x, gap_y) / 2 + 0.5  # the gaps belong to the nearest key, so no click is lost
        self._hit = [(rect.left() - half, rect.top() - half, rect.right() + half, rect.bottom() + half, key)
                     for rect, key in self._cells if key.enabled]

    def _menu_caps(self) -> bool:
        """The ⋯ menu of a keycap theme: laid out and drawn as the design, its changes animated."""
        return self.menu_style and self.theme.tactile

    def _menu_scale(self) -> float:
        return self.width() / MENU_W

    def _layout_menu(self) -> None:
        self._cells, _ = menu_geometry(self._rows, self._menu_scale())
        self._unit = self._row_h = 36 * self._menu_scale()
        self._tops = []
        self._hit = [(rect.left(), rect.top(), rect.right(), rect.bottom(), key)
                     for rect, key in self._cells if key.enabled]
        tw = self._menu_tw
        for _, key in self._cells:   # every key starts in its state, nothing fades in
            for prop in ("hover", "edge", "down"):
                tw.set((key.id, prop), 0.0)
            for prop in ("on", "left"):
                tw.set((key.id, prop), 1.0 if self.states.get(key.id) else 0.0)

    def _gaps(self) -> tuple[float, float]:
        """Space between keys across and down. Keycaps keep their edge inside the key, so rows need less
        (the design: 6 px across, 4 px under the edge); the shortcut panel is airier (7 and 6 px)."""
        if not self.theme.tactile or self.flat_tools or self.menu_style:
            return self.gap, self.gap
        if self.in_tray:
            return self.gap * 7 / 6, self.gap
        return self.gap, self.gap * ROW_GAP

    def _layout_flow(self) -> None:
        """One row: every key as wide as its label plus padding, shifted left by the scroll offset."""
        height = float(self.height())
        self._unit, self._row_h = height, height
        font = text_font()
        font.setPixelSize(round(self._word_px(max(8.0, height * self.text_ratio * self.font_scale))))
        metrics = QFontMetricsF(font)
        if self._tray():   # the design: each word as wide as its text, close together from the left
            pad, least, gap, start = height * TRAY_WORD_PAD, height * 0.75, height * TRAY_WORD_GAP, height * 0.1
        else:
            pad, least, gap, start = height * 0.42, height * 1.5, self.gap, 0.0
        keys = self._rows[0]
        lead = height * LEAD_ICON * 1.4   # an icon before the label and its gap
        widths = [metrics.horizontalAdvance(key.label) + pad if key.joined else
                  max(least, metrics.horizontalAdvance(key.label) + 2 * pad + (lead if leads(key) else 0))
                  for key in keys]
        gaps = [0.0 if key.joined else gap for key in keys[1:]]
        self._content = sum(widths) + sum(gaps) + 2 * start
        self._scroll = max(0.0, min(self._scroll, self._content - self.width()))
        x = start - self._scroll
        # one key drawn in two parts: the inner sides of a key and the one joined to it stay open
        self._seams = {}
        for i, (key, width) in enumerate(zip(keys, widths)):
            if key.joined and i:
                x -= gap
                self._seams[id(key)] = "left"
                self._seams[id(keys[i - 1])] = "right"
            self._cells.append((QRectF(x, 0, width, height), key))
            x += width + gap
        half = gap / 2 + 0.5
        self._hit = [(rect.left() - half, 0.0, rect.right() + half, height, key)
                     for rect, key in self._cells if key.enabled]

    # --- arrows of a flowing row ----------------------------------------------

    def _arrows(self) -> tuple[bool, bool]:
        """Whether the left and the right arrow show: only where the row goes on."""
        if not self._flow or self._content <= self.width():
            return False, False
        return self._scroll > 0.5, self._scroll < self._content - self.width() - 0.5

    def _arrow_at(self, pos) -> int:
        if not self._flow:
            return 0
        left, right = self._arrows()
        width = self.height() * ARROW_WIDTH
        if left and pos.x() < width:
            return -1
        if right and pos.x() >= self.width() - width:
            return 1
        return 0

    def _arrow_rect(self, direction: int) -> QRectF:
        width = self.height() * ARROW_WIDTH
        return QRectF(0 if direction < 0 else self.width() - width, 0, width, self.height())

    def _set_arrow(self, direction: int) -> None:
        if direction == self._arrow:
            return
        if self._arrow:
            self.update(self._arrow_rect(self._arrow).toAlignedRect())
        self._arrow, self._arrow_since = direction, time.monotonic()
        if direction:
            self._arrow_timer.start(ARROW_FRAME_MS)
            self.update(self._arrow_rect(direction).toAlignedRect())
        else:
            self._arrow_timer.stop()

    def _arrow_scroll(self) -> None:
        """A frame of scrolling while the cursor rests on an arrow; at the end of the row the arrow goes."""
        direction = self._arrow
        if not direction or not self._arrows()[direction > 0]:
            self._set_arrow(0)
            return
        if time.monotonic() - self._arrow_since >= ARROW_DELAY_S:
            self._scroll_to(self._scroll + direction * self.height() * ARROW_STEP)

    def _paint_arrows(self, p: QPainter, icon_font: QFont) -> None:
        t = self.theme
        for direction, shown in zip((-1, 1), self._arrows()):
            if not shown:
                continue
            rect = self._arrow_rect(direction)
            if self._tray():   # a small raised key in the tray, like the words' chip; the words slide under it
                p.save()
                p.setClipRect(rect, Qt.ClipOperation.IntersectClip)
                p.fillRect(rect, QColor(*t.tint, 255))   # outside the tray's rounded corners too
                paint_tray(p, self._tray_rect(), t, TRAY_RADIUS)
                p.restore()
                lit = self._arrow == direction
                # nearly the bar's whole height (36 px of 40), the caret in the text's colour: easy to see and hit
                pill = rect.adjusted(rect.width() * ARROW_MARGIN, rect.height() * ARROW_MARGIN,
                                     -rect.width() * ARROW_MARGIN, -rect.height() * ARROW_MARGIN)
                face = self._paint_cap(p, pill, min(7.0, pill.height() / 4), t.key_hover if lit else t.key,
                                       t.edge_hover if lit else t.edge, 0.0, None)
                side = face.height() * ARROW_ICON
                ink = t.accent if lit else t.text
                p.drawPixmap(QPointF(face.center().x() - side / 2, face.center().y() - side / 2),
                             self._icon(PANEL + ("chevron-right" if direction > 0 else "chevron-left"), side, ink))
                continue
            p.fillRect(rect, self._ground())   # the words slide under it
            pill = rect.adjusted(2, 3, -2, -3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t.key_hover if self._arrow == direction else t.key_special)
            p.drawRoundedRect(pill, min(6.0, pill.height() / 3), min(6.0, pill.height() / 3))
            font = QFont(icon_font)
            font.setPixelSize(max(8, round(rect.height() * 0.42)))
            p.setFont(font)
            p.setPen(t.accent if self._arrow == direction else t.text)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, ICON_CHEVRONS[direction > 0])

    def _scroll_to(self, offset: float) -> None:
        offset = max(0.0, min(offset, self._content - self.width()))
        if abs(offset - self._scroll) >= 0.5:
            self._scroll = offset
            self._layout()
            self.update()

    def wheelEvent(self, event) -> None:
        if not self._flow:   # a grid does not scroll
            event.accept()
            return
        delta = event.angleDelta().y() or event.angleDelta().x()
        self._scroll_to(self._scroll - delta / 120 * self.height() * 2.5)   # one notch: about two words
        self._hover = self._key_at(event.position())
        event.accept()

    def _key_at(self, pos) -> Key | None:
        # called for every mouse move, hundreds of times a second: plain number comparisons only
        if self._flow and self._arrow_at(pos):
            return None   # an arrow lies over the words there
        x, y = pos.x(), pos.y()
        for left, top, right, bottom, key in self._hit:
            if left <= x < right and top <= y < bottom:
                return None if key.id in self.dimmed else key   # a dimmed key takes no hover, click or rest
        return None

    # --- mouse --------------------------------------------------------------

    def mouseMoveEvent(self, event) -> None:
        if self._ster_from is not None:   # no key lights up or clicks itself under the steering cursor
            self._ster_move(event.position())
            return
        if self._tracing:
            self._trace_move(event.position())
            return
        if self._flow and self._drag is None:
            self._set_arrow(self._arrow_at(event.position()))
        if self._drag is not None:  # a flowing row is dragged sideways with the button down
            start_x, start_scroll, dragging = self._drag
            moved = event.position().x() - start_x
            if dragging or abs(moved) > DRAG_START_PX:
                self._drag = (start_x, start_scroll, True)
                self._hover = self._pressed = None
                self._scroll_to(start_scroll - moved)
                return
        if self._popup is not None:  # choosing among a key's alternatives: only the choice follows the cursor
            chosen = self._popup_at(event.position())
            if chosen != self._popup_choice:
                self._popup_choice = chosen
                self.update()
            return
        if self._trail is not None and self._pressed is not None:
            pos = event.position()
            last = self._trail[-1]
            if abs(pos.x() - last.x()) + abs(pos.y() - last.y()) >= 2:  # skip sub-pixel jitter
                self._trail.append(pos)
                self._trail_times.append(time.monotonic())
            start = self._trail[0]
            far = abs(pos.x() - start.x()) + abs(pos.y() - start.y()) > self._unit * SWIPE_START_UNITS
            if not self._swiping and far and self._key_at(pos) is not self._pressed and not self._hold_fired:
                self._swiping = True
                self._hover = None  # no key lights up under a swipe
                self._hold.stop()
                self._trail_from, self._trail_area = 0, QRectF()
                self._fade.start(TRAIL_FRAME_MS)
                self.update()
                if self.preview_swipe:
                    self._preview.start(SWIPE_PREVIEW_MS)
            if self._swiping:
                if self.drop_target is not None and (pos.y() < 0 or last.y() < 0):
                    self.drop_target(self.mapToGlobal(pos), False)
                return  # the frame timer repaints; a move only adds a point
        key = self._key_at(event.position())
        if key is not self._hover:
            previous, self._hover = self._hover, key
            self._update_keys(previous, key)
            self._hover_moved()
        elif self._still_at is not None and self._dwell_key is None:
            self._dwell_arm()   # the cursor may have moved far enough now

    def leaveEvent(self, event) -> None:
        self._trace_cancel()   # out of the keyboard: the swipe by resting is dropped
        self._set_arrow(0)
        if self._hover is not None:
            previous, self._hover = self._hover, None
            self._update_keys(previous)
            self._hover_moved()

    def mousePressEvent(self, event) -> None:
        if event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            return
        if self._ster_from is not None:   # a click while steering by rest ends it, and clicks nothing
            self._ster_end()
            return
        self._trace_cancel()
        arrow = self._arrow_at(event.position()) if event.button() == Qt.MouseButton.LeftButton else 0
        if arrow:   # most of a width that way; the arrow itself is never pressed
            self._pressed, self._drag = None, None
            self._scroll_to(self._scroll + arrow * self.width() * 0.8)
            return
        key = self._key_at(event.position())
        self._pressed = self._hover = key
        if self._ghost is not None:   # a new press: the last swipe's comet goes at once
            self._ghost = None
            self._fade.stop()
            self.update(self._trail_area.toAlignedRect())
        self._dwell_stop()
        self._dwell_spent = key.id if key is not None else ""   # clicked by hand: no auto-click on top of it
        self._tip.stop()
        hide_tip()
        self._note_click(key, event.position())
        self._pressed_right = event.button() == Qt.MouseButton.RightButton
        self._hold_fired = False
        self._swiping = False
        if key is not None and key.kind == "ster" and not self._pressed_right:
            self._trail = None
            self._ster_begin(key, event.position(), rest=False)
            return
        # a drag that starts on a letter and leaves it becomes a swipe
        # or on a symbol beside a letter (, . ; - next to m, l, p): a fast swipe often lands there; it then
        # starts on the nearest letter (_swipe_trail)
        can_swipe = (self.swipe_enabled and key is not None and not self._pressed_right
                     and (self._swipeable(key) or self._letter_near(key, event.position()) is not None))
        self._trail = [event.position()] if can_swipe else None
        self._trail_times = [time.monotonic()]
        scrollable = self._flow and not self._pressed_right and self._content > self.width()
        self._drag = (event.position().x(), self._scroll, False) if scrollable else None
        if key and key.repeat:
            self.activated.emit(key, self._pressed_right)
            self._repeat.start(REPEAT_DELAY_MS)
        elif key and key.hold_value and not self._pressed_right:
            self._hold.start(self.hold_ms)   # a click sends the value on release, a hold the hold value
        elif key and (key.options and self.macro_keys is None or key.kind == "mod") and not self._pressed_right:
            self._hold.start(self.hold_ms)   # a hold on a modifier locks it (Caps Lock on Shift)
        elif key and self._pressed_right and len(key.options) > 1 and self._popup_default(key) is None:
            # the right button on a key like &123 opens its row of symbols at once, without the hold
            self._hold_fired = True
            self._popup = (key, key.options, self._popup_cells(key))
            self._popup_choice = None
        self.update()

    # A fast second click on the same key arrives as a double click; it is a normal press.
    mouseDoubleClickEvent = mousePressEvent

    def mouseReleaseEvent(self, event) -> None:
        if self._ster_from is not None and not self._ster_rest:
            self._pressed = None
            self._ster_end()
            return
        key, self._pressed = self._pressed, None
        drag, self._drag = self._drag, None
        if drag is not None and drag[2]:   # the row was scrolled, nothing was clicked
            self._hover = self._key_at(event.position())
            self.update()
            return
        self._repeat.stop()
        self._hold.stop()
        trail, self._trail = self._trail, None
        if self._swiping and trail and self.show_trail:   # the comet goes on drawing itself in for a moment
            self._ghost = (trail[self._trail_from:], self._trail_times[self._trail_from:])
        else:
            self._fade.stop()
        self.update()
        if self._popup is not None:
            options, choice = self._popup[1], self._popup_choice
            self._popup = None
            self._hover = self._key_at(event.position())
            if key is not None and choice is not None:
                self.chosen.emit(key, options[choice])
            return
        if self._swiping:
            self._swiping = False
            self._preview.stop()
            self._hover = self._key_at(event.position())
            if (self.drop_target is not None and event.position().y() < 0
                    and self.drop_target(self.mapToGlobal(event.position()), True)):
                return
            if key is not None and trail and self._unit > 0:
                self.swipe_times = list(self._trail_times)
                self.swiped.emit(self._swipe_path(self._swipe_trail(key, trail)))
            return
        # a letter that can start a swipe is typed even if the cursor slipped just off it
        on_key = self._key_at(event.position()) is key or trail is not None
        if key and not key.repeat and not self._hold_fired and on_key:
            self.activated.emit(key, self._pressed_right)

    def _note_click(self, key: Key | None, pos: QPointF | None) -> None:
        """Where in its key a click falls (see click_at); the gap around a key belongs to it."""
        self.click_at = None
        if key is not None and pos is not None and key.kind in ("t9", "char"):
            rect = self.key_rect(key.id)
            if rect is not None and rect.width() > 0 and rect.height() > 0:
                centre = rect.center()
                self.click_at = ((pos.x() - centre.x()) / (rect.width() + self.gap),
                                 (pos.y() - centre.y()) / (rect.height() + self.gap))

    def _swipe_path(self, trail: list) -> list[tuple[float, float]]:
        """A trail in key units, the same space the decoder's key centres live in."""
        return [(p.x() / self._unit, self._in_rows(p.y())) for p in trail]

    def in_units(self, pos: QPointF) -> tuple[float, float]:
        """A global position in key units, also outside the grid."""
        return self._swipe_path([self.mapFromGlobal(pos)])[0]

    def _preview_tick(self) -> None:
        """The path so far of the swipe under way; empty once it was dropped without a release."""
        if not self._swiping or not self._trail or self._unit <= 0:
            self._preview.stop()
            self.swipe_moved.emit([])
        elif self._trail[-1].y() >= 0:   # above the grid the cursor is choosing from the bar
            self.swipe_moved.emit(self._swipe_path(self._swipe_trail(self._pressed, self._trail)))

    def _letter_near(self, key: Key | None, pos: QPointF) -> QPointF | None:
        """Centre of the letter nearest to a press on a symbol key, if one is within SYMBOL_START_UNITS;
        None for any other key."""
        if (key is None or self.macro_keys is not None or key.kind != "char" or len(key.value) != 1
                or key.value.isalpha() or self._unit <= 0):
            return None
        best, limit = None, (SYMBOL_START_UNITS * self._unit) ** 2
        for rect, other in self._cells:
            if other.kind == "char" and len(other.value) == 1 and other.value.isalpha():
                c = rect.center()
                d = (c.x() - pos.x()) ** 2 + (c.y() - pos.y()) ** 2
                if d < limit:
                    best, limit = c, d
        return best

    def _swipe_trail(self, key: Key | None, trail: list) -> list:
        """A swipe's trail as the decoder gets it: one begun on a symbol starts on the nearest letter."""
        start = None if key is None or self._swipeable(key) else self._letter_near(key, trail[0])
        return trail if start is None else [start, *trail[1:]]

    def point_at(self, pos: QPointF | None) -> Key | None:
        """Light the key at a position (None: no key), for a drag that began on another grid."""
        key = self._key_at(pos) if pos is not None else None
        if key is not self._hover:
            previous, self._hover = self._hover, key
            self._update_keys(previous, key)
        return key

    def _on_hold(self) -> None:
        """The key was held long enough: type the alternative now, the release adds nothing."""
        key = self._pressed
        if key is None or key is not self._hover:
            return
        self._hold_fired = True
        self.update()
        if key.hold_value:
            self._hold_count = 1
            self.activated.emit(replace(key, value=key.hold_value), False)
            self._repeat.start(hold_wait(1))
            return
        if key.kind == "mod":
            self.activated.emit(replace(key, kind="mod_lock"), False)
            return
        if len(key.options) > 1:
            # several alternatives: show them under the key; the one the button is released on is typed
            self._popup = (key, key.options, self._popup_cells(key))
            self._popup_choice = self._popup_default(key)
            self._trail = None   # moving to an option must not start a swipe
            return
        self.activated.emit(key, True)

    def _popup_cells(self, key: Key) -> list[QRectF]:
        """One cell per alternative, the first right under the key (above it in the bottom row)."""
        rect = self.key_rect(key.id)
        count = len(key.options)
        width = min(rect.width(), self._unit - self.gap)   # cells of a wide T9 field are one key wide
        x = max(0.0, min(rect.left(), self.width() - count * (width + self.gap) + self.gap))
        y = rect.bottom() + self.gap
        if y + rect.height() > self.height():
            y = rect.top() - self.gap - rect.height()
        return [QRectF(x + i * (width + self.gap), y, width, rect.height()) for i in range(count)]

    def _popup_at(self, pos) -> int | None:
        """Index of the alternative under the cursor; the key itself stands for the first; None cancels."""
        key, _, cells = self._popup
        half = self.gap / 2 + 0.5
        for i, cell in enumerate(cells):
            if cell.adjusted(-half, -half, half, half).contains(pos):
                return i
        return self._popup_default(key) if self._key_at(pos) is key else None

    @staticmethod
    def _popup_default(key: Key) -> int | None:
        """What releasing on the key itself picks: the first option of a character key, nothing on
        keys that do something else when clicked (the symbols key with its row of quick symbols)."""
        return 0 if key.kind in ("char", "t9", "marks") else None

    def _on_repeat(self) -> None:
        if self._pressed is None:
            self._repeat.stop()
            return
        key = self._pressed
        if key.hold_value:   # held: the hold value again, at its own pace
            self._hold_count += 1
            self._repeat.setInterval(hold_wait(self._hold_count))
            self.activated.emit(replace(key, value=key.hold_value), False)
            return
        self._repeat.setInterval(REPEAT_INTERVAL_MS)
        self.activated.emit(key, self._pressed_right)

    # --- painting -----------------------------------------------------------

    def _in_rows(self, y: float) -> float:
        """A height in pixels as rows: row r spans r to r + 1, however high it is drawn (swipe units)."""
        r = max(0, next((i for i in range(len(self._tops) - 1, -1, -1) if y >= self._tops[i]), 0))
        return r + (y - self._tops[r]) / (self._row_h * self._heights[r]) if self._tops else y / self._row_h

    def _key_height(self) -> float:
        """Height of a key of a full row: labels have the same size in a lower row."""
        return self._row_h if self._flow else self._row_h - self._gaps()[1]

    def _animated(self) -> bool:
        """Hover and press animate: keycaps, and the words in the suggestion tray."""
        return self._caps() or self._tray()

    def _caps(self) -> bool:
        """The keys of this grid are keycaps (not the suggestion bar, the top strip or the menu)."""
        return self.theme.tactile and not (self._flow or self.flat_tools or self.menu_style)

    def _edge_px(self) -> float:
        """Height of a keycap's lower edge, and how far a press slides the cap down (0: flat keys)."""
        return max(2.0, min(4.0, self._key_height() * CAP_EDGE)) if self.theme.tactile else 0.0

    def _fonts(self, key_h: float) -> tuple[float, float, QFont, QFont, QFont]:
        caps = self._caps()
        radius = min(10.0, key_h * CAP_RADIUS) if caps else min(6.0, key_h / 4)
        size = max(8.0, key_h * self.text_ratio * self.font_scale * (CAP_TEXT if caps else 1.0))
        icon_font = QFont(ICON_FONT)
        icon_font.setPixelSize(round(size * 0.95))
        hint_font = text_font()
        hint_font.setPixelSize(max(7, round(size * HINT_SIZE)))
        hint_font.setWeight(HINT_WEIGHT)
        return radius, size, text_font(), icon_font, hint_font

    def _base_layer(self) -> QPixmap:
        """Every key in its resting look, rendered once and reused until something about the keys changes.

        Painting 50 keys with their labels is the expensive part of a repaint. Mouse movement alone
        (a hover moving on, a swipe trail growing) must not pay for it again and again.
        """
        if self._base is None:
            ratio = self.devicePixelRatioF()
            base = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
            base.setDevicePixelRatio(ratio)
            base.fill(Qt.GlobalColor.transparent)
            p = QPainter(base)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            fonts = self._fonts(self._key_height())
            if self._tray() or self._own_tray():
                paint_tray(p, self._tray_rect(), self.theme, TRAY_RADIUS if self._tray() else 14.0)
            for band in self._bands():
                self._paint_group(p, band)
            self._painting_base = True   # every key at rest, whatever animation is under way
            try:
                for rect, key in self._cells:
                    self._paint_key(p, rect, key, fonts, hover=False, pressed=False)
            finally:
                self._painting_base = False
            if self._plain_words():   # short dividers in the gaps between words
                faint, strong = QPen(self._faint(0.18), 1), QPen(self._faint(0.5), 1.5)
                for (left, before), (right, key) in zip(self._cells, self._cells[1:]):
                    if key.joined:
                        continue
                    # a longer, darker one where the other readings of a swipe end and the next words begin
                    turn = before.special and before.kind == "suggestion" and key.kind == "suggestion" and not key.special
                    if not turn and self._tray():
                        continue
                    p.setPen(strong if turn else faint)
                    x, inset = (left.right() + right.left()) / 2, left.height() * (0.18 if turn else 0.3)
                    p.drawLine(QPointF(x, left.top() + inset), QPointF(x, left.bottom() - inset))
            p.end()
            self._base = base
        return self._base

    def _live_cells(self) -> list[tuple[QRectF, Key]]:
        """Keys that currently look different from the base layer: under the cursor, pressed, or still
        animating out of either."""
        pressed = self._pressed if not self._swiping else None
        lit = self._trace_key if self._tracing else self._ster_key
        moving = set(self._glows) | set(self._springs)
        menu = self._menu_caps()
        if self._hover is None and pressed is None and lit is None and not moving and not menu:
            return []
        return [(rect, key) for rect, key in self._cells
                if key is self._hover or key is pressed or key is lit or id(key) in moving
                or (menu and self._menu_tw.busy(key.id))]

    def _hover_moved(self) -> None:
        """The key under the cursor changed: drop the tooltip, and time a new one if the key has one."""
        self._tip.stop()
        hide_tip()
        self._dwell_arm()
        # with auto-click a tooltip would cover the progress bar; not while paused, nor on the pause key,
        # whose look alone does not say what it is
        quiet = self.dwell_ms and not self.dwell_paused and self._hover is not None and self._hover.id != AUTOCLICK_KEY
        if self._hover is not None and self._tip_of(self._hover) and self._pressed is None and not quiet:
            self._tip.start(TIP_DELAY_MS)

    def _tip_of(self, key: Key) -> str:
        """The tooltip of a key: its own, or with Fn the whole name of the macro a letter runs (the key
        has room for a few words only)."""
        if self.macro_keys is not None and key.kind == "char" and key.value in self.macro_keys:
            return self.macro_keys[key.value]
        return key.tip

    # --- auto-click ---------------------------------------------------------

    def _dwell_arm(self) -> None:
        """The key under the cursor changed: start timing a rest on it, if auto-click is on and the key may
        be clicked so. A key clicked last needs the cursor to leave it first."""
        key = self._hover
        if self._tracing:   # the trace times its rests itself, by distance, not by key
            return
        if KeyGrid._steering is not None:   # Ster steers by rest: the cursor crosses keys, clicking none
            self._dwell_stop()
            return
        if key is None or key.id != self._dwell_spent:
            self._dwell_spent = ""
        if self._dwell_key is not None and key is not self._dwell_key:
            self._dwell_stop()
        if (not self.dwell_ms or key is None or key is self._dwell_key or self._pressed is not None
                or self._popup is not None or key.id == self._dwell_spent
                or (self.dwell_paused and key.id != AUTOCLICK_KEY)):
            return
        if self._still_at is not None:
            if (QCursor.pos() - self._still_at).manhattanLength() < DWELL_MOVE_PX:
                return
            self._still_at = None
        self._dwell_count = 0
        self._dwell_start(key, self.dwell_ms * (2 if self._acts_outside(key) else 1))

    def _acts_outside(self, key: Key) -> bool:
        """A key whose click does more than type: a panel shortcut, a macro, a git command, an action on
        selected text. Auto-click waits twice as long on it."""
        return key.kind in ACTION_KINDS or (self.macro_keys is not None and key.kind == "char")

    def _dwell_start(self, key: Key, wait: int) -> None:
        self._dwell_key, self._dwell_from, self._dwell_wait = key, time.monotonic(), wait
        self._dwell.start(wait)
        self._dwell_frames.start(DWELL_FRAME_MS)

    def _dwell_stop(self) -> None:
        key, self._dwell_key = self._dwell_key, None
        self._dwell.stop()
        self._dwell_frames.stop()
        if key is not None:
            self._update_keys(key)

    def _on_dwell(self) -> None:
        """The cursor rested long enough: a left click. A modifier rested on once more locks (as a double
        click would); Backspace, arrows and Del go on repeating (Backspace: characters, or words with
        dwell_back_words, after the first character); any other key waits for the cursor to leave,
        or with dwell_repeat (letters, digits, space) for a rest twice as long."""
        key = self._dwell_key
        self._dwell.stop()
        if self._tracing:   # timed by distance from where the rest began, whatever key is under it
            self._trace_end()
            return
        if key is None or key is not self._hover or self._pressed is not None:
            self._dwell_stop()
            return
        if self.dwell_swipe and self.swipe_enabled and self._swipeable(key):
            self._trace_start(key)
            return
        if key.kind == "ster":   # a rest on Ster: it steers until a rest in the middle or a move far out
            self._dwell_stop()
            self._ster_begin(key, self._cursor_here() or self.key_rect(key.id).center(), rest=True)
            return
        self._dwell_count += 1
        self._dwell_spent = key.id
        self._dwell_frames.stop()
        self._update_keys(key)
        lock = key.kind == "mod" and self._dwell_count == 2
        sent = key
        self._note_click(key, self._cursor_here())
        if key.id == "back" and self._dwell_count > 1:   # resting on Backspace: characters or words, as chosen
            sent = replace(key, value="back_word" if self.dwell_back_words else "back")
        self.activated.emit(replace(key, kind="lock") if lock else sent, False)
        if self._hover is not key:   # the click rebuilt the rows (a suggestion picked): this rest is over
            self._dwell_key = None
            return
        if key.kind == "mod" and self._dwell_count == 1:
            self._dwell_start(key, self.dwell_ms)
        elif (key.repeat or key.hold_value) and self._dwell_count <= DWELL_REPEAT_MAX:
            self._dwell_start(key, max(DWELL_REPEAT_MIN_MS, self.dwell_ms // 2))
        elif self.dwell_repeat and (key.kind in ("char", "t9", "marks") or key.id == "space"):   # typing keys only
            self._dwell_start(key, 2 * self.dwell_ms)
        else:
            self._dwell_key = None

    def _swipeable(self, key: Key) -> bool:
        """A key a swipe can start on: a letter, or a T9 field; not while Fn turns the keys into macros."""
        return self.macro_keys is None and (key.kind == "t9" or key.kind == "char" and len(key.value) == 1
                                            and key.value.isalpha())

    # --- Ster ---------------------------------------------------------------
    # Held down (or rested on, with auto-click), the knob key steers: the cursor's offset from where it began
    # goes out as ster_moved, the controller moves the caret or scrolls by it. Drawn: rings of the zones.

    @property
    def steering(self) -> bool:
        return self._ster_from is not None

    def _ster_begin(self, key: Key, at: QPointF, rest: bool) -> None:
        self._ster_key, self._ster_from, self._ster_at, self._ster_rest = key, QPointF(at), QPointF(at), rest
        self._ster_out, self._ster_since, self._ster_held = False, time.monotonic(), False
        self._tip.stop()
        hide_tip()
        if rest:
            KeyGrid._steering = self
            self._ster_poll.start(STER_POLL_MS)
        else:
            self._ster_hold.start(self.hold_ms)
        self.ster_started.emit(rest)
        self._ster_repaint()

    def _ster_move(self, pos: QPointF) -> None:
        if self._ster_from is None or self._unit <= 0:
            return
        self._ster_at = QPointF(pos)
        dx, dy = self._ster_offset()
        if not self._ster_out and (dx * dx + dy * dy) ** 0.5 >= self.ster_zones[0]:
            self._ster_out, self._ster_since = True, time.monotonic()
        self.ster_moved.emit(dx, dy)
        self._ster_repaint()

    def _ster_offset(self) -> tuple[float, float]:
        if self._ster_from is None or self._unit <= 0:
            return 0.0, 0.0
        return ((self._ster_at.x() - self._ster_from.x()) / self._unit,
                (self._ster_at.y() - self._ster_from.y()) / self._unit)

    def _ster_tick(self) -> None:
        """Steering by rest: follow the cursor wherever it is, and end on a rest in the dead zone after
        leaving it, on a move far past the last ring, or when the cursor never leaves the dead zone."""
        if self._ster_from is None:
            self._ster_poll.stop()
            return
        self._ster_move(QPointF(self.mapFromGlobal(QCursor.pos())))
        dx, dy = self._ster_offset()
        distance = (dx * dx + dy * dy) ** 0.5
        dead, _, far = self.ster_zones
        now = time.monotonic()
        if distance > far + STER_LEAVE_UNITS:
            self._ster_end()
        elif distance >= dead:
            self._ster_out, self._ster_since = True, now
        elif now - self._ster_since >= (max(self.dwell_ms, 300) / 1000 if self._ster_out else STER_IDLE_S):
            self._ster_end()

    def _ster_held_long(self) -> None:
        if self._ster_from is not None:
            self._ster_held = True
            self._ster_repaint()

    def stop_steering(self) -> None:
        self._ster_end()

    def _ster_end(self) -> None:
        if self._ster_from is None:
            return
        key = self._ster_key
        self.ster_showed = self._ster_veiled()   # the indicator was up: no hint needed after it
        self._ster_from, self._ster_key, self.ster_label = None, None, ""
        self._ster_poll.stop()
        self._ster_hold.stop()
        if KeyGrid._steering is self:
            KeyGrid._steering = None
        self._dwell_spent = key.id if key is not None else ""   # no new rest on it before the cursor leaves
        self._ster_repaint()
        self._update_keys(key)
        here = self._cursor_here()
        self._hover = self._key_at(here) if here is not None else None
        self.ster_ended.emit()

    def set_ster_label(self, label: str) -> None:
        if label != self.ster_label:
            self.ster_label = label
            self._update_keys(self._ster_key)
            self._ster_repaint()

    def show_key_tip(self, key_id: str, text: str) -> None:
        """A tooltip over a key, now (Ster's hint after a click)."""
        rect = self.key_rect(key_id)
        if rect is None:
            return
        rect = rect.toAlignedRect()
        rect.moveTopLeft(self.mapToGlobal(rect.topLeft()))
        show_tip(self.theme, text, rect, bool(getattr(self.window(), "capture_hidden", False)))

    def _ster_veiled(self) -> bool:
        """Held: once the cursor left the dead zone or after hold_ms (a plain click shows nothing); by rest
        at once, as nothing else says that steering began."""
        return self._ster_from is not None and (self._ster_out or self._ster_rest or self._ster_held)

    def _ster_repaint(self) -> None:
        veiled = self._ster_veiled()
        if self.ster_overlay is not None:
            self.ster_overlay.update()
        if veiled != self._ster_veil_shown:   # the veil comes or goes over every key
            self._ster_veil_shown = veiled
            self._ster_area = self._ster_overlay_rect()
            self.update()
            # only scrolling needs the window behind it seen; moving the caret keeps the keyboard as it is
            # (the user types on right after, 2026-12-11)
            self.see_through.emit(veiled and self.ster_scroll)
            return
        area = self._ster_overlay_rect()
        self.update(area.united(self._ster_area).toAlignedRect())
        self._ster_area = area

    def _ster_overlay_rect(self) -> QRectF:
        if self._ster_from is None:
            return QRectF()
        reach = self.ster_zones[2] * self._unit + 4
        c = self._ster_from
        rings = QRectF(c.x() - reach, c.y() - reach - self._unit * 0.6, 2 * reach, 2 * reach + self._unit * 0.6)
        dot = QRectF(self._ster_at.x() - 10, self._ster_at.y() - 10, 20, 20)
        # the pill above it and the shadow under it too
        hud = self._hud_rect().adjusted(-70, -self._unit * 0.7 - 14, 70, 14)
        return rings.united(dot).united(hud)

    def _ster_home(self) -> QPointF:
        """The middle of the Ster key: the disc and the cross stand over it, wherever it was grabbed (the
        offset is still taken from where it was grabbed)."""
        rect = self.key_rect(self._ster_key.id) if self._ster_key is not None else None
        return rect.center() if rect is not None else (self._ster_from or QPointF())

    def _hud_room(self) -> QRectF:
        """Where the indicator may be drawn, in this grid's coordinates: the whole window when it has an
        overlay (ster_overlay), else the grid itself."""
        overlay = self.ster_overlay
        if overlay is None:
            return QRectF(self.rect())
        at = overlay.mapFromGlobal(self.mapToGlobal(QPoint(0, 0)))   # a sibling: mapTo needs a parent
        return QRectF(overlay.rect()).translated(-at.x(), -at.y())

    def _hud_scale(self) -> float:
        """How much larger than STER_CELL / STER_HUD_RADIUS the indicator is drawn: up to STER_HUD_SCALE,
        as far as the room above the knob allows (a small window keeps it at 1)."""
        unit, room = self._unit, self._hud_room()
        if self.ster_scroll:
            width = height = 2 * STER_HUD_RADIUS * unit
        else:
            width, height = 7.4 * STER_CELL * unit, 5.4 * STER_CELL * unit
        pill = unit * 0.3 + 24   # the label above it
        above = self._ster_home().y() - unit * 0.55 - pill - room.top() - 4
        return max(1.0, min(STER_HUD_SCALE, above / height, (room.width() - 8) / width))

    def _hud_x(self, width: float) -> float:
        """The indicator's middle: over the knob, moved in so that all of it stays in the room."""
        room, x = self._hud_room(), self._ster_home().x()
        return min(max(x, room.left() + width / 2 + 4), room.right() - width / 2 - 4)

    def _hud_rect(self) -> QRectF:
        """Where the disc (scrolling) or the cross (text) goes: above the knob."""
        if self.ster_scroll:
            centre, radius = self._scroll_hud()
            return QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)
        cell = self._unit * STER_CELL * self._hud_scale()
        width, height = 7.4 * cell, 5.4 * cell
        bottom = self._ster_home().y() - self._unit * 0.55
        return QRectF(self._hud_x(width) - width / 2, bottom - height, width, height)

    def _scroll_hud(self) -> tuple[QPointF, float]:
        """Centre and radius of the scrolling disc: above the knob (Ster is in the bottom row: arrows
        around the knob itself lost the one pointing down)."""
        radius = self._unit * STER_HUD_RADIUS * self._hud_scale()
        c = self._ster_home()
        return QPointF(self._hud_x(2 * radius), c.y() - self._unit * 0.55 - radius), radius

    def _paint_ster(self, p: QPainter) -> None:
        """Text: the rings of the zones around where steering began. Scrolling: a disc above the knob
        with four arrows, the way it scrolls lit. A dot where the cursor is, a pill saying what moves."""
        t, c, unit = self.theme, self._ster_from, self._unit
        dx, dy = self._ster_offset()
        distance = (dx * dx + dy * dy) ** 0.5
        p.save()
        dead = self.ster_zones[0]
        label = self.ster_label
        if self.ster_scroll:
            centre, radius = self._scroll_hud()
            self._paint_scroll_hud(p, centre, radius, dx, dy, distance >= dead)
            label = label or "Przewijanie"
            top, mid = centre.y() - radius, centre.x()
        else:
            hud = self._hud_rect()
            self._paint_text_hud(p, hud, dx, dy)
            label = label or "Kursor"
            top, mid = hud.top(), hud.center().x()
        p.setPen(QPen(QColor(*t.tint), 2))   # where the cursor is: an accent dot, ringed off the keys
        p.setBrush(t.accent)
        p.drawEllipse(self._ster_at, 6.0, 6.0)
        p.setPen(Qt.PenStyle.NoPen)
        if label:   # in a pill above the dead zone, or above the disc
            font = text_font()
            font.setPixelSize(max(11, round(unit * 0.3)))
            font.setWeight(QFont.Weight.Bold)
            p.setFont(font)
            width = QFontMetricsF(font).horizontalAdvance(label) + 20
            height = font.pixelSize() + 10
            pill = QRectF(mid - width / 2, top - height - 6, width, height)
            p.setBrush(t.accent)
            p.drawRoundedRect(pill, height / 2, height / 2)
            p.setPen(t.accent_text)
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)
        p.restore()

    def _paint_text_hud(self, p: QPainter, hud: QRectF, dx: float, dy: float) -> None:
        """A cross like a D-pad: sideways characters, words, the line's start or end (one, two chevrons, a
        chevron at a bar), up and down lines and pages; what the offset moves now is lit. Rings of zones
        around the knob said little (2026-12-10)."""
        t = self.theme
        scale = self._hud_scale()
        cell = self._unit * STER_CELL * scale
        line = scale ** 0.6   # strokes grow less than the shape
        c = hud.center()
        arm = cell * 1.4
        cross = QPainterPath()
        cross.setFillRule(Qt.FillRule.WindingFill)   # the arms' overlap is filled, not a hole in the middle
        cross.addRoundedRect(QRectF(hud.left(), c.y() - arm / 2, hud.width(), arm), arm / 2, arm / 2)
        cross.addRoundedRect(QRectF(c.x() - arm / 2, hud.top(), arm, hud.height()), arm / 2, arm / 2)
        cross = cross.simplified()
        self._paint_hud_plate(p, cross, line)
        dead, near, far = self.ster_zones
        horizontal = self.ster_axis == "x" if self.ster_axis else abs(dx) >= abs(dy)
        d = abs(dx) if horizontal else abs(dy)
        zone = 0 if d < dead else 1 if d < near else 2 if d < far else 3
        if not horizontal and zone:
            zone = 2 if zone == 3 else 1   # up and down: lines in zones 1 and 2, pages in 3
        sign = (1 if dx > 0 else -1) if horizontal else (1 if dy > 0 else -1)
        lit = ((sign, 0) if horizontal else (0, sign), zone) if zone else None
        dot = QColor(t.text)
        dot.setAlphaF(0.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot)
        p.drawEllipse(c, cell * 0.12, cell * 0.12)
        marks = [((ux, 0), slot) for ux in (-1, 1) for slot in (1, 2, 3)] + [((0, uy), slot) for uy in (-1, 1)
                                                                            for slot in (1, 2)]
        for (ux, uy), slot in marks:
            on = lit == ((ux, uy), slot)
            at = QPointF(c.x() + ux * slot * cell, c.y() + uy * slot * cell)
            if on:   # in an accent circle with a halo, as the way it scrolls is lit
                self._paint_lit(p, at, cell * 0.56)
                color = QColor(t.accent_text)
            else:
                color = QColor(t.text)
            kind = "bar" if slot == 3 else "double" if slot == 2 else "single"
            self._paint_chevron(p, at, ux, uy, cell * (0.4 if on else 0.36), kind, color,
                                (3.0 if on else 2.6) * line)

    def _paint_hud_plate(self, p: QPainter, shape: QPainterPath, line: float = 1.0) -> None:
        """The cross or the disc: in the window's colour over a soft shadow, with a thick accent rim, so it
        stands off the keys under it (a thin rim on the keys' own colour was hard to see, 2026-12-11)."""
        t = self.theme
        p.setPen(Qt.PenStyle.NoPen)
        below = QTransform.fromTranslate(0, 2)
        for grow, alpha in ((7.0, 0.07), (4.0, 0.10), (2.0, 0.16)):
            stroker = QPainterPathStroker()
            stroker.setWidth(2 * grow)
            p.setBrush(QColor(0, 0, 0, round(alpha * 255)))
            p.drawPath(below.map(stroker.createStroke(shape).united(shape)))
        p.setPen(QPen(t.accent, 3.2 * line))
        p.setBrush(QColor(*t.tint))
        p.drawPath(shape)

    def _paint_lit(self, p: QPainter, at: QPointF, radius: float) -> None:
        """The lit step or arrow: an accent circle in a faint accent halo."""
        halo = QColor(self.theme.accent)
        halo.setAlphaF(0.3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(at, radius * 1.3, radius * 1.3)
        p.setBrush(self.theme.accent)
        p.drawEllipse(at, radius, radius)

    @staticmethod
    def _paint_chevron(p: QPainter, at: QPointF, ux: int, uy: int, size: float, kind: str, color: QColor,
                       width: float) -> None:
        """A chevron pointing (ux, uy) centred at `at`; "double": two; "bar": one against a bar (the end)."""
        pen = QPen(color, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        along, across = QPointF(ux, uy), QPointF(-uy, ux)
        offsets = (-0.3, 0.3) if kind == "double" else (-0.15,) if kind == "bar" else (0.0,)
        for o in offsets:
            tip = at + along * (size * (0.5 + o))
            back = at + along * (size * (-0.5 + o))
            path = QPainterPath()
            path.moveTo(back + across * size * 0.6)
            path.lineTo(tip)
            path.lineTo(back - across * size * 0.6)
            p.drawPath(path)
        if kind == "bar":
            end = at + along * (size * 0.55)
            p.drawLine(end + across * size * 0.65, end - across * size * 0.65)

    def _paint_scroll_hud(self, p: QPainter, c: QPointF, radius: float, dx: float, dy: float, out: bool) -> None:
        """A disc in the window's colour with an accent rim and four arrows; the way it scrolls now is lit
        (rings of zones said nothing about scrolling, 2026-12-10); the pill says how fast."""
        t = self.theme
        disc = QPainterPath()
        disc.addEllipse(c, radius, radius)
        self._paint_hud_plate(p, disc, self._hud_scale() ** 0.6)
        at, size = radius * 0.34, radius * 0.4
        horizontal = self.ster_axis == "x" if self.ster_axis else abs(dx) > abs(dy)
        lit = ((-1, 0) if dx < 0 else (1, 0)) if horizontal else ((0, -1) if dy < 0 else (0, 1))
        p.setPen(Qt.PenStyle.NoPen)
        for ux, uy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            on = out and (ux, uy) == lit   # the way it scrolls: larger, in the accent; the others plainly visible
            length = size * (1.35 if on else 1.0)
            if on:   # a halo behind it
                halo = QColor(t.accent)
                halo.setAlphaF(0.25)
                p.setBrush(halo)
                p.drawEllipse(QPointF(c.x() + ux * (at + length * 0.45), c.y() + uy * (at + length * 0.45)),
                              length * 0.75, length * 0.75)
            tip = QPointF(c.x() + ux * (at + length), c.y() + uy * (at + length))
            base = QPointF(c.x() + ux * at, c.y() + uy * at)
            side = QPointF(-uy * length * 0.6, ux * length * 0.6)
            arrow = QPainterPath()
            arrow.moveTo(tip)
            arrow.lineTo(base + side)
            arrow.lineTo(base - side)
            arrow.closeSubpath()
            p.setBrush(QColor(t.accent) if on else QColor(t.text))
            p.drawPath(arrow)


    def _paint_ster_key(self, p: QPainter, rect: QRectF, key: Key) -> None:
        """An accent knob with a darker rim at its bottom, squares leaving it in four directions as in the
        keys' icons (no word: the user did not want one, 2026-12-10); while it steers the knob leans the way
        it steers."""
        t = self.theme
        h = rect.height()
        unit = min(h * 0.68, rect.width() * 0.8) / 24   # the icon's box of 24 units
        r = 5.2 * unit
        centre = rect.center()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(t.accent)
        for away, half in STER_SQUARES:
            away, half = away * unit, half * unit
            for dx, dy in ((away, 0), (-away, 0), (0, away), (0, -away)):
                p.drawRoundedRect(QRectF(centre.x() + dx - half, centre.y() + dy - half, 2 * half, 2 * half),
                                  half * 0.4, half * 0.4)
        if key is self._ster_key and self._ster_from is not None:
            dx, dy = self._ster_offset()
            distance = (dx * dx + dy * dy) ** 0.5
            if distance > 1e-6:
                lean = min(1.0, distance / self.ster_zones[2]) * h * 0.1
                centre += QPointF(dx / distance * lean, dy / distance * lean)
        p.setBrush(QColor(t.accent).darker(260))
        p.drawEllipse(centre, r, r)
        knob = QPainterPath()
        knob.addEllipse(centre, r, r)
        top = QPainterPath()
        top.addEllipse(centre - QPointF(0, r * 0.2), r, r)
        p.setBrush(t.accent)
        p.drawPath(knob.intersected(top))

    # --- swipe by resting ---------------------------------------------------

    def _trace_start(self, key: Key) -> None:
        """A rest on a letter: the swipe starts here. The trail shows whole until it ends, nothing fades."""
        at = self._cursor_here() or self.key_rect(key.id).center()
        self._tracing, self._trace_key = True, key
        self._trail, self._trail_times = [at], [time.monotonic()]
        self._swiping = True
        self._trail_from, self._trail_area = 0, QRectF()
        self._fade.start(TRAIL_FRAME_MS)
        self._dwell_frames.stop()
        self._trace_new_rest(at)
        self.update()

    def _trace_new_rest(self, at: QPointF) -> None:
        """The cursor moved on: time a rest from here; the bar on the key under it shows its progress."""
        self._trace_anchor, self._trace_rest = at, len(self._trail) - 1
        key = self._hover
        if key is not None:
            self._dwell_start(key, self.dwell_ms)
        else:
            self._dwell_key, self._dwell_from, self._dwell_wait = None, time.monotonic(), self.dwell_ms
            self._dwell.start(self.dwell_ms)

    def _trace_move(self, pos: QPointF) -> None:
        last = self._trail[-1]
        if abs(pos.x() - last.x()) + abs(pos.y() - last.y()) >= 2:
            self._trail.append(pos)
            self._trail_times.append(time.monotonic())
        key = self._key_at(pos)
        if key is not self._hover:
            previous, self._hover = self._hover, key
            if self._dwell_key is not None:
                self._dwell_key = key   # the countdown belongs to the key the cursor stands on
            self._update_keys(previous, key)
        anchor = self._trace_anchor
        if (pos.x() - anchor.x()) ** 2 + (pos.y() - anchor.y()) ** 2 > (self._unit * TRACE_REST_UNITS) ** 2:
            self._trace_new_rest(pos)

    def _trace_end(self) -> None:
        """The cursor rested again: the path up to this rest, with the rest itself as one point, goes to the
        decoder, thinned of its tremble. A path that never left the first letter types that letter."""
        trail, start_key, rest = self._trail or [], self._trace_key, self._trace_rest
        self._trace_cancel()
        if not trail or start_key is None or self._unit <= 0:
            return
        resting = trail[rest:]
        end = QPointF(sum(q.x() for q in resting) / len(resting), sum(q.y() for q in resting) / len(resting))
        path = trail[:rest] + [end]
        first = path[0]
        far = max(abs(q.x() - first.x()) + abs(q.y() - first.y()) for q in path) > self._unit * SWIPE_START_UNITS
        self._dwell_spent = self._hover.id if self._hover is not None else ""   # no new rest on the last key
        if not far:   # no further than the first letter: that letter alone (w, z, i)
            self._note_click(start_key, first)
            self.activated.emit(start_key, False)
            return
        self.swipe_times = None
        self.swiped.emit(thin([(q.x() / self._unit, self._in_rows(q.y())) for q in path]))

    def _trace_cancel(self) -> None:
        if not self._tracing:
            return
        self._tracing, self._trace_key = False, None
        self._trail, self._swiping = None, False
        self._fade.stop()
        self._dwell_stop()
        self.update()

    def _paint_dwell(self, p: QPainter, rect: QRectF) -> None:
        """How much of the rest has passed: a bar along the bottom of the key, growing to its full width.
        The rest that ends a swipe counts down instead, over the whole key: a half-transparent fill in the accent
        colour (the start letter has it solid) shrinks to the key's centre; it shows only once the cursor has
        stood still for TRACE_SHOW_MS, so keys merely passed over show nothing."""
        elapsed = (time.monotonic() - self._dwell_from) * 1000
        inset = min(6.0, rect.width() / 6)
        full = rect.width() - 2 * inset
        if self._tracing:
            if elapsed < TRACE_SHOW_MS:
                return
            left = max(0.0, 1.0 - (elapsed - TRACE_SHOW_MS) / max(1, self._dwell_wait - TRACE_SHOW_MS))
            w, h = rect.width() * left, rect.height() * left
            fill = QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h)
            # on the start letter itself (oko, kajak) the accent would vanish in its solid accent: the colour of
            # the text on the accent instead, which stands out from it in every theme
            on_start = self._dwell_key is self._trace_key
            color = QColor(self.theme.accent_text if on_start else self.theme.accent)
            color.setAlphaF(0.4 if on_start else 0.45)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            radius = min(6.0, rect.height() / 4) * left
            p.drawRoundedRect(fill, radius, radius)
            return
        else:
            share = min(1.0, elapsed / max(1, self._dwell_wait))
            if self._caps() and self._dwell_key is not None and not self.states.get(self._dwell_key.id):
                # keycaps: the key's own lower edge fills with the accent from the left, no second bar
                # (the edge stays dark under the cursor while auto-click is on, see _autoclicking)
                self._paint_edge_progress(p, rect, share)
                return
            bar = QRectF(rect.left() + inset, rect.bottom() - 6, full * share, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.theme.accent)
        p.drawRoundedRect(bar, 2, 2)

    def _paint_edge_progress(self, p: QPainter, rect: QRectF, share: float) -> None:
        """The lower edge of the keycap in `rect`, filled with the accent over `share` of its width."""
        fonts = self._fonts(self._key_height())
        radius = fonts[0]
        top_px, bottom_px = round(rect.top()), round(rect.bottom())
        cap_rect = QRectF(rect.left(), top_px, rect.width(), bottom_px - top_px)
        e = round(self._edge_px())
        cap, face = QPainterPath(), QPainterPath()
        cap.addRoundedRect(cap_rect, radius, radius)
        face.addRoundedRect(cap_rect.adjusted(0, 0, 0, -e), radius, radius)
        p.save()
        p.setClipRect(QRectF(cap_rect.left(), cap_rect.top(), cap_rect.width() * share, cap_rect.height()))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.theme.accent)
        p.drawPath(cap.subtracted(face))
        p.restore()

    def _on_window(self, color: QColor) -> QColor:
        """A translucent theme colour as it looks over the window's background, made opaque."""
        a = color.alphaF()
        base = self.theme.tint
        return QColor(*(round(b + (c - b) * a) for b, c in zip(base, color.getRgb()[:3])))

    def _autoclicking(self) -> bool:
        """Auto-click counts down on the key under the cursor (its edge shows the progress)."""
        return bool(self.dwell_ms) and not self.dwell_paused

    def _cursor_here(self) -> QPointF | None:
        """The cursor in this widget's coordinates, None when it is elsewhere."""
        return QPointF(self.mapFromGlobal(QCursor.pos())) if self.underMouse() else None

    def _show_tip(self) -> None:
        key = self._hover
        tip = self._tip_of(key) if key is not None else ""
        if not tip or self._pressed is not None:
            return
        rect = self.key_rect(key.id).toAlignedRect()
        rect.moveTopLeft(self.mapToGlobal(rect.topLeft()))
        show_tip(self.theme, tip, rect, bool(getattr(self.window(), "capture_hidden", False)))

    def hideEvent(self, event) -> None:
        self._ster_end()
        self._tip.stop()
        hide_tip()   # the keyboard or the menu went away: its tooltip with it
        super().hideEvent(event)

    def _update_keys(self, *keys: Key | None) -> None:
        """Repaint only the given keys."""
        for rect, key in self._cells:
            if key is not None and any(key is k for k in keys):
                self.update(rect.toAlignedRect().adjusted(-2, -2, 2, 2))

    def paintEvent(self, event) -> None:
        if not self._cells:
            return
        t = self.theme
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        live = self._live_cells()
        if live:  # the base layer everywhere except under the keys that are drawn afresh
            region = QRegion(event.rect())
            grow = self._hole()
            gap_x, gap_y = self._gaps()
            for rect, key in live:
                hole = QRegion(rect.toAlignedRect().adjusted(-1, -1, 1, grow))
                notch = self._notches.get(id(key))
                if notch:   # an L-shaped key: the key in its cut-out corner stays as it is
                    hole -= QRegion(QRectF(rect.left() - 2, rect.top() - 2, notch[0] - gap_x / 2 + 2,
                                           notch[1] - gap_y / 2 + 2).toAlignedRect())
                region -= hole
            p.setClipRegion(region)
        if self.faded:   # see-through while Ster steers: the window clears its ground (see_through)
            p.setOpacity(STER_KEYS_SHOWN)
        p.drawPixmap(0, 0, self._base_layer())
        p.setClipRegion(QRegion(event.rect()))
        key_h = self._key_height()
        fonts = self._fonts(key_h)
        radius, size, text_font = fonts[0], fonts[1], fonts[2]
        for rect, key in live:
            if self._own_tray():   # the base layer is cut out under a live key: put the tray back there
                self._restore_bands(p, rect)
            self._paint_key(p, rect, key, fonts, hover=key is self._hover,
                            pressed=key is self._pressed and not self._swiping)
            if key is self._dwell_key and self._dwell.isActive():
                self._paint_dwell(p, rect)
        if self._plain_words() and not self._tray():   # a hairline under the bar; live, so a hovered word never cuts it
            p.setPen(QPen(self._faint(0.12), 1))
            y = self.height() - 0.5
            p.drawLine(QPointF(8, y), QPointF(self.width() - 8, y))

        if self._flow and self._content > self.width():   # fading edges say that the row goes on
            edge = min(28.0, self.width() / 6)
            ground = self._ground()
            solid, clear = QColor(ground), QColor(ground)
            clear.setAlpha(0)
            for at_start, more in ((True, self._scroll > 0.5), (False, self._scroll < self._content - self.width() - 0.5)):
                if more:   # right beside the arrow that stands at that end
                    arrow = self.height() * ARROW_WIDTH
                    x0 = arrow if at_start else self.width() - arrow - edge
                    fade = QLinearGradient(x0, 0, x0 + edge, 0)
                    fade.setColorAt(0.0 if at_start else 1.0, solid)
                    fade.setColorAt(1.0 if at_start else 0.0, clear)
                    p.fillRect(QRectF(x0, 0, edge, self.height()), fade)
        if self._flow:
            self._paint_arrows(p, fonts[3])
        if self.show_trail and self._comet() is not None:
            self._paint_trail(p, self._comet_width())
        if self._ster_veiled():   # Ster, the rings and the arrows at full strength over the faded keys
            p.setOpacity(1.0)
            for rect, key in self._cells:
                if key is self._ster_key:
                    self._paint_key(p, rect, key, fonts, hover=True, pressed=key is self._pressed)
            if self.ster_overlay is None:
                self._paint_ster(p)
        if self._popup is not None:
            _, options, cells = self._popup
            text_font.setPixelSize(round(size))
            text_font.setBold(False)
            p.setFont(text_font)
            # one opaque panel behind the whole row, so the keys underneath do not show between the cells
            pad = self.gap
            panel = cells[0].united(cells[-1]).adjusted(-pad, -pad, pad, pad)
            p.setPen(Qt.PenStyle.NoPen)
            if self._caps():
                # keycaps: a card floating over the keys (a soft shadow, a faint rim), its options keys too;
                # the one under the cursor tinted like an active modifier
                for spread, alpha in ((6, 40), (3, 70)):
                    p.setBrush(QColor(0, 0, 0, alpha if t.dark else alpha // 3))
                    p.drawRoundedRect(panel.adjusted(-spread / 2, 0, spread / 2, spread), radius + pad, radius + pad)
                p.setBrush(QColor(*t.tint))
                p.setPen(QPen(self._faint(0.1), 1))
                p.drawRoundedRect(panel, radius + pad / 2, radius + pad / 2)
                text_font.setWeight(QFont.Weight.Medium)
                p.setFont(text_font)
                for i, (cell, option) in enumerate(zip(cells, options)):
                    picked = i == self._popup_choice
                    face = self._paint_cap(p, cell, radius, t.on_fill if picked else t.key_hover,
                                           t.on_edge if picked else t.edge, 0.0, None)
                    p.setPen(t.accent if picked else t.text)
                    p.drawText(face, Qt.AlignmentFlag.AlignCenter, option.upper() if self.uppercase else option)
                p.end()
                return
            p.setBrush(QColor(*t.tint))
            p.drawRoundedRect(panel, radius + pad / 2, radius + pad / 2)
            for i, (cell, option) in enumerate(zip(cells, options)):
                picked = i == self._popup_choice
                p.setPen(QPen(t.accent, 1.5))
                p.setBrush(t.accent if picked else t.key_hover)
                p.drawRoundedRect(cell, radius, radius)
                p.setPen(t.accent_text if picked else t.text)
                p.drawText(cell, Qt.AlignmentFlag.AlignCenter, option.upper() if self.uppercase else option)
        p.end()

    def _plain_words(self) -> bool:
        """The suggestion bar shows words on the window background rather than as keys
        (except in high contrast, where every key keeps its border)."""
        return self._flow and self.theme.border is None

    def _tray(self) -> bool:
        """The suggestion bar of a keycap theme lies in a recess."""
        return self._plain_words() and self.theme.tactile

    def _own_tray(self) -> bool:
        return self.own_tray and self._caps()

    def _word_px(self, size: float) -> float:
        """Text size of a suggestion for the grid's letter size `size`."""
        return size * (TRAY_WORD / self.text_ratio if self._tray() else WORD_TEXT)

    def _tray_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

    def _ground(self) -> QColor:
        """What the words of the bar lie on: the recess, or the window."""
        return QColor(self.theme.tray) if self._tray() else QColor(*self.theme.tint, 255)

    def _faint(self, alpha: float) -> QColor:
        color = QColor(self.theme.text)
        color.setAlphaF(alpha)
        return color

    def _reading_groups(self) -> list[QRectF]:
        """One band under each run of swipe readings (words that would replace the word just swiped)
        or of pinned smileys."""
        groups, start, end = [], None, None
        for rect, key in self._cells + [(None, None)]:
            if key is not None and key.special and key.kind in ("suggestion", "smiley"):
                start = rect if start is None else start
                end = rect
            elif start is not None:
                inset = start.height() * WORD_PILL_INSET
                groups.append(QRectF(start.left() + 2, start.top() + inset,
                                     end.right() - start.left() - 4, start.height() - 2 * inset))
                start = None
        return groups

    def _tool_groups(self) -> list[QRectF]:
        """One band under each group of the tool strip; the last group (the window buttons) stays bare."""
        groups, run = [], []
        for rect, key in self._cells + [(None, None)]:
            if key is not None and key.kind != "spacer":
                run.append(rect)
                continue
            if run and key is not None:
                groups.append(run[0].united(run[-1]).adjusted(-1, 0, 1, 0))
            run = []
        return groups

    def _menu_trays(self) -> list[QRectF]:
        """The ⋯ menu of a keycap theme: one recess under each row of choices (mode, language)."""
        trays, run = [], []
        pad = MENU_SEG_PAD * self._menu_scale()
        for rect, key in self._cells + [(None, None)]:
            choice = key is not None and self._menu_kind(key) == "choice"
            if choice and run and abs(rect.top() - run[-1].top()) < 0.5:
                run.append(rect)
                continue
            if run:
                trays.append(run[0].united(run[-1]).adjusted(-pad, -pad, pad, pad))
            run = [rect] if choice else []
        return trays

    def _menu_kind(self, key: Key) -> str:
        row = next((r for r in self._rows if any(k is key for k in r)), [key])
        return menu_row_kind(row)

    def _bands(self) -> list[QRectF]:
        if self._plain_words():
            return self._reading_groups()
        if self._flat():
            return self._tool_groups()
        if self._menu_caps():
            return self._menu_trays()
        return []

    def _paint_group(self, p: QPainter, band: QRectF) -> None:
        if self._menu_caps():   # the design's .seg: #11141a, inset 0 2px 5px rgba(0,0,0,.45), radius 10
            c, s = menu_colors(self.theme), self._menu_scale()
            dy, blur, color = c["tray_shadow"]
            paint_recess(p, band, MENU_TRAY_RADIUS * s, c["tray"], (dy * s, blur * s, color))
            return
        if self.menu_style:
            paint_tray(p, band, self.theme, MENU_TRAY_RADIUS)
            return
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._faint(0.07))
        p.drawRoundedRect(band, band.height() / 2, band.height() / 2)

    def _restore_bands(self, p: QPainter, rect: QRectF) -> None:
        """A live key is drawn where the base layer is not: put back its piece of any band."""
        p.save()
        # wider than the hole cut in the base layer (rect.toAlignedRect() grown by 1), or a column of the
        # window's colour shows at its side
        p.setClipRect(QRectF(rect.toAlignedRect().adjusted(-2, -2, 2, self._hole() + 1)),
                      Qt.ClipOperation.IntersectClip)
        if self._tray() or self._own_tray():
            paint_tray(p, self._tray_rect(), self.theme, TRAY_RADIUS if self._tray() else 14.0)
        for band in self._bands():
            self._paint_group(p, band)
        p.restore()

    def _hole(self) -> int:
        """How far below a live key the base layer is cut away: in the menu, a pressed choice's edge
        reaches 3 px under its cell."""
        return 4 if self._menu_caps() else 1

    def _flat(self) -> bool:
        """The tool strip draws its buttons flat, like a title bar (not in high contrast)."""
        return self.flat_tools and self.theme.border is None

    def _paint_tool(self, p: QPainter, rect: QRectF, key: Key, fonts: tuple, hover: bool, pressed: bool) -> None:
        """A title-bar button: no fill at rest, a tile under the cursor (red for the close button),
        an accent tint while its toggle is on."""
        t = self.theme
        _, size, text_font, icon_font, _ = fonts
        if hover or pressed:
            self._restore_bands(p, rect)
        on = self.states.get(key.id)
        ink, fill = t.text, None
        if key.id == "hide" and (hover or pressed):
            fill, ink = CLOSE_RED, QColor(255, 255, 255)
        elif pressed:
            fill = t.key_pressed
        elif hover:
            fill = t.key_hover
        elif on:
            fill = QColor(t.accent)
            fill.setAlphaF(0.22)
            ink = t.accent
        if fill is not None:
            pill = rect.adjusted(1, 1, -1, -1)
            round_ = min(pill.height() / 2, 7.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(pill, round_, round_)
        if key.svg:   # the strip's own icons: one box and stroke, so every button looks the same size
            side = min(rect.height() * 0.72, rect.width() * 0.7)
            p.drawPixmap(QPointF(rect.center().x() - side / 2, rect.center().y() - side / 2), self._icon(key.svg, side, ink))
            return
        font = icon_font if key.icon else text_font
        px = round(size * (1.0 if key.icon else 0.85))
        font.setPixelSize(px)
        font.setBold(False)
        if not key.icon:   # shrink a label that does not fit; the strip is sized for it, this is a fallback
            room = rect.width() - 6
            width = QFontMetricsF(font).horizontalAdvance(key.label)
            if width > room > 0:
                font.setPixelSize(max(7, int(px * room / width)))
        p.setFont(font)
        p.setPen(ink)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, key.label)

    def _paint_word(self, p: QPainter, rect: QRectF, key: Key, size: float, text_font: QFont,
                    hover: bool, pressed: bool) -> None:
        """One suggestion as plain text; a pill behind it only while hovered or pressed, for the
        autocorrect word (accent tint) and for the add-word button (outline)."""
        t = self.theme
        tray = self._tray()
        if tray:   # the design: a pill 30 of the bar's 40 px, corners of 7 px
            pill = rect.adjusted(0, rect.height() * 0.125, 0, -rect.height() * 0.125)
            round_ = min(7.0, pill.height() / 4)
        else:
            pill = rect.adjusted(2, rect.height() * WORD_PILL_INSET, -2, -rect.height() * WORD_PILL_INSET)
            round_ = pill.height() / 2
        # in the tray the autocorrect word (the one the space will type) is a raised chip with an accent
        # label; the design raised the first suggestion, but nothing types that one by itself
        top = tray and key.emphasis
        glow = self._glow(key) if tray else float(hover)   # in the tray the hover fades in and out
        if (hover or pressed or glow > 0) and (key.special or tray):
            self._restore_bands(p, rect)
        if top:   # pressed, it slides down like a key
            pill = self._paint_cap(p, pill, round_, t.key, t.edge, pressed, None)
        elif pressed or glow > 0 or key.emphasis:
            if pressed:
                fill = t.key_pressed
            elif glow > 0:
                fill = self._faint(0.075 * glow) if tray else t.key_hover
            else:
                fill = QColor(t.accent)
                fill.setAlphaF(0.16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(pill, round_, round_)
        elif key.kind in ("add_word", "undo_correction"):
            p.setPen(QPen(self._faint(0.28), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(pill, round_, round_)
        if top or key.emphasis:
            ink = t.accent
        elif tray and not pressed:
            ink = self._faint(TRAY_WORD_ALPHA + (1 - TRAY_WORD_ALPHA) * glow)
        else:
            ink = t.text   # swipe readings are told apart by their band, not by grey text
        px = size * SMILEY_TEXT if key.kind == "smiley" and not key.label.isascii() else self._word_px(size)
        text_font.setPixelSize(round(px))
        bold = key.emphasis or top
        text_font.setWeight(QFont.Weight.DemiBold if bold and tray else QFont.Weight.Bold if bold else QFont.Weight.Normal)
        measure = (key.label, round(px), bold)
        width = self._widths.get(measure)
        if width is None:
            width = self._widths[measure] = QFontMetricsF(text_font).horizontalAdvance(key.label)
        room = rect.width() - 6
        if width > room > 0:
            text_font.setPixelSize(max(7, int(px * room / width)))
        p.setFont(text_font)
        p.setPen(ink)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, key.label)

    def _paint_menu(self, p: QPainter, rect: QRectF, key: Key, fonts: tuple, hover: bool, pressed: bool) -> None:
        """A key of the ⋯ menu: a section title (small, grey, capitals, left), a line, a choice in a row
        (a tile, tinted in the accent when chosen) or an item over the full width (icon, label on the
        left, a check on the right when on)."""
        t = self.theme
        _, _, text_font, _, _ = fonts
        unit = self._row_h   # px of a full menu row
        on = bool(self.states.get(key.id))
        p.setPen(Qt.PenStyle.NoPen)
        if self._menu_caps():
            self._paint_menu_design(p, rect, key)
            return
        if key.kind == "menu_sep":
            p.setBrush(_mix(t.tint, t.text, 0.16))
            p.drawRect(QRectF(rect.left() + 4, rect.center().y() - 0.5, rect.width() - 8, 1))
            return
        if key.kind == "menu_title":
            font = QFont(text_font)
            font.setPixelSize(max(9, round(unit * 0.30 * self.font_scale)))
            font.setBold(False)
            font.setCapitalization(QFont.Capitalization.AllUppercase)
            font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 106)
            p.setFont(font)
            p.setPen(t.text_dim)
            p.drawText(rect.adjusted(10, 0, -4, -2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, key.label)
            return
        if hover or pressed:
            self._restore_bands(p, rect)
        tile = rect.adjusted(0, 1, 0, -1)
        accent = QColor(t.accent)
        accent.setAlphaF(0.24)
        item = key.width >= MENU_ITEM_UNITS
        if pressed:
            fill = t.key_pressed
        elif hover:
            fill = t.key_hover
        elif on and not item:
            fill = accent
        else:
            fill = None if item else _mix(t.tint, t.text, 0.10 if t.dark else 0.05)
        if fill is not None:
            p.setBrush(fill)
            p.drawRoundedRect(tile, 8, 8)
        ink = t.accent if on and not item and not (hover or pressed) else t.text
        font = QFont(text_font)
        font.setPixelSize(max(10, round(unit * (0.36 if item else 0.34) * self.font_scale)))
        font.setBold(False)
        font.setWeight(QFont.Weight.DemiBold if key.id == "settings" else QFont.Weight.Medium if not item
                       else QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(ink)
        if not item:
            p.drawText(tile, Qt.AlignmentFlag.AlignCenter, key.label)
            return
        side = unit * 0.46
        x = tile.left() + 10
        if key.svg:
            p.drawPixmap(QPointF(x, tile.center().y() - side / 2), self._icon(key.svg, side, t.text))
            x += side + 10
        p.drawText(QRectF(x, tile.top(), tile.right() - x - side - 14, tile.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, key.label)
        if on:
            check = side * 0.9
            p.drawPixmap(QPointF(tile.right() - 10 - check, tile.center().y() - check / 2),
                         self._icon("ui:check", check, t.accent))

    def _menu_font(self, px: float, weight: QFont.Weight, spacing: float = 0.0) -> QFont:
        font = text_font()
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)   # smooth, as on the keys
        font.setPixelSize(max(8, round(px * self._menu_scale() * self.font_scale)))
        font.setWeight(weight)
        if spacing:
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing * self._menu_scale())
        return font

    def _menu_text(self, p: QPainter, rect: QRectF, align, text: str, font: QFont, ink: QColor,
                   ground: QColor) -> None:
        """Text with ClearType although the menu's window is translucent (where Qt draws text in grey
        levels only, thin and ragged beside the design): the text is drawn on an opaque image of `ground`,
        the colour under it, and the image is laid in at whole pixels. Only the text's own box is covered."""
        metrics = QFontMetricsF(font)
        width, height = metrics.horizontalAdvance(text), metrics.height()
        if align & Qt.AlignmentFlag.AlignHCenter:
            x = rect.center().x() - width / 2
        elif align & Qt.AlignmentFlag.AlignRight:
            x = rect.right() - width
        else:
            x = rect.left()
        y = rect.center().y() - height / 2 if align & Qt.AlignmentFlag.AlignVCenter else rect.top()
        left, top = int(x) - 2, int(y) - 1
        w, h = int(width) + 6, int(height) + 3
        ratio = self.devicePixelRatioF()
        image = QImage(round(w * ratio), round(h * ratio), QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(ratio)
        image.fill(QColor(ground.red(), ground.green(), ground.blue()))
        q = QPainter(image)
        q.setFont(font)
        q.setPen(ink)
        q.drawText(rect.translated(-left, -top), align, text)
        q.end()
        p.drawImage(QPointF(left, top), image)

    def _paint_menu_design(self, p: QPainter, rect: QRectF, key: Key) -> None:
        """The ⋯ menu of a keycap theme, as the design: section titles in spaced capitals; choices in their
        row's recess, the chosen one a raised key with an accent label; toggles as rows with a switch;
        'Wszystkie ustawienia' a keycap with the cog in the accent. Hover, press and state changes ease
        over the design's times (_menu_tw)."""
        c, s = menu_colors(self.theme), self._menu_scale()
        kind = self._menu_kind(key)
        rest = self._painting_base
        state = 1.0 if self.states.get(key.id) else 0.0

        def value(prop: str, still: float = 0.0) -> float:
            return still if rest else self._menu_tw.value((key.id, prop), still)

        nudge = MENU_TEXT_NUDGE * s
        left_middle = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        if kind == "title":
            line = QRectF(rect.left() + 6 * s, rect.bottom() - (MENU_TITLE_BELOW + MENU_TITLE_TEXT) * s + nudge,
                          rect.width() - 12 * s, MENU_TITLE_TEXT * s)
            self._menu_text(p, line, left_middle, key.label.upper(), self._menu_font(11, QFont.Weight.DemiBold, 0.88),
                            c["head"], c["card"])
            return
        if kind == "line":
            p.fillRect(QRectF(rect.left() + 2 * s, rect.top() + 10 * s, rect.width() - 4 * s, s), c["sep"])
            return
        if not rest:
            self._restore_bands(p, rect)
        if kind == "choice":
            hover, on, down = value("hover"), value("on", state), value("down")
            face = rect.translated(0, s * down)
            ground = QColor(c["choice_hover"])
            ground.setAlpha(0)
            fill = blend(blend(ground, c["choice_hover"], hover), c["key"], on)
            if state:   # box-shadow: not among the transitions, it comes and goes at once
                paint_cap(p, face, MENU_CHIP_RADIUS * s, fill, c["sel_edge"], 2 * s, c["hi"])
            elif fill.alpha():
                p.setBrush(fill)
                p.drawRoundedRect(face, MENU_CHIP_RADIUS * s, MENU_CHIP_RADIUS * s)
            ground = blend(blend(c["tray"], c["choice_hover"], hover), c["key"], on)
            self._menu_text(p, face.translated(0, nudge), Qt.AlignmentFlag.AlignCenter, key.label,
                            self._menu_font(13, QFont.Weight.DemiBold if state else QFont.Weight.Medium),
                            blend(blend(c["ink"], c["text"], hover), c["accent"], on), ground)
            return
        side = 18 * s
        if kind == "item":
            hover = value("hover")
            if hover > 0:
                fill = QColor(c["item_hover"])
                fill.setAlphaF(hover)
                p.setBrush(fill)
                p.drawRoundedRect(rect, 9 * s, 9 * s)
            x = rect.left() + 8 * s
            if key.svg:
                p.drawPixmap(QPointF(x, rect.center().y() - side / 2), self._icon(key.svg, side, c["ink"]))
            track = QRectF(rect.right() - 8 * s - 34 * s, rect.center().y() - 10 * s, 34 * s, 20 * s)
            dy, blur, shade = c["track_shadow"]
            paint_toggle(p, track, bool(state), value("left", state), value("on", state), c["tray"], c["on_fill"],
                         (dy * s, blur * s, shade), c["key"], c["edge"], None, c["accent"], c["on_edge"],
                         c["muted"], c["bg"], knob=14 * s, pad=3 * s, dot=4 * s, edge_px=2 * s)
            left = x + side + 12 * s
            self._menu_text(p, QRectF(left, rect.top() + nudge, track.left() - 12 * s - left, rect.height()),
                            left_middle, key.label, self._menu_font(13, QFont.Weight.Normal), c["text"],
                            blend(c["card"], c["item_hover"], hover))
            return
        # 'Wszystkie ustawienia': the design's .all, a keycap
        hover, edge_hover, down = value("hover"), value("edge"), value("down")
        edge_px = MENU_CAP_EDGE * s
        face = QRectF(rect.left(), rect.top() + edge_px * down, rect.width(), MENU_ITEM * s)
        light = blend(c["hi"], c["hi_hover"], edge_hover)
        light.setAlphaF(light.alphaF() * (1 - down))
        paint_cap(p, face, 10 * s, blend(c["key"], c["key_hover"], hover),
                  blend(c["edge"], c["edge_hover"], edge_hover), edge_px * (1 - down), light)
        if down > 0:
            inset_shadow(p, face, 10 * s, 2 * s, 5 * s, QColor(0, 0, 0, round(89 * down)))
        x = face.left() + 12 * s
        if key.svg:
            p.drawPixmap(QPointF(x, face.center().y() - side / 2), self._icon(key.svg, side, c["accent"]))
        chevron = 16 * s
        right = face.right() - 12 * s
        p.drawPixmap(QPointF(right - chevron, face.center().y() - chevron / 2),
                     self._icon("ui:m-chevron", chevron, c["muted"]))
        left = x + side + 12 * s
        self._menu_text(p, QRectF(left, face.top() + nudge, right - chevron - 12 * s - left, face.height()),
                        left_middle, key.label, self._menu_font(13, QFont.Weight.DemiBold), c["text"],
                        blend(c["key"], c["key_hover"], hover))

    def _paint_key(self, p: QPainter, rect: QRectF, key: Key, fonts: tuple, hover: bool, pressed: bool) -> None:
        if self.menu_style:
            self._paint_menu(p, rect, key, fonts, hover, pressed)
            return
        t = self.theme
        radius, size, text_font, icon_font, hint_font = fonts
        if key.kind == "macro_head":   # the Fn panel's heading: small capitals, quiet, no cap
            text_font.setPixelSize(max(7, round(min(size * 0.42, rect.height() * 0.6))))
            text_font.setWeight(QFont.Weight.DemiBold)
            text_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 106.0)
            p.setFont(text_font)
            text_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100.0)
            p.setPen(t.text_dim)
            p.drawText(rect.adjusted(6, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, key.label)
            return
        if key.kind in WORD_KINDS and key.enabled and self._plain_words():
            self._paint_word(p, rect, key, size, text_font, hover, pressed)
            return
        if key.kind == "tool" and self._flat():
            self._paint_tool(p, rect, key, fonts, hover, pressed)
            return
        # the letter a swipe by resting started on is lit while the swipe lasts: it says the swipe is on
        state = self.states.get(key.id) or ("on" if self._tracing and key is self._trace_key else None)
        # held long enough to type its alternative; a held Backspace deleting words has none to show
        held_alt = pressed and self._hold_fired and self._popup is None and bool(key.options)
        caps = self._caps()
        # keycaps animate: glow 0..1 fades the hover in and out, sink 0..1 the press and its spring back
        glow, sink = (self._glow(key), self._sink(key)) if caps else (float(hover), float(pressed))
        # three shades of keys, as on a physical keyboard: letters, then digits and symbols, then named keys
        # (the design's variant F): dark themes lift the letters toward the hover shade, light ones have no
        # lighter shade than white and darken the digits and symbols more instead
        rest, lit = t.key, t.key_hover
        if key.special or self.quiet:
            rest = t.key_special
        elif key.kind == "char" and not key.label.isalpha():
            rest = _blend(t.key, t.key_special, SYMBOL_SHADE if t.dark else SYMBOL_SHADE_LIGHT)
        elif key.kind in ("char", "t9", "marks") and t.dark:   # T9's .,?! as its letter fields
            rest, lit = _blend(t.key, t.key_hover, LETTER_LIFT), _blend(t.key_hover, t.text, LETTER_HOVER)
        if state or held_alt:
            fill, ink = (t.on_fill, t.accent) if t.tactile else (t.accent, t.accent_text)
        elif not key.enabled:
            fill, ink = None, t.text_dim
        elif caps:
            fill = _blend(rest, lit, glow)
            fill, ink = _blend(fill, t.key_pressed, sink), t.text
            if self.in_tray:   # in a tray: the colour the key has on the window, not darkened by the tray under it
                fill = self._on_window(fill)
        elif pressed:
            fill, ink = t.key_pressed, t.text
        elif hover:
            fill, ink = t.key_hover, t.text
        else:
            fill, ink = rest, t.text
        if self.solid_ground and fill is not None and fill.alpha() < 255 and not self.in_tray:
            fill = self._on_window(fill)   # the same colour, opaque: the label gets ClearType
        ground = fill if self.solid_ground and fill is not None and fill.alpha() == 255 else None

        def pen(color: QColor) -> None:
            """A label's colour; on an opaque key a translucent one is made opaque over it (ClearType)."""
            if ground is not None and color.alpha() < 255:
                color = _blend(ground, QColor(color.red(), color.green(), color.blue()), color.alphaF())
            p.setPen(color)

        fn_char = self.macro_keys is not None and key.kind in ("char", "t9", "marks")
        macro = fn_char and key.kind == "char" and key.value in self.macro_keys   # a T9 field holds none: dimmed
        # Alt: the letter or digit in the corner is in front (ń, a T9 field's digit)
        swapped = self.alt_mode and key.alt.isalnum() and not held_alt and not fn_char
        # Shift: a symbol key's second character is in front, as it is what a click types now
        shifted = self.shift_symbols and shift_symbol(key) and not held_alt and not fn_char
        shortcut = (self.shortcut_labels.get(key.value, "") if self.shortcut_labels and key.kind in ("char", "key")
                    and not state else "")
        macro = macro or bool(shortcut)   # drawn alike: accent border and ink
        if (key.emphasis or swapped or macro) and not state:
            ink = t.accent
        elif fn_char and not macro:
            ink = t.text_dim
        # Alt: a character key without a letter or digit of its own to give types nothing useful: greyed
        alt_idle = self.alt_mode and key.kind in ("char", "t9", "marks") and not swapped and not fn_char
        if (key.id in self.dimmed or alt_idle) and not state:
            ink = self._faint(DIMMED_ALPHA) if caps else t.text_dim   # in place, plainly unavailable
        seam = self._seams.get(id(key)) if self._flow else None
        notch = self._notches.get(id(key))   # an L-shaped key (the full layout's Enter)
        if fill is not None:
            border = t.border if not (hover and t.border) else t.accent
            if swapped or macro:
                border = t.accent
            cell, shape = rect, rect
            if seam:   # drawn past the joined side and cut there: square corners where the two parts meet
                p.save()
                p.setClipRect(QRectF(rect.left(), -rect.height(), rect.width(), 3 * rect.height()),
                              Qt.ClipOperation.IntersectClip)
                reach = 2 * radius + 4
                shape = rect.adjusted(-reach if seam == "left" else 0, 0, reach if seam == "right" else 0, 0)
            if t.tactile:
                # the edge goes dark while the key is down and comes back to its hover colour as it rises
                # with auto-click the edge is the countdown's: it stays dark under the cursor until it fills
                lit = 0.0 if self._autoclicking() and key.id != AUTOCLICK_KEY else glow
                edge = t.on_edge if state or held_alt else _blend(_blend(t.edge, t.edge_hover, lit), t.edge, sink)
                rect = self._paint_cap(p, shape, radius, fill, edge, sink, border, shine=glow,
                                       shade=not (state or held_alt), notch=notch)   # labels go on the cap
            else:
                p.setPen(QPen(border, 1.5) if border else Qt.PenStyle.NoPen)
                p.setBrush(fill)
                p.drawPath(_key_path(shape, radius, notch))
            if seam:
                p.restore()
                left, right = max(rect.left(), cell.left()), min(rect.right(), cell.right())
                rect = QRectF(left, rect.top(), right - left, rect.height())
                if seam == "left":   # a hairline between the two parts
                    p.setPen(QPen(self._faint(0.22), 1))
                    x = round(cell.left()) + 0.5
                    p.drawLine(QPointF(x, rect.top() + rect.height() * 0.25), QPointF(x, rect.bottom() - rect.height() * 0.25))
        if notch:   # an L-shaped key: its label goes in the part that rises, the full height of the key
            rect = rect.adjusted(notch[0], 0, 0, 0)
        if seam == "left" and ink is t.text and not (hover or pressed):
            ink = self._faint(CAP_NAME_ALPHA if caps else 0.6)   # the quieter part: it only puts the button away
        if key.kind == "ster":
            self._paint_ster_key(p, rect, key)
            return
        if shortcut:
            letter = key.label if key.kind == "key" or len(key.label) > 1 else key.label.upper()
            self._paint_named_key(p, rect, key, shortcut, size, text_font, hint_font, letter)
            return
        if macro and not state:
            letter = key.value.upper() if self.uppercase and key.kind == "char" else key.value
            self._paint_named_key(p, rect, key, self.macro_keys.get(key.value, ""), size, text_font, hint_font,
                                  letter)
            return
        if key.kind == "macro" and key.enabled and key.value:
            self._paint_macro(p, rect, key, size, text_font)
            return

        caps = self._caps()
        lead = 0.0   # an icon before the label (the actions on selected text): its side, drawn with the label
        if leads(key):
            lead = rect.height() * LEAD_ICON
        elif key.svg:   # keycaps: 24 px on a 57 px key, as in the design
            # the panel's buttons get low when a group has many rows: their icons take more of the height
            side = min(rect.height() * (0.46 if caps and not self.in_tray else PANEL_ICON if self.in_tray else 0.56),
                       rect.width() * (0.45 if self.in_tray else 0.6))
            # as the names of function keys; the panel's own icons in full colour, as its solid shapes need
            quiet = caps and (key.special or self.quiet) and ink is t.text and not key.svg.startswith(PANEL)
            p.drawPixmap(QPointF(rect.center().x() - side / 2, rect.center().y() - side / 2),
                         self._icon(key.svg, side, self._faint(CAP_NAME_ALPHA) if quiet else ink))
        # with Alt only what it types is shown: no corner hints (ó alone, not o and 9 beside it)
        hints = not held_alt and not fn_char and self.shortcut_labels is None and not self.alt_mode
        # a symbol key with its Shift character, as on a physical keyboard: that one above, the key's own
        # below, both centred (a low key has no room: the two go side by side)
        stacked = hints and shift_symbol(key) and not key.extra and rect.height() >= rect.width() * 0.75
        label = (key.label if stacked else key.alt if swapped or shifted else key.options[0] if held_alt
                 else key.label)
        if key.svg and key.icon:   # the glyph is only the fallback name of the drawn icon
            label = ""
        icon = key.icon
        if not label:
            if state == "locked":   # an icon-only modifier (Win) still shows that it is locked
                self._paint_lock_bar(p, rect, ink)
            return
        if self.uppercase and (key.kind == "char" and len(label) == 1 or key.kind == "t9" and label.isalpha()):
            label = label.upper()   # a T9 field too: ABC, as the word will come out
        pen(ink)
        if icon:
            p.setFont(icon_font)
        else:
            # keycaps as in the design: letters medium, key names (Esc, Ctrl) smaller, semibold and quieter
            weight = QFont.Weight.Medium if caps else QFont.Weight.Normal
            spacing = 100.0
            if key.kind in WORD_KINDS:
                px = size * WORD_TEXT   # one size for every suggestion, however short the word
            elif key.id == "space":
                px = size * (0.667 if caps else 0.6)   # the dictionary language, quiet
                if ink is t.text:
                    ink = self._faint(CAP_SPACE_ALPHA) if caps else t.text_dim
                pen(ink)
                weight = QFont.Weight.DemiBold if caps else weight
            elif (key.special or key.kind == "key") and label.isascii():
                px = size * (0.667 if caps else 0.72)   # Fn, Ctrl, Esc, F1-F12...: one size for every key name
                if caps:
                    weight, spacing = QFont.Weight.DemiBold, 102.0
                    if ink is t.text:
                        ink = self._faint(CAP_NAME_ALPHA)
                        pen(ink)
            else:
                px = size if len(label) <= 2 or key.kind in ("t9", "marks") else size * 0.72  # T9 fields have the room
                if key.kind == "char" and (stacked or label.isdigit()):
                    # digits and symbols smaller and lighter than the letters (the design's variant A)
                    px *= DIGIT_SIZE if label.isdigit() else SYMBOL_SIZE
                    weight = QFont.Weight.Normal
                if caps and key.kind == "char" and len(label) <= 2:
                    px *= 1 + (HOVER_GROW - 1) * glow * (1 - sink)   # the letter under the cursor stands out
            text_font.setPixelSize(round(px))
            text_font.setWeight(QFont.Weight.Bold if key.emphasis else weight)
            text_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, spacing)
            if len(label) > 2:  # shrink long labels to fit the key; short ones always fit
                room = rect.width() - 6

                def advance(text: str) -> float:
                    measure = (text, round(px), key.emphasis)
                    if measure not in self._widths:
                        self._widths[measure] = QFontMetricsF(text_font).horizontalAdvance(text)
                    return self._widths[measure]
                width = advance(label)
                if width > room and key.short:
                    label = key.short   # Polski + English -> PL + EN rather than unreadably small
                    width = advance(label)
                if width > room > 0:
                    text_font.setPixelSize(max(7, int(px * room / width)))
            p.setFont(text_font)
            text_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100.0)   # shared: plain for the next use
        # a low key has no room for the hint above its character: the two go side by side, the character
        # left of the middle, the hint right of it
        # (not on the space bar: its 0 goes in the corner, clear of the language in the middle)
        side_hint = (bool(key.alt) and not key.extra and rect.height() < rect.width() * 0.75 and hints
                     and key.id != "space")
        mark = self.tap_mark
        if mark and mark[0] == key.id and label == key.label and 0 <= mark[1] < len(label) and not icon:
            self._paint_marked(p, rect, label, mark[1], ink)
        elif stacked:   # Shift: the upper character is what a click types now, the lower one goes quiet
            quiet = self._faint(CAP_HINT_ALPHA) if caps else t.text_dim
            upper = ink if shifted or state else quiet
            if self.shift_accent and not state:   # the Shift characters in the theme's accent
                upper = QColor(t.accent)
                upper.setAlphaF(1.0 if shifted else SHIFT_ACCENT_ALPHA)
            self._paint_stacked(p, rect, key.label, key.alt, hint_font, pen,
                                quiet if shifted and not state else ink, upper)
            if state == "locked":
                self._paint_lock_bar(p, rect, ink)
            return
        elif side_hint:
            p.drawText(rect.adjusted(0, 0, -rect.width() * 0.2, 0), Qt.AlignmentFlag.AlignCenter, label)
        elif lead:   # icon and label centred together
            gap = lead * 0.4
            width = min(QFontMetricsF(p.font()).horizontalAdvance(label), rect.width() - lead - gap - 6)
            left = rect.center().x() - (lead + gap + width) / 2
            p.drawPixmap(QPointF(left, rect.center().y() - lead / 2), self._icon(key.svg, lead, ink))
            p.drawText(QRectF(left + lead + gap, rect.top(), width + 2, rect.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
        else:
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

        if state == "locked":
            self._paint_lock_bar(p, rect, ink)
        # with Fn, Ctrl or Win a hold types no digit or Polish letter: their hints would only clutter
        if key.options and hints:
            p.setFont(hint_font)
            pen(ink if state else self._faint(CAP_HINT_ALPHA) if caps else t.text_dim)
            top, side = HINT_INSET if caps else (1, 3)   # px from the top and from the side
            if key.alt and (self.letter_hints or not key.alt.isalpha() or key.kind != "char"):
                hint = key.label if swapped or shifted else key.alt
                hint = hint.upper() if self.uppercase else hint
                if side_hint:   # at the right edge, level with the character
                    p.drawText(rect.adjusted(0, 0, -side, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                               hint)
                else:
                    p.drawText(rect.adjusted(0, top, -side, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
                               hint)
            if key.extra:
                p.drawText(rect.adjusted(side, top, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, key.extra)

    def _paint_cap(self, p: QPainter, rect: QRectF, radius: float, fill: QColor, edge: QColor, sink: float,
                   border: QColor | None, shine: float = 0.0, shade: bool = True,
                   notch: tuple[float, float] | None = None) -> QRectF:
        """A keycap in `rect`: at rest (sink 0) its face stands on an edge `_edge_px` high with a light line
        along its top; pressed (sink 1) the face has slid down onto the edge and a shadow lies along its
        top; in between while it springs back. The parts never overlap, so the translucent fills of the
        own themes keep their colour. Returns the face."""
        e = self._edge_px()
        t = self.theme
        sink = max(0.0, min(1.0, float(sink)))
        # whole pixels at the top and the bottom: the 1 px light line stays sharp, not smeared over two rows
        top_px, bottom_px = round(rect.top()), round(rect.bottom())
        rect = QRectF(rect.left(), top_px, rect.width(), bottom_px - top_px)
        e = round(e)
        down = sink > 0.5
        p.setPen(Qt.PenStyle.NoPen)
        face = rect.adjusted(0, e * sink, 0, -e * (1 - sink))
        body = _key_path(face, radius, notch)
        if sink < 0.999:   # the edge shows only under the face: the face's shape lowered to the cap's bottom
            under = _key_path(face.translated(0, e * (1 - sink)), radius, notch)
            p.setBrush(edge)
            p.drawPath(under.subtracted(body))
        if down:   # pressed: a soft shadow inside, along the top (the design: inset 0 2px 5px)
            p.setBrush(fill)
            p.drawPath(body)
            if shade:   # not on a tinted key (a held alternative): it reads as a dirty band there
                shadow = QLinearGradient(0, face.top(), 0, face.top() + 7)
                shadow.setColorAt(0.0, QColor(0, 0, 0, 95 if t.dark else 30))
                shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setBrush(shadow)
                p.drawPath(body)
        else:   # the face, then a light line along its top on the face's colour (CSS: inset 0 1px 0),
            # brighter under the cursor
            p.setBrush(fill)
            p.drawPath(body)
            top = _key_path(face.adjusted(0, 1, 0, 0), radius, notch)
            light = QColor(t.highlight)
            light.setAlphaF(min(1.0, light.alphaF() * (1 + 0.33 * shine)))
            p.setBrush(light)
            p.drawPath(body.subtracted(top))
        if border is not None:
            # inside the face: centred on its edge, half the line stuck out, and on the first row that
            # half lay outside the widget and was cut off (a thinner top edge under Fn or Ctrl)
            half = BORDER_PX / 2
            p.setPen(QPen(border, BORDER_PX))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(_key_path(face.adjusted(half, half, -half, -half), radius - half, notch))
        return face

    def _paint_stacked(self, p: QPainter, rect: QRectF, label: str, upper: str, hint_font: QFont, pen,
                       ink: QColor, upper_ink: QColor) -> None:
        """A symbol key as on a physical keyboard: its Shift character `upper` small at the top, its own
        `label` (in the painter's font) below it, both centred."""
        h = rect.height()
        metrics = QFontMetricsF(p.font())
        pen(ink)
        p.drawText(QPointF(rect.center().x() - metrics.horizontalAdvance(label) / 2, rect.bottom() - h * STACK_BOTTOM),
                   label)
        p.setFont(hint_font)
        small = QFontMetricsF(hint_font)
        pen(upper_ink)
        baseline = rect.top() + h * STACK_TOP + small.capHeight()
        if upper == "_":   # a small _ over - read as a second dash: a wide line on the baseline instead
            width, thick = rect.width() * 0.3, max(1.5, small.lineWidth() * 1.3)
            p.fillRect(QRectF(rect.center().x() - width / 2, baseline - thick, width, thick), p.pen().color())
            return
        p.drawText(QPointF(rect.center().x() - small.horizontalAdvance(upper) / 2, baseline), upper)

    def _paint_marked(self, p: QPainter, rect: QRectF, label: str, index: int, ink) -> None:
        """The label centred as usual, its letter at `index` bold, in the accent colour and underlined."""
        plain = QFont(p.font())
        strong = QFont(plain)
        strong.setBold(True)
        strong.setUnderline(True)
        fonts = [strong if i == index else plain for i in range(len(label))]
        widths = [QFontMetricsF(f).horizontalAdvance(ch) for f, ch in zip(fonts, label)]
        x = rect.center().x() - sum(widths) / 2
        for ch, font, width in zip(label, fonts, widths):
            p.setFont(font)
            p.setPen(self.theme.accent if font is strong else ink)
            p.drawText(QRectF(x, rect.top(), width + 1, rect.height()), Qt.AlignmentFlag.AlignVCenter, ch)
            x += width
        p.setFont(plain)
        p.setPen(ink)

    def _paint_named_key(self, p: QPainter, rect: QRectF, key: Key, name: str, size: float, text_font: QFont,
                         hint_font: QFont, letter: str) -> None:
        """A key that does something else now: Fn (a macro) or Ctrl/Win held (a shortcut, Kopiuj). The
        key's own `letter` small in the top left corner, in the accent, and the name in the text colour in
        the middle in at most two lines; a word too wide makes the text smaller down to MACRO_KEY_MIN of
        its size, then it ends in an ellipsis."""
        t = self.theme
        p.setPen(t.accent)
        p.setFont(hint_font)
        p.drawText(rect.adjusted(6, 3, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, letter)
        body = rect.adjusted(4, hint_font.pixelSize() * 0.7, -4, -2)
        if not name or body.width() <= 0:
            return
        px = size * MACRO_KEY_TEXT
        text_font.setWeight(QFont.Weight.Medium)
        text_font.setPixelSize(max(7, round(px)))
        widest = max(QFontMetricsF(text_font).horizontalAdvance(w) for w in name.split()) if name.split() else 0
        if widest > body.width():   # rounded down, or the widest word would still be a pixel too wide
            text_font.setPixelSize(max(7, int(px * max(MACRO_KEY_MIN, body.width() / widest))))
        metrics = QFontMetricsF(text_font)
        lines = _two_lines(name, body.width(), metrics.horizontalAdvance)
        lines = [metrics.elidedText(line, Qt.TextElideMode.ElideRight, body.width()) for line in lines]
        p.setFont(text_font)
        p.setPen(t.text)
        p.drawText(body, Qt.AlignmentFlag.AlignCenter, "\n".join(lines))

    def _paint_macro(self, p: QPainter, rect: QRectF, key: Key, size: float, text_font: QFont) -> None:
        """A macro of the Fn panel: its key as an accent badge on the left, its name after it in the
        text colour, the same size on every button; a name too long ends in an ellipsis (shrinking it
        made the buttons differ, 2026-12-11), its tooltip has it whole."""
        t = self.theme
        letter, _, name = key.label.partition(MACRO_SEPARATOR)
        side = min(rect.height() * 0.6, rect.width() * 0.3)
        pad = (rect.height() - side) / 2
        badge = QRectF(rect.left() + pad, rect.top() + pad, side, side)
        p.setPen(QPen(t.accent, 1.2))
        p.setBrush(t.on_fill if t.on_fill is not None else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(badge, side * 0.22, side * 0.22)
        text_font.setWeight(QFont.Weight.Bold)
        text_font.setPixelSize(max(7, round(side * 0.62)))
        p.setFont(text_font)
        p.setPen(t.accent)
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, letter.upper() if self.uppercase else letter)
        body = rect.adjusted(pad * 2 + side, 0, -pad, 0)
        text_font.setWeight(QFont.Weight.Medium)
        px = min(size * MACRO_TEXT, rect.height() * 0.42)
        text_font.setPixelSize(max(7, round(px)))
        p.setFont(text_font)
        p.setPen(t.text)
        shown = QFontMetricsF(text_font).elidedText(name, Qt.TextElideMode.ElideRight, body.width())
        p.drawText(body, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)

    @staticmethod
    def _paint_lock_bar(p: QPainter, rect: QRectF, ink: QColor) -> None:
        """A bar under a locked modifier."""
        bar_w = rect.width() * 0.3
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ink)
        p.drawRoundedRect(QRectF(rect.center().x() - bar_w / 2, rect.bottom() - 5, bar_w, 2), 1, 1)

    def _icon(self, name: str, side: float, color: QColor) -> QPixmap:
        return icon_pixmap(name, side, color, self.devicePixelRatioF())

    def _comet(self) -> tuple[list, list, bool] | None:
        """(points, times, live) of the comet to draw: the swipe under way, else the one just released."""
        if self._swiping and self._trail:
            return self._trail[self._trail_from:], self._trail_times[self._trail_from:], True
        if self._ghost is not None and self._ghost[0]:
            return self._ghost[0], self._ghost[1], False
        return None

    def _comet_width(self) -> float:
        return max(3.0, self._key_height() * COMET_WIDTH)

    def _trail_tick(self) -> None:
        """One animation frame of a swipe: drop what faded out, repaint where the comet is now and where it
        was a frame ago; a released comet that has drawn itself in completely ends the frames."""
        now = time.monotonic()
        times = self._trail_times
        while (self._swiping and not self._tracing and self._trail_from < len(times) - 1
               and now - times[self._trail_from] > TRAIL_FADE_S):
            self._trail_from += 1   # faded out for good; never looked at again
        if self._ghost is not None and not self._swiping:
            points, stamps = self._ghost
            keep = next((i for i, stamp in enumerate(stamps) if now - stamp < TRAIL_FADE_S), len(stamps))
            if keep:
                del points[:keep], stamps[:keep]
            if not points:
                self._ghost = None
                self._fade.stop()
        comet = self._comet()
        if comet is not None:
            margin = self._comet_width() / 2 * (KNOB_SIZE + KNOB_RING) + 4   # the knob is the widest part
            xs, ys = [q.x() for q in comet[0]], [q.y() for q in comet[0]]
            rect = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)).adjusted(
                -margin, -margin, margin, margin)
        else:
            rect = QRectF()
        dirty = rect.united(self._trail_area)
        self._trail_area = rect
        if not dirty.isEmpty():
            self.update(dirty.toAlignedRect())

    @staticmethod
    def _smooth(points: list[tuple]) -> list[tuple]:
        """One round of corner cutting (Chaikin): a polyline of quarter points, ends kept. Each point is
        (x, y, radius); the radii are cut alike."""
        if len(points) < 3:
            return points
        out = [points[0]]
        for (ax, ay, ar), (bx, by, br) in zip(points, points[1:]):
            out.append((0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by, 0.75 * ar + 0.25 * br))
            out.append((0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by, 0.25 * ar + 0.75 * br))
        out.append(points[-1])
        return out

    def _comet_radii(self, points: list[tuple], now: float, width: float) -> list[tuple]:
        """(x, y, time) of each point, oldest first -> (x, y, radius): by the cursor's speed there and by
        how fresh the point is."""
        if self._tracing:   # a swipe by resting is slow all along and keeps its whole trail
            return [(x, y, width / 2) for x, y, _ in points]
        out, wide, before = [], 1.0, points[0]
        for x, y, stamp in points:
            took = stamp - before[2]
            if took > 0:
                speed = math.hypot(x - before[0], y - before[1]) / took / width
                target = COMET_SLOW + (COMET_FAST - COMET_SLOW) * min(1.0, speed / COMET_SPEED)
                wide += (target - wide) * (1.0 - math.exp(-took / COMET_EVEN_S))
            before = x, y, stamp
            out.append((x, y, width / 2 * wide * self._freshness(stamp, now) ** 0.5))
        return out

    @staticmethod
    def _freshness(stamp: float, now: float) -> float:
        return min(1.0, max(0.0, 1.0 - (now - stamp) / TRAIL_FADE_S))

    @staticmethod
    def _comet_path(points: list[tuple]) -> QPainterPath:
        """The outline around (x, y, radius) points, with round ends."""
        left, right = [], []
        for i, (x, y, radius) in enumerate(points):
            ax, ay, _ = points[max(0, i - 1)]
            bx, by, _ = points[min(len(points) - 1, i + 1)]
            scale = radius / (math.hypot(bx - ax, by - ay) or 1.0)
            nx, ny = (ay - by) * scale, (bx - ax) * scale
            left.append(QPointF(x + nx, y + ny))
            right.append(QPointF(x - nx, y - ny))
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        path.addPolygon(QPolygonF(left + right[::-1]))
        path.closeSubpath()
        return path

    @staticmethod
    def _comet_joints(points: list[tuple]) -> list[tuple]:
        """Where the outline would look cut off: its start, and the sharp turns."""
        joints = [points[0]]
        for (ax, ay, _), (x, y, radius), (bx, by, _) in zip(points, points[1:], points[2:]):
            ux, uy, vx, vy = x - ax, y - ay, bx - x, by - y
            if ux * vx + uy * vy < 0.7 * math.hypot(ux, uy) * math.hypot(vx, vy):
                joints.append((x, y, radius))
        return joints

    def _paint_trail(self, p: QPainter, width: float) -> None:
        """The swipe's ribbon in one solid colour, so it stays even where it crosses itself, and its knob."""
        comet = self._comet()
        if comet is None:
            return
        points, stamps, live = comet
        now = time.monotonic()
        raw, last = [], None
        step = max(COMET_STEP_PX, width)   # a point per head width is enough once the corners are cut
        for q, stamp in zip(points, stamps):
            if (self._tracing or now - stamp < TRAIL_FADE_S) and (
                    last is None or abs(q.x() - last[0]) + abs(q.y() - last[1]) >= step):
                last = (q.x(), q.y(), stamp)
                raw.append(last)
        if live:   # the head stays under the cursor while it stands still
            raw.append((points[-1].x(), points[-1].y(), now))
        if not raw:
            return
        smooth = self._smooth(self._comet_radii(raw, now, width))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.theme.accent)
        p.drawPath(self._comet_path(smooth))
        for x, y, radius in self._comet_joints(smooth):
            p.drawEllipse(QPointF(x, y), radius, radius)
        x, y, _ = smooth[-1]
        self._paint_knob(p, QPointF(x, y), width / 2, 1.0 if self._tracing else self._freshness(raw[-1][2], now))

    def _paint_knob(self, p: QPainter, at: QPointF, half: float, fresh: float) -> None:
        """The comet's head as the logo's slider knob: a dot in the text colour inside a ring of the window
        colour (themed_logo: knob in theme.text on the plate's tint), in the logo's proportions to the
        trail; it fades with the head once the button is up."""
        if fresh <= 0.0:
            return
        ring, dot = QColor(*self.theme.tint[:3]), QColor(self.theme.text)
        ring.setAlphaF(fresh)
        dot.setAlphaF(fresh * dot.alphaF())
        p.setBrush(ring)
        p.drawEllipse(at, half * KNOB_SIZE + half * KNOB_RING, half * KNOB_SIZE + half * KNOB_RING)
        p.setBrush(dot)
        p.drawEllipse(at, half * KNOB_SIZE, half * KNOB_SIZE)
