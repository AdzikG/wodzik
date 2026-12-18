"""Draws Wodzik's own key icons, the "Rozsypka" family: solid shapes whose end falls apart into squares.

Needs shapely, which is not among the project's requirements: run it from a venv of its own.
    python tools/build_icons.py                        # wodzik/ui/icons/w-*.svg
    python tools/build_icons.py --android <res/drawable>   # key_*.xml of the Android keyboard too
"""
import argparse
from pathlib import Path

from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

ICONS = Path(__file__).parents[1] / "wodzik" / "ui" / "icons"
R = 12   # segments in a quarter of a rounded corner


def stroke(points, width, cap="round"):
    return LineString(points).buffer(width / 2, quad_segs=R, cap_style=cap)


def rounded(shape, r):
    return shape.buffer(-r, quad_segs=R).buffer(r, quad_segs=R)


def ellipse(x, y, rx, ry=None):
    return affinity.scale(Point(x, y).buffer(1, quad_segs=24), rx, ry or rx)


def rect(x, y, w, h, r):
    return box(x + r, y + r, x + w - r, y + h - r).buffer(r, quad_segs=R)


def curve(a, b, c, n=24):
    """Points of a quadratic curve."""
    return [tuple((1 - t) ** 2 * p + 2 * t * (1 - t) * q + t * t * s for p, q, s in zip(a, b, c))
            for t in (i / n for i in range(n + 1))]


def crumbs(shape, *squares):
    """The shape with the squares (centre x, y, half a side) that fell off it."""
    return unary_union([shape] + [rect(x - h, y - h, 2 * h, 2 * h, h * 0.4) for x, y, h in squares])


def icons():
    """Every icon in a box of 24 units."""
    back = Polygon([(1, 12), (8, 4.2), (12.6, 4.2), (12.6, 19.8), (8, 19.8)])
    enter = Polygon([(1.2, 15.4), (9, 8), (9, 13.2), (17.4, 13.2), (17.4, 10.4), (22.2, 10.4), (22.2, 17.6),
                     (9, 17.6), (9, 22.8)])
    shift = Polygon([(12, 1.8), (22.4, 12.4), (17, 12.4), (17, 14.6), (7, 14.6), (7, 12.4), (1.6, 12.4)])
    face = rounded(ellipse(12, 12, 10.4).difference(box(15.4, 0, 24, 24)), 0.7)
    for hole in (ellipse(7, 9, 1.35, 1.7), ellipse(11.9, 9, 1.35, 1.7), stroke(curve((5.6, 14), (9.4, 19.2), (13, 14)), 2)):
        face = face.difference(hole)
    board = rect(3.6, 3.6, 16.8, 18.8, 2.8).difference(rect(6.9, 0.2, 10.2, 7, 2.2)).difference(box(0, 14.4, 24, 24))
    bend = list(affinity.scale(LineString(Point(14.6, 13.9).buffer(5.6, quad_segs=24).exterior.coords), 1, 1).coords)
    bend = sorted((p for p in bend if p[0] >= 14.6 - 1e-9), key=lambda p: p[1])   # the right half, top to bottom
    undo = stroke([(7, 8.3), *bend, (8.5, 19.5)], 4.4, "flat").union(Polygon([(1, 8.3), (8.6, 1.6), (8.6, 15)]))
    pencil = crumbs(rounded(Polygon([(-1.4, 12), (5, 8.6), (15, 8.6), (15, 15.4), (5, 15.4)]), 0.6),
                    (17.8, 10.1, 1.35), (17.8, 13.9, 1.35), (21.8, 12, 1.25))
    left = Polygon([(1, 12), (10, 3.4), (10, 9.2), (14, 9.2), (14, 14.8), (10, 14.8), (10, 20.6)])
    return {
        "back": crumbs(rounded(back, 0.9), (16, 6, 1.6), (16, 12, 1.6), (16, 18, 1.6), (20.6, 9, 1.35), (20.6, 15, 1.35)),
        "enter": crumbs(rounded(enter, 0.6), (17.9, 7.6, 1.2), (21.8, 7.6, 1.2), (19.85, 3.4, 1.2)),
        "shift": crumbs(rounded(shift, 0.7), (8, 17.6, 1.3), (12, 17.6, 1.3), (16, 17.6, 1.3), (10, 21.7, 1.25),
                        (14, 21.7, 1.25)),
        "emoji": crumbs(face, (18.5, 6, 1.5), (18.5, 12, 1.5), (18.5, 18, 1.5), (22.4, 9, 1.2), (22.4, 15, 1.2)),
        "paste": crumbs(rounded(board, 0.7).union(rect(8.4, 1.2, 7.2, 4.4, 1.5)), (5.6, 17.6, 1.6), (12, 17.6, 1.6),
                        (18.4, 17.6, 1.6), (8.8, 21.9, 1.3), (15.2, 21.9, 1.3)),
        "undo": crumbs(rounded(undo.difference(box(0, 15.5, 13.4, 24)), 0.6), (10.8, 17.9, 1.15), (10.8, 21.1, 1.15),
                       (6.9, 19.5, 1.15)),
        "mic": crumbs(rect(8, 1, 8, 12.6, 4).union(stroke([(4.6, 10), *curve((4.6, 10), (4.8, 16.9), (12, 16.9)),
                                                           *curve((12, 16.9), (19.2, 16.9), (19.4, 10))], 2.2)),
                      (12, 20.2, 1.25), (8.2, 22.4, 1.15), (15.8, 22.4, 1.15)),
        "pencil": affinity.rotate(pencil, -45, origin=(12, 12)),
        "left": crumbs(rounded(left, 0.6), (17, 10.1, 1.35), (17, 13.9, 1.35), (21.2, 12, 1.3)),
        "close": crumbs(stroke([(4.6, 4.6), (19.4, 19.4)], 4).union(stroke([(4.6, 19.4), (12, 12)], 4)),
                        (16.8, 7.2, 1.5), (20.4, 3.6, 1.3)),
    }


def path(shape):
    def ring(line):
        return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in list(line.simplify(0.012).coords)[:-1]) + "Z"
    return "".join(ring(part.exterior) + "".join(map(ring, part.interiors)) for part in getattr(shape, "geoms", [shape]))


SVG = """<!-- Drawn for Wodzik by tools/build_icons.py -->
<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="currentColor">
  <path fill-rule="evenodd" d="{}"/>
</svg>
"""
VECTOR = """<?xml version="1.0" encoding="utf-8"?>
<!-- Drawn for Wodzik by tools/build_icons.py of the Windows project -->
<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="24dp" android:height="24dp" android:viewportWidth="24" android:viewportHeight="24">
    <path android:pathData="{}" android:fillColor="#ffffff" android:fillType="evenOdd" />
</vector>
"""
WINDOWS = ("back", "enter", "shift", "emoji", "mic", "pencil", "left", "close")
ANDROID = {"back": "key_back", "enter": "key_enter", "shift": "key_shift", "emoji": "key_smile", "paste": "key_paste",
           "undo": "key_undo"}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--android", type=Path)
    android = parser.parse_args().android
    drawn = icons()
    for name in WINDOWS:
        (ICONS / f"w-{name}.svg").write_text(SVG.format(path(drawn[name])), encoding="utf-8", newline="\n")
    if android:
        for name, file in ANDROID.items():
            (android / f"{file}.xml").write_text(VECTOR.format(path(drawn[name])), encoding="utf-8", newline="\n")
