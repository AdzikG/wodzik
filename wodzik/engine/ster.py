"""Ster: a key that works as a pointing stick. No Qt here.

The cursor's offset from the key's centre (in key widths) says where to and how fast. In "text" the caret
moves (characters, then words, then a jump to the start or end of the line; lines, then pages); in
"scroll" the window scrolls, smoothly, faster the further out. Each step() turns the offset held for dt
seconds into actions; the caller sends them.
"""
from dataclasses import dataclass, field

TEXT, SCROLL = "text", "scroll"
# zone edges in key widths: inside DEAD nothing moves; then zone 1 to NEAR, zone 2 to FAR, zone 3 beyond
DEAD, NEAR, FAR = 0.3, 1.0, 2.0
# Rates at speed 1 (the settings' text_speed and scroll_speed multiply them). Halved 2026-12-11: twice
# these was too quick for the user.
CHARS_PER_S = (1.5, 4.0)     # zone 1, sideways: characters a second from its inner to its outer edge
WORDS_PER_S = (1.5, 3.0)     # zone 2, sideways: words
LINES_PER_S = (1.5, 5.0)     # zones 1 and 2, up and down: lines (1.5 a second all through zone 1)
PAGES_PER_S = 1.0            # zone 3, up and down: pages
# scrolling, wheel units a second: zone 1 in, zone 2 in, zone 2 out, zone 3 (2026-12-10: 120, 480, 2400, 3600
# was too quick for the user; 2026-12-11 halved again)
WHEEL_PER_S = (25.0, 100.0, 450.0, 700.0)
# wheel units sent at once at least (a notch is 120): small steps often, or a slow scroll goes in jerks
# (30 was jerky for the user, 2026-12-10)
WHEEL_STEP = 6
# once moving along one axis it stays there; the other takes over only when this many times as far out
# (a sideways move with a little up went up, 2026-12-10); back in the dead zone the lock is gone
AXIS_SWITCH = 2.0


@dataclass
class Action:
    """keys: a key combination to press `count` times (["ctrl", "left"]); or a wheel turn (wheel units,
    positive up or to the right)."""
    keys: tuple = ()
    count: int = 0
    wheel: int = 0
    horizontal: bool = False


@dataclass
class Steer:
    text_speed: float = 1.0           # multiplies the caret's rates (CHARS_PER_S ... PAGES_PER_S)
    scroll_speed: float = 1.0         # multiplies WHEEL_PER_S
    mode: str = TEXT
    _acc: float = 0.0                 # steps owed in the current unit
    _unit: tuple = ()                 # (axis, zone, direction) of the steps owed
    _jumped: tuple = ()               # the zone 3 jump made sideways, until the cursor leaves zone 3
    _wheel: list = field(default_factory=lambda: [0.0, 0.0])   # wheel units owed: vertical, horizontal
    moved: bool = False               # something was sent since start()
    _axis: str = ""                   # "x" or "y" while moving along it (AXIS_SWITCH), "" at rest

    def zones(self) -> tuple[float, float, float]:
        """(dead, near, far) radii in key widths."""
        return DEAD, NEAR, FAR

    def start(self, mode: str) -> None:
        self.mode, self._acc, self._unit, self._jumped, self._wheel, self.moved = mode, 0.0, (), (), [0.0, 0.0], False
        self._axis = ""

    def zone(self, distance: float) -> int:
        dead, near, far = self.zones()
        return 0 if distance < dead else 1 if distance < near else 2 if distance < far else 3

    def axis(self, dx: float, dy: float) -> str:
        """The axis an offset moves along: "x", "y", or "" in the dead zone. The one moved along so far
        keeps it until the other is AXIS_SWITCH times as far out."""
        ax, ay = abs(dx), abs(dy)
        if max(ax, ay) < self.zones()[0]:
            return ""
        if self._axis == "x":
            return "y" if ay >= AXIS_SWITCH * ax else "x"
        if self._axis == "y":
            return "x" if ax >= AXIS_SWITCH * ay else "y"
        return "x" if ax >= ay else "y"

    def step(self, dx: float, dy: float, dt: float) -> list[Action]:
        """Actions for an offset (dx right, dy down, key widths) held for dt seconds."""
        self._axis = self.axis(dx, dy)
        actions = self._scroll(dx, dy, dt) if self.mode == SCROLL else self._text(dx, dy, dt)
        self.moved = self.moved or bool(actions)
        return actions

    def label(self, dx: float, dy: float) -> str:
        """What the key shows while held: the direction and what moves."""
        axis = self.axis(dx, dy)
        if not axis:
            return ""
        horizontal = axis == "x"
        if self.mode == SCROLL:   # the way it scrolls, and how fast
            zone = self.zone(abs(dx) if horizontal else abs(dy))
            arrow = ("←" if dx < 0 else "→") if horizontal else ("↑" if dy < 0 else "↓")
            return arrow + " " + ("wolno", "szybciej", "najszybciej")[zone - 1]
        zone = self.zone(abs(dx) if horizontal else abs(dy))
        if zone == 0:
            return ""
        if horizontal:
            arrow = "←" if dx < 0 else "→"
            return arrow + " " + ("znaki", "słowa", "wiersz")[zone - 1]
        return ("↑" if dy < 0 else "↓") + " " + ("wiersze", "wiersze", "strony")[zone - 1]

    # --- text ------------------------------------------------------------------

    def _text(self, dx: float, dy: float, dt: float) -> list[Action]:
        horizontal = self._axis == "x"
        d = abs(dx) if horizontal else abs(dy)
        zone = self.zone(d) if self._axis else 0
        if zone < 3:
            self._jumped = ()
        if zone == 0:
            self._unit, self._acc = (), 0.0
            return []
        sign = (1 if dx > 0 else -1) if horizontal else (1 if dy > 0 else -1)
        unit = ("x" if horizontal else "y", zone, sign)
        if horizontal and zone == 3:   # one jump to the line's start or end, again only after leaving zone 3
            if self._jumped == unit:
                return []
            self._jumped, self._unit = unit, unit
            return [Action(("end",) if sign > 0 else ("home",), 1)]
        if unit != self._unit:   # a new unit or direction: its first step at once
            self._unit, self._acc = unit, 1.0
        dead, near, far = self.zones()
        if horizontal:
            low, high = (CHARS_PER_S if zone == 1 else WORDS_PER_S)
            inner, outer = (dead, near) if zone == 1 else (near, far)
        elif zone == 3:
            low = high = PAGES_PER_S
            inner, outer = far, far + 1
        else:
            low, high = (LINES_PER_S[0], LINES_PER_S[0]) if zone == 1 else LINES_PER_S
            inner, outer = (dead, near) if zone == 1 else (near, far)
        share = min(1.0, max(0.0, (d - inner) / (outer - inner)))
        self._acc += (low + (high - low) * share) * max(0.1, self.text_speed) * dt
        count = int(self._acc)
        if not count:
            return []
        self._acc -= count
        if horizontal:
            keys = ("ctrl", "right" if sign > 0 else "left") if zone == 2 else ("right" if sign > 0 else "left",)
        else:
            keys = (("pgdn" if sign > 0 else "pgup") if zone == 3 else ("down" if sign > 0 else "up"),)
        return [Action(keys, count)]

    # --- scroll ----------------------------------------------------------------

    def _speed(self, d: float) -> float:
        """Wheel units a second for an offset of d along one axis."""
        dead, near, far = self.zones()
        zone = self.zone(d)
        if zone == 0:
            return 0.0
        if zone == 3:
            speed = WHEEL_PER_S[3]
        elif zone == 1:
            speed = WHEEL_PER_S[0] + (WHEEL_PER_S[1] - WHEEL_PER_S[0]) * (d - dead) / (near - dead)
        else:
            speed = WHEEL_PER_S[1] + (WHEEL_PER_S[2] - WHEEL_PER_S[1]) * (d - near) / (far - near)
        return speed * max(0.1, self.scroll_speed)

    def _scroll(self, dx: float, dy: float, dt: float) -> list[Action]:
        actions = []
        for i, (d, horizontal) in enumerate(((dy, False), (dx, True))):
            # only along the axis it moves on: a little of the other way scrolls nothing
            speed = self._speed(abs(d)) if self._axis == ("x" if horizontal else "y") else 0.0
            if not speed:
                self._wheel[i] = 0.0
                continue
            # the wheel turns up for a positive delta: the view goes down for a cursor below the centre
            direction = (1 if d > 0 else -1) if horizontal else (-1 if d > 0 else 1)
            if self._wheel[i] * direction < 0:
                self._wheel[i] = 0.0
            if not self._wheel[i]:
                self._wheel[i] = direction * WHEEL_STEP   # the first step at once
            else:
                self._wheel[i] += direction * speed * dt
            if abs(self._wheel[i]) >= WHEEL_STEP:
                sent = int(self._wheel[i])
                self._wheel[i] -= sent
                if not self._wheel[i]:
                    self._wheel[i] = direction * 1e-9   # keeps "under way": no second immediate step
                actions.append(Action(wheel=sent, horizontal=horizontal))
        return actions
