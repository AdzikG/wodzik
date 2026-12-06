"""Diver mode: when the keyboard dives into its floating icon. No Qt; the clock is passed in (tests use their own)."""

NEAR_DIPS = 12   # the cursor this close to the keyboard still counts as on it: brushing the edge does nothing


class Diver:
    """Decides, poll by poll, when the keyboard should dive.

    Once the cursor has been on the keyboard since it last came out (armed), it dives after the cursor has been
    away for the delay while nothing blocked it. Brought out by a click into a text field, the hotkey or the
    tray, the cursor is still in the document: the keyboard then waits the longer unseen delay, time to reach
    it, before it dives unused.
    """

    def __init__(self) -> None:
        self.armed = False
        self._away_since: float | None = None

    def reset(self) -> None:
        """The keyboard has just come out (or dived): wait for the cursor to come to it again."""
        self.armed = False
        self._away_since = None

    def step(self, now: float, near: bool, blocked: bool, delay_s: float, unseen_s: float) -> bool:
        """True when the keyboard should dive now. near: the cursor is on the keyboard or by its edge;
        blocked: something is going on that the keyboard must stay for (a key held, the menu open);
        unseen_s: the delay before the cursor has come to it (never shorter than delay_s)."""
        if near:
            self.armed = True
        if near or blocked:
            self._away_since = None
            return False
        if self._away_since is None:
            self._away_since = now
        return now - self._away_since >= (delay_s if self.armed else max(delay_s, unseen_s))
