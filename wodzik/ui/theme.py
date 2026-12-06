"""Colours of the keyboard for the light, dark and high-contrast themes."""
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette

TEXT_FONT = "Inter"   # bundled (ui/fonts, SIL OFL), so every computer shows the same letters; Segoe UI if it fails
ICON_FONT = "Segoe Fluent Icons"
# Four static weights rather than the variable font: drawing with the variable one cost about 5 MB more
FONT_FILES = [Path(__file__).resolve().parent / "fonts" / f"Inter-{weight}.ttf"
              for weight in ("Regular", "Medium", "SemiBold", "Bold")]
_font_loaded: bool | None = None


def load_fonts() -> bool:
    """Register the bundled text font with Qt, once, after the application exists. False when it could
    not be read: Qt then falls back to the system font (Segoe UI) wherever TEXT_FONT is asked for."""
    global _font_loaded
    if _font_loaded is None and QGuiApplication.instance() is not None:
        _font_loaded = all(QFontDatabase.addApplicationFont(str(path)) != -1 for path in FONT_FILES)
        # Unhinted, as a browser draws it (the design): Windows hinting rounds Inter's x-height up a pixel,
        # so small text came out taller, heavier and tighter than in the design
        font = QGuiApplication.font()
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        QGuiApplication.setFont(font)
    return bool(_font_loaded)


def warm_emoji_font(sample: str) -> None:
    """Draw a few emoji off screen, on any thread: the first emoji Qt draws loads the colour emoji
    font of Windows, which took 300-400 ms on the UI thread when the emoji layer opened the first time.
    The glyph cache is per thread, so that layer still draws its glyphs once (about 120 ms). Costs
    about 0.3 MB."""
    from PySide6.QtGui import QImage, QPainter
    image = QImage(32, 32, QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    try:
        painter.setFont(text_font())
        for ch in sample.split():
            painter.drawText(2, 24, ch)
    finally:
        painter.end()


def text_font() -> QFont:
    """The text font, unhinted. Measure and draw with this: a bare QFont(TEXT_FONT) is measured with
    hinting (wider) but drawn without it under the application font, so text placed after measured
    text (the preview's last word) drifted right."""
    font = QFont(TEXT_FONT)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


@dataclass(frozen=True)
class Theme:
    dark: bool
    tint: tuple[int, int, int]      # window background
    key: QColor
    key_special: QColor             # Shift, Backspace, layer switches
    key_hover: QColor
    key_pressed: QColor
    text: QColor
    text_dim: QColor
    accent: QColor
    accent_text: QColor
    border: QColor | None = None    # drawn around keys in high contrast
    opaque: bool = False            # ignore blur and opacity settings
    # Keycaps (Wodzik's own themes): an edge under each key, a light line on its top, a press that
    # slides it down onto the edge; the suggestion bar and the shortcut panel lie in a recessed tray
    tactile: bool = False
    edge: QColor | None = None        # the cap's lower edge at rest
    edge_hover: QColor | None = None  # ... under the cursor: tinted with the accent
    highlight: QColor | None = None   # the light line along the top of a cap
    on_fill: QColor | None = None     # an active modifier: the cap tinted with the accent, accent label
    on_edge: QColor | None = None
    tray: QColor | None = None        # the recess under the suggestions and the shortcut panel
    name: str = ""                    # the theme's settings name (graphite, ...)


def rgba(r: int, g: int, b: int, a: float) -> QColor:
    return QColor(r, g, b, round(a * 255))


def system_is_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


# Wodzik's own palettes: (dark, background, key overlay colour, text, accent, text on accent).
# Keys are a translucent layer of the overlay colour over the background, so each theme keeps one hue.
_PALETTES: dict[str, tuple[bool, tuple, tuple, tuple, tuple, tuple]] = {
    "graphite": (True, (23, 26, 32), (170, 195, 225), (238, 242, 247), (95, 224, 212), (4, 40, 37)),
    "midnight": (True, (19, 21, 43), (150, 160, 255), (236, 238, 255), (158, 138, 255), (16, 10, 46)),
    "forest": (True, (21, 33, 27), (160, 222, 182), (234, 244, 236), (240, 182, 72), (42, 27, 0)),
    "sand": (False, (240, 231, 216), (255, 252, 244), (54, 43, 32), (188, 88, 48), (255, 255, 255)),
    "mist": (False, (226, 233, 242), (255, 255, 255), (27, 36, 54), (72, 92, 204), (255, 255, 255)),
}
THEME_NAMES = ("system", "light", "dark", *_PALETTES, "contrast")

# The design's colours of Wodzik's own themes for the settings window and the ⋯ menu (CSS variables of the
# canvas boards "Ustawienia A" and "Menu A"); muted is the quiet text, soft the navigation's
DESIGN = {
    "graphite": dict(bg="#171a20", tray="#11141a", card="#1d2128", key="#2d333d", key_hover="#353c48",
                     edge="#0d1014", edge_hover="#1d6f68", text="#eef2f7", soft="#c9d1dc", muted="#8d97a6",
                     accent="#5fe0d4", on_fill="#22403d", on_edge="#17544f", sep="#262b34", nav_hover="#191d24",
                     hi=0.09, hi2=0.04, shadow=(2, 5, 0.45)),
    "midnight": dict(bg="#13152b", tray="#0d0f21", card="#1a1d38", key="#2b2e54", key_hover="#34386a",
                     edge="#090a18", edge_hover="#4a3d99", text="#eceeff", soft="#cfd2f2", muted="#9094c2",
                     accent="#9e8aff", on_fill="#2d2858", on_edge="#43369a", sep="#252949", nav_hover="#161931",
                     hi=0.09, hi2=0.04, shadow=(2, 5, 0.5)),
    "forest": dict(bg="#15211b", tray="#0f1914", card="#1b2a22", key="#2a3d33", key_hover="#33493d",
                   edge="#09110c", edge_hover="#7a5a17", text="#eaf4ec", soft="#cbdacf", muted="#8fa597",
                   accent="#f0b648", on_fill="#3b3421", on_edge="#6e5216", sep="#24352b", nav_hover="#18261f",
                   hi=0.08, hi2=0.04, shadow=(2, 5, 0.45)),
    "sand": dict(bg="#f0e7d8", tray="#e5d8c2", card="#f8f2e7", key="#fffcf4", key_hover="#ffffff",
                 edge="#cdbea3", edge_hover="#d8a184", text="#362b20", soft="#4d4033", muted="#7a6b5a",
                 accent="#bc5830", on_fill="#f4dccd", on_edge="#d8a184", sep="#e8dcc8", nav_hover="#ece1cf",
                 hi=0.9, hi2=0.7, shadow=(1, 3, (80, 60, 30, 0.18))),
    "mist": dict(bg="#e2e9f2", tray="#d4dde9", card="#eef3f9", key="#ffffff", key_hover="#ffffff",
                 edge="#b5c1d3", edge_hover="#95a2e2", text="#1b2436", soft="#2f3a50", muted="#5d6a80",
                 accent="#485ccc", on_fill="#dbe0f6", on_edge="#95a2e2", sep="#d8e0eb", nav_hover="#d9e1ec",
                 hi=0.95, hi2=0.8, shadow=(1, 3, (30, 45, 80, 0.16))),
}


def mix(a: tuple, b: tuple, amount: float) -> QColor:
    """Opaque colour `amount` of the way from `a` to `b` (RGB tuples)."""
    return QColor(*(round(x + (y - x) * amount) for x, y in zip(a[:3], b[:3])))


def _own_theme(name: str) -> Theme:
    dark, tint, overlay, text, accent, accent_text = _PALETTES[name]
    if dark:   # Graphite gives the design's colours (variant B): keys #2d333d, function keys #242a32,
        # hover #353c48, edge #0d1014, hover edge #1d6f68, active #22403d on #17544f, tray #11141a
        key, special, hover, pressed = 0.15, 0.09, 0.205, 0.12
        pressed_color = rgba(*overlay, pressed)
        edge = _hsv(tint, 1.25, 0.63)
        edge_hover, on_fill, on_edge = _hsv(accent, 1.27, 0.49), _hsv(accent, 0.81, 0.285), _hsv(accent, 1.26, 0.375)
        highlight, tray = rgba(255, 255, 255, 0.09), _hsv(tint, 1.1, 0.8)
    else:
        key, special, hover = 0.82, 0.45, 1.0
        pressed_color = rgba(*text, 0.08)
        edge, highlight = mix(tint, text, 0.2), rgba(255, 255, 255, 0.9)
        edge_hover, on_fill, on_edge = mix(tint, accent, 0.55), mix(tint, accent, 0.16), mix(tint, accent, 0.5)
        tray = mix(tint, text, 0.06)
    return Theme(dark, tint, rgba(*overlay, key), rgba(*overlay, special), rgba(*overlay, hover), pressed_color,
                 QColor(*text), rgba(*text, 0.62), QColor(*accent), QColor(*accent_text),
                 tactile=True, edge=edge, edge_hover=edge_hover, highlight=highlight,
                 on_fill=on_fill, on_edge=on_edge, tray=tray, name=name)


def _hsv(rgb: tuple, saturation: float, value: float) -> QColor:
    """`rgb` with the same hue, its saturation and brightness scaled (a deeper or darker shade)."""
    h, s, v, _ = QColor(*rgb).getHsvF()
    return QColor.fromHsvF(max(0.0, h), min(1.0, s * saturation), min(1.0, v * value))


def build_theme(name: str) -> Theme:
    load_fonts()   # every window builds its theme first: the font is there before anything is drawn
    if name in _PALETTES:
        return _own_theme(name)
    if name == "contrast":
        return Theme(True, (0, 0, 0), QColor(0, 0, 0), QColor(0, 0, 0), QColor(60, 60, 0), QColor(110, 110, 0),
                     QColor(255, 255, 255), QColor(255, 255, 255), QColor(255, 255, 0), QColor(0, 0, 0),
                     border=QColor(255, 255, 255), opaque=True)
    dark = system_is_dark() if name == "system" else name == "dark"
    accent = QGuiApplication.palette().color(QPalette.ColorRole.Highlight)
    if dark:
        return Theme(True, (32, 32, 32), rgba(255, 255, 255, 0.10), rgba(255, 255, 255, 0.05),
                     rgba(255, 255, 255, 0.18), rgba(255, 255, 255, 0.07),
                     QColor(255, 255, 255), rgba(255, 255, 255, 0.62), accent.lighter(135), QColor(0, 0, 0))
    return Theme(False, (243, 243, 243), rgba(255, 255, 255, 0.78), rgba(255, 255, 255, 0.42),
                 rgba(255, 255, 255, 1.0), rgba(0, 0, 0, 0.06),
                 QColor(27, 27, 27), rgba(0, 0, 0, 0.60), accent, QColor(255, 255, 255))
