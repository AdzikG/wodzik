"""User settings: one YAML file in %APPDATA%\\Wodzik, applied live through listeners."""
import base64
import copy
import json
import os
import shutil
from pathlib import Path
from typing import Any, Callable

import yaml

from .protect import MAGIC, protect, unprotect, write_atomic
from .shortcut_edit import DEFAULT_GROUP, MAX_GROUPS, normalize_groups, panel_fits, valid_groups

PROTECTED = "protected"   # key under which an encrypted value is stored in the file
SEALED = ("macros", "code_macros")   # sections stored encrypted; never exported or imported
# privacy switches only this computer decides: neither exported nor imported
LOCAL_PRIVACY = ("privacy.hide_from_capture", "privacy.record_gestures", "privacy.private")

APP_NAME = "Wodzik"
SUPPORT_URL = "https://buycoffee.to/wodzik"   # only ever opened in the browser, on a click
APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
BASE_SIZE = (860, 300)

# Rows of the shortcut panel. keys: key names joined with "+"; text: what the button does, shown in
# its tooltip (and on the button when it has no icon); icon: name of a file in ui/icons/panel (Phosphor), or a
# code point of Segoe Fluent Icons such as E7A7. Each row fills the panel, its buttons equally wide.
SHORTCUTS = [
    [{"icon": "undo-2", "text": "Cofnij", "keys": "ctrl+z"}, {"icon": "redo-2", "text": "Ponów", "keys": "ctrl+y"},
     {"icon": "save", "text": "Zapisz", "keys": "ctrl+s"}],
    [{"icon": "scissors", "text": "Wytnij", "keys": "ctrl+x"}, {"icon": "copy", "text": "Kopiuj", "keys": "ctrl+c"},
     {"icon": "clipboard-paste", "text": "Wklej", "keys": "ctrl+v"}],
    [{"icon": "text-select", "text": "Zaznacz wszystko", "keys": "ctrl+a"},
     {"icon": "search", "text": "Znajdź", "keys": "ctrl+f"},
     {"icon": "clipboard-list", "text": "Historia schowka", "keys": "win+v"}],
    [{"icon": "eraser", "text": "Usuń słowo", "keys": "ctrl+back"},
     {"icon": "camera", "text": "Screenshot", "keys": "win+shift+s"}],
    [{"icon": "arrow-left-to-line", "text": "Początek wiersza", "keys": "home"},
     {"icon": "arrow-up", "text": "W górę", "keys": "up"},
     {"icon": "arrow-right-to-line", "text": "Koniec wiersza", "keys": "end"}],
    [{"icon": "arrow-left", "text": "W lewo", "keys": "left"}, {"icon": "arrow-down", "text": "W dół", "keys": "down"},
     {"icon": "arrow-right", "text": "W prawo", "keys": "right"}],
    [{"icon": "arrow-up-to-line", "text": "Strona w górę", "keys": "pgup"},
     {"icon": "arrow-down-to-line", "text": "Strona w dół", "keys": "pgdn"}],
]

# The panel of the first versions; a settings file that still holds exactly this gets the new one.
_FIRST_SHORTCUTS = [
    [{"text": "Cofnij", "keys": "ctrl+z"}, {"text": "Ponów", "keys": "ctrl+y"}, {"text": "Zapisz", "keys": "ctrl+s"}],
    [{"text": "Wytnij", "keys": "ctrl+x"}, {"text": "Kopiuj", "keys": "ctrl+c"}, {"text": "Wklej", "keys": "ctrl+v"}],
    [{"text": "Zazn. wsz.", "keys": "ctrl+a"}, {"text": "Znajdź", "keys": "ctrl+f"}, {"text": "Schowek", "keys": "win+v"}],
    [{"text": "Usuń słowo", "keys": "ctrl+back"}, {"text": "Del", "keys": "del"}, {"text": "Wycinek", "keys": "win+shift+s"}],
    [{"text": "Home", "keys": "home"}, {"text": "↑", "keys": "up"}, {"text": "End", "keys": "end"}],
    [{"text": "←", "keys": "left"}, {"text": "↓", "keys": "down"}, {"text": "→", "keys": "right"}],
    [{"text": "← słowo", "keys": "ctrl+left"}, {"text": "Tab", "keys": "tab"}, {"text": "słowo →", "keys": "ctrl+right"}],
]

DEFAULTS: dict[str, Any] = {
    "appearance": {
        # graphite | midnight | forest | sand | mist (own palettes) | system | light | dark | contrast
        "theme": "mist",   # a new install: theme_for(), by Windows' light or dark mode
        "blur": True,
        "opacity": 0.70,            # background opacity, 0.2-1.0
        "idle_opacity": 1.0,        # whole-window opacity when the cursor is elsewhere
        "font_scale": 1.0,
        "key_gap": 6,                # the design (variant B): 6 px between keys
        "panel": True,              # show the shortcut panel on the right
        "text_preview": True,       # the drag strip shows the end of the text typed, the last word marked
        "letter_hints": True,       # Polish letters in the corners of the letter keys (ą on a)
        "shift_accent": True,       # the Shift characters over digits and symbols in the theme's accent
    },
    # language: pl | en | pl+en; swipe: dragging over the letters types a whole word
    # mode: qwerty | t9 (the last one used is kept)
    # t9_multitap: T9 fields type letter by letter (abc abc abc -> c) instead of guessing the word
    # profile: text | code; code_language: the language of the code mode (engine/code.py)
    # code_styles: naming style chosen per language, when not the language's default
    # t9_available / code_available: the mode can be switched on from the tool strip at all
    "typing": {"language": "pl", "mode": "qwerty", "t9_multitap": False, "hold_ms": 400, "swipe": True,
               "swipe_trail": True, "swipe_preview": True, "profile": "text", "code_language": "python", "code_styles": {},
               "t9_available": False, "code_available": False, "auto_digits": True,   # numbers field: &123
               "letters_after_digits": True,   # &123: a space after a digit brings the letters back
               "word_backspace": False,    # a hold on Backspace deletes words, a click one character
               "number_row": False,        # a row of digits above the letters (QWERTY text, not code or T9)
               "hold_digits": True,        # without that row: a hold on q-p offers their digits
               "smileys": "emoji",         # the set the smiley key opens first: emoji | emoticons (text, :-))
               # Ster (engine/ster.py): the knob key by the space bar that moves the caret or scrolls;
               # ster_text_speed, ster_scroll_speed: how fast it moves the caret and scrolls (1 = engine/ster.py's rates)
               "ster": True, "ster_text_speed": 1.0, "ster_scroll_speed": 1.0},
    # learn: record new words in the personal dictionary; emoji: emoji for the typed word in the bar (serce: ❤️)
    # no_space_before: characters that take the automatic space after a swiped or picked word away (test/)
    # double_space_period: a second Space right after a word gives ". " (as on phones)
    # spell_swipes: after a swipe no dictionary word fits, the bar also offers its letters (engine/spell.py)
    "prediction": {"autocorrect": True, "auto_space": True, "auto_capitalize": True, "next_word": True,
                   "learn": True, "emoji": True, "no_space_before": "/)]}", "double_space_period": True,
                   "spell_swipes": True},
    # place: where actions for text selected in another program show up: bar (the suggestion bar),
    # bubble (a small window above the selection) or off; clipboard_preview: "Wklej: ..." in the bar
    # for a while after a copy and after entering a text field
    "selection": {"place": "bar", "clipboard_preview": True},
    # autoclick: a key clicks itself when the cursor rests on it for dwell_ms; dwell_repeat: the same key
    # again after a rest twice as long, without leaving it (double letters); dwell_backspace: what Backspace
    # deletes on the rests after the first character: char | word; dwell_swipe: letters are swiped by resting
    # (a rest on a letter starts the path, a rest ends it) instead of clicked one by one
    "accessibility": {"autoclick": False, "dwell_ms": 800, "dwell_repeat": False, "dwell_backspace": "char",
                      "dwell_swipe": False},
    "privacy": {
        # programs (file names) in which nothing is suggested, corrected or learned
        "excluded_apps": ["keepass.exe", "keepassxc.exe", "1password.exe", "bitwarden.exe"],
        "hide_from_capture": False,   # keep the keyboard out of screenshots and screen sharing
        "record_gestures": False,     # keep swipe paths and their words for tuning (engine/gestures.py)
        # private mode, from the top strip or the ⋯ menu: as in a password field, nothing is suggested,
        # corrected, learned or previewed, for fields no program marks as a password; off only by hand
        "private": False,
    },
    # locked: the edges no longer resize the window (it can still be moved)
    # auto_show: come out when a text field gets the focus (it never goes away by itself)
    # minimize: where the strip's _ button puts the keyboard, "taskbar" (a button there) or "tray" (as X does)
    "window": {"x": None, "y": None, "w": BASE_SIZE[0], "h": BASE_SIZE[1], "locked": False, "auto_show": False,
               "minimize": "taskbar"},
    # diver mode: once the cursor has been on the keyboard and then stays away from it for delay_ms, the
    # keyboard dives into a small floating icon; resting on the icon for return_ms (0: at once) or a click on
    # it brings it back where it was, and so does a click into a text field with window.auto_show. icon_place: by the
    # keyboard (right, left: above that corner; below), following it, or custom: icon_x, icon_y, where the user
    # dragged the icon's centre, in screen pixels; it stays there when the keyboard moves.
    # "enabled", not "on": YAML 1.1 reads a bare on: as a boolean key
    "diver": {"enabled": False, "delay_ms": 1500, "unseen_ms": 4000, "return_ms": 500, "icon_size": 40,
              "icon_opacity": 0.85, "icon_place": "right", "icon_x": None, "icon_y": None},
    "hotkey": "ctrl+alt+k",
    # Fn + character -> macro, see engine/macros.py: {"a": {"name": "Powitanie", "text": "Dzień dobry,{enter}"}}
    "macros": {},
    "code_macros": {},   # the same for the code mode: its own set under Fn
    # the keys of the macros last run, newest first, per set ("macros", "code_macros"): the Fn panel's order
    "macro_recent": {},
    "shortcuts": SHORTCUTS,   # the panel shown: the rows of the active group
    # named sets of panel rows, [{"name": "Multimedia", "rows": [...]}]; filled from `shortcuts` when empty
    "shortcut_groups": [],
    "shortcut_group": DEFAULT_GROUP,   # the active one, chosen in the settings
}


_LOCAL_ONLY = ("x", "y")   # window keys that are never exported or imported
_LOCAL_DIVER = ("icon_x", "icon_y")   # nor where the diver icon was dragged: both belong to this computer's screens


LANG_POLISH = 0x15   # primary language id of Polish (LANGID & 0x3FF)


def language_for(langid: int) -> str:
    """The dictionary of a new install for Windows' display language: Polish for Polish, else English."""
    return "pl" if langid & 0x3FF == LANG_POLISH else "en"


def theme_for(dark: bool) -> str:
    """The theme of a new install: Mist in Windows' light mode, Midnight in its dark mode, both in the
    colours of the app icon and the website."""
    return "midnight" if dark else "mist"


def _same_kind(value: Any, default: Any) -> bool:
    """Whether an imported value can stand in for a default: same type, ints accepted for floats."""
    if isinstance(default, bool) or isinstance(value, bool):
        return isinstance(value, bool) and isinstance(default, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float))
    return isinstance(value, type(default))


# Limits of the values a file may bring (the dialog's sliders and lists). A settings file from someone
# else must not, for example, make every key click itself 1 ms after the cursor touches it.
RANGES: dict[str, tuple[float, float]] = {
    "appearance.opacity": (0.2, 1.0), "appearance.idle_opacity": (0.25, 1.0), "appearance.font_scale": (0.7, 1.5),
    "appearance.key_gap": (1, 14), "typing.hold_ms": (150, 1000), "accessibility.dwell_ms": (300, 2000),
    "diver.delay_ms": (0, 3000), "diver.unseen_ms": (1000, 8000), "diver.return_ms": (0, 1000), "diver.icon_size": (32, 128),
    "diver.icon_opacity": (0.3, 1.0), "typing.ster_text_speed": (0.25, 2.0),
    "typing.ster_scroll_speed": (0.25, 2.0),
}
CHOICES: dict[str, tuple[str, ...]] = {
    "appearance.theme": ("graphite", "midnight", "forest", "sand", "mist", "system", "light", "dark", "contrast"),
    "typing.language": ("pl", "en", "pl+en"), "typing.mode": ("qwerty", "t9"), "typing.profile": ("text", "code"),
    "typing.smileys": ("emoji", "emoticons"), "selection.place": ("bar", "bubble", "off"), "accessibility.dwell_backspace": ("char", "word"),
    "window.minimize": ("taskbar", "tray"), "diver.icon_place": ("right", "left", "below", "custom"),
}


def fits(key: str, value: Any) -> bool:
    """Whether `value` is within the limits of the dotted `key` (True for keys without limits)."""
    if key in RANGES:
        low, high = RANGES[key]
        return isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high
    return key not in CHOICES or value in CHOICES[key]


# Options removed in later versions, dropped from a loaded file
REMOVED = ("typing.space_gestures",      # the space bar's drags (Backspace, Enter), removed 2026-12-07
           "typing.ster_sensitivity")    # Ster's zone size, 2026-12-11: two speeds instead


def _sanitize(data: dict) -> None:
    """A loaded file: values of the wrong type or out of their limits go back to their defaults."""
    for section, default in DEFAULTS.items():
        values = data.get(section)
        if not isinstance(default, dict) or section in SEALED or not isinstance(values, dict):
            continue
        for key, fallback in default.items():
            value = values.get(key)
            if fallback is not None and not (_same_kind(value, fallback) and fits(f"{section}.{key}", value)):
                values[key] = copy.deepcopy(fallback)


def _shortcut_rows(value: Any) -> bool:
    """A non-empty list of rows, each a list of buttons with a key combination."""
    return (isinstance(value, list) and bool(value)
            and all(isinstance(row, list) and all(isinstance(b, dict) and isinstance(b.get("keys"), str) for b in row)
                    for row in value))


def _merge(base: dict, override: dict) -> dict:
    """Overlay a loaded file on the defaults so that new options get their default value."""
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or APP_DIR / "settings.yaml"
        self.data = copy.deepcopy(DEFAULTS)
        self.dirty = False
        self._listeners: list[Callable[[str], None]] = []
        self.load_error: str | None = None
        self.first_start = not self.path.exists()   # a new install: no settings saved yet
        if self.path.exists():
            try:
                loaded = yaml.safe_load(self.path.read_text(encoding="utf-8"))
                if loaded is None:   # what a power cut during a save used to leave
                    raise ValueError("the file is empty")
                if not isinstance(loaded, dict):
                    raise ValueError("the top level must be a mapping")
                self.data = _merge(DEFAULTS, loaded)
                _sanitize(self.data)
                for gone in REMOVED:   # options of earlier versions: not kept, not exported
                    section, _, key = gone.partition(".")
                    if isinstance(self.data.get(section), dict) and self.data[section].pop(key, None) is not None:
                        self.dirty = True
                if self.data.get("shortcuts") == _FIRST_SHORTCUTS:   # never customised: take the new panel
                    self.data["shortcuts"] = copy.deepcopy(SHORTCUTS)
                    self.dirty = True
                for section in SEALED:
                    sealed = self.data.get(section)
                    if isinstance(sealed, dict) and set(sealed) == {PROTECTED}:
                        raw = unprotect(base64.b64decode(sealed[PROTECTED]))
                        if raw is None:
                            self.data[section] = {}
                            raise ValueError("the macros were saved by another Windows account")
                        self.data[section] = json.loads(raw.decode("utf-8"))
            except (OSError, ValueError, yaml.YAMLError) as exc:
                # Run on defaults; the next save replaces the file, so a copy of it is kept first
                # (macros sealed by another Windows account can still be read there)
                self.load_error = str(exc)
                try:
                    shutil.copyfile(self.path, self.broken_copy)
                except OSError:
                    pass
        self._sync_groups()

    def _sync_groups(self) -> None:
        """The active group holds what the panel shows (`shortcuts` is what older versions wrote)."""
        groups, active = normalize_groups(self.data.get("shortcut_groups"), self.data.get("shortcuts") or [],
                                          str(self.data.get("shortcut_group", "")))
        self.data["shortcut_groups"], self.data["shortcut_group"] = groups, active

    def get(self, key: str) -> Any:
        """Read by dotted path: get('appearance.opacity')."""
        node = self.data
        for part in key.split("."):
            node = node[part]
        return node

    def set(self, key: str, value: Any) -> None:
        *parents, leaf = key.split(".")
        node = self.data
        for part in parents:
            node = node[part]
        old = node.get(leaf)
        # dicts compare equal in any order; the order of macros is what the user sets, so it counts
        if old == value and not (isinstance(value, dict) and list(old) != list(value)):
            return
        node[leaf] = value
        self.dirty = True
        for listener in list(self._listeners):
            listener(key)

    def export_data(self) -> dict:
        """The settings as plain data, for moving to another computer. Left out: the window position (it
        belongs to this computer's screens), the macros (they may hold passwords and are never imported)
        and the switches only this computer decides (LOCAL_PRIVACY)."""
        data = copy.deepcopy(self.data)
        for key in _LOCAL_ONLY:
            data["window"].pop(key, None)
        for key in _LOCAL_DIVER:
            data["diver"].pop(key, None)
        for section in (*SEALED, "macro_recent"):   # the order of the macros left out goes with them
            data.pop(section, None)
        for key in LOCAL_PRIVACY:
            data["privacy"].pop(key.split(".")[1], None)
        return data

    def import_changes(self, data: dict) -> list[tuple[str, Any]]:
        """What importing `data` would change, as (dotted key, new value), without changing anything.

        Unknown keys and values of the wrong type or out of their limits are skipped, so a damaged or
        foreign file cannot break the app. Never taken: the macros (a macro sends keys, {win+r}cmd{enter}
        under an innocent name; they are typed in by hand), LOCAL_PRIVACY, the window and diver icon position. The
        excluded programs are only added to: a file cannot take a password manager off the list.
        """
        if not isinstance(data, dict):
            raise ValueError("ustawienia w pliku nie są słownikiem")
        changes: list[tuple[str, Any]] = []
        for section, default in DEFAULTS.items():
            if section not in data or section in SEALED:
                continue
            if isinstance(default, dict):
                if not isinstance(data[section], dict):
                    continue
                for key, value in data[section].items():
                    dotted = f"{section}.{key}"
                    if ((section == "window" and key in _LOCAL_ONLY) or (section == "diver" and key in _LOCAL_DIVER)
                            or key not in default or dotted in LOCAL_PRIVACY):
                        continue
                    if dotted == "privacy.excluded_apps" and isinstance(value, list):
                        mine = self.data["privacy"]["excluded_apps"]
                        value = mine + [app for app in dict.fromkeys(str(v).strip().lower() for v in value)
                                        if app and app not in mine]
                    if (_same_kind(value, default[key]) and fits(dotted, value)
                            and value != self.data[section][key]):
                        changes.append((dotted, copy.deepcopy(value)))
            elif section == "shortcuts" and not (_shortcut_rows(data[section]) and panel_fits(data[section])):
                continue
            elif section == "shortcut_groups" and not (
                    valid_groups(data[section]) and len(data[section]) <= MAX_GROUPS
                    and all(panel_fits(group["rows"]) for group in data[section])):
                continue
            elif _same_kind(data[section], default) and data[section] != self.data[section]:
                changes.append((section, copy.deepcopy(data[section])))
        return changes

    def import_data(self, data: dict) -> list[str]:
        """Take over the settings of an export (see import_changes); returns the dotted keys that changed.
        Every change goes through `set`, so it applies live like a change in the dialog."""
        changed = []
        for key, value in self.import_changes(data):
            self.set(key, value)
            changed.append(key)
        before = (copy.deepcopy(self.data["shortcut_groups"]), self.data["shortcut_group"])
        self._sync_groups()   # an older export has no groups: its panel goes into the active one
        if (self.data["shortcut_groups"], self.data["shortcut_group"]) != before:
            self.dirty = True
        return changed

    def subscribe(self, listener: Callable[[str], None]) -> None:
        self._listeners.append(listener)

    def save(self) -> None:
        if not self.dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = self.data
        for section in SEALED:   # macro texts may hold addresses or passwords: stored encrypted
            if data.get(section):
                sealed = protect(json.dumps(data[section], ensure_ascii=False).encode("utf-8"))
                if sealed.startswith(MAGIC):
                    data = {**data, section: {PROTECTED: base64.b64encode(sealed).decode("ascii")}}
        text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=200)
        write_atomic(self.path, text.encode("utf-8"))
        self.dirty = False

    @property
    def broken_copy(self) -> Path:
        """Where an unreadable settings file is copied before it is replaced."""
        return self.path.with_name("settings.bad.yaml")
