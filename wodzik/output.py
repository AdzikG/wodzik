"""Where typed text goes: the focused application, or a buffer in tests."""
import time

from . import winapi
from .engine.textutil import graphemes

REPLACE_GAP_S = 0.02
# a key event sent just before posted messages is handled after them (messages come first): text
# posted right after a shortcut (a macro: {ctrl+a}text) waits this long for it
KEYS_FIRST_S = 0.1
# Web editors (Teams, Gmail) take the caret moved by arrows into their own model only when the browser
# reports the selection change, a moment later: Backspace and text sent at once still land at the old
# place (an edit of an earlier word changed the last one). Editing a word waits this long after the
# arrows, and before the arrows that bring the caret back.
MOVE_GAP_S = 0.08


class SendInputOutput:
    """Sends text and key combinations to whichever window has keyboard focus. Where a program loses
    characters of a burst of key events (winapi.POSTED_TEXT: Notepad), text and plain keys go to its
    focused control as messages instead; shortcuts with modifiers always go as key events."""

    def __init__(self) -> None:
        self._erased = False  # the last thing sent was a run of Backspaces
        self._keys_at = 0.0   # when key events were last sent (see KEYS_FIRST_S)
        self._moved_at = 0.0     # when the caret was last moved with arrows (see MOVE_GAP_S)
        self._changed_at = 0.0   # when text or Backspace was last sent

    def _settle(self, moving: bool) -> None:
        """A pause where caret moves and changes of the text meet (MOVE_GAP_S): text or Backspace right
        after arrows, arrows right after text or Backspace. Typing alone never waits."""
        wait = MOVE_GAP_S - (time.monotonic() - (self._changed_at if moving else self._moved_at))
        if wait > 0:
            time.sleep(wait)
        if moving:
            self._moved_at = time.monotonic()
        else:
            self._changed_at = time.monotonic()

    def _posted(self) -> int:
        """The control to post to (winapi.posted_text_target), after key events sent just before it."""
        control = winapi.posted_text_target()
        if control:
            wait = KEYS_FIRST_S - (time.monotonic() - self._keys_at)
            if wait > 0:
                time.sleep(wait)
        return control

    def text(self, text: str) -> None:
        self._settle(moving=False)
        control = self._posted()
        if control:
            self._erased = False
            winapi.post_text(control, text)
            return
        if self._erased and text:
            # Some applications handle deletions asynchronously; text that arrives in the same
            # burst can be applied before they finish. A short pause keeps the two apart.
            time.sleep(REPLACE_GAP_S)
        self._erased = False
        winapi.send_text(text)
        self._keys_at = time.monotonic()

    def backspace(self, count: int = 1) -> None:
        if count > 0:
            self._settle(moving=False)
            self._key("back", count)
            self._erased = count > 1

    def combo(self, keys: list[str]) -> None:
        self._erased = False
        if len(keys) == 1 and keys[0] in winapi.POSTED_KEYS:
            self._key(keys[0])
            return
        winapi.send_combo(keys)
        self._keys_at = time.monotonic()

    def move(self, count: int) -> None:
        """The caret `count` characters to the right (negative: to the left), arrows in one burst."""
        if count:
            self._erased = False
            self._settle(moving=True)
            self._key("right" if count > 0 else "left", abs(count))

    def select_back(self, count: int) -> None:
        """Select the `count` characters before the caret (Shift + Left), as key events everywhere: a
        posted arrow knows no Shift. Waits as arrows after text do (MOVE_GAP_S)."""
        if count > 0:
            self._erased = False
            self._settle(moving=True)
            winapi.send_combo(["shift", "left"], repeat=count)
            self._keys_at = time.monotonic()

    def _key(self, key: str, repeat: int = 1) -> None:
        control = self._posted()
        if control:
            winapi.post_keys(control, key, repeat)
        else:
            winapi.send_combo([key], repeat=repeat)
            self._keys_at = time.monotonic()

    def hold(self, key: str, down: bool) -> None:
        winapi.send_key(key, down)
        self._keys_at = time.monotonic()


class BufferOutput:
    """Applies the same operations to a string, standing in for an application."""

    def __init__(self) -> None:
        self.buffer = ""
        self.caret: int | None = None      # None: at the end, where typing normally goes
        self.combos: list[list[str]] = []  # as the application sees them: held keys + pressed keys
        self.held: list[str] = []

    def _at(self) -> int:
        return len(self.buffer) if self.caret is None else self.caret

    def move(self, count: int) -> None:
        """As an arrow key: over whole graphemes (an emoji with its selector is one step)."""
        ends = [0]
        for part in graphemes(self.buffer):
            ends.append(ends[-1] + len(part))
        step = max(i for i, end in enumerate(ends) if end <= self._at())
        at = ends[max(0, min(len(ends) - 1, step + count))]
        self.caret = None if at == len(self.buffer) else at

    def hold(self, key: str, down: bool) -> None:
        if down and key not in self.held:
            self.held.append(key)
        elif not down and key in self.held:
            self.held.remove(key)

    def text(self, text: str) -> None:
        at = self._at()
        self.buffer = self.buffer[:at] + text + self.buffer[at:]
        if self.caret is not None:
            self.caret += len(text)

    def backspace(self, count: int = 1) -> None:
        if count > 0:
            at = self._at()
            cut = max(0, at - count)
            self.buffer = self.buffer[:cut] + self.buffer[at:]
            if self.caret is not None:
                self.caret = cut

    def combo(self, keys: list[str]) -> None:
        self.combos.append(self.held + keys)

    def select_back(self, count: int) -> None:
        """Shift + Left `count` times; the buffer keeps no selection, only the keys are recorded."""
        self.combos += [self.held + ["shift", "left"]] * count
