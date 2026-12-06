"""The keycap look of Wodzik's own themes (design variant B): colours, the cap's edge, hover and press
animations, the words in the suggestion tray, the swipe comet."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from wodzik.ui import keygrid, layouts
from wodzik.ui.keygrid import Key, KeyGrid, _ease_out
from wodzik.ui.theme import build_theme

app = QApplication.instance() or QApplication([])


def close(color: QColor, hex_: str, within: int = 3) -> bool:
    other = QColor(hex_)
    return all(abs(a - b) <= within for a, b in zip(color.getRgb()[:3], other.getRgb()[:3]))


@pytest.fixture
def grid():
    grid = KeyGrid(build_theme("graphite"))
    grid.resize(760, 250)
    grid.set_rows(layouts.key_rows("letters", polish=True))
    yield grid
    grid.deleteLater()


def key(grid, key_id):
    return next(k for _, k in grid._cells if k.id == key_id)


def test_graphite_has_the_design_colours():
    t = build_theme("graphite")
    assert t.tactile
    for color, wanted in ((t.edge, "#0d1014"), (t.edge_hover, "#1d6f68"), (t.on_fill, "#22403d"),
                          (t.on_edge, "#17544f"), (t.tray, "#11141a")):
        assert close(color, wanted), (color.name(), wanted)
    assert not build_theme("contrast").tactile and not build_theme("dark").tactile


def test_ease_out_is_the_css_curve():
    assert _ease_out(0) == pytest.approx(0, abs=1e-4) and _ease_out(1) == pytest.approx(1, abs=1e-4)
    assert _ease_out(0.5) == pytest.approx(0.685, abs=0.01)   # cubic-bezier(0, 0, 0.58, 1)
    values = [_ease_out(x / 20) for x in range(21)]
    assert values == sorted(values)


def test_a_rising_key_shows_no_edge_above_its_face(grid):
    """It once flashed the accent at its top: the edge was the whole cap minus the face."""
    image = QImage(80, 80, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    face = grid._paint_cap(p, QRectF(10, 10, 50, 57), 8, QColor("#2d333d"), QColor("#ff0000"), 0.5, None)
    p.end()
    above = [QColor(image.pixel(35, y)) for y in range(10, int(face.top()))]
    assert above and all(c.red() < 200 or c.alpha() == 0 for c in above)
    below = QColor(image.pixel(35, int(face.bottom() + 0.5)))   # the first row under the face
    assert below.red() > 200   # the edge is under the face


def test_the_hover_fades_in_and_out(grid):
    g = key(grid, "c:g")
    grid._hover = g
    assert grid._anim.isActive()
    assert grid._glow(g) < 0.5
    since = grid._glows[id(g)][1]
    assert grid._glow(g, since + keygrid.HOVER_S) == pytest.approx(1)
    grid._hover = None
    assert grid._glow(g) > 0   # fading out from where it was, not jumping to 0
    grid._glows.clear()
    grid._anim_tick()
    assert not grid._anim.isActive()


def test_a_released_key_springs_back(grid):
    g = key(grid, "c:g")
    grid._pressed = g
    assert grid._sink(g) == 1
    grid._pressed = None
    assert 0 < grid._sink(g) <= 1
    grid._springs[id(g)] = (g, time.monotonic() - keygrid.SPRING_S)
    assert grid._sink(g) == pytest.approx(0, abs=1e-3)


def test_the_base_layer_shows_keys_at_rest_whatever_animates(grid):
    g = key(grid, "c:g")
    grid._hover = grid._pressed = g
    grid._painting_base = True
    assert grid._glow(g) == 0 and grid._sink(g) == 0
    grid._painting_base = False


def test_words_in_the_tray_are_as_wide_as_their_text():
    bar = KeyGrid(build_theme("graphite"))
    bar.resize(700, 40)
    bar.text_ratio = 0.44
    bar.set_rows([[Key("a", "i", "suggestion", "i"), Key("b", "zobaczyłem", "suggestion", "zobaczyłem")]], flow=True)
    (short, _), (long_, _) = bar._cells
    assert short.left() == pytest.approx(4)   # from the left, as in the design
    assert short.width() < 40 < long_.width()
    assert long_.left() - short.right() == pytest.approx(4)


def test_the_comet_draws_itself_in_after_release(grid):
    now = time.monotonic()
    grid._ghost = ([QPointF(10, 10), QPointF(60, 20)], [now - keygrid.TRAIL_FADE_S - 0.1, now - 0.1])
    assert grid._comet() is not None
    grid._fade.start(keygrid.TRAIL_FRAME_MS)
    grid._trail_tick()
    assert grid._ghost is not None and len(grid._ghost[0]) == 1   # the old point is gone, the fresh one stays
    grid._ghost[1][0] = now - keygrid.TRAIL_FADE_S - 0.1
    grid._trail_tick()
    assert grid._ghost is None and not grid._fade.isActive()


def test_the_trail_is_wider_where_the_cursor_went_slowly_and_thins_out_with_age(grid):
    now = time.monotonic()
    slow = grid._comet_radii([(i * 6.0, 0.0, now - 0.2 + i * 0.02) for i in range(11)], now, 6.0)
    fast = grid._comet_radii([(i * 60.0, 0.0, now - 0.2 + i * 0.02) for i in range(11)], now, 6.0)
    assert slow[-1][2] > 1.5 * fast[-1][2]
    old = grid._comet_radii([(0.0, 0.0, now - keygrid.TRAIL_FADE_S), (6.0, 0.0, now)], now, 6.0)
    assert old[0][2] == pytest.approx(0.0, abs=1e-3) and old[1][2] > 1.0


def test_the_trail_has_round_ends_only_at_its_start_and_at_sharp_turns(grid):
    bend = [(0.0, 0.0, 3.0), (20.0, 0.0, 3.0), (40.0, 4.0, 3.0), (20.0, 6.0, 3.0)]
    assert grid._comet_joints(bend) == [bend[0], bend[2]]
