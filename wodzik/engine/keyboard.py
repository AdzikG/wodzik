"""Key handling above the composer: sticky modifiers and routing of keys and shortcuts."""
import time

from .composer import Composer
from .t9 import T9_KEYS

MODIFIERS = ("ctrl", "shift", "alt", "win")
HELD = ("ctrl", "win")  # Shift and Alt stay virtual: they change what we send (see alt_chars)
OFF, ONCE, LOCKED = 0, 1, 2
DOUBLE_CLICK_S = 0.45
NO_TAP = ("", 0, 0.0)
MULTITAP_S = 1.0   # a second press of the same key within this time changes the letter instead of adding one


class KeyboardLogic:
    def __init__(self, output, composer: Composer, clock=time.monotonic, sleep=time.sleep):
        self.out = output
        self.composer = composer
        self.clock = clock
        self.sleep = sleep
        # "fn" is sticky like the others but never sent: it selects F keys and macros
        self.mods = dict.fromkeys(MODIFIERS + ("fn",), OFF)
        # the modifier clicked last, when, its state before and after the click
        self._last_toggle: tuple[str, float, int, int] = ("", 0.0, OFF, OFF)
        self._tap: tuple[str, int, float] = NO_TAP   # multi-tap: key, index of its letter shown, time
        self._tap_upper = False
        self.word_backspace = False   # a hold on Backspace deletes words, a click one character
        self.multitap_s = MULTITAP_S  # longer with auto-click, whose clicks come slower
        self.caps = False             # Caps Lock: letters are capitals, symbols stay as they are (unlike Shift)
        self.shift_caps = False       # the full layout: a double click (or hold) on Shift turns Caps Lock on

    # --- modifiers ------------------------------------------------------------

    def toggle_mod(self, name: str, lock: bool = False) -> None:
        """One click holds the modifier for the next key; a double click locks it, whatever the first click
        did (Shift on, off, or the automatic capital cancelled), unless the first one unlocked it.
        lock: auto-click rested on the key a second time, which stands for the double click (two rests
        are never 0.45 s apart)."""
        now = self.clock()
        last_name, last_time, last_state, left = self._last_toggle
        state = self.mods[name]
        # a key in between (a letter that used up Shift) makes the next click a click of its own
        second = last_name == name and state == left and (lock or now - last_time <= DOUBLE_CLICK_S)
        if second and last_state != LOCKED:
            self.lock_mod(name)
            return
        if name == "shift" and self.shift_caps and self.caps:   # a click on Shift ends Caps Lock
            self.caps = False
            self._set(name, OFF)
            self._last_toggle = (name, now, LOCKED, OFF)   # not the first click of a double click
            return
        if name == "shift" and state == OFF and self.composer.cap_pending:
            self.composer.cap_pending = False  # cancel the automatic capital letter
        else:
            self._set(name, ONCE if state == OFF else OFF)
        self._last_toggle = (name, now, state, self.mods[name])

    def lock_mod(self, name: str) -> None:
        """Lock a modifier at once (a hold on its key); Shift locked replaces the automatic capital."""
        if name == "shift":
            self.composer.cap_pending = False
            if self.shift_caps:   # the full layout has Caps Lock: Shift locked would be the same, symbols aside
                self.caps = True
                self._set(name, OFF)
                self._last_toggle = (name, self.clock(), LOCKED, LOCKED)
                return
        self._last_toggle = (name, self.clock(), LOCKED, LOCKED)   # a click right after unlocks it
        self._set(name, LOCKED)

    def _set(self, name: str, state: int) -> None:
        """Ctrl and Win are really held down while active, so they also apply
        to mouse clicks in other windows (Ctrl+click selects several files)."""
        was_down = self.mods[name] != OFF
        self.mods[name] = state
        if name in HELD and was_down != (state != OFF):
            self.out.hold(name, state != OFF)

    def release_all(self) -> None:
        """Let go of every held modifier; Shift is left alone."""
        for name in HELD:
            self._set(name, OFF)

    def toggle_caps(self) -> None:
        self.caps = not self.caps

    @property
    def uppercase(self) -> bool:
        return self.mods["shift"] != OFF or self.caps or self.composer.cap_pending

    def _capital(self) -> bool:
        """A clicked letter is a capital: Shift, Caps Lock, or a sentence start after a space (plik.txt
        stays small)."""
        return (self.mods["shift"] != OFF or self.caps
                or (self.composer.cap_pending and not self.composer.glued))

    def mod_states(self) -> dict[str, str]:
        """Modifiers to highlight: name -> 'on' | 'locked'."""
        states = {m: ("locked" if s == LOCKED else "on") for m, s in self.mods.items() if s != OFF}
        if self.composer.cap_pending:
            states.setdefault("shift", "on")
        return states

    def _held(self, include_shift: bool = True) -> list[str]:
        return [m for m in MODIFIERS if self.mods[m] != OFF and (include_shift or m != "shift")]

    def _release_once(self) -> None:
        for name, state in self.mods.items():
            if state == ONCE:
                self._set(name, OFF)

    # --- keys -----------------------------------------------------------------

    @property
    def shortcut_held(self) -> bool:
        """Ctrl, Alt or Win is active: the next key is a shortcut, not text."""
        return bool(self._held(include_shift=False))

    @property
    def alt_chars(self) -> bool:
        """Alt on its own works like AltGr: keys type their alternative character (n -> ń)."""
        return self.mods["alt"] != OFF and self.mods["ctrl"] == OFF and self.mods["win"] == OFF

    def char(self, ch: str, alt: str = "", at: tuple[float, float] | None = None) -> None:
        """alt: the key's alternative character, typed instead of ch while Alt is active.
        at: where on its key it was clicked (see Composer.type_char)."""
        self._tap = NO_TAP
        if alt and self.alt_chars:
            ch = alt
        elif self._held(include_shift=False):  # Ctrl+C and friends: a key press, not text
            self._send_combo(self._held() + [ch])
            return
        if len(ch) == 1 and ch.isalpha() and self._capital():  # an emoticon like xD is typed as it is
            ch = ch.upper()
        self.composer.type_char(ch, at)
        for name in ("shift", "alt"):
            if self.mods[name] == ONCE:
                self.mods[name] = OFF

    def key(self, name: str) -> None:
        """A non-character key: space, back, enter, tab, arrows..."""
        self._tap = NO_TAP
        text_key = name in ("space", "back", "back_word", "enter")
        if self._held(include_shift=not text_key):
            self._send_combo(self._held() + ["back" if name == "back_word" else name])
        elif name == "space":
            self.composer.space()
        elif name == "back":
            # with Backspace deleting words on hold, a click is always one character, after a swipe too
            self.composer.backspace(whole_swipe=not self.word_backspace)
        elif name == "back_word":
            if not self.composer.backspace_word():
                self._send_combo(["ctrl", "back"])   # the text before the caret is unknown: the app knows it
        elif name == "enter":
            # Shift+Enter is a line break where Enter sends (chats, Teams, ChatGPT): it must reach the
            # application as that combination, Shift being virtual
            shift = self.mods["shift"] != OFF
            self.composer.enter(shift=shift)
            if shift and self.mods["shift"] == ONCE:
                self.mods["shift"] = OFF
        else:
            self._send_combo([name])

    def combo(self, keys: list[str]) -> None:
        """A shortcut button; sticky modifiers are added to it (Shift + End selects).
        A media key alone (play, volume) goes as it is: it moves no caret, the typed text stays known."""
        self._tap = NO_TAP
        if len(keys) == 1 and keys[0].startswith(("media_", "volume_")):
            self.out.combo(keys)
            return
        self._send_combo([m for m in self._held() if m not in keys] + keys)

    def t9(self, digit: str, at: tuple[float, float] | None = None) -> None:
        """A press of a T9 key: one more letter of a word the dictionary will work out.
        at: where in the field it was clicked (see Composer.t9_key)."""
        if self.composer.secret and digit in T9_KEYS and not self._held(include_shift=False):
            # a password field shows dots and no suggestions: a dictionary guess would type another
            # password unseen, so the letters are picked one by one
            self.multitap(digit, T9_KEYS[digit])
            return
        self._tap = NO_TAP
        if self._held(include_shift=False):  # Ctrl+2 and friends
            self._send_combo(self._held() + [digit])
            return
        case = "upper" if self.mods["shift"] == LOCKED or self.caps else "title" if self._capital() else ""
        self.composer.t9_key(digit, case, at)
        if self.mods["shift"] == ONCE:
            self.mods["shift"] = OFF

    def multitap(self, key: str, letters: str) -> None:
        """Classic multi-tap: repeated presses of one key step through its letters (abc: a, b, c, a...).

        A press of another key, or a pause longer than MULTITAP_S, starts the next letter.
        """
        now = self.clock()
        last_key, index, at = self._tap
        if last_key == key and now - at <= self.multitap_s and not self._held(include_shift=False):
            before, index = letters[index], (index + 1) % len(letters)
            if not before.isalnum():   # T9's .,?!: the space put after a mark stays after the next one
                self.composer.retype_mark(before, letters[index])
            else:
                self.composer.retype_last(letters[index].upper() if self._tap_upper else letters[index])
        else:
            index = 0
            self._tap_upper = self._capital()
            shortcut = bool(self._held(include_shift=False))   # as in char(): Ctrl, Alt or Win make it a key press
            self.char(letters[0])   # the first letter goes the normal way: Shift, shortcuts, suggestions
            if shortcut:
                return   # it became a shortcut, not a letter: there is nothing to step through
        self._tap = (key, index, now)

    def tap_mark(self) -> tuple[str, int, float] | None:
        """The multi-tap key whose letter the next press would change: (key, index of the letter shown,
        seconds left for that press), None once a press would add a new letter."""
        key, index, at = self._tap
        left = self.multitap_s - (self.clock() - at)
        return (key, index, left) if key and left > 0 else None

    @property
    def can_swipe(self) -> bool:
        """A swipe types a word, which makes no sense while a shortcut modifier or Fn is active."""
        return not self._held(include_shift=False) and not self.fn_active

    def swipe(self, words: list[str]) -> None:
        """Type the best reading of a swipe (see Composer.swipe), capitalised as Shift says."""
        self._tap = NO_TAP
        if not self.can_swipe:
            return
        self.composer.swipe(self.swipe_cased(words))
        if self.mods["shift"] == ONCE:
            self.mods["shift"] = OFF

    def swipe_cased(self, words: list[str]) -> list[str]:
        """The readings of a swipe as Shift and Caps Lock say."""
        if self.mods["shift"] == LOCKED or self.caps:
            words = [w.upper() for w in words]
        elif self.uppercase:
            words = [w[:1].upper() + w[1:] for w in words]
        return list(dict.fromkeys(words))

    @property
    def fn_active(self) -> bool:
        return self.mods["fn"] != OFF

    def run_macro(self, steps: list) -> None:
        """Play parsed macro steps (see engine.macros); an empty list only lets go of a one-shot Fn."""
        self._tap = NO_TAP
        if steps:
            self.release_all()  # a macro means what it says, whatever happens to be held
        for kind, value in steps:
            if kind == "text":
                self.out.text(value)
            elif kind == "combo":
                try:
                    self.out.combo(value)
                except ValueError:
                    pass
            elif kind == "pause":
                self.sleep(value / 1000)
        if steps:
            self.composer.reset()
        self._release_once()

    def pick(self, suggestion: str) -> None:
        self._tap = NO_TAP
        self.release_all()  # text typed with Ctrl or Alt down would act as shortcuts
        self.composer.pick(suggestion)
        if self.mods["shift"] == ONCE:
            self.mods["shift"] = OFF

    def _send_combo(self, keys: list[str]) -> None:
        down = [m for m in HELD if self.mods[m] != OFF]  # already pressed, must not be released by the combo
        try:
            self.out.combo([k for k in keys if k not in down])
        except ValueError:
            pass  # a character with no key on the current layout
        self.composer.reset()  # the caret may have moved; the typed context is unknown now
        self._release_once()
